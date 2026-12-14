function hoursView(host, options, exportRows) {
const el = id => host.querySelector("#" + (id === "hoursWeek" ? "week" : id === "loadStatus" ? "status" : id));
const advisorFilter = () => el("agent").value;
const data = options.result;
let advisorView;
const esc = value => String(value ?? "—").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const teamName = team => ({HOGAR:"Hogar", MOVIL:"Móvil", all:"Ambas campañas"})[team] ?? team;
const hours = n => {
  if(n==null)return "—";
  const minutes=Math.round(Math.abs(n)*60);
  return (n<0?"−":"")+String(Math.floor(minutes/60)).padStart(2,"0")+":"+String(minutes%60).padStart(2,"0");
};
const preciseHours = value => {
  if (value == null) return "—";
  const seconds = Math.round(Math.abs(value) * 3600);
  return (value < 0 ? "−" : "") + [Math.floor(seconds/3600), Math.floor(seconds/60)%60, seconds%60]
    .map(part => String(part).padStart(2,"0")).join(":");
};
const tone = (value, threshold=0) => value == null ? "metric-neutral" : value < threshold ? "metric-negative" : "metric-positive";
const state = value => value == null ? "Sin información" : value < 100 ? "No cumple" : "Cumple";
const personnelFields = ["supervisor","modality","status"];
const percent = n => n == null ? "—" : n.toFixed(1) + "%";
const count = n => n == null ? "—" : n.toLocaleString("es-PE");
const sum = (rows, key) => rows.length && rows.every(r => Number.isFinite(r[key])) ? rows.reduce((a,r) => a+r[key],0) : null;
const ratio = (n,d) => n != null && d > 0 ? 100*n/d : null;
const dayLabel = d => d.split("-").slice(1).reverse().join("/");
const keyFor = row => JSON.stringify([row.key,row.team]);
const calendarDays = period => new Date(Number(period.slice(0,4)), Number(period.slice(5)), 0).getDate();

const performanceNow=()=>window.performance.now();

const reducedMotion=window.matchMedia("(prefers-reduced-motion: reduce)");
let kpiFrame;
function animateKpis() {
  cancelAnimationFrame(kpiFrame);
  if(reducedMotion.matches)return;
  const items=[...el("personal-content").querySelectorAll(".kpi strong")].flatMap(node=>{
    const final=node.textContent;
    const duration=final.match(/^([−-]?)(\d+):(\d{2})$/);
    if(duration) {
      const minutes=Number(duration[2])*60+Number(duration[3]);
      return [{node,final,format:f=>hours(Math.round(minutes*f)/60*(duration[1]?-1:1))}];
    }
    if(!/^[−-]?\d[\d,]*(?:\.\d+)?%?$/.test(final))return [];
    const value=Number(final.replace(/,/g,"").replace("−","-").replace("%",""));
    const digits=final.match(/\.(\d+)/)?.[1].length??0;
    const format=new Intl.NumberFormat("en-US",{useGrouping:final.includes(","),minimumFractionDigits:digits,maximumFractionDigits:digits});
    return [{node,final,format:f=>format.format(value*f)+ (final.endsWith("%")?"%":"")}];
  });
  if(!items.length)return;
  const start=performanceNow();
  const paint=now=>{
    const progress=Math.min(1,(now-start)/650);
    for(const item of items)item.node.textContent=progress===1?item.final:item.format(1-(1-progress)**3);
    if(progress<1)kpiFrame=requestAnimationFrame(paint);
  };
  paint(start);
}
const tip = (...lines) => `data-tip="${esc(lines.join("\n"))}"`;
const differenceHours=(cloud,need)=>hours(cloud==null||need==null?null:cloud-need);
const dayTip=(d, label=teamName(data.filter_team))=>tip(
  d.date+" · "+label,"Requeridas: "+hours(d.need),"Cloud: "+hours(d.cloud),
  "Diferencia: "+differenceHours(d.cloud,d.need),"Cumplimiento: "+percent(ratio(d.cloud,d.need))
);
const cards = (entries, extra = "") => `<div class="kpis ${extra}">${entries.map(([name,value,note,color]) =>
  `<div class="kpi"><div class="muted">${esc(name)}</div><strong class="${color??""}">${esc(value)}</strong><span class="${color??(String(note).startsWith("−")?"warn":"good")}" style="font-size:11px">${esc(note)}</span></div>`).join("")}</div>`;
const table = (headers, rows) => `<div class="tablewrap"><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${
  rows.length ? rows.map(row=>`<tr>${row.map(v=>Array.isArray(v)?`<td class="${v[1]}">${esc(v[0])}</td>`:`<td>${esc(v)}</td>`).join("")}</tr>`).join("") : `<tr><td colspan="${headers.length}">Sin registros para los filtros seleccionados.</td></tr>`}</tbody></table></div>`;
const panel = (title, content, kind = "") => `<section class="panel ${kind}"><div class="panelhead"><h2>${esc(title)}</h2><button type="button" data-personal-expand aria-expanded="false">Ampliar ↗</button></div>${content}</section>`;
const option = (value, label, selected = false) => `<option value="${esc(value)}"${selected?" selected":""}>${esc(label)}</option>`;

const normalized = value => String(value ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toUpperCase().replace(/[^A-Z0-9]/g,"");
const samePerson = (a,b) => normalized(a) === normalized(b);


function dailyBars(days) {
  const max=Math.max(1,...days.flatMap(d=>[d.cloud??0,d.need??0]));
  const graph=days.map(d=>`<div class="day" tabindex="0" ${dayTip(d)}>${["cloud","need"].map((key,i)=>d[key]==null?"":`<div class="bar ${i?"plan":""}" style="height:${100*d[key]/max}%"><span>${hours(d[key])}</span></div>`).join("")}</div>`).join("");
  return `<div class="legend"><i class="dot"></i>Cloud <i class="dot" style="background:#ff8800"></i>Requeridas</div><div class="chart-scroll"><div class="daily-grid" style="--day-count:${Math.max(days.length,1)}"><div class="bars">${graph}</div><div class="days">${days.map(d=>"<span>"+dayLabel(d.date)+"</span>").join("")}</div></div></div>`;
}
const times=["talked","written","available","paused"];
const colors=["#416cff","#ff8800","#19b98a","#a56af4"];
const timeLabels=["Hablado","Escrito / ACW","Disponible","Pausas"];
function ring(totals) {
  const total=times.every(k=>totals[k]!=null)?times.reduce((n,k)=>n+totals[k],0):null;
  const point=f=>[90+60*Math.sin(f*2*Math.PI),90-60*Math.cos(f*2*Math.PI)];
  let cursor=0;
  const legend=times.map((key,i)=>`<span><i class="dot" style="background:${colors[i]}"></i>${timeLabels[i]} · ${hours(totals[key])} · ${percent(ratio(totals[key],total))}</span>`).join("");
  const segments=times.map((key,i)=>{
    const share=ratio(totals[key],total);
    if(!share)return "";
    const start=cursor;
    cursor+=share/100;
    const a=point(start),b=point(Math.min(cursor,start+.99999)),mid=point(start+share/200);
    const detail=tip(timeLabels[i],hours(totals[key])+" (h:min)",percent(share),teamName(data.filter_team),i<2?"Productivo":"No productivo");
    return `<g class="donut-slice" tabindex="0" role="button" aria-pressed="false" aria-label="${esc(timeLabels[i]+" "+percent(share))}" ${detail}><path pathLength="1" d="M${a.join(" ")} A60 60 0 ${share>50?1:0} 1 ${b.join(" ")}" stroke="${colors[i]}" style="--delay:${start*650}ms;--duration:${share*6.5}ms"/>${share>=9?`<text x="${mid[0]}" y="${mid[1]+3}">${percent(share)}</text>`:""}</g>`;
  }).join("");
  return `<svg class="donut-chart" viewBox="0 0 180 180" aria-label="Distribución del tiempo"><circle cx="90" cy="90" r="60" fill="none" stroke="#263752" stroke-width="27"/>${segments}<text x="90" y="89" class="donut-total">${percent(ratio(totals.talked+totals.written,total))}</text><text x="90" y="105">Productivo</text></svg><div class="legend donut-legend">${legend}</div>`;
}
function lineChart(days, label) {
  const max=Math.max(1,...days.flatMap(r=>[r.cloud??0,r.need??0]));
  const width=Math.max(360,days.length*56+48);
  const x=i=>40+i*(width-66)/Math.max(1,days.length-1), y=v=>155-v*125/max;
  let lines="";
  for (const [field,color] of [["cloud","#527aff"],["need","#ff8800"]]) {
    days.forEach((d,i)=>{
      if(d[field]==null)return;
      if(i && days[i-1][field]!=null)lines+=`<path pathLength="1" class="line-rise" d="M${x(i-1)} ${y(days[i-1][field])} L${x(i)} ${y(d[field])}" stroke="${color}" stroke-width="2.5"/>`;
      const offset=field==="cloud"?-8:12;
      lines+=`<g tabindex="0" ${dayTip(d,label)}><circle cx="${x(i)}" cy="${y(d[field])}" r="4" fill="#142139" stroke="${color}"/><text text-anchor="middle" x="${x(i)}" y="${y(d[field])+offset}">${hours(d[field])}</text></g>`;
    });
  }
  return `<div class="chart-scroll"><svg class="linechart" style="min-width:${width}px" viewBox="0 0 ${width} 180">${[0,1,2,3,4].map(i=>`<path d="M35 ${30+i*31.25}H${width-10}" stroke="#35445f"/><text x="0" y="${33+i*31.25}">${(max*(1-i/4)).toFixed(0)} h</text>`).join("")}${lines}${days.map((d,i)=>`<text text-anchor="middle" x="${x(i)}" y="174">${dayLabel(d.date)}</text>`).join("")}</svg></div><div class="legend">🔵 Cloud　🟠 Requeridas</div>`;
}
function advisorCharts(agents, days) {
  const max=Math.max(1,...agents.flatMap(r=>[r.cloud??0,r.required??0]));
  const row=(r,tracks,label)=>`<div class="hrow"><span title="${esc(r.name)}">${esc(r.name)}</span>${tracks}<span>${esc(label)}</span></div>`;
  const distribution=agents.map(r=>{
    const activity=r.observed?.distribution??{};
    const total=activity.known?times.reduce((n,k)=>n+activity[k],0):null;
    const detail=tip(r.name,teamName(r.team),...times.map((k,i)=>timeLabels[i]+": "+hours(activity[k])+" · "+percent(ratio(activity[k],total))));
    const bars=times.map((k,i)=>{
      const share=ratio(activity[k],total);
      return share?`<i style="width:${share}%;background:${colors[i]}">${share>=22?percent(share):""}</i>`:"";
    }).join("");
    return row(r,`<div tabindex="0" ${detail}><div class="track">${bars}</div><small class="bar-values">${times.map((k,i)=>`<span style="color:${colors[i]}">${hours(activity[k])}</span>`).join(" · ")}</small></div>`,hours(total));
  }).join("");
  const comparison=agents.map(r=>{
    const detail=tip(r.name,teamName(r.team),"Requeridas: "+hours(r.required),"Cloud: "+hours(r.cloud),"Diferencia: "+differenceHours(r.cloud,r.required),"Adherencia: "+percent(r.adherence));
    const tracks=[[r.required,"#ff8800"],[r.cloud,"#416cff"]].map(([value,color])=>`<div class="compare-row"><div class="track"><i style="width:${ratio(value,max)??0}%;background:${color}"></i></div><span>${hours(value)}</span></div>`).join("");
    return row(r,`<div tabindex="0" ${detail}>${tracks}</div>`,percent(r.adherence));
  }).join("");
  const label=agents.length===1?agents[0].name:teamName(data.filter_team);
  return `<div class="charts triple">${panel("Evolución diaria de conexión",lineChart(days,label))}${panel("Distribución de tiempo por asesor",`<div class="hbars">${distribution}</div><div class="legend">🔵 Hablado　🟠 Escrito　🟢 Disponible　🟣 Pausa</div>`)}${panel("Cumplimiento por asesor",`<div class="hbars">${comparison}</div><div class="legend">🟠 Requeridas　🔵 Cloud</div>`)}</div>`;
}
function advisorDays(rows) {
  const groups=new Map();
  for (const row of rows) {const list=groups.get(row.date)??[];list.push(row);groups.set(row.date,list);}
  return [...groups].sort(([a],[b])=>a.localeCompare(b)).map(([date, list])=>{
    const connected=list.filter(r=>r.cloud!=null);
    const shifts=connected.map(r=>data.schedule.find(s=>s.key===r.key&&s.team===r.team&&s.month===data.period)?.hours);
    return {date,cloud:sum(list,"cloud"),need:shifts.length&&shifts.every(Number.isFinite)?shifts.reduce((a,b)=>a+b,0):null};
  });
}
function renderHours(byAdvisor) {
  const agents=byAdvisor&&advisorFilter()?data.agents.filter(r=>keyFor(r)===advisorFilter()):data.agents;
  const rows=byAdvisor&&advisorFilter()?data.rows.filter(r=>keyFor(r)===advisorFilter()):data.rows;
  const fields=[...times,"cut","cut_observed","calls","calls_per_hour"];
  const coverage=advisorFilter()&&byAdvisor?agents[0]?.observed??{}:data.observed;
  const totals={...Object.fromEntries(fields.map(k=>[k,coverage[k]?.value??null])),
    cloud:sum(agents,"cloud"),required:sum(agents,"required")};
  const provenance=(field,label)=>{
    const value=coverage[field];
    return value?.known<value?.total?`${label} · ${value.known}/${value.total} registros`:label;
  };
  const required=byAdvisor?totals.required:data.summary.need, cloud=byAdvisor?totals.cloud:data.summary.cloud;
  const difference=required!=null&&cloud!=null?cloud-required:null;
  const pct=ratio(cloud,required);
  const distribution=coverage.distribution??{};
  const activityTotal=times.every(field=>distribution[field]!=null)?times.reduce((total,field)=>total+distribution[field],0):null;
  const productive=ratio(distribution.talked+distribution.written,activityTotal);
  const unproductive=ratio(distribution.available+distribution.paused,activityTotal);
  const dailyStats=data.summary;
  const headline=cards([["Horas requeridas",hours(required),byAdvisor?"Programación":"Meta de campaña"],["Conexión Cloud",hours(cloud),"Horas registradas"],["Corte caja",hours(totals.cut),provenance("cut","Horario operativo")],["% Adherencia",percent(pct),state(pct),tone(pct,100)],["Tiempo hablado",hours(totals.talked),provenance("talked","Actividad de voz")],["Tiempo escrito / ACW",hours(totals.written),provenance("written","Gestión posterior")],["Diferencia",hours(difference),"Cloud menos requeridas",tone(difference)],["Llamadas",count(totals.calls),provenance("calls","Total voz")],...(byAdvisor?[["Disponible",hours(totals.available),"Tiempo inactivo"],["Pausas",hours(totals.paused),"Fuera de cola"],["Calls / hora",totals.calls_per_hour?.toFixed(2)??"—",provenance("calls_per_hour","Días comparables")],["% Tiempo productivo",percent(productive),"Hablado y ACW"],["% No productivo",percent(unproductive),"Disponible y pausas"]]:[
    ["Días evaluados",dailyStats.evaluated+"/"+calendarDays(data.period),"Con datos comparables"],
    ["Días cumplidos",count(dailyStats.good),"Cumple",tone(dailyStats.good)],
    ["Días no cumplidos",count(dailyStats.bad),"No cumple",tone(dailyStats.bad==null?null:-dailyStats.bad)],
    ["% de días cumplidos",percent(dailyStats.days_pct),"Sobre días evaluados",tone(dailyStats.days_pct,100)]
  ])]);
  const graphs=byAdvisor?advisorCharts(agents,advisorDays(rows)):`<div class="charts">${panel("Evolución diaria · Cloud vs requeridas",dailyBars(data.summary.daily))}${panel("Distribución del tiempo",ring(coverage.distribution??{}))}</div>`;
  const daily=Object.entries(data.campaigns).flatMap(([team,ds])=>ds.map(d=>({...d,team}))).sort((a,b)=>a.date.localeCompare(b.date));
  const details=byAdvisor?agents.map(r=>[r.name,teamName(r.team),hours(r.required),hours(r.cloud),[percent(r.adherence),tone(r.adherence,100)],[state(r.adherence),tone(r.adherence,100)],hours(r.observed?.cut?.value),hours(r.observed?.cut_observed?.value),percent(r.productive),percent(r.productive==null?null:100-r.productive)]):daily.map(r=>[dayLabel(r.date),teamName(r.team),preciseHours(r.need),preciseHours(r.cloud),[percent(r.pct),tone(r.pct,100)],[state(r.pct),tone(r.pct,100)],[preciseHours(r.difference),tone(r.difference)]]);
  if(byAdvisor)advisorView=advisorExtension(agents, rows, totals, coverage, {
    data, el: id => id === "from" ? {value:data.filter_from ?? ""} : id === "to"
      ? {value:data.filter_to ?? data.latest_date ?? ""} : el(id),
    esc, hours, percent, ratio, sum, teamName, keyFor, dayLabel, tip, panel,
    calendarDays, normal: normalized, samePerson, records: periodRows(), field, exportRows
  });
  return headline+graphs+(byAdvisor?advisorView.html:"")+panel(byAdvisor?"Detalle de cobertura por asesor":"Detalle diario por campaña",
    table([byAdvisor?"Asesor":"Fecha","Campaña","Requeridas","Cloud","Adherencia","Estado",...(byAdvisor?["Corte caja","Corte observado","% Productivo","% No productivo"]:["Diferencia"])],details),byAdvisor?"":"daily-detail");
}

const field = (record,...keys) => Object.entries(record).find(([name])=>keys.includes(normalized(name)))?.[1];
function sheetDate(value) {
  const s=String(value??"");
  if (/^\d{4}-\d\d-\d\d/.test(s)) return s.slice(0,10);
  const match=s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  return match ? match[3]+"-"+match[2].padStart(2,"0")+"-"+match[1].padStart(2,"0") : "";
}
function sourceValidations() {
  return Object.entries(data.validations).flatMap(([sheet, value])=>value.rows.map(record=>({
    kind:sheet,
    person:field(record,"ASESOR","NOMBRE","NOMBRECOMPLETO"),
    date:sheetDate(field(record,"FECHA","FECHAINICIO","FECHADEINICIO","INICIO","DESDE","DIA")),
    end:sheetDate(field(record,"FECHAFIN","FECHADETERMINO","FIN","HASTA")),
    code:field(record,"TIPO","CODIGO","MOTIVO","JUSTIFICACION"),
    detail:field(record,"DETALLE","OBSERVACION","OBSERVACIONES","COMENTARIO"),
    record
  })));
}
function periodRows() {
  const team=data.filter_team;
  const start=data.filter_from, end=data.filter_to;
  return sourceValidations().filter(r=>{
    const campaign=normalized(field(r.record,"CAMPANA","CAJA","SKILL","CAMPANADEORIGEN"));
    if(team!=="all"&&campaign&&!campaign.includes(team))return false;
    return !r.date || (r.date.startsWith(data.period+"-") && (!start || (r.end||r.date)>=start) && (!end || r.date<=end));
  });
}


const root = el("personal-content");
const dialog = el("expanded");
const expandedContent = el("expanded-content");
let moved;
root.innerHTML = renderHours(options.mode === "asesores");
advisorView?.bind(root);
animateKpis();
el("close").onclick = () => dialog.close();
root.addEventListener("click", event => {
  const button = event.target.closest("[data-personal-expand]");
  if (!button || dialog.open) return;
  const section = button.closest(".panel");
  const anchor = document.createComment("personal-hours");
  section.before(anchor);
  section.classList.add("expanded");
  button.setAttribute("aria-expanded", "true");
  dialog.classList.add("personal-hours-dialog");
  expandedContent.classList.add("personal-hours");
  el("expanded-title").textContent = section.querySelector("h2").textContent;
  el("expanded-controls").replaceChildren();
  moved = {section, anchor, button};
  dialog.dataset.personal = "";
  expandedContent.replaceChildren(section);
  dialog.showModal();
  el("close").focus();
});

dialog.addEventListener("close", () => {
  if (!moved) return;
  const {section, anchor, button} = moved;
  moved = null;
  section.classList.remove("expanded");
  button.setAttribute("aria-expanded", "false");
  anchor.replaceWith(section);
  expandedContent.classList.remove("personal-hours");
  dialog.classList.remove("personal-hours-dialog");
  delete dialog.dataset.personal;
  el("tip").hidden = true;
});

const personalTarget = target => target.closest(".personal-hours [data-tip], .personal-hours .donut-slice");
host.addEventListener("click", event => {
  const segment = personalTarget(event.target)?.closest(".donut-slice");
  if (!segment) return;
  const selected = segment.getAttribute("aria-pressed")==="true";
  segment.closest("svg").querySelectorAll(".donut-slice").forEach(node => node.setAttribute("aria-pressed", "false"));
  segment.setAttribute("aria-pressed", String(!selected));
});
host.addEventListener("keydown", event => {
  if (personalTarget(event.target)?.matches(".donut-slice") && ["Enter", " "].includes(event.key)) {
    event.preventDefault();
    event.target.dispatchEvent(new MouseEvent("click", {bubbles:true}));
  }
});
host.addEventListener("focusin", event => {
  const target = personalTarget(event.target);
  if (!target?.dataset.tip) return;
  const box = target.getBoundingClientRect();
  target.dispatchEvent(new MouseEvent("pointermove", {bubbles:true, clientX:box.left, clientY:box.bottom}));
});
host.addEventListener("focusout", event => {
  if (personalTarget(event.target)) el("tip").hidden = true;
});

}
