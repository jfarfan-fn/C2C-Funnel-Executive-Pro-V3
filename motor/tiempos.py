from collections import OrderedDict, defaultdict
import re
from threading import Lock
from datetime import datetime
from .fuentes import carpeta, archivo, libro, diarios, descargar, csv_filas, header_key

def norm(x):
    return str(x or "").strip().upper()

def number(x, blank=None):
    value = x.strip()
    if not value:
        return blank
    if "," in value and "." in value:
        value = value.replace(".", "").replace(",", ".") if value.rfind(",") > value.rfind(".") else value.replace(",", "")
    else:
        value = value.replace(",", ".")
    return float(value)

def total(values):
    return sum(values) if values and all(v is not None for v in values) else None

def hours(values):
    value=total(values)
    return value/3600000 if value is not None else None

def timestamp(x):
    for fmt in ("%d/%m/%y %H:%M","%d/%m/%Y %H:%M","%d/%m/%y %H:%M:%S","%d/%m/%Y %H:%M:%S"):
        try: return datetime.strptime(x.strip(),fmt)
        except ValueError: pass
    raise ValueError("Fecha de intervalo no reconocida")

def date(x):
    return timestamp(x).date().isoformat()

def session_bounds(rows):
    try:
        starts = [timestamp(row["Iniciar sesión"]) for row in rows if row["Iniciar sesión"].strip()]
        ends = [timestamp(row["Cerrar sesión"]) for row in rows if row["Cerrar sesión"].strip()]
    except ValueError:
        return None
    if starts and ends and max(ends) >= min(starts):
        return min(starts), max(ends)
    return None


def horario_caja(d):
    day = datetime.fromisoformat(d)
    special = day.weekday() >= 5 or d in ("2026-10-12", "2026-10-31", "2026-11-01", "2026-12-08", "2026-12-25")
    opening = day.replace(hour=8 if special else 7)
    closing = day.replace(hour=18 if special else 19)
    return opening, closing


def corte(rows, d):
    bounds = session_bounds(rows)
    if bounds is None:
        return None
    start, end = bounds
    opening, closing = horario_caja(d)
    return max(0.0, (min(end, closing) - max(start, opening)).total_seconds() / 3600)


def corte_observado(rows, d):
    if not rows:
        return None
    opening, closing = horario_caja(d)
    accumulated = []
    try:
        for row in rows:
            start = timestamp(row.get("Inicio del intervalo", ""))
            end = timestamp(row.get("Fin del intervalo", ""))
            if end <= start:
                return None
            if end <= opening or start >= closing:
                continue
            if start < opening or end > closing:
                return None
            accumulated.append(number(row["Conectado"]))
    except ValueError:
        return None
    return hours(accumulated) if accumulated else 0.0


def claves_nombre(name):
    return tuple(sorted(header_key(word) for word in re.findall(r"[^\W_]+", name)))


_daily_cache = OrderedDict()
_daily_lock = Lock()


def parsed_daily(service, item, fields, optional):
    version = item.get("md5Checksum") or item.get("modifiedTime")
    key = (item["id"], version, tuple(fields), optional)
    cacheable = version and 0 < int(item.get("size") or 0) <= 512 * 1024
    if cacheable:
        with _daily_lock:
            if key in _daily_cache:
                _daily_cache.move_to_end(key)
                return _daily_cache[key]
    rows = tuple(csv_filas(descargar(service, item["id"]), fields, optional))
    if cacheable:
        with _daily_lock:
            _daily_cache[key] = rows
            _daily_cache.move_to_end(key)
            if len(_daily_cache) > 32:
                _daily_cache.popitem(last=False)
    return rows


