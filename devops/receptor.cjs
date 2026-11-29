// Exporta la rama de recepción del flujo que también utiliza el laboratorio Windows.
const fs = require("node:fs");
const [entrada, salida] = process.argv.slice(2);
const nodos = JSON.parse(fs.readFileSync(entrada, "utf8"));
const porId = new Map(nodos.map(n => [n.id, n]));
const ids = new Set();
function recorrer(id) {
    if (ids.has(id)) return;
    const nodo = porId.get(id);
    if (!nodo) throw new Error("Referencia ausente en el flujo: " + id);
    ids.add(id);
    for (const destino of (nodo.wires || []).flat()) recorrer(destino);
}
recorrer("entrada_http");
const seleccion = nodos.filter(n => ids.has(n.id) || n.id === porId.get("entrada_http").z);
const escritura = seleccion.find(n => n.id === "guardar_influx");
if (!escritura || !ids.has("fn_cls") || !ids.has("respuesta_http")) throw new Error("Receptor incompleto");
const url = new URL(escritura.url);
url.hostname = "influxdb";
url.port = "8086";
escritura.url = url.href;
const tab = porId.get("entrada_http").z;
seleccion.push(
    { id: "salud_http", z: tab, type: "http in", method: "get", url: "/salud", wires: [["salud_json"]] },
    { id: "salud_json", z: tab, type: "function", outputs: 1,
      func: 'msg.payload = {servicio: "recepcion", estado: "disponible"}; return msg;',
      wires: [["respuesta_http"]] }
);
fs.writeFileSync(salida, JSON.stringify(seleccion));
