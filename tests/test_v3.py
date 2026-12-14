from datetime import date
from io import BytesIO
from pathlib import Path
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
import polars as pl

import drive_connection
from horas import Hours
from motor.operaciones_cache import SourceCache
from operaciones import calculate
from streamlit_app import MODES, export_workbook


class FunnelTests(unittest.TestCase):
    def test_sin_acceso_a_drive_por_defecto(self):
        app = AppTest.from_file("streamlit_app.py").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.radio[0].options, list(MODES.values()))
        for mode, title in list(MODES.items())[1:]:
            app.radio[0].set_value(mode).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.subheader[0].value, title)
        self.assertIn("desactivada", app.info[0].value)

    def test_toml_y_credencial_restringida(self):
        raw = Path("streamlit-secrets.example.toml").read_text()
        template = tomllib.loads(raw)
        self.assertIs(template["FUNNEL_ENABLE_DATA"], False)
        with patch.object(drive_connection.st, "secrets", template):
            with self.assertRaises(drive_connection.DriveConfigurationError):
                drive_connection.config()

    def test_historico_sellado_no_descarga_fuentes_originales(self):
        cache = SourceCache(Mock(), "raiz")
        with (
            patch("motor.operaciones_cache.root_id", return_value="raiz"),
            patch("motor.operaciones_cache.listar", return_value=[]),
            patch.object(cache, "_published", return_value=None),
            patch("motor.operaciones_cache.descargar") as download,
        ):
            with self.assertRaisesRegex(ValueError, "sellado"):
                cache.get("2026-11", "LTS", "HOGAR", require_sealed=True)
            download.assert_not_called()

    def test_contactados_usa_lts_y_filtra_campana(self):
        source = Mock()
        source.get.return_value = SimpleNamespace(frame=pl.DataFrame(), stale=False)
        with patch("operaciones.daily_lts", return_value=[[1]]) as aggregate:
            data = calculate("2026-12", "contactos", source, "{}", "HOGAR")
        self.assertEqual(data["campaigns"], {"HOGAR": {"lts": [[1]]}})
        source.get.assert_called_once_with("2026-12", "LTS", "HOGAR", require_sealed=False)
        aggregate.assert_called_once()

    def test_horas_resumen_mantiene_restos_oficiales(self):
        hours = Hours(Mock(), "tiempos")
        payload = {"rows": [], "validations": {"Test": {"rows": [
            {"Asesor": "Prueba", "Tipo": "Descanso", "Dato ajeno": "excluir"},
            {"Asesor": "Prueba 2", "Tipo": "Descanso médico"},
        ]}}, "errors": []}
        with (
            patch("horas.today", return_value=date(2026, 12, 14)),
            patch.object(hours, "read_dataset", return_value=({}, "archive")),
            patch("horas.resumir", return_value=payload) as official,
        ):
            result = hours.query("2026-11", "MOVIL", None, None, 2, {"status": "Activo"})
        official.assert_called_once_with({}, "MOVIL", None, None, week=2, personnel={"status": "Activo"})
        self.assertEqual(result["validations"]["Descansos"]["rows"], [{"Asesor": "Prueba", "Tipo": "Descanso"}])
        self.assertTrue(result["closed"])

    def test_excel_validado_y_formula_tratada_como_texto(self):
        kind, data = export_workbook({
            "kind": "matriz", "sheets": [[["Asesor", "Día"], ["=1+1", 2]], [["Asesor", "Día"], ["Prueba", 2.5]]],
        })
        self.assertEqual(kind, "matriz")
        book = load_workbook(BytesIO(data))
        self.assertEqual(book.sheetnames, ["Cantidad de llamadas", "Calls por hora"])
        self.assertEqual(book.worksheets[0]["A2"].data_type, "s")
        self.assertEqual(book.worksheets[1]["B2"].number_format, "0.00")
