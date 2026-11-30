"""Pruebas formales y herramientas para medir el recorrido de atención."""
import csv
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "asistente")]
import agente
import analisis as ia
import atencion as at
import fuentes as lab
from servicios import Servicios

AUDIO = ROOT / "asistente/nota_demostracion.wav"
ESTUDIO = ROOT / ".laboratorio/medicion"
MEDICIONES = ESTUDIO / "kpi"
EVIDENCIA_LOCAL = ROOT / ".laboratorio/verificacion"
ORDEN = ("manual", "asistida", "asistida", "manual", "manual", "asistida")


def leer_json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(ia.json_texto(datos) + "\n", encoding="utf-8")
    temporal.replace(ruta)


def verificar(condicion, detalle):
    if not condicion:
        raise RuntimeError(detalle)


def publicar(equipo, temperatura):
    ts = time.time_ns() // 1_000_000
    req = Request("http://127.0.0.1:1881/api/lecturas", headers={"Content-Type": "application/json"},
                  data=json.dumps(dict(dispositivo=equipo, temperatura=temperatura, ts_ms=ts)).encode())
    with urlopen(req, timeout=15) as respuesta:
        verificar(respuesta.status == 201, "El receptor no confirmó la lectura.")
        recibida = json.load(respuesta)
    verificable = lab.lectura_por_id(f"{equipo}-{ts}")
    verificar(verificable is not None and verificable["lectura_id"] == recibida["lectura_id"] and
              verificable["temperatura_c"] == temperatura and verificable["alerta"] is recibida["alerta"],
              "La lectura guardada no coincide con la respuesta del receptor.")
    return verificable


def ficha_evidencia(ficha, ruta):
    origen = lab.SALIDA_BOT / ficha["ejecucion_id"] / "consultas.csv"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(origen, ruta)


def preparar(lectura):
    ficha = lab.ficha_bot(lectura) or lab.consultar_bot(lectura)
    cliente = Servicios()
    audio = AUDIO.read_bytes()
    nota = cliente.transcribir(AUDIO.name, audio)
    datos = ia.contexto(lectura, ficha, nota)
    variantes = ia.comparar(cliente, datos)
    variante = "zero-shot"
    verificar("json_validado" in variantes[variante].get("clasificacion", {}),
              "La variante de operación no completó la clasificación.")
    expediente = ia.guardar(cliente, datos, variantes, AUDIO.name, audio, nota)
    sid = at.solicitar(lectura, expediente["ejecucion_id"], variante)
    verificar(agente.despachar(sid, at.CONSULTAR)["estado"] == "PENDIENTE",
              "El agente no dejó el borrador pendiente de aprobación.")
    return sid


def aprobar(sid):
    caso = at.comprobante(sid)
    if caso["estado"] == "PENDIENTE":
        estado = at.decidir(sid, caso["huella"], True, "Confirmado durante el ensayo asistido",
                            operador="Operador del ensayo")
        verificar(estado in {"APROBADA", "REGISTRADA"}, "El expediente requiere revisión.")
    caso = at.comprobante(sid)
    if caso["estado"] == "APROBADA":
        agente.despachar(sid, at.REGISTRAR)
        caso = at.comprobante(sid)
    verificar(caso["estado"] == "REGISTRADA" and caso["ticket_id"], "El agente no confirmó el ticket.")
    return caso


def segundos(inicio, fin):
    delta = datetime.fromisoformat(fin) - datetime.fromisoformat(inicio)
    verificar(delta.total_seconds() >= 0, "El reloj del ensayo retrocedió.")
    return round(delta.total_seconds(), 3)


