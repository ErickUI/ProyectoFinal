"""Lanza el paquete publicado y devuelve exclusivamente la consulta de esta ejecución."""
import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
SALIDA = BASE / "salida"


def encontrar_robot():
    candidatos = [os.getenv("TIC_UIROBOT"), shutil.which("UiRobot.exe")]
    for entorno in ("ProgramFiles", "LocalAppData", "ProgramFiles(x86)"):
        if not os.getenv(entorno):
            continue
        raiz = Path(os.environ[entorno])
        candidatos.extend(sorted((raiz/"UiPathPlatform/Robot").glob("*/UiRobot.exe"), reverse=True))
        candidatos.extend([raiz/"UiPath/Studio/UiRobot.exe", raiz/"Programs/UiPath/Studio/UiRobot.exe"])
    for ruta in candidatos:
        if ruta and Path(ruta).is_file():
            return Path(ruta)
    raise RuntimeError("UiPath Robot no está disponible. Puedes indicar UiRobot.exe con TIC_UIROBOT.")


def consultar(equipo, lectura="", incidente=""):
    equipo = equipo.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{1,64}",equipo):
        raise ValueError("Identificador de equipo inválido.")
    if bool(lectura) != bool(incidente):
        raise ValueError("Una consulta vinculada requiere los identificadores de lectura e incidente.")
    version = json.loads((BASE/"BotCatalogoRacks/project.json").read_text(encoding="utf-8"))["projectVersion"]
    paquete = BASE/"paquetes"/f"BotCatalogoRacks.{version}.nupkg"
    robot = encontrar_robot()
    if not paquete.is_file():
        raise RuntimeError("Paquete publicado de UiPath ausente.")
    pendiente = SALIDA/(".consulta-"+uuid.uuid4().hex)
    pendiente.mkdir(parents=True)
    argumentos = dict(in_equipo_id=equipo, in_lectura_id=lectura,in_incidente_id=incidente,
                      in_carpeta_salida=pendiente.as_posix())
    try:
        proc = subprocess.run([str(robot),"execute","--file",str(paquete),"--input",json.dumps(argumentos)],
                              capture_output=True,timeout=150)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("La consulta de UiPath excedió el tiempo disponible.") from exc
    archivos = list(pendiente.glob("*/consultas.csv"))
    if len(archivos) != 1:
        raise RuntimeError(f"El robot no produjo una consulta completa. Registro: {pendiente}")
    origen = archivos[0].parent
    destino = SALIDA/origen.name
    origen.rename(destino)
    pendiente.rmdir()
    with (destino/"consultas.csv").open(encoding="utf-8-sig",newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    if proc.returncode or len(filas)!=1:
        raise RuntimeError(f"UiPath informó un error. Registro: {destino}")
    fila = filas[0]
    if (fila["equipo_solicitado"],fila["lectura_id"],fila["incidente_id"]) != (equipo,lectura,incidente):
        raise RuntimeError("Los identificadores devueltos por UiPath no corresponden a la solicitud.")
    return fila, destino


def main():
    args = argparse.ArgumentParser(description="Consultar un activo con UiPath")
    args.add_argument("equipo", nargs="?")
    args.add_argument("--lectura",default="")
    args.add_argument("--incidente",default="")
    opt = args.parse_args()
    try:
        equipo = opt.equipo or input("ID del rack: ")
        fila, destino = consultar(equipo,opt.lectura,opt.incidente)
        print("Estado:",fila["estado"])
        if fila["estado"] == "FICHA_VALIDA":
            print(fila["equipo_extraido"],fila["ubicacion"],fila["cola_atencion"],sep=" | ")
        else:
            print(fila["motivo"])
        print("Registro:",destino/"consultas.csv")
        return {"FICHA_VALIDA":0,"REVISION":2}.get(fila["estado"],1)
    except (EOFError, ValueError, RuntimeError, OSError) as exc:
        print(str(exc),file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
