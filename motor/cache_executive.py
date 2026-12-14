"""Caché acotada para el conjunto operativo de Executive Pro."""
import os
from threading import Lock
from time import monotonic

from .fuentes import carpeta, listar
from .lectura import cargar_dataset
from .programacion_aprobada import revision as schedule_revision

FOLDER_TYPE = "application/vnd.google-apps.folder"


class ExecutiveCache:
    def __init__(self, refresh_seconds=60):
        self.lock = Lock()
        self.refresh_seconds = refresh_seconds
        self.entries = {}

    @staticmethod
    def revisions(service, root, month):
        month_folder = carpeta(service, root, month)
        children = listar(service, month_folder)
        folders = [item["id"] for item in children if item["mimeType"] == FOLDER_TYPE
                   and item["name"].casefold() in {"estados", "rendimiento", "dota"}]
        folders.append(carpeta(service, root, "Extras"))
        sources = tuple(sorted(
            (item["id"], item["name"], item.get("md5Checksum") or item.get("modifiedTime") or "", item.get("size") or "")
            for folder in folders for item in listar(service, folder)
            if item["name"].lower().endswith((".csv", ".xlsx"))
        ))
        if file_id := os.getenv("C2C_QA_APPROVED_SCHEDULE_SHEET"):
            sources += (("programacion-aprobada", *schedule_revision(service, file_id)),)
        return sources

    def get(self, drive, root, month, period, force=False, audit=None):
        started = monotonic()
        key = (root, month, period)
        with self.lock:
            current = self.entries.get(key)
            if current and (current[0] >= started or not force and started-current[0] < self.refresh_seconds):
                return current[2], "memory"
            service = drive()
            revisions = self.revisions(service, root, month)
            if current and current[1] == revisions:
                self.entries[key] = (monotonic(), revisions, current[2])
                return current[2], "unchanged"
            dataset = cargar_dataset(service, root, month, period=period, audit=audit)
            self.entries = {key: (monotonic(), revisions, dataset)}
            return dataset, "loaded"
