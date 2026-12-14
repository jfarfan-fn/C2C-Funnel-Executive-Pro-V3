from datetime import datetime, date, time, timedelta
import math
import unicodedata

from .fuentes import carpeta, listar, libro
from .tiempos import norm

def horas(value, number_format="General"):
    if isinstance(value, timedelta):
        result = value.total_seconds() / 3600
    elif isinstance(value, time):
        result = value.hour + value.minute / 60 + value.second / 3600
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        from openpyxl.styles.numbers import is_date_format
        result = value * 24 if is_date_format(number_format) else value
    elif isinstance(value, str) and value.strip():
        try:
            parts = [float(part.replace(",", ".")) for part in value.strip().split(":")]
            if len(parts) > 3 or any(not 0 <= part < 60 for part in parts[1:]):
                return None
            result = sum(part / 60 ** index for index, part in enumerate(parts))
        except ValueError:
            return None
    else:
        return None
    return result if math.isfinite(result) and result >= 0 else None


MONTH_NAMES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
               "septiembre", "octubre", "noviembre", "diciembre")


def periodo(value, year_month):
    if isinstance(value, date):
        return value.strftime("%Y-%m") == year_month
    key = workbook_key(value)
    if fecha_caja(value) is not None:
        return fecha_caja(value).startswith(year_month)
    year, month = year_month.split("-")
    names = {
        "09": {"SEP", "SEPT", "SET", "SEPTIEMBRE", "SETIEMBRE"},
        "10": {"OCT", "OCTUBRE"},
        "11": {"NOV", "NOVIEMBRE"},
        "12": {"DIC", "DICIEMBRE"},
    }.get(month, {MONTH_NAMES[int(month) - 1].upper(), MONTH_NAMES[int(month) - 1][:3].upper()})
    return key in {workbook_key(year_month), str(int(month)), month} or any(
        key in {name, f"{int(month)}{name}", f"{month}{name}", f"{name}{year}"}
        for name in names
    )


def fecha_caja(value):
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, str):
        for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
            try:
                return datetime.strptime(value.strip(), pattern).date().isoformat()
            except ValueError:
                continue
    return None


def workbook_key(value):
    text = unicodedata.normalize("NFKD", norm(value))
    return "".join(c for c in text if c.isalnum() and not unicodedata.combining(c))


def programacion_libro(service, root):
    extras = carpeta(service, root, "Extras")
    candidates = [
        item for item in listar(service, extras)
        if workbook_key(item["name"]) == workbook_key("Programacion C2c.xlsx")
        and item["name"].strip().casefold().endswith(".xlsx")
    ]
    if not candidates:
        raise ValueError("No se encontró Programacion C2c.xlsx en Extras")
    eligible, inventory = [], []
    try:
        for item in candidates:
            book = libro(service, item["id"])
            inventory.append(f'{item["name"]} ({item["id"]}): {", ".join(book.sheetnames)}')
            keys = [workbook_key(name) for name in book.sheetnames]
            if all(keys.count(required) == 1 for required in ("PROGRAMACION", "CAJA")):
                eligible.append((item, book))
            else:
                book.close()
        if len(eligible) != 1:
            raise ValueError("Se requiere un único libro con Programacion y Caja. " + " | ".join(inventory))
    except Exception:
        for _, book in eligible:
            book.close()
        raise
    return eligible[0]


def cargar_programacion(service,root):
    _, wb = programacion_libro(service, root)
    needs, roster=[],[]
    try:
        for name, output in [("Caja",needs),("Programacion",roster)]:
            matches=[s for s in wb.sheetnames if workbook_key(s) == workbook_key(name)]
            if len(matches)!=1:
                raise ValueError('Hoja requerida '+name+'; disponibles: '+', '.join(wb.sheetnames))
            rows=wb[matches[0]].iter_rows()
            headers=[workbook_key(cell.value) for cell in next(rows, ())]
            required = {"DIA", "HORASPLANIFICADASHOGAR", "HORASPLANIFICADASMOVIL"} if name == "Caja" else {"ASESOR", "MES", "HORASDIARIAS"}
            if any(headers.count(key) != 1 for key in required):
                raise ValueError(f"Encabezados faltantes o duplicados en {name}")
            for cells in rows:
                r=dict(zip(headers,(cell.value for cell in cells)))
                formats=dict(zip(headers,(getattr(cell, "number_format", "General") for cell in cells)))
                if name=="Caja":
                    d=fecha_caja(r.get("DIA"))
                    if d is None: continue
                    for team in ("HOGAR","MOVIL"):
                        key = "HORASPLANIFICADAS" + team
                        value=horas(r.get(key), formats.get(key, "General"))
                        if value is not None: output.append(dict(date=d,team=team,need=value))
                else:
                    if not r.get("ASESOR"): continue
                    team = workbook_key(r.get("CAJA"))
                    if team.endswith(("HOGAR", "MOVIL")):
                        team = "HOGAR" if team.endswith("HOGAR") else "MOVIL"
                    output.append(dict(
                        name=norm(r["ASESOR"]), month=r.get("MES"),
                        hours=horas(r.get("HORASDIARIAS"), formats["HORASDIARIAS"]),
                        team=team, status=norm(r.get("STATUS")),
                        supervisor=norm(r.get("SUPERVISOR")), modality=norm(r.get("MODALIDAD")),
                        date=fecha_caja(r.get("FECHA") or r.get("DIA")),
                    ))
    finally: wb.close()
    return needs,roster
