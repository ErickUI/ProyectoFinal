"""Prepara dependencias privadas del proyecto para Windows x64."""
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DEPS = ROOT / ".dependencias"
INFLUX = ("https://dl.influxdata.com/influxdb/releases/influxdb2-2.9.1-windows_amd64.zip",
          "d8b93916a5e21fe348dfdb8de7ea04fb7425b38939486e874cd8096463b91043")
GRAFANA = ("https://dl.grafana.com/grafana/release/13.2.3/grafana_13.2.3_36482603486_windows_amd64.tar.gz",
           "dafe883a7c15543c6d6710b868eb8b4053353441ce7ceacf150942b8de3960f0")


def nativo(nombre, paquete, patron, variable, comunes):
    destino = DEPS/nombre
    externos = [os.getenv(variable), shutil.which(Path(patron).name), *destino.glob(patron), *comunes]
    for ruta in externos:
        if ruta and Path(ruta).is_file():
            return Path(ruta).resolve()
    url, esperado = paquete
    print("Instalando",nombre,flush=True)
    with tempfile.TemporaryDirectory(dir=DEPS) as temp:
        archivo = Path(temp)/url.rsplit("/",1)[1]
        with urlopen(url, timeout=90) as resp, archivo.open("wb") as out:
            shutil.copyfileobj(resp,out)
        with archivo.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest() != esperado:
                raise RuntimeError("La suma SHA-256 difiere para "+nombre)
        arbol = Path(temp)/"extraido"
        arbol.mkdir()
        if archivo.suffix == ".zip":
            with zipfile.ZipFile(archivo) as z:
                z.extractall(arbol)
        else:
            with tarfile.open(archivo) as t:
                t.extractall(arbol,filter="data")
        exe = next(arbol.glob(patron),None)
        if not exe:
            raise RuntimeError("El archivo descargado no contiene el ejecutable de "+nombre)
        destino.mkdir(exist_ok=True)
        shutil.copytree(arbol,destino,dirs_exist_ok=True)
        return destino/exe.relative_to(arbol)


def main():
    if sys.platform != "win32" or sys.version_info < (3,12):
        raise SystemExit("Se necesita Windows x64 y Python 3.12 o superior.")
    if not shutil.which("node") or not shutil.which("npm.cmd"):
        raise SystemExit("Instala Node.js 24 LTS x64 (incluye npm) y vuelve a abrir este programa.")
    DEPS.mkdir(exist_ok=True)
    nativo("influx",INFLUX,"**/influxd.exe","TIC_INFLUXD",["C:/InfluxData/influxd.exe"])
    grafana = nativo("grafana",GRAFANA,"**/bin/grafana.exe","TIC_GRAFANA",Path("C:/Grafana").glob("*/bin/grafana.exe"))
    plugin = DEPS/"plugins"
    if not any((d/"influxdb/plugin.json").is_file() for d in (grafana.parents[1]/"data/plugins", plugin)):
        plugin.mkdir(exist_ok=True)
        subprocess.run([str(grafana),"cli","--homepath",str(grafana.parents[1]),"--pluginsDir",str(plugin),
                        "plugins","install","influxdb","13.1.7"],check=True)
    global_red = Path(os.environ["APPDATA"])/"npm/node_modules/node-red/red.js"
    local_red = DEPS/"node-red/node_modules/node-red/red.js"
    if not any(p and Path(p).is_file() for p in (os.getenv("TIC_NODE_RED_JS"),global_red,local_red)):
        subprocess.run([shutil.which("npm.cmd"),"install","--prefix",str(DEPS/"node-red"),"node-red@5.0.8",
                        "--no-audit","--no-fund"],check=True)
    entorno = ROOT/".venv"
    python = entorno/"Scripts/python.exe"
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(entorno)
    subprocess.run([str(python),"-m","pip","install","-r",str(ROOT/"asistente/requirements.txt")],check=True)
    from rpa.ejecutar import encontrar_robot
    encontrar_robot()
    print("Dependencias listas. Para el robot, activa la extensión de UiPath en Chrome.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
