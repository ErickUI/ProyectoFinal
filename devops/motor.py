"""Acceso compartido a Docker para el laboratorio y las ejecuciones aisladas de CI."""
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


class Docker:
    def __init__(self, carpeta=ROOT):
        self.carpeta = Path(carpeta).resolve()
        if shutil.which("docker"):
            self.prefijo = ["docker"]
        elif os.name == "nt" and shutil.which("wsl.exe"):
            wsl = ["wsl.exe", "-d", "TIC-DevOps", "--cd", str(self.carpeta), "--"]
            resultado = subprocess.run([*wsl, "docker", "info"],capture_output=True)
            if resultado.returncode:
                inicio = ("command -v dockerd >/dev/null || exit 1\n"
                          "nohup dockerd </dev/null >/tmp/tic-dockerd.log 2>&1 &\n"
                          "for i in $(seq 1 30); do docker info >/dev/null 2>&1 && exit 0; sleep 1; done\nexit 1\n")
                if subprocess.run([*wsl,"sh","-s"],input=inicio.encode(),capture_output=True).returncode:
                    raise RuntimeError("Inicia Docker Desktop (contenedores Linux) o el motor de TIC-DevOps.")
            self.prefijo = [*wsl, "docker"]
        else:
            raise RuntimeError("Se requiere Docker Engine y el complemento Compose.")
        self.cmd("version", "--format", "{{.Server.Version}}", salida=True)

    def cmd(self, *args, salida=False):
        p = subprocess.run([*self.prefijo, *map(str, args)], cwd=self.carpeta,
                           capture_output=salida, encoding="utf-8", errors="replace")
        if p.returncode:
            raise RuntimeError(f"Docker devolvió {p.returncode} al ejecutar {args[0]}.")
        return p.stdout.strip() if salida else None


class Proyecto:
    def __init__(self, motor, nombre, config):
        self.motor = motor
        self.nombre = nombre
        self.config = Path(config)
        self.config.parent.mkdir(parents=True, exist_ok=True)

    def configurar(self, imagen, puerto_db, puerto_receptor, token=""):
        self.config.write_text(f"TIC_IMAGEN={imagen}\nTIC_DB_PORT={puerto_db}\n"
                               f"TIC_RECEPTOR_PORT={puerto_receptor}\nTIC_INFLUX_ESCRITURA={token}\n",
                               encoding="utf-8")

    def compose(self, *args, salida=False):
        archivo = self.config.relative_to(self.motor.carpeta).as_posix()
        return self.motor.cmd("compose", "--project-name", self.nombre, "--env-file", archivo,
                              "-f", "compose.yaml", *args, salida=salida)

    def manifiesto(self):
        return json.loads(self.compose("config", "--format", "json", salida=True))
