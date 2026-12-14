const activityFields = ["talked", "written", "available", "paused"];
const pending = "Sin fórmula aprobada";
const columns = [
  "Asesor", "STATUS", "MODALIDAD", "Horas diarias", "Días Laborado", "Total HCX Requeridas",
  "ADH CONEX", "Horas de Conexión Cloud", "Horas de Conexión Corte caja", "HABLADO", "ESCRITO",
  "HABLADO %", "ESCRITO %", "DISPO", "PAUSA", "PAUSA DIA", "DISPO DIA", "DISPO %", "PAUSA %",
  "Tiempo Productivo", "Tiempo No Productivo", "Tiempo Productivo %", "Tiempo No Productivo %",
  "Calls", "Calls / hora"
];
const integer = new Intl.NumberFormat("es-PE");
const rateText = value => value == null ? "—" : value.toFixed(2);
const empty = () => ({calls: 0, knownCalls: 0, comparableCalls: 0, comparableHours: 0});
const calls = cell => cell?.knownCalls ? cell.calls : null;
const rate = cell => cell?.comparableHours > 0 ? cell.comparableCalls / cell.comparableHours : null;
function accumulate(cell, row) {
  if (row.calls == null) return;
  cell.calls += row.calls;
  cell.knownCalls++;
  // Same coverage as motor.lectura.observed().
  if (row.cloud == null) return;
  cell.comparableCalls += row.calls;
  cell.comparableHours += row.cloud;
}

function productivity(rows, dates) {
  const byAgent = new Map();
  const byDate = new Map(dates.map(date => [date, empty()]));
  const total = empty();
  for (const row of rows) {
    const day = byDate.get(row.date);
    if (!day) continue;
    const key = JSON.stringify([row.key, row.team]);
    if (!byAgent.has(key)) byAgent.set(key, {days: new Map(), total: empty()});
    const agent = byAgent.get(key);
    if (!agent.days.has(row.date)) agent.days.set(row.date, empty());
    for (const cell of [agent.days.get(row.date), agent.total, day, total]) accumulate(cell, row);
  }
  return {byAgent, byDate, total};
}

