"""Construye el ZIP distribuible a partir del código, la configuración y los recursos."""
import json
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
SALIDA = ROOT/"entregas/Infraestructura-termica.zip"
ARCHIVOS = (
    "README.md", "Dockerfile", ".dockerignore", "compose.yaml", ".github/workflows/recepcion.yml",
    "Iniciar laboratorio con Docker.cmd", "devops/*.py", "devops/*.cjs", "devops/ejemplo.env",
    "LEEME.md","preparar_entorno.py","empaquetar.py","Preparar entorno.cmd","Configurar Groq.cmd",
    "Iniciar laboratorio.cmd","Abrir asistente de temperatura.cmd","Ejecutar bot de racks.cmd",
    "iot/laboratorio.py","iot/flujo_temperatura.json","iot/catalogo/catalogo.html","iot/catalogo/racks.json","iot/catalogo/racks.jpg",
    "iot/grafana/dashboards/*.json","iot/grafana/provisioning/datasources/*.yaml",
    "rpa/ejecutar.py","rpa/BotCatalogoRacks/*.json","rpa/BotCatalogoRacks/*.xaml","rpa/paquetes/*.nupkg",
    "rpa/BotCatalogoRacks/.objects/.type","rpa/BotCatalogoRacks/.objects/.metadata",
    "rpa/BotCatalogoRacks/.project/PackageBindingsMetadata.json",
    "asistente/*.py","asistente/ejecutar_agente.cmd","asistente/estilo.css","asistente/requirements.txt","asistente/.streamlit/config.toml",
    "asistente/nota_demostracion.wav","asistente/.env.example",".gitignore",
    "pruebas/*.py", "Medir tiempos de atención.cmd", "verificacion/pruebas/LEEME.md",
    "verificacion/pruebas/matriz/*.json", "verificacion/pruebas/matriz/*.csv",
    "verificacion/pruebas/matriz/*.png",
    "verificacion/pruebas/kpi/mediciones.csv", "verificacion/pruebas/kpi/resultado.json",
)


def empaquetar():
    archivos = set()
    for patron in ARCHIVOS:
        grupo = [p for p in ROOT.glob(patron) if p.is_file()]
        if not grupo:
            raise FileNotFoundError(patron)
        archivos.update(grupo)
    archivos.update((ROOT/"verificacion/rpa").glob("*.csv"))
    for patron in ("ensayo-*.json", "ficha-*.csv", "expediente-*.json", "resultado-consola.png", "descartes/*.json"):
        archivos.update((ROOT/"verificacion/pruebas/kpi").glob(patron))
    for nombre in ("exitosa.json","bloqueada.json","github.json","integracion.json"):
        muestra = ROOT/"verificacion/devops"/nombre
        if not muestra.is_file():
            raise FileNotFoundError(muestra)
        archivos.add(muestra)
    for nombre in ("ticket-aprobado.json","revision-sin-ficha.json","resultados.json","consulta-RACK-01.csv","consulta-RACK-99.csv",
                   "aprobacion-pendiente.png","ticket-registrado.png","revision-activo.png"):
        muestra = ROOT/"verificacion/atencion"/nombre
        if not muestra.is_file():
            raise FileNotFoundError(muestra)
        archivos.add(muestra)
    for nombre in ("Expediente-RACK-01.zip", "consulta-web.json"):
        muestra = ROOT/"verificacion/ia"/nombre
        if muestra.is_file():
            archivos.add(muestra)
    SALIDA.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=SALIDA.parent,suffix=".tmp",delete=False) as f:
        nombre = Path(f.name)
    try:
        with zipfile.ZipFile(nombre,"w",zipfile.ZIP_DEFLATED) as z:
            for ruta in sorted(archivos):
                z.write(ruta, "Infraestructura-termica/"+ruta.relative_to(ROOT).as_posix())
            flujo = json.loads((ROOT/"iot/flujo_temperatura.json").read_text(encoding="utf-8"))
            tab = [n for n in flujo if n["id"]=="tab_agente_atencion" or n.get("z")=="tab_agente_atencion"]
            if not any(n["type"]=="http in" for n in tab):
                raise ValueError("Falta el flujo del agente de atención.")
            z.writestr("Infraestructura-termica/iot/agente_atencion.json",json.dumps(tab,ensure_ascii=False,indent=2))
        with zipfile.ZipFile(nombre) as z:
            if z.testzip():
                raise RuntimeError("El ZIP no pasó la comprobación de integridad.")
        nombre.replace(SALIDA)
    finally:
        nombre.unlink(missing_ok=True)
    return SALIDA


if __name__ == "__main__":
    print(empaquetar())
