import base64
import io
import json
import zipfile
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import analisis as ia
import agente
import atencion as at
import consola_atencion
import fuentes as lab
from servicios import ErrorServicio, PROYECTO, Servicios

st.set_page_config(page_title="Operaciones térmicas · Infraestructura", page_icon=":material/thermostat:", layout="wide")
st.html("<style>" + (PROYECTO / "estilo.css").read_text(encoding="utf-8") + "</style>")


def grados(t):
    return f"{t:g}".replace(".", ",") + " °C"


@st.cache_data(show_spinner=False)
def imagen_portada():
    return base64.b64encode((lab.RAIZ / 'iot/catalogo/racks.jpg').read_bytes()).decode('ascii')


def portada():
    st.html('''<div class="appnav"><span class="appbrand"><span aria-hidden="true" class="mark"><i></i><i></i><i></i></span>Infraestructura</span>
    <nav aria-label="Navegación principal"><a href="http://127.0.0.1:1881/catalogo" target="_self">Activos</a>
    <a href="/" aria-current="page" target="_self">Operaciones</a><a href="http://127.0.0.1:13000/d/temperatura-tic/temperatura-del-laboratorio" target="_self">Telemetría</a></nav></div>''')
    imagen = "url(data:image/jpeg;base64," + imagen_portada() + ")"
    st.html(f'''<header class="mast" style="background-image:linear-gradient(90deg,#10252cf5 2%,#12282dce 40%,#152a3410 82%),{imagen}">
            <h1>Operaciones térmicas</h1></header>''')


@st.cache_data(ttl=8, show_spinner=False)
def cargar_lecturas():
    return lab.lecturas()


def panel_indicadores(r, ficha):
    alerta = r["alerta"]
    estado = "Alerta térmica" if alerta else "Normal"
    valida = lab.ficha_valida(ficha,r)
    lugar = ficha["ubicacion"] if valida else "Ubicación pendiente"
    cola = ficha["cola_atencion"] if valida else ("Sin asignar" if alerta else "Sin incidencia")
    fecha = lab.hora_lima(r["fecha_hora"])
    tarjetas = [("◉","Temperatura",grados(r["temperatura_c"]),estado),
                ("▤","Activo",r["equipo_id"],lugar),("↗","Cola de atención",cola,fecha+" · Lima")]
    bloques = [f'<section class="meter {"hot" if alerta and i == 0 else ""}"><div class="meter-title"><span class="meter-icon" aria-hidden="true">{icono}</span>{titulo}</div><strong>{escape(valor)}</strong><small>{escape(pie)}</small></section>'
               for i,(icono,titulo,valor,pie) in enumerate(tarjetas)]
    st.html('<div class="meters">'+''.join(bloques)+'</div>')


def grafico(filas, seleccion):
    rec = [r for r in filas if r["equipo_id"] == seleccion["equipo_id"]][:20][::-1]
    # Eje de muestras para que varias mediciones del mismo segundo sean distinguibles.
    datos = pd.DataFrame([{"Muestra":i, "Temperatura":r["temperatura_c"], "Hora de Lima":lab.hora_lima(r["fecha_hora"]),
                           "ID":r["lectura_id"], "Estado":"Alerta" if r["alerta"] else "Normal"}
                          for i,r in enumerate(rec,1)])
    dominio = [min(30,datos["Temperatura"].min())-0.7, max(30,datos["Temperatura"].max())+0.7]
    escala = alt.Scale(domain=dominio, nice=False, zero=False)
    eje = alt.Chart(datos).encode(x=alt.X("Muestra:O", title="Muestra", axis=alt.Axis(labelAngle=0)),
                                  y=alt.Y("Temperatura:Q", title="°C", scale=escala, axis=alt.Axis(tickCount=5)))
    linea = eje.mark_line(color="#33796c",strokeWidth=2.5)
    pts = eje.mark_point(filled=True, size=78).encode(color=alt.Color("Estado:N",scale=alt.Scale(
        domain=["Normal","Alerta"],range=["#08776e","#ae5507"]),legend=None),
        tooltip=["ID:N","Hora de Lima:N","Temperatura:Q","Estado:N"])
    foco = eje.transform_filter(alt.datum.ID == seleccion["lectura_id"]).mark_point(size=240,stroke="#182f45",strokeWidth=2)
    regla = alt.Chart(pd.DataFrame({"limite":[30]})).mark_rule(color="#925c22",strokeDash=[5,4]).encode(
        y=alt.Y("limite:Q",scale=escala))
    graf = (regla+linea+pts+foco).properties(background="#fffefa").configure_view(stroke=None)
    st.altair_chart(graf,width="stretch",height=245,theme=None)
    st.caption("Umbral de alerta · > 30 °C")


