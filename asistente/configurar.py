import getpass
import os
import re
import tempfile
from pathlib import Path


def main():
    clave = getpass.getpass("Clave privada de Groq (entrada oculta): ").strip()
    if not re.fullmatch(r"gsk_[A-Za-z0-9_-]+",clave):
        raise SystemExit("La entrada no tiene formato de clave Groq.")
    destino = Path(__file__).with_name(".env")
    base = destino if destino.exists() else destino.with_name(".env.example")
    lineas = [linea for linea in base.read_text(encoding="utf-8-sig").splitlines()
              if not re.match(r"^\s*(?:export\s+)?GROQ_API_KEY\s*=",linea)]
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",prefix=".env.",dir=destino.parent,delete=False) as archivo:
        archivo.write("\n".join(lineas+["GROQ_API_KEY="+clave])+"\n")
    os.replace(archivo.name,destino)
    print("Credencial guardada en la configuración local.")


if __name__ == "__main__":
    main()
