"""C2C Funnel Executive Pro V3, interfaz nativa de Streamlit."""
import base64
import calendar
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import logging
from pathlib import Path

import streamlit as st

from drive_connection import DriveConfigurationError, config, discover_sources, drive

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).parent
UI = ROOT / "ui"
MODES = {
    "retenciones": "Retenciones",
    "contactos": "Total de contactados",
    "leads": "Total Leads",
    "efectividad": "Efectividad",
    "horas": "Cumplimiento de horas",
    "asesores": "Análisis por asesor",
}
TEAMS = {"": "Ambas campañas", "HOGAR": "Hogar", "MOVIL": "Móvil"}
PERSONNEL = {"supervisor": "Supervisor", "modality": "Modalidad", "status": "Status"}
PERSONAL = {"horas", "asesores"}


@st.cache_resource(show_spinner=False)
def operations_cache(root):
    from motor.operaciones_cache import SourceCache

    return SourceCache(drive, root)


@st.cache_data(ttl=60, max_entries=8, show_spinner=False)
def operations_result(root, period, mode, campaign, wrapups):
    from operaciones import calculate

    return calculate(period, mode, operations_cache(root), wrapups, campaign)


@st.cache_resource(show_spinner=False)
def hours_cache(root):
    from horas import Hours

    return Hours(drive, root)


def asset(name):
    return (UI / name).read_text(encoding="utf-8")


@st.cache_resource(show_spinner=False)
def dashboard():
    css = asset("gestion_operaciones.css").replace(":root", ":host", 1).replace("body{", ".executive{")
    css += asset("funnel_horas.css")
    css += asset("v3.css")
    scripts = "\n".join(asset(name) for name in (
        "operations.js", "advisor.js", "hours.js", "mount.js",
    ))
    return st.components.v2.component(
        "c2c_executive_v3", html=asset("dashboard.html"), css=css, js=scripts,
    )