def mostrar_resultados(exp):
    st.caption(f"Modelo solicitado · {exp['modelo_solicitado']}   |   Prompt · {exp['version_prompt']}   |   Temperatura del modelo · 0")
    modelos = {s["modelo"] for r in exp["variantes"].values() for s in r.values() if s.get("modelo")}
    if len(modelos) > 1:
        st.warning("El proveedor devolvió modelos diferentes. Repite con un modelo fijo para comparar las variantes.")
    viables = []
    for col, (nombre,r) in zip(st.columns(2),exp["variantes"].items()):
        with col, st.container(border=True):
            st.subheader(nombre.capitalize())
            for k,titulo in (("extraccion","Extracción"),("clasificacion","Clasificación")):
                paso = r.get(k)
                if not paso:
                    st.caption(f"{titulo} pendiente por el resultado anterior.")
                    continue
                if "error" in paso:
                    st.error(titulo + " · " + paso["error"])
                    if paso.get("texto"):
                        st.code(paso["texto"], language=None)
                    continue
                st.caption(f"{titulo} validada · {paso['segundos']:.2f} s · {paso['modelo']}")
                d = paso["json_validado"]
                if k == "extraccion":
                    st.json(d,expanded=True)
                else:
                    viables.append(nombre)
                    st.write(d["clasificacion"])
                    st.write(d["accion_sugerida"])
    with st.expander("Registro técnico"):
        st.json(exp, expanded=False)
    st.download_button("Exportar resultados (.json)",ia.json_texto(exp),exp["ejecucion_id"]+".json","application/json",
                       key="descarga-"+exp["ejecucion_id"])
    if viables:
        with st.form("evaluar-"+exp["ejecucion_id"]):
            st.markdown("#### Evaluación del encargado")
            eleccion = st.selectbox("Variante seleccionada",viables, index=None)
            motivo = st.text_area("Justificación",placeholder="Motivo de la selección")
            if st.form_submit_button("Guardar evaluación"):
                try:
                    ia.revisar(exp,eleccion,motivo)
                    st.success("Evaluación guardada junto a la comparación.")
                except ValueError as exc:
                    st.warning(str(exc))
    carpeta = lab.EVIDENCIAS / exp["ejecucion_id"]
    revisiones = sorted(carpeta.glob("revision-*.json"),key=lambda p:p.stat().st_mtime,reverse=True)
    if revisiones:
        revision = json.loads(revisiones[0].read_text(encoding="utf-8"))
        st.write(f"**Evaluación guardada · {revision['variante']}**")
        st.write(revision["motivo"])
    def paquete():
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w", compression=zipfile.ZIP_DEFLATED) as zip_salida:
            archivos = [carpeta/"comparacion.json",carpeta/exp["audio"]["archivo"],*revisiones]
            if (carpeta/"consulta.json").is_file():
                archivos.append(carpeta/"consulta.json")
            for ruta in archivos:
                zip_salida.write(ruta,ruta.name)
            for solicitud in at.solicitudes(exp["entrada"]["lectura"]["lectura_id"]):
                if solicitud["expediente_id"] == exp["ejecucion_id"]:
                    registro = at.comprobante(solicitud["id"])
                    zip_salida.writestr("atencion/"+solicitud["id"]+".json",ia.json_texto(registro))
        return memoria.getvalue()
    st.download_button("Exportar expediente (.zip)",paquete,
                       exp["ejecucion_id"]+".zip","application/zip",key="paquete-"+exp["ejecucion_id"])


def historial(r):
    opciones = {}
    for ruta in sorted(lab.EVIDENCIAS.glob("*/comparacion.json"), reverse=True):
        try:
            exp = json.loads(ruta.read_text(encoding="utf-8"))
            if exp["entrada"]["lectura"]["lectura_id"] == r["lectura_id"]:
                opciones[exp["ejecucion_id"]] = (exp,ruta)
        except (ValueError, KeyError, OSError):
            continue
    return opciones



