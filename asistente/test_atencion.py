import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import agente
import analisis as ia
import atencion as at
import fuentes as lab
from test_asistente import ACCION, BORRADOR, FICHA, LECTURA, NOTA


class AtencionTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for campo,valor in [("atencion.BASE",tmp/"mesa.sqlite"),("analisis.EVIDENCIAS",tmp/"exp"),
                            ("fuentes.EVIDENCIAS",tmp/"exp")]:
            self.enterContext(patch(campo,valor))
        self.lecturas = {}
        self.fichas = {}
        self.enterContext(patch("fuentes.lectura_por_id",side_effect=self.lecturas.get))
        self.enterContext(patch("fuentes.ficha_bot",side_effect=lambda r:self.fichas.get(r["lectura_id"])))
        self.enterContext(patch("servicios.Servicios.pedir_herramienta",side_effect=lambda n,d,l,**opciones:{
            "herramienta":n,"argumentos":{"lectura_id":l},"llamada_id":"local-test","modelo":"prueba","proveedor":"local"}))
        self.r,self.exp = self.preparar("RACK-01-1795892532157")

    def preparar(self,lid):
        r = {**LECTURA,"lectura_id":lid}
        f = {**FICHA,"lectura_id":lid,"incidente_id":lab.incidente(r)}
        self.lecturas[lid],self.fichas[lid] = r,f
        datos = ia.contexto(r,f,NOTA)
        def etapa(d):
            return {"json_validado":d,"texto":ia.json_texto(d)}
        variantes = {v:{"extraccion":etapa(BORRADOR),"clasificacion":etapa(ACCION)} for v in ia.VARIANTES}
        cliente = SimpleNamespace(proveedor="local",modelo="prueba",proveedor_audio="local",modelo_audio="prueba")
        exp = ia.guardar(cliente,datos,variantes,"nota.wav",b"audio de prueba",NOTA)
        return r,exp

    def consultar(self,r=None,exp=None,variante="zero-shot"):
        r,exp = r or self.r,exp or self.exp
        sid = at.solicitar(r,exp["ejecucion_id"],variante)
        oid = at.orden_para(sid,at.CONSULTAR)
        agente.procesar("seleccionar",oid)
        agente.procesar(at.CONSULTAR,oid)
        return sid

    def aprobar(self,sid):
        return at.decidir(sid,at.comprobante(sid)["huella"],True,operador="Prueba automatizada")

    def registrar(self,sid):
        oid = at.orden_para(sid,at.REGISTRAR)
        agente.procesar("seleccionar",oid)
        return agente.procesar(at.REGISTRAR,oid)

    def test_umbral_aprobacion_y_devolucion(self):
        for t in [27,30]:
            with self.assertRaises(at.ErrorAtencion):
                at.solicitar(dict(self.r,temperatura_c=t,alerta=t==30))
        sid = self.consultar()
        self.assertEqual(at.comprobante(sid)["estado"],"PENDIENTE")
        with self.assertRaises(at.ErrorAtencion):
            at.orden_para(sid,at.REGISTRAR)
        with self.assertRaises(at.ErrorAtencion):
            agente.procesar(at.REGISTRAR,at.orden_para(sid,at.CONSULTAR))
        with self.assertRaises(at.ErrorAtencion):
            at.decidir(sid,"huella-incorrecta",True)
        h = at.comprobante(sid)["huella"]
        with self.assertRaises(at.ErrorAtencion):
            at.decidir(sid,h,False," ")
        self.assertEqual(at.decidir(sid,h,False,"Falta contraste físico."),"RECHAZADA")
        with self.assertRaises(at.ErrorAtencion):
            self.aprobar(sid)
        self.assertIsNone(at.comprobante(sid)["ticket_id"])

    def test_fuentes_incompletas_o_cruzadas(self):
        for alteracion in ({"estado":"REVISION","motivo":"Ficha ausente."},{"ubicacion":""},
                           {"equipo_extraido":"RACK-99"},{"incidente_id":"INC-otro"}):
            with self.subTest(alteracion=alteracion):
                r,e = self.preparar(self.r["lectura_id"])
                self.fichas[r["lectura_id"]].update(alteracion)
                c = at.comprobante(self.consultar(r,e))
                self.assertEqual(c["estado"],"REVISION")
                self.assertIsNone(c["ticket_id"])

    def test_cambio_antes_y_despues_de_aprobar(self):
        for antes in (True,False):
            with self.subTest(antes=antes):
                r,e = self.preparar(self.r["lectura_id"])
                sid = self.consultar(r,e)
                if not antes:
                    self.aprobar(sid)
                self.fichas[r["lectura_id"]]["cola_atencion"]="Otra cola"
                if antes:
                    self.aprobar(sid)
                else:
                    self.registrar(sid)
                c=at.comprobante(sid)
                self.assertEqual(c["estado"],"REVISION")
                self.assertIsNone(c["ticket_id"])

    def test_integridad_del_expediente_y_audio(self):
        ruta = lab.EVIDENCIAS/self.exp["ejecucion_id"]
        p = ruta/"comparacion.json"
        exp = json.loads(p.read_text(encoding="utf-8"))
        exp["variantes"]["zero-shot"]["extraccion"]["json_validado"]["cola_atención"]="Alterna"
        p.write_text(ia.json_texto(exp),encoding="utf-8")
        self.assertEqual(at.comprobante(self.consultar())["estado"],"REVISION")
        (ruta/"nota.wav").write_bytes(b"audio modificado")
        self.assertEqual(at.comprobante(self.consultar(variante="few-shot"))["estado"],"REVISION")

    def test_reintentos_concurrentes_y_lecturas_consecutivas(self):
        sid=self.consultar()
        otra=self.consultar(variante="few-shot")
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(set(pool.map(lambda _:self.aprobar(sid),range(4))),{"APROBADA"})
        with self.assertRaises(at.ErrorAtencion):
            self.aprobar(otra)
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids={r["ticket_id"] for r in pool.map(lambda _:self.registrar(sid),range(4))}
        self.assertEqual(len(ids),1)
        c=at.comprobante(sid)
        eventos=[e["tipo"] for e in c["eventos"]]
        self.assertEqual(eventos.count("APROBADA"),1)
        self.assertEqual(eventos.count("TICKET_REGISTRADO"),1)
        self.assertLess(eventos.index("APROBADA"),eventos.index("TICKET_REGISTRADO"))
        r,e=self.preparar("RACK-01-1795892532158")
        s2=self.consultar(r,e)
        self.aprobar(s2)
        self.assertNotIn(self.registrar(s2)["ticket_id"],ids)

    def test_fallo_parcial_reintentable(self):
        sid=self.consultar()
        self.aprobar(sid)
        with at.conexion(True) as db:
            db.execute("""CREATE TRIGGER prueba_abort BEFORE INSERT ON eventos WHEN NEW.tipo='TICKET_REGISTRADO'
                          BEGIN SELECT RAISE(ABORT,'fallo controlado'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.registrar(sid)
        self.assertIsNone(at.comprobante(sid)["ticket_id"])
        self.assertEqual(at.comprobante(sid)["estado"],"APROBADA")
        with at.conexion(True) as db:
            db.execute("DROP TRIGGER prueba_abort")
        self.assertEqual(self.registrar(sid)["estado"],"REGISTRADA")

    def test_controles_de_aprobacion_y_devolucion_en_la_web(self):
        from streamlit.testing.v1 import AppTest

        def despachar(sid,nombre):
            oid = at.orden_para(sid,nombre)
            agente.procesar("seleccionar",oid)
            return agente.procesar(nombre,oid)

        self.enterContext(patch("agente.despachar",side_effect=despachar))
        self.enterContext(patch("getpass.getuser",return_value="Operador de prueba aislada"))
        for indice,aprobar in enumerate((True,False)):
            r,e = self.preparar(f"RACK-01-179589253216{indice}")
            sid = self.consultar(r,e)
            codigo = ("import consola_atencion as ui, atencion as at\n"
                      f"ui._panel(at.comprobante({sid!r}))")
            app = AppTest.from_string(codigo).run(timeout=15)
            if aprobar:
                next(b for b in app.button if b.label=="Aprobar y registrar ticket").click().run()
            else:
                app.text_area[0].set_value("Confirmar el parte con el operador.")
                next(b for b in app.button if b.label=="Confirmar devolución").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(any(b.label=="Aprobar y registrar ticket" for b in app.button))
            c = at.comprobante(sid)
            self.assertEqual(c["estado"],"REGISTRADA" if aprobar else "RECHAZADA")
            self.assertEqual(bool(c["ticket_id"]),aprobar)
