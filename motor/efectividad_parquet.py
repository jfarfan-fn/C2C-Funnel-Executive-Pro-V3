"""Instantánea de Efectividad activa, compartida por ambas campañas."""
from hashlib import sha256
from io import BytesIO
import json

import polars as pl

from .fuentes import descargar

SCHEMA = "efectividad-v1"
ACTIVE_PERIOD = "2026-12"
FILE_NAME = "efectividad-2026-12.parquet"


def metadata(service, file_id):
    item = service.files().get(
        fileId=file_id, fields="name,parents,trashed,size,sha256Checksum,properties,capabilities(canEdit)",
        supportsAllDrives=True,
    ).execute()
    if item.get("trashed") or item.get("name") != FILE_NAME:
        raise ValueError("Archivo activo de Efectividad incorrecto")
    return item


def fingerprint(revisions):
    return sha256(json.dumps([SCHEMA, revisions], sort_keys=True).encode()).hexdigest()


def load(service, file_id, item):
    props = item.get("properties") or {}
    size = int(item.get("size") or 0)
    if (props.get("schema") != SCHEMA or not props.get("sha256")
            or props["sha256"] != item.get("sha256Checksum") or not 0 < size <= 16 * 1024 * 1024):
        raise ValueError("Manifiesto activo de Efectividad inválido")
    payload = descargar(service, file_id)
    if len(payload) != size or sha256(payload).hexdigest() != props["sha256"]:
        raise ValueError("Integridad del Parquet de Efectividad inválida")
    frame = pl.read_parquet(BytesIO(payload))
    if set(frame["campaign"]) != {"HOGAR", "MOVIL"} or set(frame["period"]) != {ACTIVE_PERIOD}:
        raise ValueError("Campañas o periodo incorrectos")
    return frame
