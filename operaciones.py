"""Obtiene los agregados oficiales del Funnel para las vistas nativas."""
from datetime import datetime
from itertools import chain
import json
import logging
from zoneinfo import ZoneInfo

from motor.operaciones_cache import BASE, CAMPAIGNS
from motor.operaciones_datos import response_times
from motor.operaciones_resumen import daily_calls, daily_effectiveness, daily_lts, daily_response

LOGGER = logging.getLogger(__name__)
SEALED = {"2026-09", "2026-10", "2026-11"}

def active_period():
    return datetime.now(ZoneInfo("America/Lima")).strftime("%Y-%m")


def following(period):
    year, month = (int(part) for part in period.split("-"))
    return f"{year+1}-01" if month == 12 else f"{year}-{month+1:02d}"


def periods():
    end = active_period()
    period = BASE
    while period <= end:
        yield period
        period = following(period)


def calculate(period, mode, cache, wrapups, campaign_filter=""):
    campaigns, issues = {}, []
    mapping = json.loads(wrapups)
    for name in CAMPAIGNS:
        if campaign_filter and name != campaign_filter:
            continue
        try:
            source = "Efectividad" if mode == "efectividad" else "LTS"
            snapshot = cache.get(period, source, name, require_sealed=period in SEALED)
            if snapshot.stale:
                issues.append(f"{source} {name}: datos de la última revisión válida.")
            if mode == "efectividad":
                campaigns[name] = {"bi": daily_effectiveness(snapshot.frame)}
                continue
            campaigns[name] = {"lts": daily_lts(snapshot.frame, mapping.get(name, {}))}
            if mode == "contactos":
                continue
            if snapshot.sealed:
                issues.append(f"{name}: cruce de un periodo sellado disponible solo con su derivado publicado.")
                continue
            try:
                interactions = cache.get(period, "Innteracciones", name)
                if interactions.stale:
                    issues.append(f"Interacciones {name}: datos de la última revisión válida.")
                campaigns[name]["calls"] = daily_calls(interactions.frame.iter_rows(named=True), period)
                calls = interactions.frame.iter_rows(named=True)
                next_period = following(period)
                boundary = []
                if next_period <= active_period():
                    try:
                        boundary = cache.get(next_period, "LTS", name).frame.iter_rows(named=True)
                        next_calls = cache.get(next_period, "Innteracciones", name).frame.iter_rows(named=True)
                        calls = chain(calls, next_calls)
                    except Exception as exc:
                        LOGGER.info("Operaciones cruce mensual %s %s: %s", period, name, type(exc).__name__)
                        issues.append(f"{name}: cruce con el mes siguiente incompleto.")
                response = response_times(chain(snapshot.frame.iter_rows(named=True), boundary), calls)
                campaigns[name]["response"] = daily_response(snapshot.frame.iter_rows(named=True), response)
            except Exception as exc:
                LOGGER.warning("Operaciones interacciones %s %s: %s", period, name, type(exc).__name__)
                issues.append(f"Interacciones {name} no disponibles.")
        except Exception as exc:
            LOGGER.warning("Operaciones %s %s %s: %s", period, mode, name, type(exc).__name__)
            issues.append(f"Fuente de {mode} {name} no disponible.")
    return dict(campaigns=campaigns, issues=issues)