def cargar(service, root, month, audit=None):
    parent=carpeta(service,root,month)
    wb=libro(service,archivo(service,carpeta(service,parent,"Dota"),"DOTACION_A365.xlsx"))
    roster={}
    supervisors=defaultdict(set)
    by_id, by_name, by_email = defaultdict(set), defaultdict(set), defaultdict(set)
    try:
        ws=next(w for w in wb if w.title.upper().startswith("DOTACION_A365"))
        rows=ws.values
        headers=[norm(x) for x in next(rows)]
        for values in rows:
            r=dict(zip(headers,values))
            key=norm(r.get("USUARIO WDE"))
            skill=norm(r.get("HABILIDAD ACTUAL"))
            if not key or skill not in ("RETENCIONES C2C - HOGAR","RETENCIONES C2C - MOVIL") or norm(r.get("CANAL"))=="MESAS TECNICAS": continue
            name=" ".join(norm(r.get(k)) for k in ("NOMBRE","APELLIDO1","APELLIDO2")).strip()
            team=skill.split(" - ")[-1]
            roster[key]=(name,team)
            direct = norm(r.get("NOMBRE JEFE DIRECTO"))
            if direct:
                supervisors[key, team].add(direct)
            else:
                for field in ("SUPERVISOR", "NOMBRE DEL SUPERVISOR", "NOMBRE SUPERVISOR", "SUPERVISOR DIRECTO"):
                    if value := norm(r.get(field)):
                        supervisors[key, team].add(value)
            if name:
                by_name[claves_nombre(name)].add(key)
            by_email[key.split("@")[0]].add(key)
            for field in ("ID DEL AGENTE", "ID AGENTE", "ID GENESYS", "GENESYS ID", "AGENT ID"):
                identifier = norm(r.get(field))
                if identifier:
                    by_id[identifier].add(key)
    finally: wb.close()
    groups=defaultdict(lambda: {"e":[],"r":[]})
    errors=[]
    for folder,prefix,kind,fields in [
        ("Estados","E","e",["Inicio del intervalo","Correo electrónico","Conectado","Inactivo","Fuera de la cola"]),
        ("Rendimiento","R","r",["Inicio del intervalo","Correo electrónico","Tipo de medios","Conversación total","Total de ACW","Contestadas","Saliente"])]:
        for item in diarios(service,carpeta(service,parent,folder),prefix):
            try:
                pending=[]
                optional = ("ID del agente", "Nombre del agente")
                if kind == "e":
                    optional += ("Iniciar sesión", "Cerrar sesión", "Fin del intervalo")
                inspect = audit is not None and month == "12.Dic" and item["name"].casefold() == "r_8.csv"
                if inspect:
                    optional += ("Filtros", "Intervalo completo", "Fin del intervalo")
                source_rows = parsed_daily(service, item, fields, optional)
                for r in source_rows:
                    key=norm(r["Correo electrónico"])
                    if key.split("@")[0]=="AAP_JFARFAN": continue
                    if key and key not in roster:
                        keys = by_email[key.split("@")[0]]
                        if len(keys) != 1:
                            continue
                        key = next(iter(keys))
                    if not key:
                        keys = by_id[norm(r["ID del agente"])] or by_name[claves_nombre(r["Nombre del agente"])]
                        if len(keys) != 1:
                            continue
                        key = next(iter(keys))
                    if key.split("@")[0] == "AAP_JFARFAN":
                        continue
                    d=date(r["Inicio del intervalo"])
                    if int(d[-2:])!=int(item["name"].split("_")[1].split(".")[0]): raise ValueError("Día no coincide")
                    pending.append(((key,d),r))
                if inspect:
                    audit(item, source_rows, [(roster[key][1], row) for (key, _), row in pending])
                if not pending:
                    errors.append({"file": item["name"], "error": "Sin registros conciliados con la dotación C2C"})
                for k,r in pending: groups[k][kind].append(r)
            except Exception as exc: errors.append({"file":item["name"],"error":str(exc)})
    result=[]
    for (key,d),g in sorted(groups.items()):
        e,r=g["e"],g["r"]
        voice=[x for x in r if norm(x["Tipo de medios"]) in ("VOZ","VOICE")]
        name,team=roster[key]
        bounds = session_bounds(e)
        candidates=supervisors[key, team]
        supervisor=next(iter(candidates)) if len(candidates) == 1 else None
        result.append(dict(key=key,date=d,name=name,team=team,supervisor=supervisor,
            cloud=hours([number(x["Conectado"]) for x in e]),
            available=hours([number(x["Inactivo"], blank=0) for x in e]),
            paused=hours([number(x["Fuera de la cola"]) for x in e]),
            talked=hours([number(x["Conversación total"]) for x in r]),
            written=hours([number(x["Total de ACW"]) for x in r]),
            calls=total([number(x[k], blank=0) for x in voice for k in ("Contestadas","Saliente")]) if voice else (0 if r else None),
            real=(bounds[1]-bounds[0]).total_seconds()/3600 if bounds else None,
            cut=corte(e,d), cut_observed=corte_observado(e,d)))
    return result,errors
