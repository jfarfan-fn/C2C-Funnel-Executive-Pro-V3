function operations(host, options) {
const $ = id => host.querySelector("#" + id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char]
));
const number = new Intl.NumberFormat("es-PE", {maximumFractionDigits: 2});
const format = value => value == null ? "—" : number.format(value);
const percent = value => value == null ? "—" : format(value) + "%";
const ratio = (part, total) => part != null && total > 0 ? part / total * 100 : null;
const duration = value => value == null ? "—" : [
    Math.floor(Math.round(value) / 3600), Math.floor(Math.round(value) / 60) % 60, Math.round(value) % 60
].map(part => String(part).padStart(2, "0")).join(":");
const total = (rows, value) => rows.reduce((sum, row) => sum + (value(row) ?? 0), 0);
const group = (rows, key) => {
    const groups = new Map();
    for (const row of rows) {
        const name = key(row);
        if (!groups.has(name)) groups.set(name, []);
        groups.get(name).push(row);
    }
    return groups;
};
const entries = (rows, key) => [...group(rows, key)].sort(([a], [b]) => String(a).localeCompare(String(b), "es", {numeric: true}));
const colors = ["#ff8800", "#0800ff", "#60dff9", "#8b74f0", "#45d7a7", "#f18fb9", "#bca763"];
const teamLabel = {HOGAR: "Hogar", MOVIL: "Móvil"};
const state = {mode: options.mode, payload: options.result, panels: []};
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const message = text => { $("status").textContent = text; };
const week = day => Math.ceil(Number(day.slice(-2)) / 7);
const dayLabel = day => day ? day.slice(8) + "/" + day.slice(5, 7) : "Sin fecha";

function accepted(day) {
    const from = $("from").value, to = $("to").value, chosen = $("day").value, selectedWeek = $("week").value;
    if (!day) return !(from || to || chosen || selectedWeek);
    return (!from || day >= from) && (!to || day <= to) && (!chosen || day === chosen)
        && (!selectedWeek || week(day) === Number(selectedWeek));
}

function rowsFor(key) {
    return Object.entries(state.payload.campaigns).flatMap(([team, content]) =>
        (!$("campaign").value || $("campaign").value === team)
            ? (content[key] ?? []).filter(row => accepted(row[0])).map(row => [...row, team])
            : []
    );
}

function cards(items) {
    $("cards").innerHTML = items.map(([label, value, formatter]) => (
        '<article class="card"><span>' + esc(label) + '</span><strong>' + esc((formatter ?? format)(value)) + '</strong></article>'
    )).join("");
    if (reduced.matches) return;
    [...$("cards").children].forEach((node, index) => {
        const [, value, formatter = format] = items[index];
        if (!Number.isFinite(value)) return;
        const target = node.querySelector("strong"), started = performance.now();
        function frame(now) {
            const progress = Math.min(1, (now-started)/380);
            const amount = value * progress;
            target.textContent = formatter(Number.isInteger(value) && formatter === format ? Math.round(amount) : amount);
            if (progress < 1 && target.isConnected) requestAnimationFrame(frame);
        }
        requestAnimationFrame(frame);
    });
}

const empty = () => '<p class="empty">Sin información para el corte.</p>';
const legend = (labels, palette = colors) => '<div class="legend">' + labels.map((label, index) => (
    '<span><i class="swatch" style="--color:' + palette[index % palette.length] + '"></i>' + esc(label) + '</span>'
)).join("") + '</div>';

function ranking(items, formatter = format, color = colors[2]) {
    const available = items.filter(([, value]) => value != null);
    if (!available.length) return empty();
    const max = Math.max(1, ...available.map(([, value]) => Math.abs(value)));
    return '<div class="ranking">' + available.map(([label, value]) => (
        '<div class="rank"><span>' + esc(label) + '</span><span class="track" data-tip="' + esc(label + " · " + formatter(value)) +
        '"><i style="width:' + (Math.abs(value) * 100 / max) + '%;--color:' + color +
        '"></i></span><strong>' + esc(formatter(value)) + '</strong></div>'
    )).join("") + '</div>';
}

function funnel(stages, base) {
    if (!base) return empty();
    return '<div class="funnel">' + stages.map(([label, value], index) => {
        const share = value / base * 100;
        const text = label + " · " + format(value) + " · " + percent(share);
        return '<div class="stage" tabindex="0" style="width:' + Math.max(20, share) +
            '%;animation-delay:' + 33*index + 'ms" data-tip="' + esc(text) + '">' +
            '<span>' + esc(label) + '</span><strong>' + format(value) + '</strong><small>' +
            percent(share) + '</small></div>';
    }).join("") + '</div>';
}

