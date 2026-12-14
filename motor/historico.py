"""Archivo Parquet de meses cerrados. El portal lo abre exclusivamente para lectura."""
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

CLOSED_MONTHS = {
    "9.Set": "2026-09",
    "10.Oct": "2026-10",
    "11.Nov": "2026-11",
}
ACTIVE_MONTH = "12.Dic"
ACTIVE_PERIOD = "2026-12"
SECTIONS = ("rows", "needs", "schedule", "errors", "validations")


def archive_path(period):
    directory = os.getenv("FUNNEL_HORAS_ARCHIVE_DIR")
    if not directory:
        return None
    path = Path(directory)
    if not path.is_absolute() or not path.is_mount():
        return None
    return path / f"{period}.parquet"


def drive_reference(month):
    manifest = json.loads(os.getenv("FUNNEL_HORAS_ARCHIVE_DRIVE", "{}"))
    entry = manifest.get(month)
    if entry is None:
        return None
    file_id, digest = entry["file_id"], entry["sha256"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", file_id) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Referencia histórica inválida")
    return file_id, digest


@lru_cache(maxsize=1)
def _verified_dataset(period, digest, payload):
    if hashlib.sha256(payload).hexdigest() != digest:
        raise ValueError("El consolidado histórico cambió")
    with tempfile.TemporaryDirectory() as workspace:
        pending = Path(workspace) / f"{period}.parquet"
        pending.write_bytes(payload)
        return read_snapshot(pending, period)


def load_hours_snapshot(month, period, drive):
    path = archive_path(period)
    if path is not None and path.is_file():
        return read_snapshot(path, period)
    active_id = os.getenv("FUNNEL_HORAS_ACTIVE_FILE_ID") if period == ACTIVE_PERIOD else None
    reference = (active_id, None) if active_id else drive_reference(month)
    if reference is None:
        return None
    file_id, digest = reference
    service = drive()
    metadata = service.files().get(
        fileId=file_id, fields="name,size,trashed,properties,sha256Checksum", supportsAllDrives=True,
    ).execute()
    if metadata.get("trashed") or metadata.get("name") != f"{period}.parquet":
        raise ValueError("Archivo histórico no válido")
    if active_id:
        props = metadata.get("properties") or {}
        digest = props.get("sha256", "")
        if (props.get("schema") != "horas-diarias-v1" or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or metadata.get("sha256Checksum") != digest):
            raise ValueError("Manifiesto de Horas activo inválido")
    if not 0 < int(metadata.get("size") or 0) <= 16 * 1024 * 1024:
        raise ValueError("Tamaño de archivo histórico no permitido")
    from .fuentes import descargar
    payload = descargar(service, file_id)
    if len(payload) != int(metadata["size"]):
        raise ValueError("Tamaño de archivo histórico incorrecto")
    return _verified_dataset(period, digest, payload)


def read_snapshot(path, period):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as connection:
        records = connection.execute(
            "SELECT period, section, payload FROM read_parquet(?) ORDER BY ordinal",
            [str(path)],
        ).fetchall()
    if not records or any(stored_period != period for stored_period, _, _ in records):
        raise ValueError("Periodo incorrecto en el archivo histórico")
    if len(records) != len(SECTIONS) or set(section for _, section, _ in records) != set(SECTIONS):
        raise ValueError("Estructura histórica incorrecta")
    dataset = {section: json.loads(payload) for _, section, payload in records}
    validate_snapshot(period, dataset)
    return dataset


def validate_snapshot(period, dataset):
    from datetime import date

    if set(dataset) != set(SECTIONS):
        raise ValueError("Secciones históricas incompletas")
    if not isinstance(dataset["validations"], dict) or any(
        not isinstance(dataset[key], list) for key in SECTIONS if key != "validations"
    ):
        raise ValueError("Tipos incorrectos en el consolidado")
    if not dataset["rows"] or not dataset["needs"]:
        raise ValueError("El consolidado requiere registros y metas")
    for key in ("rows", "needs"):
        if any(date.fromisoformat(row["date"]).isoformat()[:7] != period for row in dataset[key]):
            raise ValueError("El consolidado contiene fechas de otro mes")
    if any(row["month"] != period for row in dataset["schedule"]):
        raise ValueError("El consolidado contiene programación de otro mes")


