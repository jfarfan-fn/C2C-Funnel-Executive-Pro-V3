"""Conexión de solo lectura. Los consumidores reciben un cliente Drive por operación."""

import json
import re

import streamlit as st
from google.auth.exceptions import GoogleAuthError
from google.oauth2 import service_account
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from httplib2 import Http
from streamlit.errors import StreamlitSecretNotFoundError

SECRET = "FUNNEL_DRIVE_CREDENTIALS_JSON"
READER = "c2c-dashboard-lector@dashboard-c2c-a365.iam.gserviceaccount.com"
FOLDER = "application/vnd.google-apps.folder"
READ_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+")


class DriveConfigurationError(RuntimeError):
    """Error de configuración que puede mostrarse sin revelar valores."""


def config():
    try:
        raw = st.secrets.get(SECRET)
        preferred_root = st.secrets.get("FUNNEL_DATA_ROOT", "")
    except StreamlitSecretNotFoundError:
        raw, preferred_root = None, ""
    if not isinstance(raw, str) or not raw.strip():
        raise DriveConfigurationError(f"Configura {SECRET} en Streamlit Secrets.")
    if not isinstance(preferred_root, str) or (
        preferred_root and not SAFE_ID.fullmatch(preferred_root)
    ):
        raise DriveConfigurationError("FUNNEL_DATA_ROOT debe ser un ID de carpeta de Drive.")
    try:
        info = json.loads(raw)
    except ValueError:
        raise DriveConfigurationError(f"{SECRET} debe contener el JSON original de Google.") from None
    if (
        not isinstance(info, dict)
        or info.get("type") != "service_account"
        or info.get("client_email") != READER
        or info.get("token_uri") != "https://oauth2.googleapis.com/token"
    ):
        raise DriveConfigurationError("El JSON debe pertenecer a la cuenta lectora autorizada.")
    return info, preferred_root


def _client(info):
    try:
        credential = service_account.Credentials.from_service_account_info(
            info, scopes=[READ_SCOPE]
        )
    except (GoogleAuthError, TypeError, ValueError):
        raise DriveConfigurationError("Google no pudo interpretar la clave de la cuenta lectora.") from None
    return build(
        "drive", "v3", http=AuthorizedHttp(credential, http=Http(timeout=15)),
        cache_discovery=False,
    )


def drive():
    """Cada operación recibe su transporte propio, sin compartir httplib2 entre sesiones."""
    info, _ = config()
    return _client(info)


def _folders(service, query):
    folders, token = [], None
    while True:
        page = service.files().list(
            q=query, fields="nextPageToken,incompleteSearch,files(id,name)",
            pageSize=100, pageToken=token, supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()
        if page.get("incompleteSearch"):
            raise DriveConfigurationError("Drive devolvió una búsqueda incompleta. Configura FUNNEL_DATA_ROOT.")
        folders.extend(page.get("files", []))
        token = page.get("nextPageToken")
        if not token:
            return folders


@st.cache_data(ttl=60, max_entries=4, show_spinner=False)
def source_folders(preferred_root, _service):
    """Identifica las carpetas actuales sin descargar bases ni mostrar sus identificadores."""
    query = f"mimeType = '{FOLDER}' and trashed = false"
    if preferred_root:
        root = _service.files().get(
            fileId=preferred_root, fields="id,name,mimeType,trashed", supportsAllDrives=True
        ).execute()
        candidates = [root] if (
            root.get("name") == "C2C DARSH" and root.get("mimeType") == FOLDER
            and not root.get("trashed")
        ) else []
    else:
        candidates = _folders(_service, f"{query} and name = 'C2C DARSH'")
    if len(candidates) != 1:
        raise DriveConfigurationError("No se pudo identificar una única carpeta C2C DARSH. Verifica FUNNEL_DATA_ROOT.")
    root_id = candidates[0]["id"]
    children = _folders(_service, f"{query} and '{root_id}' in parents")
    sources = {}
    for label, names in {
        "LTS": {"lts"}, "Interacciones": {"interacciones", "innteracciones"},
        "Efectividad": {"efectividad"}, "Tiempos": {"tiempos"},
        "Auditorias y Tipis": {"auditorias y tipis"}, "pedidos": {"pedidos"},
        "CACHE_OPERACIONES": {"cache_operaciones"},
    }.items():
        matches = [entry["id"] for entry in children if entry["name"].casefold() in names]
        if len(matches) > 1:
            raise DriveConfigurationError(f"Hay más de una carpeta que coincide con {label}.")
        if matches:
            sources[label] = matches[0]
    return root_id, sources


def discover_sources():
    """Realiza la consulta de Drive desde el servidor y devuelve IDs a los motores."""
    info, preferred_root = config()
    with _client(info) as service:
        return source_folders(preferred_root, service)