def completar_manual(ensayo, equipo, temperatura, ubicacion, cola, resumen):
    inventario = leer_json(ROOT / "iot/catalogo/racks.json")
    lectura = ensayo["lectura"]
    ficha = next(f for f in inventario if f["equipo_id"] == lectura["equipo_id"])
    try:
        temp = float(temperatura.strip().replace(",", "."))
    except ValueError:
        temp = None
    if (equipo.strip().upper(), temp, ubicacion.strip().upper(), cola.strip().casefold()) != (
            lectura["equipo_id"], lectura["temperatura_c"], ficha["ubicacion"], ficha["cola_atencion"].casefold()):
        raise ValueError("Revisa el equipo, la temperatura, la ubicación y la cola que anotaste.")
    if len(resumen.strip()) < 12 or "ventil" not in resumen.casefold():
        raise ValueError("El resumen debe recoger la solicitud del parte de voz.")
    fin = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    return dict(ticket_id=f"MAN-{lectura['lectura_id']}", incidente_id=lab.incidente(lectura),
                estado="LISTO_PARA_DERIVAR", registrado_utc=fin, equipo_id=lectura["equipo_id"],
                temperatura_c=temp, ubicacion=ficha["ubicacion"], cola_atencion=ficha["cola_atencion"],
                resumen=resumen.strip())


def salvar_ensayo(ensayo, comprobante):
    ensayo.update(registro=comprobante, fin_utc=comprobante["registrado_utc"])
    ensayo["duracion_s"] = segundos(ensayo["lectura"]["fecha_hora"], ensayo["fin_utc"])
    guardar(MEDICIONES / f"ensayo-{ensayo['numero']:02}.json", ensayo)
    generar_kpi()


def generar_kpi():
    carpeta = MEDICIONES
    carpeta.mkdir(parents=True, exist_ok=True)
    filas = [leer_json(p) for p in sorted(carpeta.glob("ensayo-*.json"))]
    campos = ["numero", "modalidad", "lectura_id", "incidente_id", "ticket_id", "deteccion_utc", "fin_utc", "duracion_s"]
    tmp = carpeta / "mediciones.tmp"
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        for e in filas:
            writer.writerow(dict(numero=e["numero"], modalidad=e["modalidad"], lectura_id=e["lectura"]["lectura_id"],
                                 incidente_id=lab.incidente(e["lectura"]), ticket_id=e["registro"]["ticket_id"],
                                 deteccion_utc=e["lectura"]["fecha_hora"], fin_utc=e["fin_utc"], duracion_s=e["duracion_s"]))
    tmp.replace(carpeta / "mediciones.csv")
    grupos = {m: [e["duracion_s"] for e in filas if e["modalidad"] == m] for m in ("manual", "asistida")}
    totales = {m: len(v) for m, v in grupos.items()}
    completo = totales == {"manual": 3, "asistida": 3}
    resumen = dict(estado="COMPLETO" if completo else "PENDIENTE", ensayos_validos=totales,
                   promedio_s=None, diferencia_s=None, reduccion_pct=None)
    if completo:
        medias = {m: sum(v) / len(v) for m, v in grupos.items()}
        diferencia = medias["manual"] - medias["asistida"]
        resumen.update(promedio_s={m: round(v, 3) for m, v in medias.items()},
                       diferencia_s=round(diferencia, 3),
                       reduccion_pct=round(100 * diferencia / medias["manual"], 2) if medias["manual"] else None)
    guardar(carpeta / "resultado.json", resumen)


def exportar_kpi(destino):
    generar_kpi()
    for origen in MEDICIONES.glob("**/*"):
        if origen.is_file():
            ruta = destino / origen.relative_to(MEDICIONES)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origen, ruta)


def validar_ticket(caso, lectura, ficha):
    snap = caso["instantanea"]
    verificar(caso["estado"] == "REGISTRADA" and caso["ticket_id"] and
              (caso["lectura_id"], snap["incidente_id"], snap["equipo_id"], caso["ficha_id"]) ==
              (lectura["lectura_id"], lab.incidente(lectura), lectura["equipo_id"], ficha["ejecucion_id"]) and
              snap["ubicacion"] == ficha["ubicacion"] and snap["cola_atención"] == ficha["cola_atencion"] and
              snap["temperatura_c"] == lectura["temperatura_c"], "Se perdió la trazabilidad del ticket.")
    eventos = [e["tipo"] for e in caso["eventos"]]
    verificar(eventos.count("TICKET_REGISTRADO") == 1 and eventos.index("APROBADA") < eventos.index("TICKET_REGISTRADO"),
              "El registro del ticket es duplicado o carece de aprobación previa.")