def voz(s, r, f, sesion):
    st.subheader("Parte de voz",anchor=False)
    if not r["alerta"]:
        st.write("Lectura dentro del umbral.")
        return
    if not lab.ficha_valida(f,r):
        st.warning(f["motivo"] if f and f.get("motivo") else "Ficha del activo pendiente.")
        if st.button("Consultar activo",icon=":material/search:"):
            try:
                with st.spinner("Consultando el catálogo…"):
                    lab.consultar_bot(r)
                    ultima = lab.ficha_bot(r)
                    if ultima and not lab.ficha_valida(ultima,r):
                        agente.despachar(at.solicitar(r),at.CONSULTAR)
                st.rerun()
            except (lab.ErrorLaboratorio,at.ErrorAtencion) as exc:
                st.error(str(exc))
        return
    lid = r["lectura_id"]
    modo = st.radio("Entrada de audio",["Grabar","Adjuntar"],horizontal=True,key="modo-"+lid,label_visibility="collapsed")
    if modo == "Grabar":
        archivo = st.audio_input("Grabar nota",key="mic-"+lid)
    else:
        archivo = st.file_uploader("Archivo de audio",type=["wav","mp3","m4a"],key="subir-"+lid)
    if archivo is not None:
        audio = archivo.getvalue()
        origen = (ia.hash_bytes(audio),s.proveedor_audio,s.modelo_audio)
        if sesion.get("origen") != origen:
            sesion.clear()
            sesion["origen"] = origen
        if modo == "Adjuntar":
            st.audio(audio,format={".wav":"audio/wav",".mp3":"audio/mpeg",".m4a":"audio/mp4"}[Path(archivo.name).suffix.lower()])
        if not sesion.get("nota") and st.button("Transcribir",disabled=not s.audio_key,icon=":material/graphic_eq:"):
            try:
                with st.spinner("Transcribiendo…"):
                    nota = s.transcribir(archivo.name,audio)
                sesion.update(nota=nota,nombre=archivo.name,audio=audio,confirmada=False)
            except ErrorServicio as exc:
                st.error(str(exc))
    elif sesion.get("origen"):
        sesion.clear()
    if not s.audio_key:
        st.caption("Servicio de transcripción sin configurar.")
    if sesion.get("nota"):
        st.markdown("**Transcripción**")
        st.write(sesion["nota"])
        conflictos = ia.advertencias_nota(sesion["nota"],r)
        for conflicto in conflictos:
            st.warning(conflicto)
        if not conflictos and not sesion["confirmada"] and st.button("Vincular nota",icon=":material/link:"):
            sesion["confirmada"] = True
        if sesion["confirmada"]:
            st.caption("Nota vinculada al incidente.")


def conversacion_caso(s,sesion,contexto_chat):
    st.subheader("Asistente de operaciones",anchor=False)
    huella = ia.hash_bytes(ia.json_texto(contexto_chat).encode())
    mensajes = sesion.setdefault("conversaciones", {}).setdefault(huella, [])
    for m in mensajes:
        with st.chat_message(m["role"]):
            st.write(m["content"])
    if not s.chat_key:
        st.caption("Servicio de conversación sin configurar.")
    pregunta = st.chat_input("Consultar sobre esta lectura",disabled=not s.chat_key)
    if pregunta:
        mensajes.append({"role":"user","content":pregunta})
        with st.chat_message("user"):
            st.write(pregunta)
        try:
            with st.spinner("Consultando…"):
                respuesta = s.completar([{"role":"system","content":ia.CHAT},ia.mensaje_caso(contexto_chat)]+mensajes[-10:])
            mensajes.append({"role":"assistant","content":respuesta["texto"]})
            with st.chat_message("assistant"):
                st.write(respuesta["texto"])
        except ErrorServicio as exc:
            mensajes.pop()
            st.error(str(exc))


