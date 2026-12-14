"""Revisiones independientes y lectura verificada de archivos publicados."""
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import logging
import os

from memoria import measured
from threading import Lock
from time import monotonic

import polars as pl

from .fuentes import listar, descargar
from . import efectividad_parquet
from .operaciones_datos import lts, cloud, effectiveness

FOLDER = "application/vnd.google-apps.folder"
MONTHS = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic")
CAMPAIGNS = ("HOGAR", "MOVIL")
BASE = "2026-09"
FILES = {
    "LTS": ("CAMB_DOMICILIO.csv", "ISLA_RETENCION.csv", lts),
    "Innteracciones": ("interacciones Hogar.csv", "interacciones movil.csv", cloud),
    "Efectividad": ("bt_efectividad_hogar.xlsx", "bt_retencion_movil.xlsx", effectiveness),
}


def exact(items, name, folder=False, optional=False):
    candidates = [item for item in items if item["name"].casefold() == name.casefold()
                  and (item["mimeType"] == FOLDER) == folder]
    if not candidates and optional:
        return None
    if len(candidates) != 1:
        raise ValueError(f"{name}: {len(candidates)} coincidencias")
    return candidates[0]


def root_id(service, preferred):
    info = service.files().get(fileId=preferred, fields="id,name", supportsAllDrives=True).execute()
    if info["name"].strip().casefold() == "c2c darsh":
        return info["id"]
    page = service.files().list(
        q=f"name = 'C2C DARSH' and mimeType = '{FOLDER}' and trashed = false",
        fields="nextPageToken,files(id,name,mimeType)", pageSize=100,
        includeItemsFromAllDrives=True, supportsAllDrives=True,
    ).execute()
    if page.get("nextPageToken"):
        raise ValueError("Carpeta C2C DARSH ambigua")
    return exact(page["files"], "C2C DARSH", folder=True)["id"]


def month_labels(period):
    month = int(period[-2:])
    label = MONTHS[month-1]
    return f"{month:02d}.{label}", f"{month}.{label}"


def month_folder(service, parent, period):
    entries = listar(service, parent)
    year = exact(entries, period[:4], folder=True, optional=True)
    names = (*month_labels(period), period)
    if year:
        entries = listar(service, year["id"])
    elif period[:4] != "2026":
        names = (period,)
    candidates = [item for item in entries if item["mimeType"] == FOLDER and
                  item["name"].casefold() in {name.casefold() for name in names}]
    if len(candidates) != 1:
        raise ValueError(f"Carpeta del periodo {period}: {len(candidates)} coincidencias")
    return candidates[0]["id"]


def revision_of(entry):
    return tuple(entry.get(field) for field in ("id", "md5Checksum", "modifiedTime", "size"))


@dataclass(frozen=True)
class Snapshot:
    frame: pl.DataFrame
    revision: tuple
    checked: float
    stale: bool = False
    sealed: bool = False


LOGGER = logging.getLogger("gunicorn.error")


class SourceCache:
    def __init__(self, drive, root, ttl=60):
        self.drive = drive
        self.root = root
        self.ttl = ttl
        self.entries = OrderedDict()
        self.lock = Lock()

    def _remember(self, key, snapshot):
        self.entries[key] = snapshot
        self.entries.move_to_end(key)
        budget_bytes = 80 * 1024 * 1024
        while len(self.entries) > 8 or (len(self.entries) > 1 and sum(
            item.frame.estimated_size() for item in self.entries.values()
        ) > budget_bytes):
            self.entries.popitem(last=False)

    def _published(self, service, roots, period, source, campaign):
        cache = exact(roots, "CACHE_OPERACIONES", folder=True, optional=True)
        cache_root = os.getenv("FUNNEL_OPERACIONES_CACHE_ROOT") or (cache and cache["id"])
        if not cache_root:
            return None
        directory = month_folder(service, cache_root, period)
        files = listar(service, directory)
        reference = exact(files, "manifiesto.json", optional=True)
        if not reference:
            return None
        manifest = json.loads(descargar(service, reference["id"]))
        if manifest.get("period") != period or manifest.get("schema") != 1:
            raise ValueError("Manifiesto de Operaciones incompatible")
        entry = manifest.get("sources", {}).get(source, {}).get(campaign)
        if not entry:
            return None
        file = exact(files, entry["file"])
        raw = measured(LOGGER, "descarga_parquet", descargar, service, file["id"])
        digest = sha256(raw).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError("Parquet de Operaciones con SHA-256 inválido")
        return Snapshot(measured(LOGGER, "lectura_parquet", pl.read_parquet, BytesIO(raw)), tuple(entry["revision"]), monotonic(),
                        sealed=manifest.get("sealed") is True)

    def _active_effectiveness(self, service, file_id, now):
        item = efectividad_parquet.metadata(service, file_id)
        revision = (file_id, item.get("sha256Checksum"))
        keys = [(efectividad_parquet.ACTIVE_PERIOD, "Efectividad", name) for name in CAMPAIGNS]
        if all(key in self.entries and self.entries[key].revision == revision for key in keys):
            for key in keys:
                self._remember(key, Snapshot(self.entries[key].frame, revision, now))
            return
        frame = measured(LOGGER, "parquet:efectividad", efectividad_parquet.load, service, file_id, item)
        for key in keys:
            filtered = frame.filter(pl.col("campaign") == key[2]).drop("campaign")
            self._remember(key, Snapshot(filtered, revision, now))

    def get(self, period, source, campaign, allow_published=True, *, require_sealed=False):
        key = period, source, campaign
        with self.lock:
            previous = self.entries.get(key)
            if previous is not None:
                self.entries.move_to_end(key)
            now = monotonic()
            if previous and (previous.sealed or not require_sealed and now - previous.checked < self.ttl):
                return previous
            try:
                service = self.drive()
                file_id = os.getenv("FUNNEL_EFECTIVIDAD_ACTIVE_FILE_ID")
                if file_id and source == "Efectividad" and period == efectividad_parquet.ACTIVE_PERIOD:
                    try:
                        self._active_effectiveness(service, file_id, now)
                        return self.entries[key]
                    except ValueError:
                        if previous is not None:
                            raise
                        LOGGER.warning("Parquet activo de Efectividad aún no disponible; se usa la fuente original")
                roots = listar(service, root_id(service, self.root))
                if previous is None and allow_published:
                    try:
                        previous = self._published(service, roots, *key)
                    except ValueError:
                        previous = None
                    if previous and previous.sealed:
                        self._remember(key, previous)
                        return previous
                if require_sealed:
                    raise ValueError("No hay un derivado sellado para el periodo.")
                folder = exact(roots, source, folder=True)["id"]
                directory = month_folder(service, folder, period)
                *names, parser = FILES[source]
                entry = exact(listar(service, directory), names[CAMPAIGNS.index(campaign)])
                revision = revision_of(entry)
                if previous and previous.revision == revision:
                    result = Snapshot(previous.frame, revision, now)
                else:
                    raw = measured(LOGGER, f"descarga:{source}", descargar, service, entry["id"])
                    records = parser(raw, period, campaign) if source == "Efectividad" else parser(raw, period)
                    frame = measured(LOGGER, f"lectura:{source}", lambda: pl.DataFrame(list(records), infer_schema_length=None))
                    result = Snapshot(frame, revision, now)
            except Exception:
                if previous is None or require_sealed:
                    raise
                result = Snapshot(previous.frame, previous.revision, now, stale=True)
            self._remember(key, result)
            return result