function advisorExtension(agents, rows, totals, coverage, ui) {
  const {data, el, esc, hours, percent, ratio, sum, teamName, keyFor, dayLabel, tip, panel,
    calendarDays, normal, samePerson, records, field, exportRows} = ui;
  const dates = Array.from({length: calendarDays(data.period)}, (_, index) =>
    data.period + "-" + String(index + 1).padStart(2, "0")).filter((date) => {
    const week = el("hoursWeek").value;
    return date >= (el("from").value || date) && date <= (el("to").value || date)
      && (!week || Math.ceil(Number(date.slice(-2)) / 7) === Number(week));
  });
  const results = productivity(rows, dates);
  const schedule = new Map(data.schedule.filter(item => item.month === data.period)
    .map(item => [keyFor(item), item]));
  const approvedRest = (data.projection ?? []).filter(item => item.approved && item.status === "DESCANSO");
  const validRest = records.filter(record =>
    normal(record.code).includes("DESCANSO") && !normal(record.code).includes("MEDICO"));
  const cells = (name, assignment, days, observed, values) => {
    const activity = observed?.distribution ?? {};
    const denominator = activityFields.every(k => activity[k] != null)
      ? activityFields.reduce((total, key) => total + activity[key], 0) : null;
    const productive = denominator == null ? null : activity.talked + activity.written;
    const unproductive = denominator == null ? null : activity.available + activity.paused;
    const value = fieldName => observed?.[fieldName]?.value ?? null;
    return [
      name, assignment.status, assignment.modality, hours(assignment.hours), days, hours(values.required),
      percent(ratio(values.cloud, values.required)), hours(values.cloud), hours(value("cut")),
      hours(value("talked")), hours(value("written")), percent(ratio(activity.talked, denominator)),
      percent(ratio(activity.written, denominator)), hours(value("available")), hours(value("paused")),
      pending, pending, percent(ratio(activity.available, denominator)), percent(ratio(activity.paused, denominator)),
      hours(productive), hours(unproductive), percent(ratio(productive, denominator)),
      percent(ratio(unproductive, denominator)), value("calls"), rateText(value("calls_per_hour"))
    ];
  };
  const nameFor = agent => agent.name + " · " + teamName(agent.team);
  let detail = agents.map(agent => cells(nameFor(agent), schedule.get(keyFor(agent)) ?? {}, agent.days,
    agent.observed, agent));
  const grand = cells("Total operación", {}, sum(agents, "days"), coverage, totals);
  const sort = {column: -1, ascending: true};
  let matrixMode = 0;
  const visible = [true, true];
  const controls = (name, label) =>
    `<button type="button" data-advisor-export="${name}">${label}</button>`;
  const grid = (headers, entries, footer, sortable = false) => {
    const row = (values, isMatrix = false) => `<tr>${values.map((value, i) => {
      const tag = i === 0 ? "th" : "td";
      const label = isMatrix && i > 0 ? value.label : value;
      const tooltip = isMatrix && i > 0 ? ` tabindex="0" ${tip(value.help)}` : "";
      return `<${tag}${i === 0 ? ' scope="row"' : ""}${tooltip}>${esc(label)}</${tag}>`;
    }).join("")}</tr>`;
    return `<div class="tablewrap advisor-grid"><table><thead><tr>${headers.map((header, index) => {
      const direction = sort.column === index ? (sort.ascending ? "ascending" : "descending") : "none";
      return sortable
        ? `<th scope="col" aria-sort="${direction}"><button type="button" data-advisor-sort="${index}">${esc(header)}</button></th>`
        : `<th scope="col">${esc(header)}</th>`;
    }).join("")}</tr></thead><tbody>${entries.map(values => row(values, !sortable)).join("")}</tbody>
      <tfoot>${row(footer, !sortable)}</tfoot></table></div>`;
  };
  const detailGrid = () => grid(columns, detail, grand, true);
  const matrixHeaders = ["Asesor", ...dates, "Acumulado"];
  const rest = (agent, date) => approvedRest.some(item => item.date === date && item.team === agent.team
    && samePerson(item.name, agent.name)) || validRest.some(record => {
    const campaign = normal(field(record.record, "CAMPANA", "CAJA", "SKILL", "CAMPANADEORIGEN"));
    return record.date && record.date <= date && (record.end || record.date) >= date
      && (!campaign || campaign.includes(agent.team)) && samePerson(record.person, agent.name);
  });
  const entry = (cell, mode, label, isRest = false) => {
    const value = mode ? rate(cell) : calls(cell);
    const fallback = isRest ? "Descanso" : !mode || calls(cell) == null ? "Sin dato" : "Sin horas comparables";
    return {label: value ?? fallback, display: value == null ? fallback : mode ? rateText(value) : integer.format(value),
      help: [label, value == null ? fallback : "", "Llamadas: " + (calls(cell) ?? "—"),
        "Llamadas comparables: " + (cell?.knownCalls ? cell.comparableCalls : "—"),
        "Horas comparables: " + (cell?.knownCalls ? hours(cell.comparableHours) : "—"),
        "Calls / hora: " + rateText(rate(cell))].filter(Boolean).join("\n")};
  };
  // Classify each advisor-day once. Toggling a matrix only formats the cached result.
  const matrix = agents.map(agent => {
    const group = results.byAgent.get(keyFor(agent));
    return {name: nameFor(agent), total: group?.total,
      cells: dates.map(date => ({date, metrics: group?.days.get(date), isRest: rest(agent, date)}))};
  });
  const matrixEntries = mode => {
    const format = (metrics, name, isRest) => {
      const value = entry(metrics, mode, name, isRest);
      return {...value, raw: value.label, label: value.display};
    };
    const rows = matrix.map(agent => [agent.name, ...agent.cells.map(cell =>
      format(cell.metrics, agent.name + " · " + cell.date, cell.isRest)), format(agent.total, agent.name + " · Acumulado")]);
    const total = ["Total operación", ...dates.map(date => format(results.byDate.get(date), date)),
      format(results.total, "Acumulado de la operación")];
    return [rows, total];
  };
  const matrixGrid = () => grid(matrixHeaders, ...matrixEntries(matrixMode));

  const graph = () => {
    const width = Math.max(560, dates.length * 58 + 96), left = 62, right = width - 64;
    const x = index => dates.length === 1 ? (left + right) / 2 : left + (right - left) * index / Math.max(1, dates.length - 1);
    const series = [calls, rate].map(fn => dates.map(date => fn(results.byDate.get(date))));
    const max = [Math.max(4, Math.ceil(Math.max(0, ...series[0]) / 4) * 4),
      Math.max(1, Math.ceil(Math.max(0, ...series[1])))];
    const y = (value, axis) => 36 + 144 * (1 - value / max[axis]);
    const palette = ["#4195ff", "#ff8800"];
    const labels = ["Cantidad de llamadas", "Calls / hora"];
    const axes = Array.from({length: 5}, (_, i) => {
      const height = 36 + i * 36;
      return `<path d="M${left} ${height}H${right}" stroke="#35445f"/>
        <text x="${left - 8}" y="${height + 4}" text-anchor="end">${integer.format(max[0] * (4-i)/4)}</text>
        <text x="${right + 8}" y="${height + 4}">${(max[1] * (4-i)/4).toFixed(2)}</text>`;
    }).join("");
    const lines = series.map((values, axis) => {
      let connected = false, path = "";
      const points = values.map((value, index) => {
        if (value == null) {connected = false; return "";}
        const px = x(index), py = y(value, axis);
        path += `${connected ? "L" : "M"}${px} ${py} `;
        connected = true;
        const info = entry(results.byDate.get(dates[index]), axis, dates[index]);
        return `<g class="advisor-point" tabindex="0" ${tip(info.help)}><circle cx="${px}" cy="${py}" r="4"/>
          <text x="${px}" y="${py + (axis ? 14 : -9)}" text-anchor="middle">${esc(info.display)}</text></g>`;
      }).join("");
      return `<g data-advisor-line="${axis}" ${visible[axis] ? "" : 'style="display:none"'} color="${palette[axis]}">
        <path class="line-rise" pathLength="1" d="${path}" fill="none" stroke="currentColor" stroke-width="2.5"/>${points}</g>`;
    }).join("");
    return `<div class="chart-scroll"><svg class="linechart advisor-chart" style="min-width:${width}px" viewBox="0 0 ${width} 215" aria-label="Evolutivo de llamadas y Calls por hora">
      <text x="${left}" y="16">Llamadas</text><text x="${right}" y="16" text-anchor="end">Calls / hora</text>
      ${axes}${lines}${dates.map((date, i) => `<text x="${x(i)}" y="203" text-anchor="middle">${dayLabel(date)}</text>`).join("")}
      </svg></div><div class="legend actions">${labels.map((label, i) =>
        `<button type="button" data-advisor-toggle="${i}" aria-pressed="${visible[i]}"><span style="color:${palette[i]}">●</span> ${label}</button>`).join("")}</div>`;
  };

  const html = panel("Detalle operativo por asesor", controls("detalle", "Exportar a Excel")
    + `<p class="muted">PAUSA DIA y DISPO DIA tienen cálculo pendiente. El total de Días Laborado suma días por asesor y campaña.</p><div data-advisor-detail>${detailGrid()}</div>`, "advisor-extension")
    + panel("Evolutivo diario de productividad", graph(), "advisor-extension")
    + panel("Matriz evolutiva diaria por asesor", `<div class="actions">
       <button type="button" data-advisor-mode="0" aria-pressed="true">Cantidad de llamadas</button>
       <button type="button" data-advisor-mode="1" aria-pressed="false">Calls / hora</button>
       ${controls("matriz", "Exportar ambos indicadores a Excel")}</div>
       <p class="muted">Descanso confirmado, sin dato y cero llamadas se muestran por separado.</p>
       <div data-advisor-matrix>${matrixGrid()}</div>`, "advisor-extension");

  function bind(root) {
    for (const section of root.querySelectorAll(".advisor-extension")) {
      section.addEventListener("click", async event => {
        const button = event.target.closest("button");
        if (!button) return;
        if (button.hasAttribute("data-advisor-sort")) {
          const column = Number(button.dataset.advisorSort);
          sort.ascending = sort.column !== column || !sort.ascending;
          sort.column = column;
          const collator = new Intl.Collator("es-PE", {numeric: true});
          detail = [...detail].sort((a, b) => {
            const missing = value => value == null || value === "—" || value === pending;
            if (missing(a[column]) || missing(b[column])) return Number(missing(a[column])) - Number(missing(b[column]));
            const parse = value => {
              const m = String(value).match(/^(−?)(\d+):(\d\d)$/);
              return m ? (m[1] ? -1 : 1) * (Number(m[2])*60 + Number(m[3])) : parseFloat(value);
            };
            const x = parse(a[column]), y = parse(b[column]);
            const compared = column > 2 && Number.isFinite(x) && Number.isFinite(y)
              ? x-y : collator.compare(String(a[column]), String(b[column]));
            return compared * (sort.ascending ? 1 : -1);
          });
          const host = section.querySelector("[data-advisor-detail]");
          const scroll = host.querySelector(".advisor-grid").scrollLeft;
          host.innerHTML = detailGrid();
          host.querySelector(".advisor-grid").scrollLeft = scroll;
          host.querySelector(`[data-advisor-sort="${column}"]`).focus({preventScroll: true});
        } else if (button.hasAttribute("data-advisor-mode")) {
          matrixMode = Number(button.dataset.advisorMode);
          const host = section.querySelector("[data-advisor-matrix]");
          const scroller = host.querySelector(".advisor-grid");
          const {scrollLeft, scrollTop} = scroller;
          host.innerHTML = matrixGrid();
          host.querySelector(".advisor-grid").scrollTo(scrollLeft, scrollTop);
          section.querySelectorAll("[data-advisor-mode]").forEach(node => node.setAttribute("aria-pressed", String(node === button)));
        } else if (button.hasAttribute("data-advisor-toggle")) {
          const axis = Number(button.dataset.advisorToggle);
          visible[axis] = !visible[axis];
          section.querySelector(`[data-advisor-line="${axis}"]`).style.display = visible[axis] ? "" : "none";
          button.setAttribute("aria-pressed", String(visible[axis]));
        } else if (button.hasAttribute("data-advisor-export")) {
          const kind = button.dataset.advisorExport;
          const sheets = kind === "detalle" ? [[columns, ...detail, grand]] : [0, 1].map(mode => {
            const [matrixRows, total] = matrixEntries(mode);
            return [matrixHeaders, ...[...matrixRows, total].map(([name, ...values]) => [name, ...values.map(value => value.raw)])];
          });
          exportRows({kind, sheets});
        }
      });
    }
  }
  return {html, bind};
}