function donut(items) {
    const sum = total(items, row => row[1]);
    if (!sum || items.some(([, value]) => value < 0)) return empty();
    let cursor = 0;
    const circles = items.map(([name, value], index) => {
        if (!value) return "";
        const share = value/sum*100, start = cursor;
        cursor += share;
        const text = esc(name + " · " + format(value) + " · " + percent(share));
        return '<circle class="donutseg" tabindex="0" cx="120" cy="120" r="87" pathLength="100"' +
            ' fill="none" stroke="' + colors[index%colors.length] + '" stroke-width="32" stroke-dasharray="' +
            share + ' 100" stroke-dashoffset="' + (-start) +
            '" transform="rotate(-90 120 120)" style="--arc:' + share + ';animation-delay:' + start*7 +
            'ms" data-tip="' + text + '" aria-label="' + text + '"/>';
    }).join("");
    return '<div class="ring"><svg viewBox="0 0 240 240" role="img" aria-label="Distribución">' +
        '<circle cx="120" cy="120" r="87" fill="none" stroke="#263450" stroke-width="32"/>' + circles +
        '<text class="ring-value" x="120" y="120" text-anchor="middle">' + format(sum) +
        '</text><text class="axis-label" x="120" y="141" text-anchor="middle">Total</text></svg></div>' +
        legend(items.map(([name, value]) => name + " · " + format(value)));
}

function chart(labels, series, {line = false, formatter = format, palette = colors} = {}) {
    const values = series.flatMap(item => item.values).filter(Number.isFinite);
    if (!values.length) return empty();
    const width = Math.max(620, labels.length * (line ? 72 : 52 * series.length));
    const height = 260, pad = 35, floor = Math.min(0, ...values), ceil = Math.max(0, ...values);
    const headroom = line ? 22 : 26 + 11 * (series.length-1);
    const y = value => headroom+(ceil-value)/(ceil-floor || 1)*(height-headroom-43);
    const step = (width-pad*2)/labels.length, barWidth = Math.min(40, step*.82/series.length);
    const x = index => pad + step*(index+.5);
    let svg = '<svg role="img" aria-label="Serie de resultados" viewBox="0 0 ' + width + ' ' + height +
        '" style="min-width:' + Math.min(width, labels.length * (line ? 52 : 34 * series.length)) + 'px">';
    svg += '<path stroke="#657599" d="M' + pad + ' ' + y(0) + 'H' + (width-pad) + '"/>';
    labels.forEach((label, index) => {
        svg += '<text class="axis-label" x="' + x(index) + '" y="' + (height-13) + '" text-anchor="middle">' + esc(label) + '</text>';
    });
    series.forEach(({name, values}, index) => {
        const color = palette[index%palette.length];
        let path = "", previous = null, marks = "";
        values.forEach((value, point) => {
            if (!Number.isFinite(value)) {previous = null; return;}
            const center = x(point) + (line ? 0 : (index-(series.length-1)/2)*barWidth);
            const top = y(value), title = esc(labels[point] + " · " + name + " · " + formatter(value));
            if (line) {
                const edge = previous ? (center + previous[0])/2 : null;
                path += previous ? ' C' + edge + ' ' + previous[1] + ' ' + edge + ' ' + top + ' ' + center + ' ' + top : ' M' + center + ' ' + top;
                previous = [center, top];
                marks += '<circle cx="' + center + '" cy="' + top + '" r="4" fill="' + color + '" data-tip="' + title + '" aria-label="' + title + '"/>';
            } else {
                marks += '<rect class="bar' + (value < 0 ? ' negative' : '') + '" x="' + (center-barWidth*.44) +
                    '" y="' + Math.min(y(0),top) + '" width="' + (barWidth*.88) + '" height="' + Math.max(1, Math.abs(top-y(0))) +
                    '" rx="4" fill="' + color + '" data-tip="' + title + '" aria-label="' + title + '"/>';
            }
            const labelOffset = line ? 8 : 8 + 11 * index;
            marks += '<text x="' + center + '" y="' + (top+(value < 0 ? 7+labelOffset : -labelOffset)) + '" text-anchor="middle">' +
                esc(formatter(value)) + '</text>';
        });
        if (path) svg += '<path class="line" pathLength="1" d="' + path + '" fill="none" stroke="' + color + '" stroke-width="3"/>';
        svg += marks;
    });
    return svg + '</svg>' + legend(series.map(item => item.name), palette);
}

