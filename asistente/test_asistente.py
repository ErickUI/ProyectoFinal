"""Pruebas del capítulo 5 con API HTTP de prueba, sin cuota ni evidencias reales."""
import json
import tempfile
import threading
import unittest
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import analisis as ia
import fuentes as lab
import servicios

LECTURA = dict(lectura_id="RACK-01-prueba", equipo_id="RACK-01", temperatura_c=31.2,
               fecha_hora="2026-11-28T18:00:00Z", alerta=True)
FICHA = dict(ejecucion_id="bot-prueba", lectura_id=LECTURA["lectura_id"], incidente_id=lab.incidente(LECTURA),
             equipo_solicitado="RACK-01", equipo_extraido="RACK-01", ubicacion="LAB-02",
             cola_atencion="Soporte de infraestructura", estado="FICHA_VALIDA")
NOTA = "El RACK-01 llegó a 31,2 grados. Solicito revisar la ventilación."
BORRADOR = dict(equipo_id="RACK-01", temperatura_c=31.2, resumen="RACK-01 registró 31,2 °C en LAB-02. El encargado solicita revisar la ventilación.",
                cola_atención="Soporte de infraestructura")
ACCION = dict(clasificacion="TEMPERATURA_ALTA", accion_sugerida="Revisar la ventilación y solicitar aprobación para derivar el aviso.")


class APIPrueba(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.endswith("/audio/transcriptions"):
            self.server.con_audio = b"RIFF" in body and b"language" in body
            data = {"text":NOTA}
        else:
            mensajes = json.loads(body)["messages"]
            self.server.llamadas.append(mensajes)
            system = mensajes[0]["content"]
            contenido = ia.json_texto(BORRADOR if system == ia.EXTRACCION else ACCION) if system != ia.CHAT else "La cola procede de la ficha de UiPath."
            data = {"id":"prueba","object":"chat.completion","created":1,"model":"modelo-local-de-prueba",
                    "choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":contenido}}]}
        datos = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self,*args):
        pass


