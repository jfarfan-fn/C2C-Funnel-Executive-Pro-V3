"""Indicadores C2C: valores ausentes nunca equivalen a cero."""
from collections import defaultdict

def suma(rows, key):
    values = [r.get(key) for r in rows]
    return sum(values) if values and all(v is not None for v in values) else None

def ratio(a,b):
    return 100*a/b if a is not None and b is not None and b>0 else None

def diferencia(a,b):
    return a-b if a is not None and b is not None else None

def cumplimiento(rows, needs, team, dates):
    daily=[]
    for date in sorted(set(dates)):
        selected=[r for r in rows if r["date"]==date and (team=="all" or r["team"]==team)]
        targets=[n["need"] for n in needs if n["date"]==date and (team=="all" or n["team"]==team)]
        required=sum(targets) if len(targets)==(2 if team=="all" else 1) else None
        cloud=suma(selected,"cloud")
        daily.append(dict(date=date,need=required,cloud=cloud,pct=ratio(cloud,required),difference=diferencia(cloud,required)))
    evaluated=[r for r in daily if r["cloud"] is not None and r["need"] is not None]
    good=sum(r["cloud"]>=r["need"] for r in evaluated)
    cloud=suma(evaluated,"cloud")
    need=suma(evaluated,"need")
    return dict(days=len(daily),evaluated=len(evaluated),good=good if evaluated else None,
        bad=len(evaluated)-good if evaluated else None,days_pct=ratio(good,len(evaluated)),
        cloud=cloud,need=need,pct=ratio(cloud,need),difference=diferencia(cloud,need),daily=daily)

def asesores(rows, roster):
    groups=defaultdict(list)
    for row in rows:
        groups[(row["key"],row["date"][:7],row.get("team"))].append(row)
    result=[]
    for (key,month,team), group in groups.items():
        matches=[r for r in roster if r["key"]==key and r["month"]==month and r.get("team") in (None, team)]
        if len(matches)>1:
            raise ValueError("Programación duplicada")
        person=matches[0] if matches else {}
        days=len({r["date"] for r in group if r.get("cloud") is not None})
        hours=person.get("hours")
        required=hours*days if hours is not None else None
        totals={k:suma(group,k) for k in ("cloud","real","cut","cut_observed","talked","written","available","paused","calls")}
        activity=[totals[k] for k in ("talked","written","available","paused")]
        productive=ratio(activity[0]+activity[1],sum(activity)) if all(v is not None for v in activity) else None
        result.append(dict(key=key,month=month,team=team,name=group[0]["name"],days=days,required=required,
            adherence=ratio(totals["cloud"],required),difference=diferencia(totals["cloud"],required),
            productive=productive,calls_per_hour=totals["calls"]/totals["cloud"] if totals["calls"] is not None and totals["cloud"] else None,**totals))
    return result
