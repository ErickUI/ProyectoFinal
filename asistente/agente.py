"""Adaptadores del flujo visual de atención. La decisión humana solo existe en la consola."""
import json
import re
import sqlite3
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import atencion as at
from fuentes import ErrorLaboratorio
from servicios import ErrorServicio, Servicios


def despachar(sid, herramienta):
    oid = at.orden_para(sid,herramienta)
    req = Request("http://127.0.0.1:1881/api/agente/atender",data=json.dumps({"orden":oid}).encode(),
                  headers={"Content-Type":"application/json","Accept":"application/json"})
    try:
        with urlopen(req,timeout=110) as resp:
            resultado = json.load(resp)
    except HTTPError as exc:
        try:
            motivo = json.load(exc).get("error")
        except (ValueError,AttributeError):
            motivo = None
        raise at.ErrorAtencion(motivo or "El flujo de atención no está disponible en Node-RED.") from exc
    except (OSError,URLError,ValueError) as exc:
        raise at.ErrorAtencion("Node-RED no completó la solicitud. Puedes reintentar la misma operación.") from exc
    if "estado" not in resultado:
        raise at.ErrorAtencion("El agente no confirmó la operación.")
    return resultado


def procesar(fase,oid):
    if not re.fullmatch(r"[0-9a-f]{32}",oid):
        raise at.ErrorAtencion("Identificador de orden inválido.")
    if fase == "seleccionar":
        o = at.datos_orden(oid)
        if o["llamada"]:
            return json.loads(o["llamada"])
        nombre = o["herramienta"]
        contexto = None
        if nombre == at.REGISTRAR:
            if o["estado"] != "APROBADA":
                raise at.ErrorAtencion("El encargado no ha autorizado el registro.")
            captura = json.loads(o["instantanea"])
            contexto = {k:captura[k] for k in ("equipo_id","temperatura_c","ubicacion","cola_atención","ficha_id","expediente_id")}
            contexto.update(estado=o["estado"],huella=o["huella"])
        llamada = Servicios().pedir_herramienta(nombre,at.DESCRIPCIONES[nombre],o["lectura_id"],contexto=contexto)
        return at.guardar_llamada(oid,llamada)
    if fase not in at.DESCRIPCIONES:
        raise at.ErrorAtencion("Herramienta desconocida.")
    return at.ejecutar_herramienta(oid,fase)


if __name__ == "__main__":
    fase, oid = sys.argv[1:]
    try:
        salida = procesar(fase,oid)
    except (at.ErrorAtencion, ErrorLaboratorio, ErrorServicio, OSError, sqlite3.Error) as exc:
        salida = {"error":str(exc)}
        try:
            at.fallo(oid,str(exc))
        except (at.ErrorAtencion, sqlite3.Error):
            pass
    print(json.dumps(salida,ensure_ascii=True))
