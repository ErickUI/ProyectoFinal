"""Solicitudes, decisiones humanas y registro transaccional del ticket local."""
import getpass
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager, closing
from datetime import datetime, timezone

import analisis as ia
import fuentes as lab

BASE = lab.RAIZ / ".laboratorio" / "atencion.sqlite3"
CONSULTAR = "consultar_ficha"
REGISTRAR = "registrar_ticket"
DESCRIPCIONES = {CONSULTAR:"Consultar la lectura, la ficha de catálogo extraída por UiPath y el borrador correspondiente.",
                 REGISTRAR:"Registrar el ticket de la lectura con la decisión humana previamente aprobada."}
ESQUEMA = """
CREATE TABLE IF NOT EXISTS solicitudes (
 id TEXT PRIMARY KEY, lectura_id TEXT NOT NULL, expediente_id TEXT NOT NULL, variante TEXT NOT NULL,
 ficha_id TEXT NOT NULL, estado TEXT NOT NULL, instantanea TEXT, huella TEXT, motivo TEXT,
 operador TEXT, decision_utc TEXT, creada_utc TEXT NOT NULL,
 UNIQUE(lectura_id,expediente_id,variante,ficha_id));
CREATE UNIQUE INDEX IF NOT EXISTS una_aprobacion ON solicitudes(lectura_id)
 WHERE estado IN ('APROBADA','REGISTRADA');
CREATE TABLE IF NOT EXISTS ordenes (
 id TEXT PRIMARY KEY, solicitud_id TEXT NOT NULL REFERENCES solicitudes(id), herramienta TEXT NOT NULL,
 llamada TEXT, resultado TEXT, UNIQUE(solicitud_id,herramienta));
CREATE TABLE IF NOT EXISTS tickets (
 ticket_id TEXT PRIMARY KEY, lectura_id TEXT NOT NULL UNIQUE, incidente_id TEXT NOT NULL UNIQUE,
 solicitud_id TEXT NOT NULL UNIQUE REFERENCES solicitudes(id), registrado_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS eventos (
 id INTEGER PRIMARY KEY, solicitud_id TEXT NOT NULL REFERENCES solicitudes(id),
 fecha_utc TEXT NOT NULL, tipo TEXT NOT NULL, detalle TEXT NOT NULL);
"""


class ErrorAtencion(Exception):
    pass


