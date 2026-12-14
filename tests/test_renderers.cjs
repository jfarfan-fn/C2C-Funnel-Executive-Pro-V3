const {readFileSync} = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const script = ["operations", "advisor", "hours"].map(
    name => readFileSync(`ui/${name}.js`, "utf8")
).join("\n");
const motion = () => ({matches: true});
const windowObject = {matchMedia: motion};
const runtime = vm.createContext({window:windowObject, matchMedia:motion, cancelAnimationFrame() {}});
vm.runInContext(script, runtime);
function host(filters = {}) {
    const nodes = new Map();
    return {
        querySelector(selector) {
            if (!nodes.has(selector)) nodes.set(selector, {
                value: filters[selector] ?? "", innerHTML: "", addEventListener() {},
                querySelectorAll() { return []; }, replaceChildren() {},
            });
            return nodes.get(selector);
        },
        addEventListener() {},
    };
}
const date = "2026-12-01";
const campaigns = {HOGAR: {
    lts:[[date,8,1,"Válido","Web",false,100]], calls:[[date,60]],
    response:[[date,8,100,40,60,3600,60,0]], bi:[[date,"Asesor ficticio","Motivo","Herramienta",35,15,0,50]],
}};
for (const [mode, panel, metric] of [
    ["retenciones","Embudo de recorrido por vuelta","Total de base"],
    ["contactos","Distribución de contactados","Total contactados"],
    ["leads","Tiempo de respuesta","Total de leads"],
    ["efectividad","Evolutivo de efectividad","Intenciones"],
]) {
    const root = host();
    runtime.operations(root, {mode,result:{campaigns,issues:[]}});
    assert.ok(root.querySelector("#cards").innerHTML.includes(metric));
    assert.ok(root.querySelector("#charts").innerHTML.includes(panel));
}
const observed = {calls:{value:80}, calls_per_hour:{value:10}, distribution:{}};
const daily = [{date, need:8, cloud:8, pct:100, difference:0}];
const result = {
    period:"2026-12", filter_team:"all", latest_date:date, observed, summary:{daily,need:8,cloud:8},
    rows:[{date,key:"a",team:"HOGAR",cloud:8,calls:80}], campaigns:{HOGAR:daily},
    agents:[{name:"Test",key:"a",team:"HOGAR",days:1,required:8,cloud:8,observed}],
    schedule:[], validations:{}, projection:[],
};
for (const [mode, panel] of [["horas","Detalle diario por campaña"],["asesores","Matriz evolutiva diaria por asesor"]]) {
    const root = host();
    runtime.hoursView(root, {mode,result}, () => {});
    const content = root.querySelector("#personal-content").innerHTML;
    assert.ok(content.includes(panel));
    if (mode === "asesores") {
        assert.equal((content.match(/data-advisor-sort="/g) ?? []).length,25);
        assert.equal((content.match(/data-advisor-line="/g) ?? []).length,2);
        assert.ok(content.includes('data-advisor-export="matriz"'));
        assert.ok(content.includes("10.00"));
    }
}
console.log("Renderizadores de las seis vistas verificados con datos de prueba.");
