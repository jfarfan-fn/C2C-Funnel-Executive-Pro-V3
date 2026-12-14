"""Control de Horas y Análisis por asesor comparten la misma lectura oficial."""
from datetime import datetime
import logging
from threading import Lock
import unicodedata
from zoneinfo import ZoneInfo

from motor.cache_executive import ExecutiveCache
from motor.historico import ACTIVE_PERIOD, CLOSED_MONTHS, load_hours_snapshot
from motor.lectura import resumir
from motor.programacion import MONTH_NAMES

LOGGER = logging.getLogger(__name__)
CLOSED = {period: month for month, period in CLOSED_MONTHS.items()}


def today():
    return datetime.now(ZoneInfo("America/Santiago")).date()


class Hours:
    def __init__(self, drive, root):
        self.drive = drive
        self.root = root
        self.lock = Lock()
        self.cache = ExecutiveCache()
        self.historical = None
        self.active_projection = None

    def read_dataset(self, period, active, refresh):
        with self.lock:
            if period != active:
                if period not in CLOSED:
                    return None, "archive"
                if self.historical is None or self.historical[0] != period:
                    snapshot = load_hours_snapshot(CLOSED[period], period, self.drive)
                    self.historical = (period, snapshot) if snapshot is not None else None
                return (self.historical[1] if self.historical is not None else None), "archive"
            if not self.root:
                return None, "unavailable"
            n = int(period[-2:])
            month = f"{n}.{MONTH_NAMES[n-1][:3].title()}"
            dataset, source = self.cache.get(self.drive, self.root, month, period, force=refresh)
            if period == ACTIVE_PERIOD and not any(row.get("approved") for row in dataset.get("projection", [])):
                if source == "loaded" or self.active_projection is None:
                    try:
                        published = load_hours_snapshot(month, period, self.drive)
                        self.active_projection = [row for row in (published or {}).get("schedule", [])
                                             if row.get("approved")]
                    except Exception as error:
                        self.active_projection = []
                        LOGGER.warning("Programación publicada de Horas: %s", type(error).__name__)
                if self.active_projection:
                    return {**dataset, "projection": self.active_projection}, source
            return dataset, source

    def query(self, period, team, start, end, week, personnel, refresh=False):
        current = today()
        active = current.strftime("%Y-%m")
        dataset, source = self.read_dataset(period, active, refresh)
        if dataset is None:
            return None
        data = resumir(dataset, team or "all", start, end, week=week, personnel=personnel)
        # These two views only need official non-medical rest records.
        def key(text):
            normalized = unicodedata.normalize("NFD", str(text or "")).upper()
            return "".join(char for char in normalized if char.isascii() and char.isalnum())

        fields = {
            "ASESOR", "NOMBRE", "NOMBRECOMPLETO", "FECHA", "FECHAINICIO", "FECHADEINICIO",
            "INICIO", "DESDE", "DIA", "FECHAFIN", "FECHADETERMINO", "FIN", "HASTA",
            "TIPO", "CODIGO", "MOTIVO", "JUSTIFICACION", "CAMPANA", "CAJA", "SKILL", "CAMPANADEORIGEN",
        }
        reasons = {"TIPO", "CODIGO", "MOTIVO", "JUSTIFICACION"}
        rests = []
        for sheet in data["validations"].values():
            for row in sheet["rows"]:
                code = next((key(value) for name, value in row.items() if key(name) in reasons), "")
                if "DESCANSO" in code and "MEDICO" not in code:
                    rests.append({name: value for name, value in row.items() if key(name) in fields})
        data["validations"] = {"Descansos": {"rows": rests}}
        for unused in ("errors", "program_issues", "targets", "projection_targets"):
            data.pop(unused, None)
        return dict(period=period, closed=period != active, today=current.isoformat(),
                    filter_team=team or "all", filter_from=start, filter_to=end,
                    source=source, **data)