class ParaRevision(ErrorAtencion):
    pass


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def codificar(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@contextmanager
def conexion(escritura=False):
    BASE.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(BASE,timeout=10,isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(ESQUEMA)
        with db:
            if escritura:
                db.execute("BEGIN IMMEDIATE")
            yield db


def evento(db, sid, tipo, detalle):
    db.execute("INSERT INTO eventos(solicitud_id,fecha_utc,tipo,detalle) VALUES (?,?,?,?)",
               (sid,ahora(),tipo,codificar(detalle)))


def solicitar(lectura, expediente_id="", variante=""):
    if not lectura["alerta"] or lectura["temperatura_c"] <= 30:
        raise ErrorAtencion("La lectura se encuentra dentro del umbral.")
    if expediente_id and (not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{8}", expediente_id) or variante not in ia.VARIANTES):
        raise ErrorAtencion("La versión del expediente es inválida.")
    if not expediente_id and variante:
        raise ErrorAtencion("La variante requiere un expediente.")
    ficha_id = (lab.ficha_bot(lectura) or {}).get("ejecucion_id","")
    clave = (lectura["lectura_id"], expediente_id, variante, ficha_id)
    with conexion(True) as db:
        previa = db.execute("SELECT id FROM solicitudes WHERE lectura_id=? AND estado IN ('APROBADA','REGISTRADA')",clave[:1]).fetchone()
        if previa:
            return previa[0]
        previa = db.execute("SELECT id FROM solicitudes WHERE lectura_id=? AND expediente_id=? AND variante=? AND ficha_id=?",clave).fetchone()
        if previa:
            return previa[0]
        sid = uuid.uuid4().hex
        db.execute("INSERT INTO solicitudes(id,lectura_id,expediente_id,variante,ficha_id,estado,creada_utc) VALUES(?,?,?,?,?,'EN_CONSULTA',?)",
                   (sid,*clave,ahora()))
        db.execute("INSERT INTO ordenes(id,solicitud_id,herramienta) VALUES(?,?,?)",(uuid.uuid4().hex,sid,CONSULTAR))
        evento(db,sid,"SOLICITUD_ABIERTA",{"lectura_id":clave[0],"expediente_id":expediente_id,"variante":variante})
        return sid


def _capturar(s):
    lectura = lab.lectura_por_id(s["lectura_id"])
    if not lectura or not lectura["alerta"] or lectura["temperatura_c"] <= 30:
        raise ParaRevision("La medición no corresponde a una alerta vigente en el historial.")
    f = lab.ficha_bot(lectura)
    if not lab.ficha_valida(f,lectura):
        raise ParaRevision((f or {}).get("motivo") or "No hay una ficha de UiPath válida para esta lectura.")
    if f["ejecucion_id"] != s["ficha_id"]:
        raise ParaRevision("La consulta de catálogo cambió. Se requiere revisar la ficha actual.")
    if not s["expediente_id"]:
        raise ParaRevision("La lectura requiere un expediente con borrador validado.")
    carpeta = lab.EVIDENCIAS/s["expediente_id"]
    try:
        exp = json.loads((carpeta/"comparacion.json").read_text(encoding="utf-8"))
        entrada = exp["entrada"]
        contexto = ia.contexto(lectura,f,entrada["nota"])
        if (exp["ejecucion_id"] != s["expediente_id"] or entrada != contexto
                or exp["entrada_sha256"] != ia.hash_bytes(ia.json_texto(entrada).encode())
                or exp["audio"]["transcripcion_api"] != entrada["nota"]
                or ia.advertencias_nota(entrada["nota"],lectura)):
            raise ParaRevision("El expediente, la lectura y la ficha no coinciden.")
        audio = exp["audio"]
        if (not re.fullmatch(r"nota\.(?:wav|mp3|m4a)",audio["archivo"]) or
                ia.hash_bytes((carpeta/audio["archivo"]).read_bytes()) != audio["sha256"]):
            raise ParaRevision("El audio del expediente no coincide con su huella.")
        etapas = exp["variantes"][s["variante"]]
        ext, cla = etapas["extraccion"], etapas["clasificacion"]
        borrador = ia.validar_borrador(ext["texto"],entrada)
        accion = ia.validar_accion(cla["texto"])
        if borrador != ext["json_validado"] or accion != cla["json_validado"]:
            raise ParaRevision("El borrador guardado difiere de la salida validada.")
    except (KeyError,TypeError,ValueError,OSError,lab.ErrorLaboratorio) as exc:
        raise ParaRevision("Faltan datos válidos para respaldar el ticket.") from exc
    return dict(lectura_id=lectura["lectura_id"], incidente_id=lab.incidente(lectura),
                deteccion_utc=lectura["fecha_hora"], ubicacion=f["ubicacion"], ficha_id=f["ejecucion_id"],
                expediente_id=s["expediente_id"], variante=s["variante"], audio_sha256=audio["sha256"],
                nota=entrada["nota"], **borrador, **accion)


def _orden(db, oid):
    row = db.execute("""SELECT o.id AS orden_id,o.herramienta,o.llamada,o.resultado,s.*
                        FROM ordenes o JOIN solicitudes s ON s.id=o.solicitud_id WHERE o.id=?""",(oid,)).fetchone()
    if row is None:
        raise ErrorAtencion("Orden de agente inexistente.")
    return row


def datos_orden(oid):
    with conexion() as db:
        return dict(_orden(db,oid))


def orden_para(sid, herramienta):
    with conexion() as db:
        r = db.execute("SELECT id FROM ordenes WHERE solicitud_id=? AND herramienta=?",(sid,herramienta)).fetchone()
        if r is None:
            raise ErrorAtencion("La operación todavía no está habilitada.")
        return r[0]


def guardar_llamada(oid,llamada):
    with conexion(True) as db:
        o = _orden(db,oid)
        if o["llamada"]:
            return json.loads(o["llamada"])
        if llamada["herramienta"] != o["herramienta"] or llamada["argumentos"] != {"lectura_id":o["lectura_id"]}:
            raise ErrorAtencion("Los argumentos del modelo no corresponden a la orden.")
        db.execute("UPDATE ordenes SET llamada=? WHERE id=?",(codificar(llamada),oid))
        evento(db,o["id"],"IA_SOLICITO_HERRAMIENTA",llamada)
        return llamada


def fallo(oid,motivo):
    with conexion(True) as db:
        o = _orden(db,oid)
        if not o["resultado"]:
            evento(db,o["id"],"ERROR_REINTENTABLE",{"herramienta":o["herramienta"],"motivo":motivo})


def ejecutar_herramienta(oid,nombre):
    o = datos_orden(oid)
    if o["herramienta"] != nombre or not o["llamada"]:
        raise ErrorAtencion("La IA no ha solicitado esta herramienta para el caso.")
    if o["resultado"]:
        return json.loads(o["resultado"])
    motivo = None
    try:
        captura = _capturar(o)
        huella = ia.hash_bytes(codificar(captura).encode())
    except ParaRevision as exc:
        motivo = str(exc)
    with conexion(True) as db:
        o = _orden(db,oid)
        if o["resultado"]:
            return json.loads(o["resultado"])
        esperado = "EN_CONSULTA" if nombre == CONSULTAR else "APROBADA"
        if o["estado"] != esperado:
            raise ErrorAtencion("La fase de la solicitud no autoriza esta herramienta.")
        if nombre == REGISTRAR and not motivo and huella != o["huella"]:
            motivo = "Las fuentes cambiaron después de la aprobación."
        if motivo:
            db.execute("UPDATE solicitudes SET estado='REVISION',motivo=? WHERE id=?",(motivo,o["id"]))
            salida = {"estado":"REVISION","motivo":motivo}
            evento(db,o["id"],"DERIVADO_A_REVISION",salida)
        elif nombre == CONSULTAR:
            db.execute("UPDATE solicitudes SET estado='PENDIENTE',instantanea=?,huella=? WHERE id=?",(codificar(captura),huella,o["id"]))
            salida = {"estado":"PENDIENTE","huella":huella,"ficha_id":captura["ficha_id"]}
            evento(db,o["id"],"FICHA_CONSULTADA",salida)
        else:
            ticket = "TK-"+uuid.uuid4().hex[:12].upper()
            fecha = ahora()
            db.execute("INSERT INTO tickets VALUES(?,?,?,?,?)",(ticket,o["lectura_id"],captura["incidente_id"],o["id"],fecha))
            db.execute("UPDATE solicitudes SET estado='REGISTRADA' WHERE id=?",(o["id"],))
            salida = {"estado":"REGISTRADA","ticket_id":ticket,"cola_atencion":captura["cola_atención"],"registrado_utc":fecha}
            evento(db,o["id"],"TICKET_REGISTRADO",salida)
        db.execute("UPDATE ordenes SET resultado=? WHERE id=?",(codificar(salida),oid))
        return salida


def decidir(sid,huella,aprobar,motivo="",*,operador=None):
    if type(aprobar) is not bool:
        raise ErrorAtencion("La decisión debe ser aprobación o devolución.")
    actor = (operador or getpass.getuser()).strip()
    if not actor or (not aprobar and not motivo.strip()):
        raise ErrorAtencion("Para devolver el expediente, indica el motivo.")
    cambio = None
    if aprobar:
        with conexion() as db:
            original = db.execute("SELECT * FROM solicitudes WHERE id=?",(sid,)).fetchone()
        if original and original["estado"]=="PENDIENTE" and original["huella"]==huella:
            try:
                if ia.hash_bytes(codificar(_capturar(original)).encode()) != huella:
                    cambio = "Los datos del expediente cambiaron antes de la aprobación."
            except ParaRevision as exc:
                cambio = str(exc)
    with conexion(True) as db:
        s = db.execute("SELECT * FROM solicitudes WHERE id=?",(sid,)).fetchone()
        if not s or s["huella"] != huella or not huella:
            raise ErrorAtencion("El borrador mostrado no coincide con la solicitud.")
        if aprobar and s["estado"] in ("APROBADA","REGISTRADA"):
            return s["estado"]
        if s["estado"] != "PENDIENTE":
            raise ErrorAtencion("Esta solicitud ya no está pendiente de decisión.")
        if cambio:
            db.execute("UPDATE solicitudes SET estado='REVISION',motivo=? WHERE id=?",(cambio,sid))
            evento(db,sid,"DERIVADO_A_REVISION",{"motivo":cambio})
            return "REVISION"
        estado = "APROBADA" if aprobar else "RECHAZADA"
        try:
            db.execute("UPDATE solicitudes SET estado=?,operador=?,decision_utc=?,motivo=? WHERE id=?",
                       (estado,actor,ahora(),motivo.strip(),sid))
        except sqlite3.IntegrityError as exc:
            raise ErrorAtencion("Esta lectura ya tiene una aprobación para otra versión.") from exc
        evento(db,sid,estado,{"operador":actor,"huella":huella,"motivo":motivo.strip()})
        if aprobar:
            otras = db.execute("""SELECT id FROM solicitudes WHERE lectura_id=? AND id<>?
                                  AND estado IN ('PENDIENTE','EN_CONSULTA')""",(s["lectura_id"],sid)).fetchall()
            for otra in otras:
                db.execute("UPDATE solicitudes SET estado='SUSTITUIDA',motivo=? WHERE id=?",
                           ("Se aprobó otra versión de la misma lectura.",otra[0]))
                evento(db,otra[0],"VERSION_SUSTITUIDA",{"solicitud_aprobada":sid})
            db.execute("INSERT INTO ordenes(id,solicitud_id,herramienta) VALUES(?,?,?)",(uuid.uuid4().hex,sid,REGISTRAR))
        return estado


def solicitudes(lectura_id=None):
    sql = """SELECT s.*,t.ticket_id,t.registrado_utc FROM solicitudes s
             LEFT JOIN tickets t ON t.solicitud_id=s.id"""
    with conexion() as db:
        if lectura_id is None:
            rows = db.execute(sql+" ORDER BY s.creada_utc DESC LIMIT 100")
        else:
            rows = db.execute(sql+" WHERE s.lectura_id=? ORDER BY s.creada_utc DESC",(lectura_id,))
        return [dict(r) for r in rows]


def comprobante(sid):
    with conexion() as db:
        with_row = db.execute("""SELECT s.*, t.ticket_id,t.registrado_utc FROM solicitudes s
             LEFT JOIN tickets t ON t.solicitud_id=s.id WHERE s.id=?""",(sid,)).fetchone()
        if not with_row:
            raise ErrorAtencion("Solicitud inexistente.")
        s = dict(with_row)
        s["instantanea"] = json.loads(s["instantanea"]) if s["instantanea"] else None
        s["cola_revision"] = "Revisión de datos" if s["estado"]=="REVISION" else None
        s["eventos"] = [dict(fecha_utc=e[0],tipo=e[1],detalle=json.loads(e[2])) for e in db.execute(
            "SELECT fecha_utc,tipo,detalle FROM eventos WHERE solicitud_id=? ORDER BY id",(sid,))]
        return s


def por_ticket(ticket_id):
    with conexion() as db:
        fila = db.execute("SELECT solicitud_id FROM tickets WHERE ticket_id=?",(ticket_id,)).fetchone()
    return comprobante(fila[0]) if fila else None
