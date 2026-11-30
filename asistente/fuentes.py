"""Lecturas persistidas en InfluxDB y fichas trazables del robot de catálogo."""
import csv
import io
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0,str(RAIZ))
from rpa.ejecutar import consultar

SALIDA_BOT = RAIZ / "rpa" / "salida"
EVIDENCIAS = RAIZ / "asistente" / "evidencias"
FLUX = """
from(bucket: "temperatura")
  |> range(start: 0)
  |> filter(fn: (r) => r._measurement == "lecturas")
  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> group() |> sort(columns: ["_time"], desc: true) |> limit(n: 100)
"""


class ErrorLaboratorio(Exception):
    pass


def _consultar_lecturas(consulta):
    try:
        datos = RAIZ / ".laboratorio"
        ruta = (datos / "devops" if (datos / "historial-docker.activo").is_file() else datos) / "credenciales.json"
        token = json.loads(ruta.read_text(encoding="utf-8"))["read"]
        puerto = int(os.getenv("TIC_PUERTO_INFLUX", "18086"))
        req = Request(f"http://127.0.0.1:{puerto}/api/v2/query?org=laboratorio-tic",
                      data=consulta.encode(), headers={"Authorization": "Token " + token,
                      "Content-Type": "application/vnd.flux", "Accept": "application/csv"})
        with urlopen(req, timeout=5) as resp:
            filas = csv.DictReader(io.StringIO(resp.read().decode("utf-8-sig")))
            resultado = []
            for f in filas:
                t = float(f["temperatura_c"])
                if not math.isfinite(t) or f["alerta"] != str(t > 30).lower():
                    raise ErrorLaboratorio("La temperatura y el indicador de alerta discrepan en InfluxDB.")
                resultado.append(dict(lectura_id=f["lectura_id"], equipo_id=f["equipo_id"],
                                      temperatura_c=t, fecha_hora=f["_time"], alerta=t > 30))
            return resultado
    except (OSError, URLError, KeyError, ValueError) as exc:
        raise ErrorLaboratorio("El historial de temperatura está fuera de línea.") from exc


def lecturas():
    return _consultar_lecturas(FLUX)


def lectura_por_id(lectura_id):
    coincidencia = re.fullmatch(r"[A-Za-z0-9_-]{1,64}-(\d{1,13})", lectura_id)
    if not coincidencia:
        return None
    ms = int(coincidencia[1])
    rango = f"range(start: time(v: {ms*1000000}), stop: time(v: {(ms+1)*1000000}))"
    consulta = FLUX.replace("range(start: 0)", rango).replace("|> limit(n: 100)", "")
    return next((r for r in _consultar_lecturas(consulta) if r["lectura_id"] == lectura_id), None)


def hora_lima(iso):
    fecha = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return fecha.astimezone(timezone(timedelta(hours=-5))).strftime("%d/%m/%Y · %H:%M:%S")


def incidente(lectura):
    return "INC-" + lectura["lectura_id"] if lectura["alerta"] else None


def ficha_bot(lectura):
    for ruta in sorted(SALIDA_BOT.glob("*/consultas.csv"), reverse=True):
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            for f in csv.DictReader(archivo):
                if (f.get("lectura_id"), f.get("incidente_id"), f.get("equipo_solicitado")) == (
                    lectura["lectura_id"], incidente(lectura), lectura["equipo_id"]
                ):
                    return f
    return None


def ficha_valida(f, lectura):
    return bool(f and lectura["alerta"] and f["estado"] == "FICHA_VALIDA"
                and f["lectura_id"] == lectura["lectura_id"] and f["incidente_id"] == incidente(lectura)
                and f["equipo_extraido"] == f["equipo_solicitado"] == lectura["equipo_id"]
                and f["ubicacion"].strip() and f["cola_atencion"].strip())


def consultar_bot(lectura):
    if not lectura["alerta"]:
        raise ErrorLaboratorio("Solo se consulta la ficha para una lectura superior a 30 °C.")
    try:
        fila,_ = consultar(lectura["equipo_id"],lectura["lectura_id"],incidente(lectura))
    except (RuntimeError,ValueError,OSError) as exc:
        raise ErrorLaboratorio(str(exc)) from exc
    if fila["estado"] == "ERROR_TECNICO":
        raise ErrorLaboratorio(fila.get("motivo") or "La consulta del activo falló.")
    return fila