def matriz(ticket_id, carpeta):
    caso = at.por_ticket(ticket_id)
    verificar(caso is not None, "El ticket de la prueba con aprobación humana no está en esta instalación.")
    alerta = lab.lectura_por_id(caso["lectura_id"])
    verificar(alerta is not None,
              "La lectura del ticket no está en el historial activo. Usa un ticket de esta modalidad de arranque.")
    verificar(alerta["equipo_id"] == "RACK-01" and alerta["temperatura_c"] == 31.2,
              "La prueba requiere un ticket aprobado de RACK-01 asociado a una lectura de 31,2 °C.")
    normal = publicar("RACK-01", 27)
    verificar(not normal["alerta"] and lab.incidente(normal) is None and not at.solicitudes(normal["lectura_id"]),
              "La lectura normal generó una solicitud.")
    guardar(carpeta / "P01.json", dict(lectura=normal, incidente_id=None, solicitudes=[]))
    ficha = lab.ficha_bot(alerta)
    validar_ticket(caso, alerta, ficha)
    expediente = leer_json(lab.EVIDENCIAS / caso["expediente_id"] / "comparacion.json")
    promocion = agente.despachar(caso["id"], at.REGISTRAR)
    verificar(promocion["ticket_id"] == caso["ticket_id"] and
              at.comprobante(caso["id"])["eventos"] == caso["eventos"], "El reintento cambió el expediente aprobado.")
    origen = "Reverificación del ticket elegido y de su aprobación humana persistida"
    guardar(carpeta / "P02.json", dict(origen=origen,
            lectura=alerta, ficha=ficha, borrador=expediente["variantes"][caso["variante"]]["extraccion"]["json_validado"],
            comprobante=caso, reintento=promocion))
    ficha_evidencia(ficha, carpeta / "P02-ficha.csv")
    rechazada = publicar("RACK-99", 32)
    ficha = lab.consultar_bot(rechazada)
    verificar(ficha["estado"] == "REVISION" and not ficha["equipo_extraido"], "Se sustituyó el activo faltante.")
    sid = at.solicitar(rechazada)
    agente.despachar(sid, at.CONSULTAR)
    caso = at.comprobante(sid)
    verificar(caso["estado"] == "REVISION" and caso["cola_revision"] == "Revisión de datos" and
              caso["ticket_id"] is None and caso["instantanea"] is None, "No se derivó la excepción correctamente.")
    guardar(carpeta / "P03.json", dict(lectura=rechazada, ficha=ficha, comprobante=caso))
    ficha_evidencia(ficha, carpeta / "P03-consulta.csv")
    filas = [
        ("P01", normal["lectura_id"], "RACK-01 · 27 °C", "Guardar lectura sin abrir incidente", "Historial confirmado. Cero solicitudes", "CONFORME", "P01.json"),
        ("P02", alerta["lectura_id"], "RACK-01 · 31,2 °C", "Ficha, JSON y ticket tras aprobación",
         f"{ticket_id} · LAB-02 · Soporte de infraestructura", "CONFORME", "P02.json"),
        ("P03", rechazada["lectura_id"], "RACK-99 · 32 °C", "Derivar a revisión sin sustituir ficha",
         "Revisión de datos. Sin ficha ni ticket", "CONFORME", "P03.json"),
    ]
    with (carpeta / "resultados.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(("caso","lectura_id","entrada","resultado_esperado","resultado_obtenido","estado","evidencia"))
        w.writerows(filas)
    for f in filas:
        print(f[0], f[-2], f[1], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    accion = parser.add_mutually_exclusive_group(required=True)
    accion.add_argument("--ticket", help="Ticket de RACK-01 a 31,2 °C registrado tras aprobación")
    accion.add_argument("--exportar-kpi", action="store_true", help="Exporta las mediciones de la estación")
    parser.add_argument("--salida", type=Path, default=EVIDENCIA_LOCAL, help="Directorio de las evidencias generadas")
    args = parser.parse_args()
    try:
        if args.exportar_kpi:
            exportar_kpi(args.salida / "kpi")
        else:
            matriz(args.ticket, args.salida / "matriz")
    except (RuntimeError, OSError, lab.ErrorLaboratorio, at.ErrorAtencion) as exc:
        parser.exit(1, f"{exc}\n")
