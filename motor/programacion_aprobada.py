"""Lee la programación aprobada de una hoja de QA autorizada."""
from collections import Counter
from datetime import date, timedelta
from io import BytesIO
from math import isfinite

from openpyxl import load_workbook

from .programacion import fecha_caja, workbook_key
from .tiempos import norm

TAB = "Programacion QA"
COLUMNS = ("REVISION", "APROBACION", "CAJA", "USUARIOWDE", "ASESOR", "FECHA",
           "ESTADOPROGRAMACION", "HORASDECONEXION")


def revision(service, file_id):
    file = service.files().get(
        fileId=file_id, fields="id,version,trashed,mimeType", supportsAllDrives=True,
    ).execute()
    if file.get("trashed") or file.get("mimeType") != "application/vnd.google-apps.spreadsheet" or not file.get("version"):
        raise ValueError("La programación QA debe ser una hoja de Google activa y versionada")
    return file["id"], file["version"]


def approved_rows(values, period):
    values = iter(values)
    headers = [workbook_key(v) for v in next(values, ())]
    if any(headers.count(field) != 1 for field in COLUMNS):
        raise ValueError("Columnas incompletas o duplicadas en Programacion QA")
    selected = {}
    seen = set()
    for row in values:
        row = dict(zip(headers, row))
        if workbook_key(row["APROBACION"]) != "APROBADA":
            continue
        day = fecha_caja(row["FECHA"])
        if not day:
            raise ValueError("Fecha inválida en una fila aprobada")
        if not day.startswith(period + "-"):
            continue
        team = workbook_key(row["CAJA"])
        key, name = norm(row["USUARIOWDE"]), norm(row["ASESOR"])
        rev = str(row["REVISION"]).strip()
        if team not in {"HOGAR", "MOVIL"} or not key or not name or not rev.isdecimal() or int(rev) < 1:
            raise ValueError("Identidad, campaña o revisión inválida en programación aprobada")
        identity = team, key, day
        if (*identity, rev) in seen:
            raise ValueError("El mismo asesor y día se repite en una revisión")
        seen.add((*identity, rev))
        if identity not in selected or int(rev) > selected[identity][0]:
            selected[identity] = int(rev), row

    rests = Counter()
    result = []
    for (team, key, day), (_, row) in sorted(selected.items()):
        state = workbook_key(row["ESTADOPROGRAMACION"])
        if state == "SINPROGRAMAR":
            continue
        if state not in {"TRABAJO", "COMPENSADOTRABAJADO", "DESCANSO", "COMPENSADO", "DESCANSOMEDICO", "VACACIONES", "PERMISO"}:
            raise ValueError("Estado inválido en programación aprobada")
        if state == "DESCANSO":
            current = date.fromisoformat(day)
            rests[team, key, current - timedelta(days=current.weekday())] += 1
        if state in {"TRABAJO", "COMPENSADOTRABAJADO"}:
            hours = float(str(row["HORASDECONEXION"]).replace(",", "."))
            if not isfinite(hours) or not 0 < hours <= 24:
                raise ValueError("Horas de conexión inválidas en turno aprobado")
        else:
            hours = 0
        result.append(dict(name=norm(row["ASESOR"]), key=key, date=day, team=team,
                           hours=hours, status="ACTIVO" if hours else "DESCANSO", approved=True))
    if any(count > 1 for count in rests.values()):
        raise ValueError("Hay más de un descanso semanal aprobado para un asesor")
    return result


def load(service, file_id, period):
    payload = service.files().export(
        fileId=file_id, mimeType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ).execute()
    with BytesIO(payload) as stream:
        book = load_workbook(stream, read_only=True, data_only=True)
        try:
            if TAB not in book.sheetnames:
                raise ValueError(f"Falta la pestaña {TAB}")
            return approved_rows(book[TAB].values, period)
        finally:
            book.close()
