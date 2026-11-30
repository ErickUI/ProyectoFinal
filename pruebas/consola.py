"""Consola local para realizar la medición comparativa con un operador."""
from datetime import datetime, timezone
import sqlite3

import streamlit as st

import medicion as m

EN_CURSO = m.ESTUDIO / "en-curso.json"
RESULTADO = m.MEDICIONES / "resultado.json"
FALLOS = (ValueError, OSError, RuntimeError, sqlite3.Error, m.lab.ErrorLaboratorio,
          m.at.ErrorAtencion, m.ia.ErrorServicio)


def iniciar(numero, modo):
    e = dict(numero=numero, modalidad=modo, lectura=m.publicar("RACK-01", 31.2))
    m.guardar(EN_CURSO, e)
    st.rerun()


def resolver(ensayo, registro):
    if ensayo["modalidad"] == "asistida":
        ficha = m.lab.ficha_bot(ensayo["lectura"])
        m.validar_ticket(registro, ensayo["lectura"], ficha)
        m.ficha_evidencia(ficha, m.MEDICIONES / f"ficha-{ensayo['numero']:02}.csv")
        expediente = m.leer_json(m.lab.EVIDENCIAS / registro["expediente_id"] / "comparacion.json")
        m.guardar(m.MEDICIONES / f"expediente-{ensayo['numero']:02}.json", expediente)
    m.salvar_ensayo(ensayo, registro)
    EN_CURSO.unlink(missing_ok=True)
    st.rerun()


def manual(ensayo):
    st.audio(m.AUDIO.read_bytes(), format="audio/wav")
    st.link_button("Abrir catálogo de racks", "http://127.0.0.1:1881/catalogo", icon=":material/inventory_2:")
    prefijo = ensayo["lectura"]["lectura_id"]
    with st.form("manual-" + prefijo, clear_on_submit=False):
        a, b = st.columns(2)
        equipo = a.text_input("Equipo", max_chars=64)
        temperatura = b.text_input("Temperatura en °C", max_chars=12)
        ubicacion = a.text_input("Ubicación", max_chars=64)
        cola = b.text_input("Cola de atención", max_chars=120)
        resumen = st.text_area("Resumen del incidente", max_chars=500)
        if st.form_submit_button("Registrar ticket listo para derivar", type="primary"):
            registro = m.completar_manual(ensayo, equipo, temperatura, ubicacion, cola, resumen)
            resolver(ensayo, registro)


def asistida(ensayo):
    if "sid" not in ensayo:
        with st.spinner("UiPath consulta el rack y el agente prepara el borrador…"):
            ensayo["sid"] = m.preparar(ensayo["lectura"])
            m.guardar(EN_CURSO, ensayo)
    caso = m.at.comprobante(ensayo["sid"])
    snap = caso["instantanea"]
    st.markdown("#### Borrador de atención")
    a, b = st.columns(2)
    a.metric("Ubicación", snap["ubicacion"])
    b.write("**Cola de atención**")
    b.write(snap["cola_atención"])
    st.write(snap["resumen"])
    st.caption(snap["accion_sugerida"])
    if st.button("Confirmar y registrar ticket", type="primary", icon=":material/how_to_reg:"):
        with st.spinner("Registrando el ticket en la mesa de atención…"):
            resolver(ensayo, m.aprobar(ensayo["sid"]))


def main():
    st.set_page_config(page_title="Medición de atención térmica", page_icon=":material/timer:", layout="centered")
    st.title("Medición de atención térmica")
    st.caption("RACK-01 · Estación de operador")
    if not RESULTADO.exists():
        m.generar_kpi()
    filas = [m.leer_json(p) for p in sorted(RESULTADO.parent.glob("ensayo-*.json"))]
    st.progress(len(filas) / len(m.ORDEN), text=f"{len(filas)} de {len(m.ORDEN)} ensayos registrados")
    if filas:
        with st.expander("Mediciones registradas", expanded=len(filas)==6):
            st.dataframe([{"Ensayo":e["numero"],"Modalidad":e["modalidad"].capitalize(),
                           "Ticket":e["registro"]["ticket_id"],"Segundos":e["duracion_s"]} for e in filas],
                         hide_index=True)
            resumen = m.leer_json(RESULTADO)
            if resumen["estado"] == "COMPLETO":
                reduccion = resumen["reduccion_pct"]
                st.write(f"Reducción medida: {reduccion:.2f} %." if reduccion is not None else "Reducción indefinida.")
    if len(filas) == len(m.ORDEN):
        st.success("Los seis ensayos quedaron registrados.")
        return
    numero = len(filas) + 1
    modo = m.ORDEN[numero - 1]
    st.subheader(f"Ensayo {numero} · {modo.capitalize()}")
    ensayo = m.leer_json(EN_CURSO) if EN_CURSO.exists() else None
    if ensayo and ensayo["numero"] < numero:
        EN_CURSO.unlink(missing_ok=True)
        ensayo = None
    if ensayo is None:
        st.write("La medición empieza al detectar la alerta y termina cuando se registra el ticket.")
        if modo == "manual":
            st.write("Escucha el parte, consulta el catálogo y completa el ticket con los datos de la alerta.")
        else:
            st.write("Espera el borrador, revisa sus datos y registra tu aprobación.")
        if st.button("Iniciar ensayo", type="primary", icon=":material/play_arrow:"):
            try:
                iniciar(numero, modo)
            except FALLOS as exc:
                st.error(str(exc))
        return
    lectura = ensayo["lectura"]
    a,b = st.columns(2)
    a.metric("Equipo", lectura["equipo_id"])
    b.metric("Temperatura", str(lectura["temperatura_c"]).replace(".", ",") + " °C")
    st.caption("Detección · " + m.lab.hora_lima(lectura["fecha_hora"]) + " · " + lectura["lectura_id"])
    try:
        manual(ensayo) if modo == "manual" else asistida(ensayo)
    except FALLOS as exc:
        st.error(str(exc))
    with st.expander("Interrumpir ensayo"):
        razon = st.text_input("Motivo de interrupción", max_chars=250)
        if st.button("Descartar intento", disabled=not razon.strip()):
            ensayo.update(motivo=razon.strip(), descarte_utc=datetime.now(timezone.utc).isoformat())
            m.guardar(m.MEDICIONES / "descartes" / (lectura["lectura_id"]+".json"), ensayo)
            EN_CURSO.unlink(missing_ok=True)
            st.rerun()


if __name__ == "__main__":
    main()