function timeSeries(rows, metrics, expanded, options) {
    const groups = entries(rows.filter(row => row[0]), row => expanded || $("day").value ? row[0] : "Sem " + week(row[0]));
    return chart(groups.map(([key]) => key.startsWith("Sem ") ? key : dayLabel(key)),
        metrics.map(([name, value]) => ({name, values: groups.map(([, data]) => value(data))})), options);
}

function matrix(headers, rows) {
    if (!rows.length) return empty();
    const cell = (tag, values) => values.map(value => '<' + tag + '>' + esc(value) + '</' + tag + '>').join("");
    return '<table class="matrix"><thead><tr>' + cell("th", headers) + '</tr></thead><tbody>' +
        rows.map(row => '<tr>' + cell("td", row) + '</tr>').join("") + '</tbody></table>';
}

const panel = (title, draw, options = {}) => ({title, draw, ...options});
const caseCount = rows => total(rows, row => row[6]);
const touch = row => row[2] != null && row[2] !== 0;
const touched = rows => caseCount(rows.filter(touch));
const attempts = rows => total(rows, row => row[2] == null ? 0 : row[2]*row[6]);

function retentions() {
    const rows = rowsFor("lts"), responses = rowsFor("response"), calls = rowsFor("calls");
    const tracked = rows.filter(row => row[2] != null);
    const count = caseCount(rows), scanned = touched(rows), pending = caseCount(rows.filter(row => row[2] === 0));
    const repeated = caseCount(rows.filter(row => row[2] > 1));
    const tries = tracked.length ? attempts(tracked) : null;
    const exclusive = entries(rows, row => row[2] ?? "Sin información").map(([attempt, data]) => [attempt, caseCount(data)]);
    const levels = Array.from({length: 6}, (_, i) => i+1);
    const stages = [["Base", count], ...levels.map(attempt => [
        "Vuelta " + attempt, caseCount(rows.filter(row => row[2] >= attempt))
    ])];
    cards([["Total de base", count], ["Casos recorridos", scanned], ["Pendientes attempt 0", pending],
        ["Intentos registrados", tries], ["Intentos promedio", scanned ? tries/scanned : null],
        ["Recorrido", ratio(scanned, count), percent], ["Casos rediscados", repeated],
        ["Intentos adicionales", tries == null ? null : tries-scanned], ["Rediscados", ratio(repeated, scanned), percent],
        ["Llamadas salientes reales", calls.length ? total(calls, row => row[1]) : null],
        ["Llamadas reales asociadas", responses.length ? total(responses, row => row[2]) : null],
        ["Attempt anómalo", caseCount(rows.filter(row => row[5]))],
        ["Contactados", contactTotal(rows)], ["No contactados", contacts(rows, "No contactado")]]);
    const hours = Array.from({length: 24}, (_, hour) => hour);
    const hourGroups = group(rows, row => row[1]);
    const campaigns = Object.keys(teamLabel).filter(team => !$("campaign").value || $("campaign").value === team);
    return [
        panel("Embudo de recorrido por vuelta", () => funnel(stages, count)),
        panel("Distribución actual por attempt", () => donut(exclusive.map(([key, value]) => [
            Number.isInteger(key) ? "Attempt " + key : key, value
        ]))),
        panel("Volumen de leads por hora", () => chart(hours.map(hour => String(hour).padStart(2, "0")), campaigns.map(team => ({
            name: teamLabel[team],
            values: hours.map(hour => caseCount((hourGroups.get(hour) ?? []).filter(row => row.at(-1) === team)))
        })), {palette: campaigns.map(team => team === "HOGAR" ? colors[0] : colors[1])}), {wide: true}),
        panel("Matriz de control por attempt", () => matrix(["Attempt", "Casos", "Intentos", "Adicionales"],
            exclusive.map(([attempt, count]) => [attempt, format(count), format(Number.isInteger(attempt) ? count*attempt : null),
                format(Number.isInteger(attempt) ? count*Math.max(0, attempt-1) : null)])), {wide: true}),
        panel("Detalle horario × attempt", () => matrix(["Hora", ...exclusive.map(([key]) => key), "Total"],
            hours.map(hour => {
                const data = hourGroups.get(hour) ?? [];
                return [hour + ":00", ...exclusive.map(([key]) => format(caseCount(data.filter(row =>
                    (row[2] ?? "Sin información") === key)))), format(caseCount(data))];
            })), {wide: true}),
        panel("Evolución semanal de recorrido", expand => timeSeries(rows, [["Base", caseCount], ["Recorridos", touched]], expand), {wide: true}),
        panel("Evolución diaria de recorrido", () => timeSeries(rows, [["Base", caseCount], ["Recorridos", touched]], true), {wide: true})
    ];
}

