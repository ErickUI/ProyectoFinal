import json
import sqlite3
from html import escape

import streamlit as st

import agente
import atencion as at
import fuentes as lab

ESTADOS = {
    "EN_CONSULTA":"En consulta", "PENDIENTE":"Pendiente de aprobación", "APROBADA":"Aprobada · registro pendiente",
    "REGISTRADA":"Ticket listo para derivar", "RECHAZADA":"Devuelta por el encargado", "REVISION":"Revisión de datos",
    "SUSTITUIDA":"Sustituida por otra versión",
}
TRAZA = {"SOLICITUD_ABIERTA":"Solicitud abierta", "IA_SOLICITO_HERRAMIENTA":"Llamada del agente",
         "FICHA_CONSULTADA":"Ficha contrastada", "APROBADA":"Aprobación humana", "RECHAZADA":"Devuelta",
         "DERIVADO_A_REVISION":"Derivación a revisión", "TICKET_REGISTRADO":"Ticket registrado",
         "ERROR_REINTENTABLE":"Fallo de ejecución","VERSION_SUSTITUIDA":"Versión sustituida"}


def historial():
    with st.expander("Historial de atención",icon=":material/history:"):
        filas = at.solicitudes()
        if not filas:
            st.caption("Sin solicitudes registradas.")
            return
        if any(f["estado"]=="REVISION" for f in filas) and st.checkbox("Solo cola de revisión"):
            filas = [f for f in filas if f["estado"]=="REVISION"]
        st.dataframe([{"Solicitud":f["id"][:8],"Lectura":f["lectura_id"],"Estado":ESTADOS[f["estado"]],
                       "Ticket":f["ticket_id"] or "—","Hora de Lima":lab.hora_lima(f["creada_utc"])}
                      for f in filas],hide_index=True,width="stretch")
        seleccion = st.selectbox("Consultar registro", [f["id"] for f in filas],index=None,
            format_func={f["id"]:f"{f['lectura_id']} · {ESTADOS[f['estado']]} · {f['id'][:8]}" for f in filas}.get)
        if seleccion:
            _traza(at.comprobante(seleccion),"hist")


def _traza(caso,origen):
    st.dataframe([{"Hora de Lima":lab.hora_lima(e["fecha_utc"]), "Evento":TRAZA.get(e["tipo"],e["tipo"]),
                   "Detalle":(e["detalle"].get("herramienta") or e["detalle"].get("ticket_id")
                              or e["detalle"].get("operador") or e["detalle"].get("motivo")
                              or e["detalle"].get("ficha_id") or e["detalle"].get("lectura_id",""))}
                  for e in caso["eventos"]],hide_index=True,width="stretch")
    st.download_button("Descargar registro JSON",json.dumps(caso,indent=2,ensure_ascii=False),
                       (caso["ticket_id"] or caso["id"])+".json","application/json",
                       key=f"registro-{origen}-{caso['id']}",icon=":material/download:")


