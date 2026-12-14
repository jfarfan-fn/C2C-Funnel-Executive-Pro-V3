"""Carga de solo lectura compartida por Executive Pro y la comprobación de QA."""
from collections import Counter, defaultdict
import re

import os

from .programacion_aprobada import load as load_approved
from .indicadores import asesores, cumplimiento
from .programacion import cargar_programacion, periodo, workbook_key
from .tiempos import cargar
from .validaciones import cargar_validaciones


def name_tokens(name):
    return tuple(sorted(workbook_key(word) for word in re.findall(r"[^\W_]+", name)))


def cargar_dataset(service, root, month, audit=None, period=None):
    rows, errors = cargar(service, root, month, **({"audit": audit} if audit else {}))
    if period:
        rows = [row for row in rows if row["date"].startswith(period + "-")]
    needs, program = cargar_programacion(service, root)
    validations = cargar_validaciones(service, root)
    roster, by_tokens = defaultdict(list), defaultdict(list)
    for person in program:
        roster[workbook_key(person["name"])].append(person)
        by_tokens[name_tokens(person["name"])].append(person)

    advisors = {(r["key"], r["name"], r["date"][:7], r["team"]) for r in rows}
    schedule = []
    for key, name, year_month, campaign in sorted(advisors):
        people = roster[workbook_key(name)]
        if not people:
            candidates = by_tokens[name_tokens(name)]
            if len({workbook_key(p["name"]) for p in candidates}) == 1:
                people = candidates
        current = [p for p in people if periodo(p["month"], year_month)]
        matches = [p for p in current if p["team"] in ("", campaign)]
        exact = [p for p in matches if p["team"] == campaign]
        matches = exact or matches
        if len(matches) == 1 and matches[0]["hours"] is not None:
            schedule.append(dict(key=key, month=year_month, team=campaign, hours=matches[0]["hours"], **{field: matches[0].get(field)
                                 for field in ("supervisor", "modality", "status")}))
        else:
            if not people:
                reason = "Asesor sin coincidencia por nombre"
            elif not current:
                reason = "Asesor sin programación para el mes"
            elif not matches:
                reason = "Asesor sin programación para la campaña"
            elif len(matches) > 1:
                reason = "Programación duplicada"
            else:
                reason = "Horas diarias ausentes o inválidas"
            errors.append({"file": "Programacion", "error": f"{name} · {year_month} · {reason}"})
    period = period or (rows[0]["date"][:7] if rows else None)
    needs = [item for item in needs if item["date"][:7] == period]
    dataset = dict(rows=rows, needs=needs, schedule=schedule, errors=errors, validations=validations)
    if month not in ("9.Set", "10.Oct", "11.Nov") and period:
        dataset["projection"] = [
            {**{key: person[key] for key in ("name", "hours", "team", "status")}, "date": person.get("date")}
            for person in program if periodo(person["month"], period)
            and person["team"] in ("HOGAR", "MOVIL") and person["hours"] is not None
        ]
        if file_id := os.getenv("C2C_QA_APPROVED_SCHEDULE_SHEET"):
            dataset["projection"] = load_approved(service, file_id, period)
    return dataset


OBSERVED_FIELDS = ("cut", "cut_observed", "talked", "written", "available", "paused", "calls")


def observed(rows):
    metrics = {}
    for key in OBSERVED_FIELDS:
        values = [row[key] for row in rows if row.get(key) is not None]
        metrics[key] = {"value": sum(values) if values else None, "known": len(values), "total": len(rows)}
    paired = [row for row in rows if row.get("calls") is not None and row.get("cloud") is not None]
    cloud = sum(row["cloud"] for row in paired)
    metrics["calls_per_hour"] = {
        "value": sum(row["calls"] for row in paired) / cloud if cloud > 0 else None,
        "known": len(paired), "total": len(rows),
    }
    complete = [row for row in rows if all(row.get(key) is not None for key in ("talked", "written", "available", "paused"))]
    metrics["distribution"] = {
        "known": len(complete), "total": len(rows),
        **{key: sum(row[key] for row in complete) if complete else None for key in ("talked", "written", "available", "paused")},
    }
    return metrics


def resumir(dataset, team, start=None, end=None, *, week=None, personnel=None):
    def in_range(item):
        day = item["date"]
        return ((start is None or day >= start) and (end is None or day <= end)
                and (week is None or (int(day[-2:]) - 1) // 7 + 1 == week))

    rows = [row for row in dataset["rows"] if in_range(row)]
    needs = [item for item in dataset["needs"] if in_range(item)]
    dates = sorted({row["date"] for row in rows})
    selected = [row for row in rows if team == "all" or row["team"] == team]
    roster = {(r["key"], r["team"], r["month"]): r for r in dataset["schedule"]}
    def personnel_value(row, field):
        assignment = roster.get((row["key"], row["team"], row["date"][:7]), {})
        return assignment.get(field) or (row.get("supervisor") if field == "supervisor" else None)

    personnel_options = {
        field: sorted({option for row in selected if (option := personnel_value(row, field))})
        for field in ("supervisor", "modality", "status")
    }
    if personnel:
        selected = [row for row in selected
                    if all(personnel_value(row, field) == value for field, value in personnel.items())]
    errors = dataset["errors"]
    agents = asesores(selected, dataset["schedule"])
    by_agent = defaultdict(list)
    for row in selected:
        by_agent[(row["key"], row["team"])].append(row)
    for person in agents:
        person["observed"] = observed(by_agent[person["key"], person["team"]])
    return dict(
        projection=dataset.get("projection", []),
        projection_targets=dataset["needs"],
        targets=[item for item in dataset["needs"] if team == "all" or item["team"] == team],
        schedule=dataset["schedule"],
        latest_date=max((row["date"] for row in dataset["rows"]), default=None),
        campaigns={group: cumplimiento(rows, needs, group, dates)["daily"] for group in ("HOGAR", "MOVIL") if team in ("all", group)},
        validations=dataset["validations"], summary=cumplimiento(rows, needs, team, dates),
        agents=agents, personnel_options=personnel_options, observed=observed(selected), errors=errors, rows=selected,
        program_issues=dict(Counter(issue["error"].rsplit(" · ", 1)[-1] for issue in errors if issue["file"] == "Programacion")),
    )


def cargar_panel(service, root, month, team, start=None, end=None, period=None):
    return resumir(cargar_dataset(service, root, month, period=period), team, start, end)
