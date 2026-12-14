"""Transformaciones de Operaciones a partir de los tres Power Query."""
from bisect import bisect_left
from collections import defaultdict
import csv
from datetime import date, datetime, time, timedelta, timezone
from io import BytesIO, StringIO
import math

import polars as pl

from .fuentes import header_key

LIMA = timezone(timedelta(hours=-5))
LTS = (
    "inin-outbound-id", "phoneNumber", "attempt", "date", "socialMediaName",
    "CallRecordLastAttempt-phoneNumber", "CallRecordLastResult-phoneNumber",
    "CallRecordLastAgentWrapup-phoneNumber",
)
CLOUD = ("Fecha", "Identificación de contacto", "Dirección inicial", "ID de conversación")


def csv_rows(raw, fields, required=None):
    required = fields if required is None else required
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    content = raw.decode(encoding)
    expected = [header_key(field) for field in fields]
    mandatory = {header_key(field) for field in required}
    matches = []
    for delimiter in (",", ";", "\t"):
        stream = csv.reader(StringIO(content, newline=""), delimiter=delimiter, strict=True)
        try:
            headers = [header_key(name) for name in next(stream, [])]
        except csv.Error:
            continue
        if all(headers.count(key) == 1 for key in mandatory) and all(headers.count(key) <= 1 for key in expected):
            matches.append((stream, headers))
    if len(matches) != 1:
        raise ValueError("Encabezados CSV faltantes, duplicados o separador ambiguo")
    stream, headers = matches[0]
    positions = [headers.index(key) if key in headers else None for key in expected]
    for row in stream:
        if not any(row):
            continue
        if len(row) != len(headers):
            raise ValueError(f"Fila CSV incompatible en línea {stream.line_num}")
        yield tuple((row[index] or None) if index is not None else None for index in positions)


def timestamp(value, local=False):
    if value is None:
        return None
    value = value.strip()
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        for pattern in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%y %H:%M:%S",
                        "%d/%m/%y %H:%M", "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y", "%d/%m/%y"):
            try:
                result = datetime.strptime(value, pattern)
                break
            except ValueError:
                continue
        else:
            return None
    if local and result.tzinfo is not None:
        result = result.astimezone(LIMA)
    return result.replace(tzinfo=None)


def identifier(value):
    return (value or "").strip().lower() or None


def number(value):
    try:
        result = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def lts(raw, period):
    for key, phone, attempt, raw_date, origin, last_attempt, result, wrapup in csv_rows(raw, LTS, ("inin-outbound-id", "attempt", "date")):
        original = timestamp(raw_date)
        local = timestamp(raw_date, local=True)
        parsed = number(attempt)
        count = int(round(parsed)) if parsed is not None and abs(parsed) < 2**63 - 1024 else None
        if original and original.strftime("%Y-%m") != period:
            continue
        yield dict(
            id=identifier(key), phone=phone, attempt=count, original=original, local=local,
            origin=origin, last_attempt=last_attempt, last_result=result, wrapup=wrapup,
            anomalous=bool(attempt is not None and (count is None or parsed < 0 or parsed != count)),
        )


def cloud(raw, period):
    seen = set()
    for raw_date, key, direction, conversation in csv_rows(raw, CLOUD):
        when = timestamp(raw_date, local=True)
        key = identifier(key)
        if key and when and (direction or "").strip().upper() in {"SALIENTE", "OUTBOUND"}:
            record = (key, when, conversation)
            if record not in seen:
                seen.add(record)
                yield dict(id=key, called=when, conversation=conversation)


def management_window(registered):
    day = registered.date()
    if registered.hour >= 19:
        following = day + timedelta(days=1)
        return datetime.combine(following, time(8)), datetime.combine(following, time(9))
    return max(registered, datetime.combine(day, time(9))), datetime.combine(day, time(19))


