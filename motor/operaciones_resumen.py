"""Agregados diarios sin publicar identificadores, teléfonos ni filas de Drive."""
from collections import Counter, defaultdict
from pathlib import Path
import unicodedata
from tempfile import TemporaryDirectory

import duckdb

CONTACT = {
    "CONTACTADO VÁLIDO": "Válido", "VÁLIDO": "Válido",
    "CONTACTADO NO VÁLIDO": "No válido", "NO VÁLIDO": "No válido",
    "CONTACTADO VÁLIDO PENDIENTE": "Válido pendiente", "VÁLIDO PENDIENTE": "Válido pendiente",
    "NO CONTACTADO": "No contactado",
    "PASO_POR_OUTBOUND_FLOW": "Sistema",
}


def query(frame, sql):
    with TemporaryDirectory() as directory, duckdb.connect(config={"threads": 1}) as db:
        path = Path(directory) / "source.parquet"
        frame.write_parquet(path)
        return db.execute(sql, [str(path)]).fetchall()


def code_key(value):
    return "".join(char for char in unicodedata.normalize("NFKD", (value or "").strip().upper())
                   if not unicodedata.combining(char))


def contact_class(code, mapping):
    exact = mapping.get(code)
    if exact is not None:
        return exact
    fields = code.split("_", 2)
    if len(fields) == 3 and fields[0] == "CONTACTADO":
        result = mapping.get(fields[1])
        if result in {"Válido", "No válido", "Válido pendiente"}:
            return result
    if len(fields) == 3 and fields[0] == fields[1] == "NO CONTACTADO":
        return "No contactado"
    return "Sistema" if code.startswith("ININ-") else "Sin clasificar" if code else "Sin información"


def lead_origin(value):
    clean = (value or "").strip()
    code = code_key(clean)
    known = {"APP": "App", "WEB": "Web", "WEB PRIVADA": "Web", "WEB PUBLICA": "Web",
             "WHATSAPP": "WhatsApp", "WSP_CLAUDIA": "Claudia", "CLAUDIA": "Claudia"}
    return known.get(code, clean or "Sin información")


def daily_lts(frame, mapping):
    if frame.is_empty():
        return []
    mapping = {code_key(key): value for key, value in {**CONTACT, **mapping}.items()}
    rows = []
    for day, hour, attempt, wrapup, origin, anomalous, count in query(frame, """
            SELECT CAST(original AS DATE), HOUR(CAST(original AS TIMESTAMP)), attempt, wrapup, origin, anomalous, COUNT(*)
            FROM read_parquet(?)
            GROUP BY ALL
            ORDER BY 1, 2, 3
    """):
        code = code_key(wrapup)
        contact = contact_class(code, mapping)
        rows.append([day.isoformat() if day else None, hour, attempt, contact, lead_origin(origin), anomalous, count])
    return rows


def daily_effectiveness(frame):
    if frame.is_empty():
        return []
    return query(frame, """
            SELECT CAST(date AS VARCHAR), agent, motive, tool,
                   SUM(retained), SUM(CAST(net AS DOUBLE)), SUM(CAST(gross AS DOUBLE)), SUM(intentions),
                   COUNT(*) FILTER (WHERE result = 'Sin clasificar'), COUNT(*)
            FROM read_parquet(?)
            GROUP BY ALL ORDER BY 1
    """)


def daily_calls(calls, period):
    per_day = Counter(row["called"].date().isoformat() for row in calls)
    return [[day, count] for day, count in sorted(per_day.items()) if day.startswith(period + "-")]


def daily_response(records, responses):
    data = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    keys = {(row["id"], row["original"], row["local"]) for row in records}
    for row in responses:
        original = row["original"]
        if original is None or (row["id"], original, row["registered"]) not in keys:
            continue
        key = original.date().isoformat(), original.hour
        item = data[key]
        item[0] += row["calls"]
        item[1] += row["first"] is None
        item[2] += row["first"] is not None
        item[3] += row["seconds"]
        item[4] += row["status"] == "DENTRO DE HORARIO"
        item[5] += row["status"] == "FUERA DE HORARIO"
    return [(day, hour, *values) for (day, hour), values in sorted(data.items())]