def expediente_caso(s,r,f,sesion,datos):
    st.subheader("Expediente del incidente",anchor=False)
    if not r["alerta"]:
        st.write("Sin incidencia.")
        return None, None, None
    guardados = historial(r)
    if not datos and not guardados:
        st.caption("Pendiente de ficha y nota vinculadas." if not lab.ficha_valida(f,r) else "Pendiente de nota vinculada.")
    if st.button("Preparar borrador",disabled=not(datos and s.chat_key),type="primary",icon=":material/description:"):
        try:
            with st.spinner("Procesando el incidente…"):
                res = ia.comparar(s,datos)
                ia.guardar(s,datos,res,sesion["nombre"],sesion["audio"],sesion["nota"])
        except lab.ErrorLaboratorio as exc:
            st.warning(str(exc))
        guardados = historial(r)
    if guardados:
        ids = list(guardados)
        seleccion = st.selectbox("Versión",ids,format_func=lambda k:lab.hora_lima(guardados[k][0]["fecha_utc"])+" · "+k[-8:]) if len(ids)>1 else ids[0]
        exp,_ = guardados[seleccion]
        revisiones = sorted((lab.EVIDENCIAS/seleccion).glob("revision-*.json"),key=lambda p:p.stat().st_mtime,reverse=True)
        elegida = json.loads(revisiones[0].read_text(encoding="utf-8"))["variante"] if revisiones else ia.VARIANTES[0]
        borrador = None
        for v in dict.fromkeys((elegida,*ia.VARIANTES)):
            resultado=exp["variantes"][v]
            if "json_validado" in resultado.get("clasificacion",{}):
                borrador = {**resultado["extraccion"]["json_validado"], **resultado["clasificacion"]["json_validado"]}
                st.markdown("**Resumen**")
                st.write(resultado["extraccion"]["json_validado"]["resumen"])
                st.markdown("**Acción propuesta**")
                st.write(resultado["clasificacion"]["json_validado"]["accion_sugerida"])
                break
        else:
            st.warning("El análisis requiere revisión.")
        with st.expander("Transcripción del parte",icon=":material/graphic_eq:"):
            st.write(exp["audio"]["transcripcion_api"])
        with st.expander("Auditoría del análisis",icon=":material/history:"):
            mostrar_resultados(exp)
        return exp, borrador, v if borrador else None
    return None, None, None


def main():
    s = Servicios()
    portada()
    if ticket_id := st.query_params.get("ticket"):
        consola_atencion.detalle_ticket(ticket_id)
        return
    try:
        filas = cargar_lecturas()
    except lab.ErrorLaboratorio as exc:
        st.error(str(exc))
        consola_atencion.historial()
        if st.button("Reconectar"):
            cargar_lecturas.clear()
            st.rerun()
        return
    if not filas:
        st.info("Sin lecturas registradas.")
        consola_atencion.historial()
        if st.button("Actualizar"):
            cargar_lecturas.clear()
            st.rerun()
        return
    etiquetas = {r["lectura_id"]: f"{r['equipo_id']}  ·  {grados(r['temperatura_c'])}  ·  {lab.hora_lima(r['fecha_hora'])}" for r in filas}
    sel, actualizar = st.columns([8,1],vertical_alignment="bottom")
    with sel:
        lid = st.selectbox("Lectura",list(etiquetas),index=next((i for i,r in enumerate(filas) if r["alerta"]),0),format_func=etiquetas.get)
    with actualizar:
        if st.button("Actualizar",icon=":material/refresh:"):
            cargar_lecturas.clear()
            st.rerun()
    r = next(r for r in filas if r["lectura_id"] == lid)
    f = lab.ficha_bot(r)
    panel_indicadores(r,f)
    sesion = st.session_state.setdefault("caso-"+lid,{})
    estado, conversacion, registros, atencion = st.tabs(["Monitoreo","Conversación","Expediente","Atención"])
    with estado:
        izq,der = st.columns([1.25,1],gap="medium")
        with izq,st.container(key="chart"):
            st.subheader("Historial térmico",anchor=False)
            grafico(filas,r)
        with der,st.container(key="voice"):
            voz(s,r,f,sesion)
        with st.expander("Trazabilidad",icon=":material/timeline:"):
            st.text("Lectura   "+lid)
            if r["alerta"]:
                st.text("Incidente   "+lab.incidente(r))
            if f:
                st.text("Consulta de catálogo   "+f["ejecucion_id"])
    datos = ia.contexto(r,f,sesion["nota"]) if lab.ficha_valida(f,r) and sesion.get("confirmada") else None
    with registros:
        exp, borrador, variante = expediente_caso(s,r,f,sesion,datos)
    with atencion:
        consola_atencion.mostrar(r,f,exp,variante)
    contexto_chat = datos or {"lectura":r,"incidente_id":lab.incidente(r),
        "ficha":{k:f[k] for k in ("equipo_extraido","ubicacion","cola_atencion")} if lab.ficha_valida(f,r) else None,
        "nota":None}
    if exp and lab.ficha_valida(f,r):
        entrada = exp["entrada"]
        misma_ficha = entrada["ficha"]["ejecucion_id"] == f["ejecucion_id"]
        if misma_ficha and (datos == entrada or not sesion.get("origen")):
            contexto_chat = {**entrada,"expediente_id":exp["ejecucion_id"],"borrador":borrador}
    with conversacion:
        ticket = next((x for x in at.solicitudes(lid) if x["ticket_id"]),None)
        if ticket:
            contexto_chat["ticket"] = {"id":ticket["ticket_id"],"estado":"Listo para derivar","registrado_utc":ticket["registrado_utc"]}
        conversacion_caso(s,sesion,contexto_chat)


main()

