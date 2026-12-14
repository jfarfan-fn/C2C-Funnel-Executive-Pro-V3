"""Lectura de fuentes C2C sin modificar Google Drive."""
import csv
import io
import re
import unicodedata
from openpyxl import load_workbook

def carpeta(service, parent, name):
    return archivo(service, parent, name, True)

def listar(service, parent):
    items, token = [], None
    while True:
        page = service.files().list(q=f"'{parent}' in parents and trashed = false",
            fields="nextPageToken,files(id,name,mimeType,md5Checksum,modifiedTime,size)",
            pageSize=1000, pageToken=token, supportsAllDrives=True,
            includeItemsFromAllDrives=True).execute()
        items.extend(page.get("files", []))
        token = page.get("nextPageToken")
        if not token:
            return items

def archivo(service, parent, name, folder=False):
    matches = [x for x in listar(service,parent) if x["name"].casefold()==name.casefold()
        and (not folder or x["mimeType"]=="application/vnd.google-apps.folder")]
    if len(matches)!=1:
        raise ValueError(f"{name}: {len(matches)} coincidencias")
    return matches[0]["id"]

def descargar(service, file_id):
    return service.files().get_media(fileId=file_id,supportsAllDrives=True).execute()

CSV_ALIASES = {
    "Correo electrónico": ("Correo electrónico del usuario", "Correo electronico del agente", "Email", "User Email", "Agent Email", "Usuario", "User"),
    "ID del agente": ("ID de agente", "Agent ID", "User ID"),
    "Nombre del agente": ("Nombre de agente", "Agent Name", "User Name"),
    "Iniciar sesión": ("Inicio de sesión", "Hora de inicio de sesión", "Login", "Login Time", "Logged In"),
    "Cerrar sesión": ("Cierre de sesión", "Hora de cierre de sesión", "Logout", "Logout Time", "Logged Out"),
}


def header_key(value):
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold()) if char.isalnum())


def csv_filas(data, required, optional=()):
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        decoded = data.decode("cp1252")
    stream = io.StringIO(decoded, newline="")
    header_line = stream.readline()
    stream.seek(0)
    delimiter = max((";", ",", "\t"), key=lambda candidate: len(next(csv.reader([header_line], delimiter=candidate), ())))
    reader = csv.reader(stream, delimiter=delimiter)
    headers = [name.strip() for name in next(reader, [])]
    normalized = [header_key(name) for name in headers]
    positions = {}
    for field in (*required, *optional):
        key = header_key(field)
        matches = [position for position, header in enumerate(headers) if header == field]
        if not matches:
            matches = [position for position, header in enumerate(normalized) if header == key]
        if not matches:
            aliases = {header_key(alias) for alias in CSV_ALIASES.get(field, ())}
            matches = [position for position, header in enumerate(normalized) if header in aliases]
        if len(matches) > 1:
            raise ValueError(f"Encabezado requerido duplicado: {field}")
        if matches:
            positions[field] = matches[0]
    missing = set(required) - positions.keys()
    if missing == {"Correo electrónico"} and (
        {"ID del agente", "Nombre del agente"} & positions.keys()
    ):
        missing.clear()
    if missing:
        raise ValueError("Columnas faltantes: " + ", ".join(sorted(missing)) + ". Encabezados: " + ", ".join(headers[:30]))
    for row in reader:
        if not any(row):
            continue
        if len(row)!=len(headers):
            raise ValueError("Fila CSV incompatible")
        yield {field: row[positions[field]] if field in positions else "" for field in (*required, *optional)}

def diarios(service, parent, prefix):
    items = [x for x in listar(service,parent) if re.fullmatch(prefix+r"_(?:[1-9]|[12][0-9]|3[01])\.csv",x["name"],re.I)]
    days = [int(x["name"].split("_")[1].split(".")[0]) for x in items]
    if len(days)!=len(set(days)):
        raise ValueError("Archivos diarios duplicados")
    return sorted(items,key=lambda x:int(x["name"].split("_")[1].split(".")[0]))

def libro(service, file_id):
    return load_workbook(io.BytesIO(descargar(service,file_id)),read_only=True,data_only=True)