const contacts = (rows, key) => caseCount(rows.filter(row => row[3] === key));
const contactTotal = rows => total(["Válido", "No válido", "Válido pendiente"], key => contacts(rows, key));

function contacted() {
    const rows = rowsFor("lts"), valid = contacts(rows, "Válido"), invalid = contacts(rows, "No válido");
    const reached = contactTotal(rows), count = caseCount(rows);
    const metrics = [["Contactados", contactTotal], ["Válidos", data => contacts(data, "Válido")],
        ["No válidos", data => contacts(data, "No válido")]];
    cards([["Total contactados", reached], ["Total válidos", valid], ["Contacto", ratio(reached, count), percent],
        ["Contacto sobre recorrido", ratio(reached, touched(rows)), percent],
        ["Contacto válido", ratio(valid, count), percent], ["Total no válidos", invalid],
        ["No válidos", ratio(invalid, count), percent]]);
    const teams = entries(rows, row => row.at(-1));
    return [
        panel("Seguimiento semanal · ampliar a diario", expand => timeSeries(rows, metrics, expand), {wide: true}),
        panel("Distribución de contactados", () => donut(["Válido", "No válido", "Válido pendiente"].map(key => [key, contacts(rows, key)]))),
        panel("Indicadores de contacto (%)", () => ranking([
            ["Contacto", ratio(reached, count)], ["Sobre recorrido", ratio(reached, touched(rows))],
            ["Válidos", ratio(valid, count)], ["No válidos", ratio(invalid, count)]
        ], percent)),
        panel("Comparativo por campaña", () => chart(teams.map(([team]) => teamLabel[team]), metrics.map(([name, value]) => (
            {name, values: teams.map(([, data]) => value(data))}
        )))),
        panel("Seguimiento diario de contacto", () => timeSeries(rows, metrics, true), {wide: true})
    ];
}

function responseChart(rows, selected = "") {
    const groups = group(rows.filter(row => !selected || row[0] === selected), row => row[1]);
    const hours = Array.from({length: 10}, (_, index) => index+7);
    const values = hours.map(hour => {
        const data = groups.get(hour) ?? [];
        const answered = total(data, row => row[4]);
        return answered ? total(data, row => row[5])/answered : null;
    });
    return chart(hours.map(hour => String(hour+2).padStart(2, "0") + ":00"),
        [{name: "Promedio con llamada", values}], {line: true, formatter: duration, palette: [colors[2]]});
}

function leads() {
    const rows = rowsFor("lts"), response = rowsFor("response");
    const origins = entries(rows, row => row[4]).map(([key, data]) => [key, caseCount(data)]).sort((a,b) => b[1]-a[1]);
    cards([["Total de leads", caseCount(rows)], ["Casos con llamada", response.length ? total(response, row => row[4]) : null],
        ["Casos sin llamada", response.length ? total(response, row => row[3]) : null],
        ["Respuesta media", total(response, row => row[4]) ? total(response, row => row[5])/total(response, row => row[4]) : null, duration],
        ["Dentro de horario", response.length ? total(response, row => row[6]) : null],
        ["Fuera de horario", response.length ? total(response, row => row[7]) : null]]);
    return [
        panel("Distribución por origen", () => donut(origins)),
        panel("Origen de leads", () => ranking(origins)),
        panel("Tiempo de respuesta · HH:MM:SS", (_, day) => responseChart(response, day), {
            wide: true, dates: [...new Set(response.map(row => row[0]))].sort()
        }),
        panel("Cumplimiento horario", () => donut([
            ["Dentro de horario", total(response, row => row[6])],
            ["Fuera de horario", total(response, row => row[7])],
            ["Sin llamada", total(response, row => row[3])]
        ]), {wide: true}),
        panel("Evolución semanal de leads", expand => timeSeries(rows, [["Leads", caseCount]], expand), {wide: true}),
        panel("Evolución diaria de leads", () => timeSeries(rows, [["Leads", caseCount]], true), {wide: true})
    ];
}