def export_workbook(request):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell

    kinds = {"detalle": ("Detalle por asesor",), "matriz": ("Cantidad de llamadas", "Calls por hora")}
    if not isinstance(request, dict) or not isinstance(request.get("kind"), str) or request["kind"] not in kinds:
        raise ValueError("Exportación inválida.")
    kind = request["kind"]
    names, sheets = kinds[kind], request.get("sheets")
    if not isinstance(sheets, list) or len(sheets) != len(names):
        raise ValueError("Exportación inválida.")
    workbook = Workbook(write_only=True)
    for name, rows in zip(names, sheets):
        if not isinstance(rows, list) or not 1 <= len(rows) <= 1000 or not isinstance(rows[0], list):
            raise ValueError("Exportación inválida.")
        width = len(rows[0])
        if not 2 <= width <= 33 or any(not isinstance(row, list) or len(row) != width for row in rows):
            raise ValueError("Exportación inválida.")
        sheet = workbook.create_sheet(name)
        sheet.freeze_panes = "B2"
        for i, row in enumerate(rows):
            cells = []
            for j, value in enumerate(row):
                if value is not None and type(value) not in (str, int, float):
                    raise ValueError("Exportación inválida.")
                if isinstance(value, str) and len(value) > 300:
                    raise ValueError("Exportación inválida.")
                cell = WriteOnlyCell(sheet, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"
                if i and j and name == "Calls por hora" and type(value) in (int, float):
                    cell.number_format = "0.00"
                cells.append(cell)
            sheet.append(cells)
    output = BytesIO()
    workbook.save(output)
    return kind, output.getvalue()


def receive_export():
    event = st.session_state.get("executive_chart", {}).get("export")
    try:
        st.session_state["pending_export"] = export_workbook(event)
    except (TypeError, ValueError):
        st.session_state["pending_export"] = None


def format_advisor(key, names):
    return names.get(key, "Todos")


def cutoff(mode):
    if mode in PERSONAL:
        from horas import CLOSED, today

        return [today().strftime("%Y-%m"), *sorted(CLOSED, reverse=True)]
    from operaciones import periods

    return sorted(periods(), reverse=True)


def filters(mode):
    available = cutoff(mode)
    a, b, c, d, e, f = st.columns([1.1, 1.25, 1, 1, 1.2, 1.2])
    period = a.selectbox("Mes", available, key="mes_horas" if mode in PERSONAL else "mes_funnel")
    campaign = b.selectbox("Campaña", list(TEAMS), format_func=TEAMS.get, key="campaign")
    year, month = map(int, period.split("-"))
    start, end = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    week = c.selectbox("Semana", [None, 1, 2, 3, 4, 5], format_func=lambda x: "Todas" if x is None else str(x))
    day = d.selectbox(
        "Día", [None, *(range(1, end.day + 1))], format_func=lambda x: "Todos" if x is None else str(x),
        key=f"día:{period}",
    )
    first = e.date_input("Fecha desde", value=None, min_value=start, max_value=end, key=f"desde:{period}")
    last = f.date_input("Fecha hasta", value=None, min_value=start, max_value=end, key=f"hasta:{period}")
    values = {
        "campaign": campaign, "week": week,
        "day": date(year, month, day).isoformat() if day else None,
        "from": first.isoformat() if first else None,
        "to": last.isoformat() if last else None,
    }
    return period, values


def hours_view(mode, period, values, sources):
    root = st.secrets.get("FUNNEL_HORAS_ROOT") or sources.get("Tiempos", "")
    engine = hours_cache(root)
    if values["day"] and (
        values["from"] and values["day"] < values["from"]
        or values["to"] and values["day"] > values["to"]
    ):
        st.warning("El día seleccionado queda fuera del intervalo.")
        return None
    start, end = (values["day"] or values["from"], values["day"] or values["to"])
    advisor = mode == "asesores"
    personnel = {}
    if advisor:
        previous = st.session_state.get("personnel_options", {})
        for cell, (field, label) in zip(st.columns(len(PERSONNEL)), PERSONNEL.items()):
            options = ["", *previous.get(field, [])]
            value = cell.selectbox(label, options, format_func=lambda value: value or "Todos", key=f"persona:{field}")
            if value:
                personnel[field] = value
    refresh = st.button("Consultar", key=f"consult:{mode}")
    with st.spinner("Consultando Control de Horas…"):
        result = engine.query(period, values["campaign"], start, end, values["week"], personnel, refresh)
    if result is None:
        st.warning("No hay un consolidado de Horas disponible para el periodo.")
        return None
    if advisor:
        options = result["personnel_options"]
        if options != st.session_state.get("personnel_options", {}):
            st.session_state["personnel_options"] = options
            st.rerun()
        names = {
            json.dumps([row["key"], row["team"]], ensure_ascii=False, separators=(",", ":")):
                f"{row['name']} · {TEAMS.get(row['team'], row['team'])}"
            for row in result["agents"]
        }
        values["agent"] = st.selectbox(
            "Asesor", ["", *names], format_func=lambda value: format_advisor(value, names), key="advisor"
        )
    if not result["rows"]:
        st.info("No hay registros para la selección.")
    # El navegador recibe únicamente los campos consumidos por los renderizadores.
    fields = {"period", "filter_team", "filter_from", "filter_to", "summary", "campaigns",
              "observed", "agents", "rows", "schedule", "latest_date", "validations", "projection"}
    result = {key: value for key, value in result.items() if key in fields}
    if not advisor:
        for field in ("rows", "schedule", "validations", "projection"):
            result.pop(field, None)
    return result


def main():
    st.set_page_config(page_title="C2C Funnel Executive Pro V3", page_icon="◈", layout="wide")
    st.html(f'<style>{asset("shell.css")}</style>')
    logo = base64.b64encode((UI / "logo-personal.webp").read_bytes()).decode("ascii")
    st.html(f'''<div class="v3-header">
        <img src="data:image/webp;base64,{logo}" alt="A 素一">
        <div><p>C2C A365 · Retenciones Entel Chile</p><h1>Funnel Executive Pro V3</h1></div>
        </div>''')
    with st.sidebar:
        mode = st.radio("Módulos", list(MODES), format_func=MODES.get, label_visibility="collapsed")
    st.subheader(MODES[mode])

    # Los Secrets por sí solos no protegen la audiencia de una app pública.
    try:
        enabled = st.secrets.get("FUNNEL_ENABLE_DATA", False)
    except st.errors.StreamlitSecretNotFoundError:
        enabled = False
    if enabled is not True:
        st.info("Lectura operativa desactivada. Habilítala únicamente en la app privada de Streamlit.")
        return
    try:
        config()
        period, values = filters(mode)
        if values["from"] and values["to"] and values["from"] > values["to"]:
            st.warning("Selecciona un intervalo válido.")
            return
        with st.spinner("Verificando fuentes de Drive…"):
            root, sources = discover_sources()
        if mode in PERSONAL:
            result = hours_view(mode, period, values, sources)
        else:
            query = "retenciones" if mode == "leads" else mode
            wrapups = st.secrets.get("FUNNEL_WRAPUPS", "{}")
            with st.spinner("Consultando Operaciones…"):
                result = operations_result(root, period, query, values["campaign"], wrapups)
    except DriveConfigurationError as error:
        st.error(str(error))
        return
    except Exception as error:
        LOGGER.warning("No se pudo consultar %s (%s).", mode, type(error).__name__)
        st.error("No se pudo leer la fuente seleccionada. Verifica su disponibilidad y la configuración.")
        return
    if result is None:
        return

    if mode == "asesores":
        key = sha256(json.dumps([period, values, result["agents"]], sort_keys=True).encode()).hexdigest()
        if st.session_state.get("export_context") != key:
            st.session_state["export_context"] = key
            st.session_state.pop("pending_export", None)
        pending = st.session_state.get("pending_export")
        if pending:
            kind, contents = pending
            st.download_button(
                "Descargar Excel", contents, f"asesores-{kind}-{period}.xlsx", on_click="ignore",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
    dashboard()(data={"mode": mode, "result": result, "filters": values}, key="executive_chart",
                on_export_change=receive_export)


if __name__ == "__main__":
    main()
