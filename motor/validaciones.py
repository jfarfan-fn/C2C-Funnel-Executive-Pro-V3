from .fuentes import carpeta, archivo, libro
from datetime import date, datetime, time, timedelta

def serial(v):
    if isinstance(v,(date,datetime,time)): return v.isoformat()
    if isinstance(v,timedelta): return v.total_seconds()/3600
    return v

def cargar_validaciones(service,root):
    wb=libro(service,archivo(service,carpeta(service,root,"Extras"),"Validaciones C2C.xlsx"))
    result={}
    try:
        for name in ("Justificaciones","Cambios_Skill","Control_Cumplimiento","Contingencia"):
            rows=wb[name].values
            headers=next(rows,())
            columns=[(i,str(v).strip()) for i,v in enumerate(headers) if v is not None and str(v).strip()]
            if len({v for i,v in columns})!=len(columns): raise ValueError("Encabezados duplicados: "+name)
            result[name]={"columns":[v for i,v in columns],"rows":[{v:serial(row[i]) if i<len(row) else None for i,v in columns} for row in rows if any(x is not None for x in row)] if columns else []}
    finally: wb.close()
    return result