function effectiveness() {
    const rows = rowsFor("bi");
    const retained = data => total(data, row => row[4]);
    const notRetained = data => total(data, row => row[5]);
    const intentions = data => total(data, row => row[7]);
    const effectivenessRate = data => ratio(retained(data), intentions(data));
    const net = notRetained(rows);
    const teams = entries(rows, row => row.at(-1));
    cards([["Intenciones", intentions(rows)], ["Retenidos", retained(rows)], ["No retenidos netos", net],
        ["Efectividad", effectivenessRate(rows), percent], ...teams.map(([team, data]) => [
            "Efectividad " + teamLabel[team], effectivenessRate(data), percent
        ])]);
    const metrics = [["Efectividad", effectivenessRate]];
    const top = column => entries(rows.filter(row => row[column]), row => row[column])
        .map(([key, data]) => [key, column === 1 ? effectivenessRate(data) : column === 3 ? retained(data) : intentions(data)])
        .filter(([, value]) => column !== 3 || value > 0)
        .sort((a,b) => (b[1] ?? -Infinity)-(a[1] ?? -Infinity));
    return [
        panel("Retenidos y no retenidos", () => donut([["Retenidos", retained(rows)], ["No retenidos netos", net]])),
        panel("Evolutivo de efectividad (%)", expand => timeSeries(rows, metrics, expand, {line: true, formatter: percent})),
        panel("Matriz de intenciones", expand => matrix(["Periodo", "Intenciones", "Retenidos", "No retenidos netos", "Efectividad"],
            entries(rows, row => expand || $("day").value || !row[0] ? row[0] : "Sem " + week(row[0]))
                .map(([key, data]) => [key?.startsWith("Sem ") ? key : dayLabel(key),
                    format(intentions(data)), format(retained(data)), format(notRetained(data)), percent(effectivenessRate(data))])), {wide: true}),
        ...[[2, "Top 5 motivos de renuncia"], [3, "Top 5 herramientas"]].map(([column, title]) => (
            panel(title, expanded => ranking(top(column).slice(0, expanded ? undefined : 5)))
        )),
        panel("Efectividad por asesor (%)", () => ranking(top(1), percent), {wide: true}),
        panel("Evolución diaria de efectividad", () => timeSeries(rows, metrics, true, {line: true, formatter: percent}), {wide: true})
    ];
}

const views = {retenciones: retentions, contactos: contacted, leads, efectividad: effectiveness};

function render() {
    if (!state.payload) return;
    const selected = $("campaign").value;
    const hasCampaign = selected ? selected in state.payload.campaigns : Object.keys(state.payload.campaigns).length > 0;
    const issues = [...state.payload.issues];
    if (!hasCampaign) issues.push("Sin fuente disponible para la selección.");
    message(issues.join(" "));
    if (!hasCampaign || $("from").value && $("to").value && $("from").value > $("to").value) {
        if (hasCampaign) message("Selecciona un intervalo de fechas válido.");
        cards([]);
        $("charts").replaceChildren();
        return;
    }
    state.panels = views[state.mode]();
    $("charts").innerHTML = state.panels.map((item, index) => (
        '<section class="chart' + (item.wide ? ' wide' : '') + '"><div class="chart-head"><h2>' + esc(item.title) +
        '</h2><button type="button" data-expand="' + index + '" aria-label="Ampliar ' + esc(item.title) +
        '">⤢</button></div><div class="plot">' + item.draw(false) + '</div></section>'
    )).join("");
}


function expand(item) {
    $("expanded-title").textContent = item.title;
    $("expanded-controls").replaceChildren();
    const draw = date => { $("expanded-content").innerHTML = item.draw(true, date); };
    if (item.dates?.length) {
        $("expanded-controls").innerHTML = '<button type="button" id="previous">Anterior</button><label>Fecha<select id="response-day">' +
            '<option value="">Todos los días del corte</option>' + item.dates.map(date => (
                '<option value="' + esc(date) + '">' + esc(date) + '</option>'
            )).join("") + '</select></label><button type="button" id="next">Siguiente</button>';
        const select = $("response-day");
        const update = () => {
            $("previous").disabled = select.selectedIndex === 0;
            $("next").disabled = select.selectedIndex === select.options.length-1;
            draw(select.value);
        };
        $("previous").onclick = () => { select.selectedIndex--; update(); };
        $("next").onclick = () => { select.selectedIndex++; update(); };
        select.onchange = update;
        update();
    } else draw("");
    $("expanded").showModal();
}


$("charts").addEventListener("click", event => {
    const button = event.target.closest("[data-expand]");
    if (button) expand(state.panels[Number(button.dataset.expand)]);
});
$("close").onclick = () => $("expanded").close();

render();
}