class AsistenteTest(unittest.TestCase):
    def test_consultar_bot_devuelve_la_fila_de_la_ejecucion(self):
        for fila in (FICHA, dict(FICHA, estado="REVISION", equipo_extraido="")):
            with self.subTest(estado=fila["estado"]), patch.object(lab, "consultar", return_value=(fila, Path("."))) as robot:
                self.assertIs(lab.consultar_bot(LECTURA), fila)
                robot.assert_called_once_with(LECTURA["equipo_id"], LECTURA["lectura_id"], lab.incidente(LECTURA))

    def test_umbral_y_ficha_de_otra_lectura(self):
        self.assertIsNone(lab.incidente(dict(LECTURA,temperatura_c=30,alerta=False)))
        for ficha in [dict(FICHA,estado="REVISION"),dict(FICHA,equipo_extraido="RACK-99"),
                      dict(FICHA,lectura_id="otra"), dict(FICHA,incidente_id="otro"), None]:
            with self.subTest(ficha=ficha), self.assertRaises(lab.ErrorLaboratorio):
                ia.contexto(LECTURA,ficha,NOTA)

    def test_discrepancias_y_esquema(self):
        ctx = ia.contexto(LECTURA,FICHA,NOTA)
        for nota in ["RACK-99 alcanzó 31,2 grados.","Se registraron 34 °C."]:
            self.assertTrue(ia.advertencias_nota(nota,LECTURA))
        self.assertFalse(ia.advertencias_nota(NOTA,LECTURA))
        for obj in [dict(BORRADOR,temperatura_c="31.2"),dict(BORRADOR,temperatura_c=True),
                    dict(BORRADOR,cola_atención="otra"),dict(BORRADOR,resumen="RACK-02 en alerta."),
                    dict(BORRADOR,extra="inventado")]:
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                ia.validar_borrador(ia.json_texto(obj),ctx)
        with self.assertRaises(ValueError):
            ia.validar_accion(ia.json_texto(dict(ACCION,accion_sugerida="Enviar sin aprobación.")))

    def test_dictado_de_equipo_y_temperatura(self):
        for nota in ("El rack cero uno llegó a treinta y uno coma dos grados.",
                     "Rack 01 a 31.2 °C, por encima del umbral de treinta grados."):
            with self.subTest(nota=nota):
                self.assertEqual(ia.advertencias_nota(nota, LECTURA), [])
        for nota in ("Rack cero nueve a 31,2 grados.", "El RAC 09 del laboratorio llegó a 31,2 grados.",
                     "El rack uno llegó a treinta y cuatro grados.",
                     "RACK-01 a 31,8°.", "Rack uno a treinta y uno punto cero dos grados."):
            with self.subTest(nota=nota):
                self.assertTrue(ia.advertencias_nota(nota, LECTURA))

    def test_interfaz_con_api_local(self):
        with ExitStack() as pila:
            api = ThreadingHTTPServer(("127.0.0.1",0),APIPrueba)
            api.llamadas = []
            api.con_audio = False
            hilo = threading.Thread(target=api.serve_forever,daemon=True)
            hilo.start()
            pila.callback(api.server_close)
            pila.callback(api.shutdown)
            tmp = Path(pila.enter_context(tempfile.TemporaryDirectory()))
            cliente = servicios.Servicios()
            cliente.chat_key = cliente.audio_key = "solo-para-prueba-local"
            cliente.chat_url = cliente.audio_url = f"http://127.0.0.1:{api.server_port}/v1"
            cliente.proveedor = cliente.proveedor_audio = "127.0.0.1"
            cliente.modelo = cliente.modelo_audio = "modelo-local-de-prueba"
            for destino,valor in [("atencion.BASE",tmp/"atencion.sqlite3"),("servicios.Servicios",lambda **kw:cliente),("fuentes.lecturas",lambda:[LECTURA]),
                                  ("fuentes.ficha_bot",lambda r:FICHA),("fuentes.EVIDENCIAS",tmp),("analisis.EVIDENCIAS",tmp)]:
                pila.enter_context(patch(destino,valor))
            app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run(timeout=30)
            def boton(etiqueta):
                return next(b for b in app.button if b.label == etiqueta)
            self.assertTrue(boton("Preparar borrador").disabled)
            app.radio[0].set_value("Adjuntar").run()
            muestra = Path(__file__).with_name("nota_demostracion.wav").read_bytes()
            app.file_uploader[0].set_value(("nota.wav",muestra,"audio/wav")).run()
            boton("Transcribir").click().run()
            self.assertTrue(api.con_audio)
            boton("Vincular nota").click().run()
            boton("Preparar borrador").click().run()
            self.assertFalse(app.exception)
            exp = json.loads(next(tmp.glob("*/comparacion.json")).read_text(encoding="utf-8"))
            self.assertEqual(exp["audio"]["transcripcion_api"],NOTA)
            self.assertEqual(api.llamadas[0][-1],api.llamadas[2][-1])
            self.assertEqual([len(m) for m in api.llamadas],[2,2,6,2])
            for r in exp["variantes"].values():
                self.assertEqual(r["extraccion"]["json_validado"],BORRADOR)
                self.assertEqual(r["clasificacion"]["json_validado"],ACCION)
            next(w for w in app.selectbox if w.label == "Variante seleccionada").select("few-shot")
            app.text_area[0].set_value("El resumen conserva la solicitud del operador.")
            boton("Guardar evaluación").click().run()
            self.assertTrue(list(tmp.glob("*/revision-*.json")))
            app.chat_input[0].set_value("¿De dónde proviene la cola?").run()
            self.assertFalse(app.exception)
            self.assertEqual(api.llamadas[-1][0]["content"],ia.CHAT)
            nueva = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run(timeout=30)
            nueva.chat_input[0].set_value("¿Qué pidió el operador y qué propuso el borrador?").run()
            self.assertFalse(nueva.exception)
            caso = json.loads(api.llamadas[-1][1]["content"].removeprefix("<caso>\n").removesuffix("\n</caso>"))
            self.assertEqual(caso["expediente_id"],exp["ejecucion_id"])
            self.assertEqual(caso["nota"],NOTA)
            self.assertEqual(caso["borrador"]["accion_sugerida"],ACCION["accion_sugerida"])


if __name__ == "__main__":
    unittest.main()