def response_times(records, calls):
    groups, outbound = defaultdict(dict), defaultdict(list)
    for row in records:
        if not row["id"] or row["local"] is None:
            continue
        per_day = groups[row["id"]]
        day = row["local"].date()
        first, maximum = per_day.get(day, (row, None))
        attempt = row["attempt"]
        if attempt is not None:
            maximum = max(attempt, maximum) if maximum is not None else attempt
        per_day[day] = (min(first, row, key=lambda r: r["local"]), maximum)
    for key, when, _ in {(r["id"], r["called"], r["conversation"]) for r in calls}:
        outbound[key].append(when)
    for key, days in groups.items():
        ordered = sorted(days.values(), key=lambda pair: pair[0]["local"])
        times = sorted(outbound[key])
        for index, (row, attempt) in enumerate(ordered):
            registered = row["local"]
            left = bisect_left(times, registered)
            right = bisect_left(times, ordered[index+1][0]["local"]) if index+1 < len(ordered) else len(times)
            first = times[left] if left < right else None
            start, end = management_window(registered)
            status = "SIN LLAMADA" if first is None else (
                "DENTRO DE HORARIO" if start <= first <= end else "FUERA DE HORARIO"
            )
            yield dict(
                id=key, original=row["original"], registered=registered, attempt=attempt,
                first=first, calls=right-left, seconds=(first-registered).total_seconds() if first else 0,
                status=status,
            )


def excel_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    stamp = timestamp(str(value))
    if stamp:
        return stamp.date()
    serial = number(value)
    return date(1899, 12, 30) + timedelta(days=int(serial)) if serial and 0 < serial < 100000 else None


def first_text(*values):
    return next((str(v).strip() for v in values if v is not None and str(v).strip()), None)


def effectiveness(raw, period, campaign):
    source = pl.read_excel(BytesIO(raw), sheet_name="Hoja1", engine="calamine", infer_schema_length=None)
    home = campaign == "HOGAR"
    center, skill = ("centro_efectiva", "habilidad_efectiva") if home else ("centro", "habilidad_actual")
    interaction, day_col = ("interaccion", "Fecha_de_apertura") if home else ("INTERACCION", "fecha")
    required = {center, skill, interaction, day_col} | (
        {"periodo", "PRODUCTO", "RETENIDO", "cantidad_bundles"} if home else {"categoria"}
    )
    missing = required.difference(source.columns)
    if missing:
        raise ValueError("Columnas BI faltantes: " + ", ".join(sorted(missing)))

    for row in source.iter_rows(named=True):
        def norm(field):
            return (first_text(row.get(field)) or "").upper()

        if norm(center) != "A365 PERU" or norm(interaction) != "C2C" or norm(skill) != f"RETENCIONES C2C - {campaign}":
            continue
        day = excel_date(row[day_col])
        if home:
            if norm("periodo") != period.replace("-", "") or norm("PRODUCTO") != "FIBRA":
                continue
            retained_raw = number(row["RETENIDO"])
            retained = retained_raw or 0
            net = number(row["cantidad_bundles"])
            gross = max(net, 0) if net is not None else None
            intentions = retained + (net or 0)
            result = "Retenido" if retained > 0 else (
                "No retenido" if (net or 0) > 0 else "Ajuste de baja" if (net or 0) < 0 else "Sin clasificar"
            )
            agent = first_text(row.get("usuario_efectivo"), row.get("usuario"))
            tool = row.get("herramienta_efectiva")
            integration = first_text(row.get("Integration_Id"))
            order = first_text(integration, row.get("numero_orden_r"))
            platform = row.get("plataforma_efectiva")
        else:
            if day is None or day.strftime("%Y-%m") != period:
                continue
            retained = retained_raw = int(norm("categoria") == "RETENIDO")
            net = gross = int(norm("categoria") == "NO RETENIDO")
            intentions = 1
            result = "Retenido" if retained else "No retenido" if net else "Sin clasificar"
            agent, tool = row.get("usuario"), row.get("herramienta")
            integration = None
            order = first_text(row.get("numero_orden"), row.get("numero_de_orden"))
            platform = first_text(row.get("PLATAFORMA_OFICIAL"), row.get("plataforma"), row.get("PLATAFORMA"))
        motive = row.get("motivos")
        yield dict(
            date=day, retained=retained, retained_raw=retained_raw, net=net, gross=gross,
            intentions=intentions, result=result, agent=first_text(agent), motive=first_text(motive),
            tool=first_text(tool), classification=first_text(tool if retained == 1 else motive),
            integration=integration, order=order, reference=first_text(order, row.get("N_de_SS")),
            service=first_text(row.get("N_de_SS")), platform=first_text(platform),
            state=first_text(row.get("Estado")) if home else None, skill=first_text(row[skill]), period=period,
        )
