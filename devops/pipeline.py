"""Construye el receptor, valida el manifiesto y prueba la imagen antes de promoverla."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from devops.motor import Docker, Proyecto
from iot.laboratorio import configure_database

FUENTES = ("Dockerfile", ".dockerignore", "compose.yaml", "iot/flujo_temperatura.json",
           "devops/receptor.cjs", "devops/settings.cjs")


def verificar(condicion, mensaje):
    if not condicion:
        raise RuntimeError(mensaje)


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(url, *, datos=None, cabeceras=None):
    req = Request(url, data=datos, headers=cabeceras or {})
    try:
        with urlopen(req, timeout=12) as r:
            return r.status, r.read()
    except HTTPError as e:
        return e.code, e.read()


def leer_puntos(db_url, token, equipo):
    flux = (f'from(bucket:"temperatura") |> range(start:-1h) |> filter(fn: (r) => '
            f'r._measurement == "lecturas" and r.equipo_id == "{equipo}") '
            '|> pivot(rowKey:["_time"],columnKey:["_field"],valueColumn:"_value")')
    estado, datos = http(db_url + "/api/v2/query?org=laboratorio-tic", datos=flux.encode(),
                         cabeceras={"Authorization": "Token " + token, "Content-Type": "application/vnd.flux",
                                    "Accept": "application/csv"})
    verificar(estado == 200, "No se pudo comprobar el historial.")
    return {r["lectura_id"]: r for r in csv.DictReader(io.StringIO(datos.decode("utf-8-sig")))}


def ensayar(url, db_url, token, equipo, valores):
    inicio = time.time_ns() // 1_000_000
    pruebas = []
    for i, (valor, alerta) in enumerate(valores):
        ts = inicio + i
        identificador = f"{equipo}-{ts}"
        cuerpo = json.dumps(dict(dispositivo=equipo, temperatura=valor, ts_ms=ts)).encode()
        status, datos = http(url + "/api/lecturas", datos=cuerpo, cabeceras={"Content-Type": "application/json"})
        verificar(status == 201, f"{valor} °C produjo HTTP {status}; se esperaba 201.")
        resultado = json.loads(datos)
        verificar(resultado["lectura_id"] == identificador and resultado["equipo_id"] == equipo,
                  "La respuesta perdió el identificador de la medición.")
        verificar(resultado["alerta"] is alerta,
                  f"{valor} °C: alerta esperada={alerta}, alerta obtenida={resultado['alerta']}.")
        pruebas.append(dict(lectura_id=identificador, temperatura_c=valor, alerta=alerta,
                            fecha_hora=resultado["fecha_hora"], http=status))
    historial = leer_puntos(db_url, token, equipo)
    for p in pruebas:
        punto = historial.get(p["lectura_id"], {})
        verificar(punto.get("alerta") == str(p["alerta"]).lower() and
                  float(punto["temperatura_c"]) == p["temperatura_c"] and
                  punto["estado"] == ("ALERTA" if p["alerta"] else "NORMAL"),
                  "El historial difiere de la respuesta HTTP.")
    return pruebas


def validar_iac(manifiesto):
    receptor = manifiesto["services"]["receptor"]
    db = manifiesto["services"]["influxdb"]
    verificar("build" in receptor and "healthcheck" in receptor and "healthcheck" in db, "Servicios incompletos.")
    verificar(receptor["depends_on"]["influxdb"]["condition"] == "service_healthy", "Falta la espera por InfluxDB.")
    verificar(any(v.get("type") == "volume" and v["target"] == "/var/lib/influxdb2" for v in db["volumes"]),
              "Falta persistencia para el historial.")
    verificar(re.fullmatch(r"influxdb:[\w.]+@sha256:[0-9a-f]{64}", db["image"]), "Imagen de InfluxDB sin fijar.")
    for servicio in (receptor, db):
        verificar(all(p.get("host_ip") == "127.0.0.1" for p in servicio["ports"]), "Puerto público inesperado.")
    return {"servicios": sorted(manifiesto["services"]), "historial": "volumen persistente", "puertos": "127.0.0.1",
            "validacion": "docker compose config --format json y comprobaciones del manifiesto"}


def seguridad(manifiesto, config_imagen, carpeta):
    r = manifiesto["services"]["receptor"]
    verificar(not r.get("privileged") and r.get("read_only") and r.get("user") == "1000:1000" and
              "ALL" in r.get("cap_drop", []) and "no-new-privileges:true" in r.get("security_opt", []),
              "El manifiesto concede privilegios excesivos al receptor.")
    verificar(config_imagen.get("User") in ("node-red", "1000", "1000:1000"), "La imagen se ejecutaría como root.")
    verificar(not any("GROQ_API_KEY=" in x or "TIC_INFLUX_ESCRITURA=" in x for x in config_imagen.get("Env", [])),
              "La imagen incorpora una credencial de aplicación.")
    verificar(not any(v.get("type") == "bind" for v in r.get("volumes", [])), "Montaje del host no autorizado.")
    verificar(re.search(r"^FROM [^\n]+@sha256:[0-9a-f]{64}$",(carpeta/"Dockerfile").read_text(),re.M),
              "Imagen base sin digest.")
    return {"usuario_imagen": config_imagen["User"], "raiz_solo_lectura": True, "capacidades": "ALL eliminadas",
            "elevacion": "deshabilitada", "credenciales_en_imagen": False}


def ejecutar(salida, regresion):
    identificador = uuid.uuid4().hex[:12]
    informe = dict(id=identificador, inicio_utc=datetime.now(timezone.utc).isoformat(),
                   escenario="regresion-umbral" if regresion else "normal", etapas=[], despliegue="omitido")
    etapa = "Preparación"
    def registrar(datos):
        informe["etapas"].append(dict(etapa=etapa, estado="aprobada", datos=datos))
        print("OK |", etapa, flush=True)

    try:
        with tempfile.TemporaryDirectory(prefix="tic-ci-") as tmp:
            carpeta = Path(tmp).resolve()
            for nombre in FUENTES:
                destino = carpeta/nombre
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT/nombre, destino)
            fuente = carpeta/"iot/flujo_temperatura.json"
            if regresion:
                nodos = json.loads(fuente.read_text(encoding="utf-8"))
                nodo = next(n for n in nodos if n["id"] == "fn_cls")
                verificar(nodo["func"].count("temperatura_c > 30") == 1, "No se pudo preparar la regresión temporal.")
                nodo["func"] = nodo["func"].replace("temperatura_c > 30", "temperatura_c >= 30")
                fuente.write_text(json.dumps(nodos,ensure_ascii=False), encoding="utf-8")
            informe["flujo_sha256"] = hashlib.sha256(fuente.read_bytes()).hexdigest()
            motor = Docker(carpeta)
            informe["docker"] = motor.cmd("version", "--format", "{{.Server.Version}}", salida=True)
            informe["compose"] = motor.cmd("compose","version","--short",salida=True)
            imagen = "infra-termica/receptor:ci-" + identificador
            proyecto = Proyecto(motor, "ticci" + identificador, carpeta/"ci.env")
            pdb = puerto_libre()
            pr = puerto_libre()
            while pr == pdb:
                pr = puerto_libre()
            db = f"http://127.0.0.1:{pdb}"
            url = f"http://127.0.0.1:{pr}"
            proyecto.configurar(imagen,pdb,pr)
            try:
                etapa = "Validación IaC"
                modelo = proyecto.manifiesto()
                registrar(validar_iac(modelo))
                etapa = "Construcción de la imagen"
                proyecto.compose("build", "receptor")
                metadatos = json.loads(motor.cmd("image", "inspect", imagen, salida=True))[0]
                registrar({"imagen_id": metadatos["Id"]})
                etapa = "Control de seguridad"
                registrar(seguridad(modelo,metadatos["Config"],carpeta))
                etapa = "Entorno de pruebas"
                proyecto.compose("up","-d","--wait","--wait-timeout","120","influxdb")
                claves = configure_database(db, carpeta/"claves.json")
                proyecto.configurar(imagen,pdb,pr,claves["write"])
                proyecto.compose("up","-d","--no-build","--wait","--wait-timeout","120","receptor")
                registrar({"http_salud": http(url+"/salud")[0]})
                etapa = "Pruebas HTTP e historial"
                pruebas = ensayar(url,db,claves["read"],"RACK-01",
                                  [(26.8,False),(27,False),(29.5,False),(30,False),(31.2,True)])
                invalida = json.dumps(dict(dispositivo="RACK-01",temperatura=90,ts_ms=time.time_ns()//1_000_000)).encode()
                codigo, _ = http(url+"/api/lecturas",datos=invalida,cabeceras={"Content-Type":"application/json"})
                verificar(codigo==400 and len(leer_puntos(db,claves["read"],"RACK-01"))==5, "La lectura inválida alteró el historial.")
                registrar({"lecturas_persistidas": pruebas, "lectura_invalida_http": codigo})
                etapa = "Despliegue simulado"
                anterior = proyecto.compose("ps","-q","receptor",salida=True)
                proyecto.compose("up","-d","--no-build","--no-deps","--force-recreate","--wait","--wait-timeout","120","receptor")
                nuevo = proyecto.compose("ps","-q","receptor",salida=True)
                desplegada = motor.cmd("inspect","--format","{{.Image}}",nuevo,salida=True)
                verificar(nuevo and anterior != nuevo and desplegada == metadatos["Id"], "Despliegue no verificable.")
                verificar(len(leer_puntos(db,claves["read"],"RACK-01"))==5, "Se perdió el historial tras el despliegue.")
                humo = ensayar(url,db,claves["read"],"RACK-QA",[(31.2,True)])
                registrar({"imagen_id":desplegada,"contenedor":nuevo,"prueba_de_humo":humo,"historial_conservado":5})
                informe["despliegue"] = "ejecutado"
            finally:
                proyecto.compose("down","--volumes","--remove-orphans")
                if motor.cmd("image","ls","-q",imagen,salida=True):
                    motor.cmd("image","rm",imagen)
        informe["resultado"] = "exitosa"
    except (RuntimeError,OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        informe["resultado"] = "bloqueada"
        informe["etapas"].append(dict(etapa=etapa,estado="fallida",detalle=str(exc)))
        print("BLOQUEADA |",etapa,"|",exc,file=sys.stderr)
    finally:
        informe["fin_utc"] = datetime.now(timezone.utc).isoformat()
        salida.parent.mkdir(parents=True,exist_ok=True)
        salida.write_text(json.dumps(informe,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return 0 if informe["resultado"]=="exitosa" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regresion-umbral",action="store_true",help="Introduce >= 30 solo en una copia de prueba.")
    parser.add_argument("--salida",type=Path,default=ROOT/".laboratorio/devops/ultima-ejecucion.json")
    args = parser.parse_args()
    sys.exit(ejecutar(args.salida, args.regresion_umbral))
