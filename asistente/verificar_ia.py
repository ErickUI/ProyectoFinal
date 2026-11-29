"""Verificación con los servicios reales de la instalación y un audio del operador."""
import argparse
import sys
from pathlib import Path

import analisis as ia
import fuentes as lab
from servicios import ErrorServicio, PROYECTO, Servicios


def ejecutar(archivo, lectura_id):
    servicios = Servicios()
    if not servicios.audio_key or not servicios.chat_key:
        raise ErrorServicio("Configura las credenciales de audio y chat antes de ejecutar la verificación.")
    if archivo.stat().st_size > 25 * 1024 * 1024:
        raise ValueError("El audio supera los 25 MB.")
    filas = lab.lecturas()
    if lectura_id:
        filas = [r for r in filas if r["lectura_id"] == lectura_id]
    else:
        filas = [r for r in filas if r["equipo_id"] == "RACK-01" and r["temperatura_c"] == 31.2]
    for lectura in filas:
        ficha = lab.ficha_bot(lectura)
        if lab.ficha_valida(ficha, lectura):
            break
    else:
        raise lab.ErrorLaboratorio("No hay una alerta coincidente con ficha de UiPath vinculada.")

    audio = archivo.read_bytes()
    print("Lectura:", lectura["lectura_id"], flush=True)
    nota = servicios.transcribir(archivo.name, audio)
    print("Transcripción:", nota, flush=True)
    datos = ia.contexto(lectura, ficha, nota)
    resultados = ia.comparar(servicios, datos)
    exp = ia.guardar(servicios, datos, resultados, archivo.name, audio, nota)
    carpeta = lab.EVIDENCIAS / exp["ejecucion_id"]
    print("Expediente:", carpeta, flush=True)
    modelos = set()
    for variante, etapas in resultados.items():
        for nombre in ("extraccion", "clasificacion"):
            etapa = etapas.get(nombre, {})
            if "json_validado" not in etapa:
                raise lab.ErrorLaboratorio(f"{variante} / {nombre}: {etapa.get('error', 'etapa pendiente')}")
            modelos.add(etapa["modelo"])
        print(variante, "· extracción y clasificación validadas")
    if len(modelos) != 1:
        raise lab.ErrorLaboratorio("El proveedor cambió de modelo durante la comparación.")

    pregunta = "¿Qué temperatura se registró, qué solicitó el operador y de dónde proviene la cola de atención?"
    respuesta = servicios.completar([{"role":"system","content":ia.CHAT}, ia.mensaje_caso(datos),
                                    {"role":"user","content":pregunta}])
    registro = dict(lectura_id=lectura["lectura_id"], incidente_id=datos["incidente_id"],
                    pregunta=pregunta, respuesta=respuesta, entrada_sha256=exp["entrada_sha256"])
    ruta = carpeta / "consulta.json"
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(ia.json_texto(registro), encoding="utf-8")
    temporal.replace(ruta)
    print("Respuesta del chat:", respuesta["texto"])
    return carpeta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, help="WAV, MP3 o M4A correspondiente a la lectura")
    parser.add_argument("--lectura", help="ID de la lectura asociada al archivo")
    args = parser.parse_args()
    if args.audio and not args.lectura:
        parser.error("Indica --lectura al proporcionar tu propio audio.")
    try:
        ejecutar(args.audio or PROYECTO / "nota_demostracion.wav", args.lectura)
    except (ValueError, OSError, ErrorServicio, lab.ErrorLaboratorio) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