def _panel(caso):
    estado = caso["estado"]
    snap = caso["instantanea"]
    color = {"REGISTRADA":"listo","PENDIENTE":"pendiente","REVISION":"revision","RECHAZADA":"revision"}.get(estado,"")
    st.html(f'<div class="decision {color}"><span>{escape(ESTADOS[estado])}</span>'
            f'<strong>{escape(caso["ticket_id"] or "INC-"+caso["lectura_id"])}</strong></div>')
    if snap:
        a,b,c = st.columns(3)
        a.metric("Equipo",snap["equipo_id"])
        b.metric("Temperatura",str(snap["temperatura_c"]).replace(".",",")+" °C")
        c.metric("Ubicación",snap["ubicacion"])
        st.markdown("**Cola de atención**")
        st.write(snap["cola_atención"])
        st.markdown("**Resumen y acción propuesta**")
        st.write(snap["resumen"])
        st.write(snap["accion_sugerida"])
        st.caption(f"Expediente {snap['expediente_id']} · {snap['variante']}")
    if caso["motivo"]:
        st.write("Motivo · "+caso["motivo"])
    if caso["operador"]:
        st.caption(f"Decisión · {caso['operador']} · {lab.hora_lima(caso['decision_utc'])} (Lima)")
    if caso["ticket_id"] and st.query_params.get("ticket") != caso["ticket_id"]:
        st.markdown(f"[Abrir ticket {caso['ticket_id']}](?ticket={caso['ticket_id']})")
    if estado == "PENDIENTE":
        if st.button("Aprobar y registrar ticket",key="aprobar-"+caso["id"]+caso["huella"],
                     type="primary",icon=":material/how_to_reg:"):
            if at.decidir(caso["id"],caso["huella"],True) in ("APROBADA","REGISTRADA"):
                with st.spinner("El agente está registrando el ticket…"):
                    agente.despachar(caso["id"],at.REGISTRAR)
            st.rerun()
        with st.expander("Devolver expediente"):
            with st.form("devolver-"+caso["id"]):
                motivo = st.text_area("Motivo de devolución",max_chars=1000)
                if st.form_submit_button("Confirmar devolución"):
                    at.decidir(caso["id"],caso["huella"],False,motivo)
                    st.rerun()
    elif estado in ("APROBADA","EN_CONSULTA"):
        etiqueta = "Reintentar registro" if estado == "APROBADA" else "Reintentar consulta"
        if st.button(etiqueta,key="reintentar-"+caso["id"],icon=":material/refresh:"):
            with st.spinner("Procesando la orden guardada…"):
                agente.despachar(caso["id"],at.REGISTRAR if estado=="APROBADA" else at.CONSULTAR)
            st.rerun()
    with st.expander("Registro de decisiones y ejecución",icon=":material/receipt_long:"):
        _traza(caso,"caso")


def mostrar(lectura,ficha,exp,variante):
    st.subheader("Mesa de atención",anchor=False)
    try:
        if lectura["alerta"]:
            filas = at.solicitudes(lectura["lectura_id"])
            exp_id = exp["ejecucion_id"] if exp and variante else ""
            ficha_id = (ficha or {}).get("ejecucion_id","")
            caso = next((r for r in filas if r["estado"] in ("APROBADA","REGISTRADA")),None)
            if not caso:
                caso = next((r for r in filas if (r["expediente_id"],r["variante"],r["ficha_id"]) ==
                             (exp_id,variante or "",ficha_id)),None)
            if caso:
                _panel(at.comprobante(caso["id"]))
            elif (exp_id and lab.ficha_valida(ficha,lectura)) or (ficha and not lab.ficha_valida(ficha,lectura)):
                etiqueta = "Solicitar aprobación" if exp_id and lab.ficha_valida(ficha,lectura) else "Derivar a revisión"
                if st.button(etiqueta,type="primary",icon=":material/assignment_ind:"):
                    sid = at.solicitar(lectura,exp_id,variante or "")
                    with st.spinner("El agente está consultando la lectura y la ficha…"):
                        agente.despachar(sid,at.CONSULTAR)
                    st.rerun()
            else:
                st.caption("Pendiente de un borrador validado." if ficha else "Pendiente de consulta del activo.")
        else:
            st.caption("Lectura dentro del umbral. Sin incidencia.")
        historial()
    except (at.ErrorAtencion,lab.ErrorLaboratorio,sqlite3.Error) as exc:
        st.error(str(exc))
        if st.button("Actualizar estado",key="actualizar-atencion"):
            st.rerun()


def detalle_ticket(ticket_id):
    caso = at.por_ticket(ticket_id)
    if caso:
        st.subheader("Ticket de atención",anchor=False)
        _panel(caso)
    else:
        st.warning("El ticket no existe en esta instalación.")
    st.markdown("[Volver a operaciones](/)")
