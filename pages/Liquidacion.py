import streamlit as st
import sqlite3
import pandas as pd
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core_liquidacion import obtener_periodo_activo, calcular_prima_tecnica, calcular_bsp, calcular_prima_servicios, calcular_prima_vacaciones, calcular_sueldo_vacaciones, calcular_bonificacion_recreacion, calcular_prima_navidad, calcular_cesantias, calcular_permiso_remunerado, calcular_asignacion_basica, calcular_salud, calcular_pension, calcular_fsp, calcular_arl, calcular_ccf, calcular_icbf, calcular_sena, calcular_licencia_no_remunerada, calcular_libranzas, calcular_cooperativa, calcular_sindical, calcular_libranza_ps, calcular_libranza_pn, calcular_embargos, calcular_retencion_fuente, calcular_retencion_pn, calcular_otras_novedades_periodicas, calcular_incapacidad, ejecutar_liquidacion, calcular_anticipo_seguridad_social_vacaciones, calcular_anticipo_deducciones_periodicas_vacaciones

def conectar():
    return sqlite3.connect("sigen.db")

def formatear_valor(v):
    try:
        return f"{v:,.0f}".replace(",", ".")
    except Exception:
        return str(v)

def fechas_vacacion(cedula, fecha_inicial):
    conexion = conectar()
    df = pd.read_sql_query("""
        SELECT fecha_final, fecha_retorno FROM vacaciones
        WHERE cedula=? AND fecha_inicial=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
        ORDER BY id DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_inicial)))
    conexion.close()
    if df.empty:
        return "", ""
    return str(df.iloc[0]["fecha_final"] or ""), str(df.iloc[0]["fecha_retorno"] or "")

st.markdown("""
<style>
div[data-testid="stRadio"] > div {
    flex-direction: row;
    gap: 4px;
    border-bottom: 2px solid #e6e6ef;
}
div[data-testid="stRadio"] label {
    background-color: transparent;
    padding: 8px 20px 10px 20px;
    border-radius: 0;
    border-bottom: 3px solid transparent;
    margin-bottom: -2px;
    cursor: pointer;
}
div[data-testid="stRadio"] label:has(input:checked) {
    border-bottom: 3px solid #FF4B4B;
    font-weight: 600;
}
div[data-testid="stRadio"] label > div:first-child {
    display: none;
}
</style>
""", unsafe_allow_html=True)

_MODO_LIQ = globals().get("MODO_LIQ")
st.title({"borrar": "🗑️ Borrar Liquidación", "cerrar": "🔒 Cerrar Liquidación"}.get(_MODO_LIQ, "🧾 Liquidación de Nómina"))
st.caption({"borrar": "Elimina la liquidación de un periodo abierto.", "cerrar": "Cierra la nómina de un periodo o la reabre (solo administrador)."}.get(_MODO_LIQ, "Motor de cálculo de nómina."))

if st.session_state.get("mensaje_exito_liquidacion"):
    st.success(st.session_state.pop("mensaje_exito_liquidacion"))

conexion = conectar()
import core_liquidacion as _cl_adm
_ver_cerrados = False
procesos_abiertos_df = pd.read_sql_query("SELECT * FROM mes_liquidar WHERE estado IN ('Abierto', 'Cerrado') ORDER BY fecha_inicial DESC" if _ver_cerrados else "SELECT * FROM mes_liquidar WHERE estado='Abierto' ORDER BY fecha_inicial DESC", conexion)
conexion.close()

if procesos_abiertos_df.empty:
    st.warning("⚠️ No hay ningún proceso de nómina Abierto en 'Mes a Liquidar'. Ve primero a esa pantalla y crea/abre el proceso correspondiente.")
    st.stop()

procesos_abiertos_df["etiqueta_proceso"] = procesos_abiertos_df["nombre_proceso"] + " — " + procesos_abiertos_df["codigo_proceso"]

# Viene de una notificación de Inicio: abrir directamente la Vista Previa de ese proceso.
_ir_vp = st.session_state.pop("ir_vista_previa", None)
if _ir_vp and _MODO_LIQ not in ("borrar", "cerrar"):
    _txt_vp = str(_ir_vp).strip().lower()
    _m_vp = procesos_abiertos_df[
        (procesos_abiertos_df["nombre_proceso"].astype(str).str.strip().str.lower() == _txt_vp)
        | (procesos_abiertos_df["etiqueta_proceso"].astype(str).str.strip().str.lower() == _txt_vp)
        | (procesos_abiertos_df["codigo_proceso"].astype(str).str.strip().str.lower() == _txt_vp)]
    if _m_vp.empty:
        _con_vp0 = conectar()
        _ids_liq = {int(r[0]) for r in _con_vp0.execute("SELECT DISTINCT periodo_id FROM nomina_liquidada").fetchall()}
        _con_vp0.close()
        _m_vp = procesos_abiertos_df[procesos_abiertos_df["id"].astype(int).isin(_ids_liq)]
    if not _m_vp.empty:
        st.session_state["liq_proceso_sel"] = _m_vp.iloc[0]["etiqueta_proceso"]
        st.session_state["liq_en_vista_previa"] = True

if "liq_proceso_sel" not in st.session_state:
    for _k in [k for k in list(st.session_state.keys())
               if str(k).startswith("liq_ej_") or str(k) in ("liq_en_vista_previa", "liq_seccion_sel", "errores_liquidacion", "mensaje_error_liquidacion")]:
        st.session_state.pop(_k, None)

etiqueta_sel = st.selectbox("🔍 Buscar Proceso de Nómina a " + ("Cerrar" if _MODO_LIQ == "cerrar" else ("Borrar" if _MODO_LIQ == "borrar" else "Liquidar")), [""] + procesos_abiertos_df["etiqueta_proceso"].tolist(), key="liq_proceso_sel")

if not etiqueta_sel:
    st.info("👆 Busca y selecciona el proceso de nómina que quieres " + ("cerrar" if _MODO_LIQ == "cerrar" else ("borrar" if _MODO_LIQ == "borrar" else "liquidar")) + ".")
    st.stop()

def _volver_busq_liq():
    st.session_state["liq_proceso_sel"] = ""
    st.session_state["liq_en_vista_previa"] = False
    st.session_state.pop("liq_seccion_sel", None)


st.button("⬅️ Volver a la búsqueda", on_click=_volver_busq_liq, key="liq_btn_volver_busq")

periodo = procesos_abiertos_df[procesos_abiertos_df["etiqueta_proceso"] == etiqueta_sel].iloc[0]
fecha_inicio_periodo = pd.to_datetime(periodo["fecha_inicial"]).date()
fecha_fin_periodo = pd.to_datetime(periodo["fecha_final"]).date()

st.info(f"📅 Proceso seleccionado: **{periodo['nombre_proceso']}** ({fecha_inicio_periodo} a {fecha_fin_periodo})")

conexion = conectar()
servidores_df = pd.read_sql_query(
    "SELECT cedula, nombres, apellidos, asignacion_basica FROM servidores WHERE estado='Activo' OR cedula IN "
    "(SELECT cedula FROM vinculaciones WHERE tipo_movimiento='Retiro' AND fecha_posesion >= ?) ORDER BY UPPER(TRIM(apellidos) || ' ' || TRIM(nombres))",
    conexion, params=(str(fecha_inicio_periodo),))
conexion.close()

if servidores_df.empty:
    st.info("No hay empleados activos.")
    st.stop()

def cargar_servidores_liq(solo_activos=True):
    import core_liquidacion as _cl
    import pandas as _pd
    con = _cl.conectar()
    filtro = (" WHERE estado='Activo' OR cedula IN (SELECT cedula FROM vinculaciones WHERE tipo_movimiento='Retiro' AND fecha_posesion >= '" + str(fecha_inicio_periodo) + "')") if solo_activos else ""
    df = _pd.read_sql_query("SELECT cedula, nombres, apellidos FROM servidores" + filtro + " ORDER BY UPPER(TRIM(apellidos) || ' ' || TRIM(nombres))", con)
    con.close()
    return df


def selector_alcance_liq(prefijo, df_srv, con_todos=True):
    if con_todos:
        alcance = st.radio("Aplicar a", ["Todos los servidores", "Por servidor"], horizontal=True, key=prefijo + "_alcance")
        if alcance == "Todos los servidores":
            return None, "todos los servidores"

    ceds = df_srv["cedula"].tolist()
    valida = {str(c): c for c in ceds}
    etiqueta = {str(c): str(c) + " - " + str(a) + " " + str(n) for c, a, n in zip(ceds, df_srv["apellidos"].tolist(), df_srv["nombres"].tolist())}
    k_lista = prefijo + "_lista"
    k_sel = prefijo + "_sel1"
    if k_lista not in st.session_state:
        st.session_state[k_lista] = []

    def _agregar():
        c = st.session_state.get(k_sel)
        if c is not None and c not in st.session_state[k_lista]:
            st.session_state[k_lista].append(c)
        st.session_state[k_sel] = None

    def _quitar(c):
        if c in st.session_state[k_lista]:
            st.session_state[k_lista].remove(c)

    st.selectbox("Servidor", options=list(etiqueta.keys()), index=None, format_func=lambda c: etiqueta[c],
                 key=k_sel, on_change=_agregar, placeholder="Escriba la cédula, el apellido o el nombre")
    lista = st.session_state[k_lista]
    if lista:
        for c in lista:
            f1, f2 = st.columns([5, 1], vertical_alignment="center")
            f1.write(etiqueta.get(c, c))
            f2.button("Quitar", key=prefijo + "_q_" + c, on_click=_quitar, args=(c,), use_container_width=True)
    else:
        st.caption("Aún no ha seleccionado ningún servidor.")
    seleccion = [valida[c] for c in lista if c in valida]
    descripcion = "; ".join([etiqueta[c] for c in lista if c in etiqueta])
    return seleccion, descripcion


def _volver_de_vista_previa():
    st.session_state["liq_en_vista_previa"] = False
    st.session_state.pop("liq_seccion_sel", None)


if _MODO_LIQ in ("borrar", "cerrar"):
    seccion_liq = "🗑️ Borrar Liquidación" if _MODO_LIQ == "borrar" else "🔒 Cerrar Liquidación"
elif st.session_state.get("liq_en_vista_previa"):
    seccion_liq = "🔎 Vista Previa"
    st.button("⬅️ Volver", on_click=_volver_de_vista_previa, key="liq_btn_volver_vp")
else:
    if st.session_state.get("liq_seccion_sel") not in ("⚙️ Ejecutar Liquidación", "🔎 Vista Previa"):
        st.session_state.pop("liq_seccion_sel", None)
    seccion_liq = st.radio("Sección", ["⚙️ Ejecutar Liquidación", "🔎 Vista Previa"], horizontal=True, key="liq_seccion_sel", label_visibility="collapsed")
    if seccion_liq == "🔎 Vista Previa":
        st.session_state["liq_en_vista_previa"] = True
        st.rerun()

# ============================================================
# SECCIÓN: EJECUTAR LIQUIDACIÓN
# ============================================================
# FILTRO VISTA PREVIA: solo servidores con liquidacion guardada en el periodo
if seccion_liq == "🔎 Vista Previa":
    import core_liquidacion as _cl_vp
    _con_vp = _cl_vp.conectar()
    _ceds_liquidadas = {str(r[0]) for r in _con_vp.execute("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (int(periodo["id"]),)).fetchall()}
    _con_vp.close()
    if str(periodo.get("tipo_proceso") or "") == "Nómina de Prestaciones Sociales":
        _cs_vp = _cl_vp.conectar()
        servidores_df = pd.read_sql_query("SELECT cedula, nombres, apellidos, asignacion_basica FROM servidores", _cs_vp)
        _cs_vp.close()
    servidores_df = servidores_df[servidores_df["cedula"].astype(str).isin(_ceds_liquidadas)]
    if servidores_df.empty:
        st.info("Este periodo aún no tiene servidores liquidados. Ejecute la liquidación para ver la Vista Previa.")
        st.stop()

if seccion_liq == "🗑️ Borrar Liquidación":
    import core_liquidacion as _cl
    if st.session_state.get("mensaje_exito_liquidacion"):
        st.success(st.session_state.pop("mensaje_exito_liquidacion"))

    _df_borrar = cargar_servidores_liq(solo_activos=False)
    cedulas_b, descripcion_b = selector_alcance_liq("liq_bo", _df_borrar)

    sin_seleccion_b = cedulas_b is not None and len(cedulas_b) == 0
    cerrado_b = str(periodo.get("estado") or "").strip().lower() == "cerrado"
    if cerrado_b:
        st.warning("Este periodo está cerrado: no se puede borrar la liquidación.")
    # Si la nómina del periodo ya fue integrada, tampoco se puede borrar la liquidación (salvo que Financiera la devuelva).
    _msg_integ_b = ""
    try:
        _con_ib = _cl.conectar()
        _u_ib = _con_ib.execute("SELECT MAX(fecha_ejecucion) FROM nomina_liquidada WHERE periodo_id=?", (int(periodo["id"]),)).fetchone()
        _con_ib.close()
        _ult_ib = (pd.to_datetime(str((_u_ib or [""])[0])) + pd.Timedelta(hours=round((__import__("datetime").datetime.now() - __import__("datetime").datetime.utcnow()).total_seconds() / 3600))).strftime("%Y-%m-%d %H:%M") if (_u_ib or [None])[0] else ""
        import financiera_sim as _fib
        _lib = _fib.lotes()
        _etq_ib = str(periodo.get("nombre_proceso") or "").strip() or ("Periodo " + str(periodo["id"]))
        _etqs_ib = {_etq_ib, _etq_ib + " (" + str(periodo.get("codigo_proceso")) + ")"}
        _xib = _lib[(_lib["reporte"] == "Integración nómina") & (_lib["periodo"].astype(str).str.strip().isin(_etqs_ib))]
        _xib = _xib[_xib["fecha_envio"].astype(str).str.replace("/", "-").str[:16] >= _ult_ib]
        _xib = _xib[~_xib["estado"].isin(["Devuelto", "Con errores"])]
        if not _xib.empty:
            _msg_integ_b = ("Esta nómina ya fue integrada (estado en Financiera: %s): no se puede borrar la liquidación. "
                            "Si Financiera la devuelve, podrá borrarla." % str(_xib.iloc[0]["estado"]))
    except Exception:
        _msg_integ_b = ""
    if _msg_integ_b:
        st.warning(_msg_integ_b)
    bloqueado_b = sin_seleccion_b or cerrado_b or bool(_msg_integ_b)

    if st.button("🗑️ Borrar Liquidación", type="primary", use_container_width=True, disabled=bloqueado_b, key="liq_btn_borrar"):
        st.session_state["liq_confirmar_borrado"] = True

    if st.session_state.get("liq_confirmar_borrado") and not bloqueado_b:
        st.warning("¿Seguro que desea borrar la liquidación de " + descripcion_b + "? Esta acción no se puede deshacer.")
        cb1, cb2, _cb3 = st.columns([1, 1, 2])
        with cb1:
            if st.button("Sí, borrar", type="primary", use_container_width=True, key="liq_btn_borrar_si"):
                n_borrados = _cl.borrar_liquidacion(int(periodo["id"]), cedulas_b)
                st.session_state.pop("liq_confirmar_borrado", None)
                st.session_state["mensaje_exito_liquidacion"] = "🗑️ Liquidación borrada: " + str(n_borrados) + " registros eliminados."
                st.rerun()
        with cb2:
            if st.button("Cancelar", use_container_width=True, key="liq_btn_borrar_no"):
                st.session_state.pop("liq_confirmar_borrado", None)
                st.rerun()
    st.stop()

if seccion_liq == "🔒 Cerrar Liquidación":
    import core_liquidacion as _cl
    if st.session_state.get("mensaje_exito_liquidacion"):
        st.success(st.session_state.pop("mensaje_exito_liquidacion"))

    st.markdown("**Cerrar la liquidación del periodo**")
    if str(periodo.get("estado") or "").strip().lower() == "cerrado":
        st.info("Este periodo ya está cerrado. No se puede modificar.")
        if _cl.es_administrador(st.session_state.get("session_token")):
            st.markdown("**Reabrir periodo (solo administrador)**")
            if st.button("🔓 Reabrir Periodo", use_container_width=True, key="liq_btn_reabrir"):
                st.session_state["liq_confirmar_reapertura"] = True
            if st.session_state.get("liq_confirmar_reapertura"):
                st.warning("¿Seguro que desea reabrir el periodo? Volverá a estado Abierto y se podrá liquidar, borrar y modificar.")
                cr1, cr2, _cr3 = st.columns([1, 1, 2])
                with cr1:
                    if st.button("Sí, reabrir", type="primary", use_container_width=True, key="liq_btn_reabrir_si"):
                        if _cl.reabrir_periodo(int(periodo["id"]), st.session_state.get("session_token")):
                            st.session_state["mensaje_exito_liquidacion"] = "🔓 Periodo reabierto. Quedó en estado Abierto."
                        st.session_state.pop("liq_confirmar_reapertura", None)
                        st.rerun()
                with cr2:
                    if st.button("Cancelar", use_container_width=True, key="liq_btn_reabrir_no"):
                        st.session_state.pop("liq_confirmar_reapertura", None)
                        st.rerun()
        else:
            st.caption("Solo un usuario con rol Administrador puede reabrir un periodo cerrado.")
    else:
        n_reg = _cl.contar_registros_liquidacion(int(periodo["id"]))
        if n_reg == 0:
            st.warning("Este periodo no tiene liquidación ejecutada, por eso no se puede cerrar.")
        else:
            st.caption("El periodo tiene " + str(n_reg) + " registros liquidados.")
            _msg_ci = ""
            try:
                _con_ci = _cl.conectar()
                _u_ci = _con_ci.execute("SELECT MAX(fecha_ejecucion) FROM nomina_liquidada WHERE periodo_id=?", (int(periodo["id"]),)).fetchone()
                _con_ci.close()
                from datetime import datetime as _dtci
                _off_ci = round((_dtci.now() - _dtci.utcnow()).total_seconds() / 3600)
                _ult_ci = (pd.to_datetime(str((_u_ci or [""])[0])) + pd.Timedelta(hours=_off_ci)).strftime("%Y-%m-%d %H:%M")
                import financiera_sim as _fci
                _lci = _fci.lotes()
                _etq_ci = str(periodo.get("nombre_proceso") or "").strip() or ("Periodo " + str(periodo["id"]))
                _etqs_ci = {_etq_ci, _etq_ci + " (" + str(periodo.get("codigo_proceso")) + ")"}
                _tp_ci = str(periodo.get("tipo_proceso") or "").upper()
                if "PRIMA" in _tp_ci:
                    _req_ci = ["Integración nómina"]
                elif "PRESTACIONES" in _tp_ci:
                    _req_ci = ["Integración nómina", "Integración patronales"]
                else:
                    _req_ci = ["Integración nómina", "Integración patronales", "Integración provisiones"]
                _falta_ci = []
                for _rep_ci in _req_ci:
                    _xci = _lci[(_lci["reporte"] == _rep_ci) & (_lci["periodo"].astype(str).str.strip().isin(_etqs_ci))]
                    _xci = _xci[_xci["fecha_envio"].astype(str).str.replace("/", "-").str[:16] >= _ult_ci]
                    _xci = _xci[_xci["estado"] == "Aprobado"]
                    if _xci.empty:
                        _falta_ci.append(_rep_ci.replace("Integración ", ""))
                if _falta_ci:
                    _msg_ci = "No se puede cerrar: faltan por integrar y aprobar en Financiera: " + ", ".join(_falta_ci) + "."
            except Exception:
                _msg_ci = "No se puede cerrar: no fue posible verificar la integración de la nómina."
            if _msg_ci:
                st.warning(_msg_ci)
            if st.button("🔒 Cerrar Liquidación", type="primary", use_container_width=True, disabled=bool(_msg_ci), key="liq_btn_cerrar"):
                st.session_state["liq_confirmar_cierre"] = True
            if st.session_state.get("liq_confirmar_cierre") and not _msg_ci:
                st.warning("¿Seguro que desea cerrar la nómina? El estado del periodo pasará a Cerrado y no se podrá liquidar, borrar ni modificar nada de este periodo.")
                cc1, cc2, _cc3 = st.columns([1, 1, 2])
                with cc1:
                    if st.button("Sí, cerrar", type="primary", use_container_width=True, key="liq_btn_cerrar_si"):
                        _cl.cerrar_periodo(int(periodo["id"]))
                        st.session_state.pop("liq_confirmar_cierre", None)
                        st.session_state["mensaje_exito_liquidacion"] = "🔒 La nómina «" + str(periodo["nombre_proceso"]) + "» se cerró exitosamente. El periodo quedó en estado Cerrado."
                        st.rerun()
                with cc2:
                    if st.button("Cancelar", use_container_width=True, key="liq_btn_cerrar_no"):
                        st.session_state.pop("liq_confirmar_cierre", None)
                        st.rerun()
    st.stop()

if seccion_liq == "⚙️ Ejecutar Liquidación":
    if st.session_state.get("mensaje_exito_liquidacion"):
        st.success(st.session_state.pop("mensaje_exito_liquidacion"))
    if st.session_state.get("mensaje_error_liquidacion"):
        for linea in st.session_state.pop("mensaje_error_liquidacion"):
            st.error(linea)
    if st.session_state.get("errores_liquidacion"):
        _eq = st.session_state["errores_liquidacion"]
        st.error("⛔ Error en " + str(len(_eq["filas"])) + " servidor(es). " + _eq["resumen"])
        with st.expander("Ver detalle de los errores"):
            st.dataframe(pd.DataFrame(_eq["filas"]), use_container_width=True, hide_index=True)
            _bio = __import__("io").BytesIO()
            (pd.DataFrame(_eq["filas"])).to_excel(_bio, index=False, sheet_name="Errores")
            st.download_button("📥 Exportar errores a Excel", data=_bio.getvalue(),
                               file_name="errores_liquidacion.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               key="liq_exp_errores")
        if st.button("✖️ Cerrar", key="liq_btn_cerrar_errores"):
            st.session_state.pop("errores_liquidacion", None)
            st.rerun()

    import core_liquidacion as _cl
    import pandas as _pd

    _con_srv = _cl.conectar()
    _es_prest = str(periodo.get("tipo_proceso") or "") == "Nómina de Prestaciones Sociales"
    if _es_prest:
        _df_srv = _pd.read_sql_query(
            "SELECT cedula, nombres, apellidos, grupo_trabajo, dependencia FROM servidores WHERE cedula IN (SELECT cedula FROM vinculaciones WHERE tipo_movimiento='Retiro') ORDER BY UPPER(TRIM(apellidos) || ' ' || TRIM(nombres))",
            _con_srv)
        st.caption("Elija los servidores retirados a los que va a liquidar las prestaciones sociales.")
    else:
        _df_srv = _pd.read_sql_query(
            "SELECT cedula, nombres, apellidos, grupo_trabajo, dependencia FROM servidores WHERE estado='Activo' OR cedula IN (SELECT cedula FROM vinculaciones WHERE tipo_movimiento='Retiro' AND fecha_posesion >= ?) ORDER BY UPPER(TRIM(apellidos) || ' ' || TRIM(nombres))",
            _con_srv, params=(str(fecha_inicio_periodo),))
    _con_srv.close()

    cedulas_sel, descripcion_alcance = selector_alcance_liq("liq_ej", _df_srv, con_todos=not _es_prest)

    sin_seleccion_liq = cedulas_sel is not None and len(cedulas_sel) == 0
    periodo_cerrado_liq = str(periodo.get("estado") or "").strip().lower() == "cerrado"
    if periodo_cerrado_liq:
        st.warning("Este periodo está cerrado: no se puede liquidar.")
    if descripcion_alcance:
        st.caption("Se liquidará: " + descripcion_alcance)

    # Una vez integrada la nómina del periodo, ya no se puede volver a liquidar (salvo que Financiera la devuelva).
    _msg_integ = ""
    try:
        _con_i = _cl.conectar()
        _u_i = _con_i.execute("SELECT MAX(fecha_ejecucion) FROM nomina_liquidada WHERE periodo_id=?", (int(periodo["id"]),)).fetchone()
        _con_i.close()
        _ult_i = (pd.to_datetime(str((_u_i or [""])[0])) + pd.Timedelta(hours=round((__import__("datetime").datetime.now() - __import__("datetime").datetime.utcnow()).total_seconds() / 3600))).strftime("%Y-%m-%d %H:%M") if (_u_i or [None])[0] else ""
        import financiera_sim as _fi
        _li = _fi.lotes()
        _etq_i = str(periodo.get("nombre_proceso") or "").strip() or ("Periodo " + str(periodo["id"]))
        _etqs_i = {_etq_i, _etq_i + " (" + str(periodo.get("codigo_proceso")) + ")"}
        _xi = _li[(_li["reporte"] == "Integración nómina") & (_li["periodo"].astype(str).str.strip().isin(_etqs_i))]
        _xi = _xi[_xi["fecha_envio"].astype(str).str.replace("/", "-").str[:16] >= _ult_i]
        _xi = _xi[~_xi["estado"].isin(["Devuelto", "Con errores"])]
        if not _xi.empty:
            _msg_integ = ("Esta nómina ya fue integrada (estado en Financiera: %s): no se puede volver a liquidar. "
                          "Si Financiera la devuelve, podrá liquidarla de nuevo." % str(_xi.iloc[0]["estado"]))
    except Exception:
        _msg_integ = ""
    if _msg_integ:
        st.warning(_msg_integ)
    ejecutar_btn = st.button("⚙️ Liquidar Nómina", type="primary", use_container_width=True,
                             disabled=sin_seleccion_liq or periodo_cerrado_liq or bool(_msg_integ), key="liq_btn_ejecutar")
    cedulas_ejec = cedulas_sel

    if ejecutar_btn and _es_prest:
        import liquidacion_final as _lf
        _bloqueo = _lf.bloqueo_nominas_abiertas(cedulas_ejec)
        if _bloqueo:
            st.markdown("<style>[data-testid='stToastContainer']{top:4rem !important;right:1rem !important;bottom:auto !important;left:auto !important;}"
                        "[data-testid='stToast']{background-color:#fdecea !important;border:1px solid #d93025 !important;color:#7a1c14 !important;}</style>",
                        unsafe_allow_html=True)
            st.toast(_bloqueo, icon="⛔")
            st.stop()
    if ejecutar_btn:
        st.session_state.pop("errores_liquidacion", None)
        with st.spinner("Ejecutando liquidación..."):
            resultado_ejec = _cl.ejecutar_liquidacion(int(periodo["id"]), fecha_inicio_periodo, fecha_fin_periodo, periodo.get("tipo_proceso"), cedulas_ejec)
        if resultado_ejec["errores"]:
            st.session_state["errores_liquidacion"] = {
                "resumen": f"Se procesaron {resultado_ejec['empleados_procesados']} empleados; los siguientes tienen errores:",
                "filas": [{"Cédula": e["cedula"], "Servidor": e["nombre"], "Error": e["error"]} for e in resultado_ejec["errores"]],
            }
        else:
            st.session_state["mensaje_exito_liquidacion"] = f"✅ Liquidación ejecutada con éxito. {_cl.contar_registros_liquidacion(int(periodo['id']))} registros guardados en el periodo para {resultado_ejec['empleados_procesados']} empleados."
        st.rerun()
# ============================================================
# SECCIÓN: VISTA PREVIA
# ============================================================
else:
    if str(periodo.get("tipo_proceso") or "") == "Nómina de Prestaciones Sociales":
        import liquidacion_final as _lfv
        _lfv.vista_previa(st, periodo, servidores_df)
        st.stop()
    conceptos_permitidos_vp = {
        "Nómina Global": ["AB", "PTS", "PTN", "RPC", "BSP", "BD", "VAC", "PV", "BR", "CESAN", "PR", "SALUD", "PENSION", "FSP", "ARL", "CCF", "ICBF", "SENA", "LNR", "LIBRANZA", "COOP", "SINDICAL", "EMBARGO", "RETENCION", "OTRAS_NOV", "INCAPACIDAD", "LPL"],
        "Nómina Adicional": ["AB", "PTS", "PTN", "RPC", "BSP", "VAC", "PV", "BR", "CESAN", "PR", "SALUD", "PENSION", "FSP", "ARL", "CCF", "ICBF", "SENA", "LNR", "LIBRANZA", "COOP", "SINDICAL", "EMBARGO", "RETENCION", "OTRAS_NOV", "INCAPACIDAD", "LPL"],
        "Nómina Prima de Servicios": ["PS", "LIBRANZA_PS"],
        "Nómina Prima de Navidad": ["PN", "LIBRANZA_PN", "RETENCION_PN"],
        "Nómina de Prestaciones Sociales": [],
        "Nómina de Retroactivo": [],
    }.get(periodo.get("tipo_proceso"), [])

    secciones = []

    # ============================================================
    # CÁLCULOS (sin agregar a "secciones" todavía)
    # ============================================================

    filas_ab = []
    for _, emp in servidores_df.iterrows():
        resultado_ab = calcular_asignacion_basica(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_ab["aplica"]:
            filas_ab.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Días Trabajados": resultado_ab["dias_trabajados"],
                "Valor AB": f"${formatear_valor(resultado_ab['valor'])}",
            })

    filas_pts = []
    filas_rpc = []
    if "PTS" in conceptos_permitidos_vp or "RPC" in conceptos_permitidos_vp:
        for _, emp in servidores_df.iterrows():
            salario = float(emp["asignacion_basica"] or 0)
            resultado_pts = calcular_prima_tecnica(emp["cedula"], salario, "Prima Técnica Salarial", fecha_inicio_periodo, fecha_fin_periodo)
            resultado_ptn = calcular_prima_tecnica(emp["cedula"], salario, "Prima Técnica No Salarial", fecha_inicio_periodo, fecha_fin_periodo)
            resultado_rpc = calcular_prima_tecnica(emp["cedula"], salario, "Prima de Coordinación", fecha_inicio_periodo, fecha_fin_periodo)
            if resultado_pts["tiene_novedad"] or resultado_ptn["tiene_novedad"]:
                filas_pts.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "PTS %": resultado_pts["porcentaje"], "PTS Días": resultado_pts["dias_trabajados"],
                    "PTS Valor": f"${formatear_valor(resultado_pts['valor'])}",
                    "PTN %": resultado_ptn["porcentaje"], "PTN Días": resultado_ptn["dias_trabajados"],
                    "PTN Valor": f"${formatear_valor(resultado_ptn['valor'])}",
                })
            if resultado_rpc["tiene_novedad"] and resultado_rpc["valor"]:
                filas_rpc.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "RPC %": resultado_rpc["porcentaje"], "RPC Días": resultado_rpc["dias_trabajados"],
                    "RPC Valor": f"${formatear_valor(resultado_rpc['valor'])}",
                })

    filas_bsp = []
    for _, emp in servidores_df.iterrows():
        resultado_bsp = calcular_bsp(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_bsp["aplica"] and not resultado_bsp.get("error"):
            filas_bsp.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Fecha de Causación": resultado_bsp["fecha_causacion"],
                "Base (Salario + PTS)": f"${formatear_valor(resultado_bsp['base'])}",
                "% Aplicado": resultado_bsp["porcentaje"], "Días": resultado_bsp.get("dias", 360),
                "Valor BSP": f"${formatear_valor(resultado_bsp['valor'])}",
            })

    filas_bd = []
    for _, emp in servidores_df.iterrows():
        resultado_bd = __import__("core_liquidacion").calcular_bonificacion_direccion(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_bd["aplica"]:
            filas_bd.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Asignación Básica": f"${formatear_valor(resultado_bd['salario'])}",
                "PTS": f"${formatear_valor(resultado_bd['pts'])}", "PTN": f"${formatear_valor(resultado_bd['ptn'])}",
                "Meses Completos": resultado_bd["meses"], "Días": resultado_bd["dias"],
                "Valor BD": f"${formatear_valor(resultado_bd['valor'])}",
            })

    filas_ps = []
    for _, emp in servidores_df.iterrows():
        resultado_ps = calcular_prima_servicios(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_ps["aplica"]:
            filas_ps.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Causación Desde": resultado_ps["inicio_causacion"], "Causación Hasta": resultado_ps["fin_causacion"],
                "Días Causados": resultado_ps["dias_causados"],
                "Doceava BSP": f"${formatear_valor(resultado_ps['doceava_bsp'])}",
                "Valor PS": f"${formatear_valor(resultado_ps['valor'])}",
            })

    filas_pv2 = []
    for _, emp in servidores_df.iterrows():
        resultado_pv = calcular_prima_vacaciones(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_pv["aplica"]:
            filas_pv2.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Inicio de Vacaciones": resultado_pv["fecha_vacacion"],
                "Fin de Vacaciones": fechas_vacacion(emp["cedula"], resultado_pv["fecha_vacacion"])[0],
                "Fecha de Retorno": fechas_vacacion(emp["cedula"], resultado_pv["fecha_vacacion"])[1],
                "Valor PV": f"${formatear_valor(resultado_pv['valor'])}",
            })

    filas_sv = []
    for _, emp in servidores_df.iterrows():
        resultado_sv = calcular_sueldo_vacaciones(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_sv["aplica"]:
            filas_sv.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Inicio de Vacaciones": resultado_sv["fecha_vacacion"],
                "Fin de Vacaciones": fechas_vacacion(emp["cedula"], resultado_sv["fecha_vacacion"])[0],
                "Fecha de Retorno": fechas_vacacion(emp["cedula"], resultado_sv["fecha_vacacion"])[1],
                "Días Calendario": resultado_sv["dias_calendario"],
                "Valor Sueldo Vacaciones": f"${formatear_valor(resultado_sv['valor'])}",
            })

    filas_br = []
    for _, emp in servidores_df.iterrows():
        resultado_br = calcular_bonificacion_recreacion(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_br["aplica"]:
            filas_br.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Inicio de Vacaciones": resultado_br["fecha_vacacion"],
                "Fin de Vacaciones": fechas_vacacion(emp["cedula"], resultado_br["fecha_vacacion"])[0],
                "Fecha de Retorno": fechas_vacacion(emp["cedula"], resultado_br["fecha_vacacion"])[1],
                "Valor BR": f"${formatear_valor(resultado_br['valor'])}",
            })

    filas_pn = []
    for _, emp in servidores_df.iterrows():
        resultado_pn = calcular_prima_navidad(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_pn["aplica"]:
            filas_pn.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Causación Desde": resultado_pn["inicio_causacion"], "Causación Hasta": resultado_pn["fin_causacion"],
                "Días Causados": resultado_pn["dias_causados"],
                "Doceava BSP": f"${formatear_valor(resultado_pn['doceava_bsp'])}",
                "Doceava PS": f"${formatear_valor(resultado_pn['doceava_ps'])}",
                "Doceava PV": f"${formatear_valor(resultado_pn['doceava_pv'])}",
                "Valor PN": f"${formatear_valor(resultado_pn['valor'])}",
            })

    filas_pr = []
    for _, emp in servidores_df.iterrows():
        resultado_pr = calcular_permiso_remunerado(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_pr["aplica"]:
            filas_pr.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Días": resultado_pr["dias_total"],
                "Valor Nómina/Parafiscales": f"${formatear_valor(resultado_pr['valor_nomina'])}",
                "Valor Seguridad Social (IBC)": f"${formatear_valor(resultado_pr['valor_seg_social'])}",
            })

    filas_lpl = []
    import core_liquidacion as _cl_lpl
    for _, emp in servidores_df.iterrows():
        resultado_lpl = _cl_lpl.calcular_licencia_luto(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_lpl["aplica"]:
            for lin in resultado_lpl["lineas"]:
                filas_lpl.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": lin["codigo_ausencia"], "Días Calendario": lin["dias"],
                    "Valor Licencia por Luto": f"${formatear_valor(lin['valor'])}",
                })

    filas_cesan = []
    for _, emp in servidores_df.iterrows():
        resultado_cesan = calcular_cesantias(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_cesan["aplica"]:
            filas_cesan.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Salario del Mes": f"${formatear_valor(resultado_cesan['salario_mes'])}",
                "PTS del Mes": f"${formatear_valor(resultado_cesan['valor_pts_mes'])}",
                "BSP del Mes": f"${formatear_valor(resultado_cesan['valor_bsp_mes'])}",
                "PS del Mes": f"${formatear_valor(resultado_cesan['valor_ps_mes'])}",
                "PV del Mes": f"${formatear_valor(resultado_cesan['valor_pv_mes'])}",
                "PN del Mes": f"${formatear_valor(resultado_cesan['valor_pn_mes'])}",
                "Valor Cesantías": f"${formatear_valor(resultado_cesan['valor'])}",
            })

    filas_lnr = []
    for _, emp in servidores_df.iterrows():
        resultado_lnr = calcular_licencia_no_remunerada(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_lnr["aplica"]:
            for nov in resultado_lnr["novedades"]:
                filas_lnr.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Fecha Liquidación Inicial": nov["fecha_liquidacion_inicial"],
                    "Fecha Liquidación Final": nov["fecha_liquidacion_final"],
                    "Días Hábiles": nov["dias_habiles"], "Días Calendario": nov["dias_calendario"],
                    "Valor a Liquidar": "$0",
                })

    filas_libranza = []
    for _, emp in servidores_df.iterrows():
        resultado_lib = calcular_libranzas(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_lib["aplica"]:
            for nov in resultado_lib["novedades"]:
                filas_libranza.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"], "Línea": nov["linea"], "Banco/Cooperativa": nov["banco"],
                    "N° Crédito": nov["numero_credito"], "Valor": f"${formatear_valor(nov['valor'])}",
                })

    filas_lib_ps = []
    for _, emp in servidores_df.iterrows():
        resultado_lib_ps = calcular_libranza_ps(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_lib_ps["aplica"]:
            for nov in resultado_lib_ps["novedades"]:
                filas_lib_ps.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"], "Línea": nov["linea"], "Banco/Cooperativa": nov["banco"],
                    "N° Crédito": nov["numero_credito"], "Valor": f"${formatear_valor(nov['valor'])}",
                })

    filas_lib_pn = []
    for _, emp in servidores_df.iterrows():
        resultado_lib_pn = calcular_libranza_pn(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_lib_pn["aplica"]:
            for nov in resultado_lib_pn["novedades"]:
                filas_lib_pn.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"], "Línea": nov["linea"], "Banco/Cooperativa": nov["banco"],
                    "N° Crédito": nov["numero_credito"], "Valor": f"${formatear_valor(nov['valor'])}",
                })

    filas_coop = []
    filas_sindical = []
    for _, emp in servidores_df.iterrows():
        resultado_coop = calcular_cooperativa(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_coop["aplica"]:
            for nov in resultado_coop["novedades"]:
                filas_coop.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"], "Entidad": nov["entidad"], "Valor": f"${formatear_valor(nov['valor'])}",
                })
        resultado_sindical = calcular_sindical(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_sindical["aplica"]:
            for nov in resultado_sindical["novedades"]:
                filas_sindical.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"], "Valor": f"${formatear_valor(nov['valor'])}",
                })

    filas_otras_nov = []
    for _, emp in servidores_df.iterrows():
        resultado_otras = calcular_otras_novedades_periodicas(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_otras["aplica"]:
            for nov in resultado_otras["novedades"]:
                filas_otras_nov.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"],
                    "Novedad": nov.get("novedad_calculada") or nov.get("concepto") or "—",
                    "_Concepto": nov.get("concepto") or "Otras Novedades Periódicas",
                    "Valor": f"${formatear_valor(nov['valor'])}",
                })

    filas_embargo = []
    for _, emp in servidores_df.iterrows():
        resultado_emb = calcular_embargos(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_emb["aplica"] and not resultado_emb.get("error"):
            for nov in resultado_emb["novedades"]:
                filas_embargo.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_novedad"], "N° Proceso": nov["numero_proceso"], "Demandante": nov["demandante"],
                    "Base Aplicada": nov["base_embargo"], "% Juzgado": nov["porcentaje"],
                    "Base Neta": f"${formatear_valor(nov['base_neta'])}",
                    "Monto a Embargar": f"${formatear_valor(nov['monto_embargar'])}",
                    "Acumulado Previo": f"${formatear_valor(nov['acumulado_previo'])}",
                    "Valor Este Periodo": f"${formatear_valor(nov['valor'])}",
                    "Saldo Restante": f"${formatear_valor(nov['saldo_restante_despues'])}",
                })

    filas_salud = []
    filas_pension = []
    filas_fsp = []
    for _, emp in servidores_df.iterrows():
        resultado_salud = calcular_salud(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_salud["aplica"]:
            if resultado_salud.get("error"):
                st.error(f"⛔ {emp['nombres']} {emp['apellidos']}: {resultado_salud['error']}")
            else:
                filas_salud.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "IBC": f"${formatear_valor(resultado_salud['ibc'])}",
                    "Total (12,5%)": f"${formatear_valor(resultado_salud['valor_total'])}",
                    "Empleado (4%)": f"${formatear_valor(resultado_salud['valor_empleado'])}",
                    "Patrón (8,5%)": f"${formatear_valor(resultado_salud['valor_patron'])}",
                })

        resultado_pension = calcular_pension(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_pension["aplica"] and not resultado_pension.get("error"):
            filas_pension.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "IBC": f"${formatear_valor(resultado_pension['ibc'])}",
                "Total (16%)": f"${formatear_valor(resultado_pension['valor_total'])}",
                "Empleado (4%)": f"${formatear_valor(resultado_pension['valor_empleado'])}",
                "Patrón (12%)": f"${formatear_valor(resultado_pension['valor_patron'])}",
            })

        resultado_fsp = calcular_fsp(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_fsp["aplica"] and not resultado_fsp.get("error"):
            filas_fsp.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "IBC": f"${formatear_valor(resultado_fsp['ibc'])}",
                "IBC en SMMLV": resultado_fsp["ibc_en_smmlv"],
                "% Aplicado": resultado_fsp["porcentaje_total"],
                "Solidaridad": f"${formatear_valor(resultado_fsp['valor_solidaridad'])}",
                "Subsistencia": f"${formatear_valor(resultado_fsp['valor_subsistencia'])}",
                "Valor Total FSP": f"${formatear_valor(resultado_fsp['valor'])}",
            })

    filas_retencion = []
    filas_afc = []
    filas_avfp = []
    filas_dependientes = []
    filas_intereses = []
    filas_medicina = []
    for _, emp in servidores_df.iterrows():
        resultado_ret = calcular_retencion_fuente(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_ret["aplica"] and not resultado_ret.get("error") and resultado_ret.get("total_ingresos_laborales"):
            nombre_emp = f"{emp['nombres']} {emp['apellidos']}"
            porcentaje_mostrar = f"{resultado_ret.get('porcentaje_proc2', 0)}%" if resultado_ret["procedimiento"] == "Procedimiento 2" else "—"
            filas_retencion.append({
                "Cédula": emp["cedula"], "Nombre": nombre_emp,
                "Procedimiento": resultado_ret["procedimiento"],
                "% Retención (Proc. 2)": porcentaje_mostrar,
                "Ingresos Laborales": f"${formatear_valor(resultado_ret['total_ingresos_laborales'])}",
                "Ingresos No Constitutivos": f"${formatear_valor(resultado_ret.get('total_no_constitutivos', 0))}",
                "Ded. Intereses Vivienda": f"${formatear_valor(resultado_ret.get('valor_intereses_aplicado', 0))}",
                "Ded. Dependientes": f"${formatear_valor(resultado_ret.get('valor_dependientes_aplicado', 0))}",
                "Ded. Medicina Prepagada": f"${formatear_valor(resultado_ret.get('valor_medicina_aplicado', 0))}",
                "AFC": f"${formatear_valor(resultado_ret.get('total_afc', 0))}",
                "AVFP": f"${formatear_valor(resultado_ret.get('total_avfp', 0))}",
                "Base Retención": f"${formatear_valor(resultado_ret['base_retencion'])}",
                "Valor Retención": f"${formatear_valor(resultado_ret['valor'])}",
            })
            for det_afc in resultado_ret.get("detalle_afc", []):
                filas_afc.append({
                    "Cédula": emp["cedula"], "Nombre": nombre_emp, "Banco (AFC)": det_afc["entidad"],
                    "N° Cuenta": det_afc["numero_cuenta"], "Valor AFC": f"${formatear_valor(det_afc['valor'])}",
                })
            for det_avfp in resultado_ret.get("detalle_avfp", []):
                filas_avfp.append({
                    "Cédula": emp["cedula"], "Nombre": nombre_emp, "Fondo de Pensiones (AVFP)": det_avfp["entidad"],
                    "N° Cuenta": det_avfp["numero_cuenta"], "Valor AVFP": f"${formatear_valor(det_avfp['valor'])}",
                })
            if resultado_ret.get("valor_dependientes_aplicado", 0) > 0:
                filas_dependientes.append({"Cédula": emp["cedula"], "Nombre": nombre_emp, "Deducción por Dependientes": f"${formatear_valor(resultado_ret['valor_dependientes_aplicado'])}"})
            if resultado_ret.get("valor_intereses_aplicado", 0) > 0:
                filas_intereses.append({"Cédula": emp["cedula"], "Nombre": nombre_emp, "Deducción Intereses de Vivienda": f"${formatear_valor(resultado_ret['valor_intereses_aplicado'])}"})
            if resultado_ret.get("valor_medicina_aplicado", 0) > 0:
                filas_medicina.append({"Cédula": emp["cedula"], "Nombre": nombre_emp, "Deducción Medicina Prepagada": f"${formatear_valor(resultado_ret['valor_medicina_aplicado'])}"})

    filas_ret_pn = []
    for _, emp in servidores_df.iterrows():
        resultado_ret_pn = calcular_retencion_pn(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_ret_pn["aplica"] and not resultado_ret_pn.get("error"):
            filas_ret_pn.append({
                "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                "Procedimiento": resultado_ret_pn["procedimiento"],
                "Valor PN": f"${formatear_valor(resultado_ret_pn['valor_pn'])}",
                "Valor Retención PN": f"${formatear_valor(resultado_ret_pn['valor'])}",
            })

    filas_arl = []
    filas_ccf = []
    filas_icbf = []
    filas_sena = []
    for _, emp in servidores_df.iterrows():
        for codigo, funcion, lista_destino, etiqueta in [
            ("ARL", calcular_arl, filas_arl, "ARL"),
            ("CCF", calcular_ccf, filas_ccf, "CCF"),
            ("ICBF", calcular_icbf, filas_icbf, "ICBF"),
            ("SENA", calcular_sena, filas_sena, "SENA"),
        ]:
            resultado = funcion(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
            if resultado["aplica"] and not resultado.get("error"):
                lista_destino.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "IBC": f"${formatear_valor(resultado['ibc'])}",
                    "Porcentaje": resultado["porcentaje"],
                    f"Valor {etiqueta}": f"${formatear_valor(resultado['valor'])}",
                })
            elif codigo == "ARL" and not resultado.get("error"):
                # Sin ARL: igual se muestra la línea en $0
                lista_destino.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "IBC": f"${formatear_valor(resultado.get('ibc') or 0)}",
                    "Porcentaje": resultado.get("porcentaje") or 0,
                    "Valor ARL": "$0",
                })

    # ============================================================
    # ORDEN FINAL: DEVENGOS → DEDUCCIONES → DEDUCCIONES DE LEY → APORTES PATRONALES
    # ============================================================
    filas_anticipo_ss = []
    filas_anticipo_lib = []
    filas_anticipo_otros = []
    if "VAC" in conceptos_permitidos_vp:
        for _, emp in servidores_df.iterrows():
            nombre_emp_ant = f"{emp['nombres']} {emp['apellidos']}"
            res_ant_ss = calcular_anticipo_seguridad_social_vacaciones(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
            if res_ant_ss.get("aplica"):
                if res_ant_ss.get("error"):
                    st.error(f"⛔ {nombre_emp_ant}: {res_ant_ss['error']}")
                else:
                    for lin in res_ant_ss["lineas"]:
                        filas_anticipo_ss.append({
                            "Cédula": emp["cedula"], "Nombre": nombre_emp_ant,
                            "Anticipo N°": lin["indice"], "Mes Real": lin["anio_mes"], "Días": lin["dias"],
                            "IBC Prorrateado": f"${formatear_valor(lin['ibc_prorrateado'])}",
                            "Salud Anticipada": f"${formatear_valor(lin['salud'])}",
                            "Pensión Anticipada": f"${formatear_valor(lin['pension'])}",
                            "FSP Anticipado": f"${formatear_valor(lin['fsp'])}",
                        })
            res_ant_ded = calcular_anticipo_deducciones_periodicas_vacaciones(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
            if res_ant_ded.get("aplica"):
                for lin in res_ant_ded["lineas"]:
                    fila_ant = {
                        "Cédula": emp["cedula"], "Nombre": nombre_emp_ant,
                        "Anticipo N°": lin["indice"], "Mes Real": lin["anio_mes"],
                        **({"Código Libranza": lin["codigo"]} if lin.get("codigo") else {}), "Concepto": lin.get("descripcion") or lin["concepto"], "Valor": f"${formatear_valor(lin['valor'])}",
                    }
                    if str(lin["concepto"]).startswith("LIBRANZA_"):
                        filas_anticipo_lib.append(fila_ant)
                    else:
                        filas_anticipo_otros.append(fila_ant)
                        
    # --- DEVENGOS ---
    if filas_ab and "AB" in conceptos_permitidos_vp:
        secciones.append(("Asignación Básica (AB)", None, pd.DataFrame(filas_ab)))
    if filas_pts and "PTS" in conceptos_permitidos_vp:
        secciones.append(("Prima Técnica Salarial y No Salarial", None, pd.DataFrame(filas_pts)))
    if filas_rpc and "RPC" in conceptos_permitidos_vp:
        secciones.append(("Reconocimiento por Coordinación (RPC)", None, pd.DataFrame(filas_rpc)))
    if filas_bd and "BD" in conceptos_permitidos_vp:
        secciones.append(("Bonificación de Dirección (BD)", None, pd.DataFrame(filas_bd)))
    if filas_bsp and "BSP" in conceptos_permitidos_vp:
        secciones.append(("Bonificación por Servicios Prestados (BSP)", None, pd.DataFrame(filas_bsp)))
    if filas_ps and "PS" in conceptos_permitidos_vp:
        secciones.append(("Prima de Servicios (PS)", None, pd.DataFrame(filas_ps)))
    if filas_pv2 and "PV" in conceptos_permitidos_vp:
        secciones.append(("Prima de Vacaciones (PV)", None, pd.DataFrame(filas_pv2)))
    if filas_sv and "VAC" in conceptos_permitidos_vp:
        secciones.append(("Sueldo de Vacaciones (VAC)", None, pd.DataFrame(filas_sv)))
    if filas_br and "BR" in conceptos_permitidos_vp:
        secciones.append(("Bonificación Especial de Recreación (BR)", None, pd.DataFrame(filas_br)))
    if filas_pn and "PN" in conceptos_permitidos_vp:
        secciones.append(("Prima de Navidad (PN)", None, pd.DataFrame(filas_pn)))
    if filas_pr and "PR" in conceptos_permitidos_vp:
        secciones.append(("Permiso Remunerado (PR)", None, pd.DataFrame(filas_pr)))
    if filas_lpl and "LPL" in conceptos_permitidos_vp:
        secciones.append(("Licencia por Luto (LPL)", None, pd.DataFrame(filas_lpl)))

    # --- DEDUCCIONES ---
    if filas_lnr and "LNR" in conceptos_permitidos_vp:
        secciones.append(("Licencia No Remunerada (LNR)", None, pd.DataFrame(filas_lnr)))
    filas_incapacidad = []
    for _, emp in servidores_df.iterrows():
        resultado_inc = calcular_incapacidad(emp["cedula"], fecha_inicio_periodo, fecha_fin_periodo)
        if resultado_inc["aplica"]:
            for nov in resultado_inc["novedades"]:
                filas_incapacidad.append({
                    "Cédula": emp["cedula"], "Nombre": f"{emp['nombres']} {emp['apellidos']}",
                    "Código": nov["codigo_ausencia"], "Concepto": nov["codigo_concepto"],
                    "Inicio Real": nov.get("fecha_inicial_real", ""), "Fin Real": nov.get("fecha_final_real", ""),
                    "Inicio Liquidación": nov.get("fecha_liq_inicial", ""), "Fin Liquidación": nov.get("fecha_liq_final", ""),
                    "Días": nov["dias"], "Valor": f"${formatear_valor(nov['valor'])}",
                })
    filas_licencias_mp = [_f for _f in filas_incapacidad if _f.get("Concepto") in ("LM", "LP")]
    filas_incapacidad = [_f for _f in filas_incapacidad if _f.get("Concepto") not in ("LM", "LP")]
    _filas_lm = [_f for _f in filas_licencias_mp if _f.get("Concepto") == "LM"]
    _filas_lp = [_f for _f in filas_licencias_mp if _f.get("Concepto") == "LP"]
    if _filas_lm and "INCAPACIDAD" in conceptos_permitidos_vp:
        secciones.append(("Licencia de Maternidad (LM)", None, pd.DataFrame(_filas_lm)))
    if _filas_lp and "INCAPACIDAD" in conceptos_permitidos_vp:
        secciones.append(("Licencia de Paternidad (LP)", None, pd.DataFrame(_filas_lp)))
    if filas_incapacidad and "INCAPACIDAD" in conceptos_permitidos_vp:
        secciones.append(("Incapacidades", None, pd.DataFrame(filas_incapacidad)))
    if filas_libranza and "LIBRANZA" in conceptos_permitidos_vp:
        secciones.append(("Libranza / Préstamo", None, pd.DataFrame(filas_libranza)))
    if filas_anticipo_lib:
        secciones.append(("Anticipos de Libranza por Vacaciones", None, pd.DataFrame(filas_anticipo_lib)))
    if filas_lib_ps and "LIBRANZA_PS" in conceptos_permitidos_vp:
        secciones.append(("Libranza - Descuento Único en Prima de Servicios", None, pd.DataFrame(filas_lib_ps)))
    if filas_lib_pn and "LIBRANZA_PN" in conceptos_permitidos_vp:
        secciones.append(("Libranza - Descuento Único en Prima de Navidad", None, pd.DataFrame(filas_lib_pn)))
    if filas_coop and "COOP" in conceptos_permitidos_vp:
        secciones.append(("Aporte a Cooperativa", None, pd.DataFrame(filas_coop)))
    if filas_sindical and "SINDICAL" in conceptos_permitidos_vp:
        secciones.append(("Cuota Sindical", None, pd.DataFrame(filas_sindical)))
    if filas_otras_nov and "OTRAS_NOV" in conceptos_permitidos_vp:
        _df_on = pd.DataFrame(filas_otras_nov)
        for _conc, _dfc in _df_on.groupby("_Concepto", sort=True):
            secciones.append((str(_conc), None, _dfc.drop(columns=["_Concepto"]).reset_index(drop=True)))
    if filas_embargo and "EMBARGO" in conceptos_permitidos_vp:
        secciones.append(("Embargo", None, pd.DataFrame(filas_embargo)))
    if filas_afc and "RETENCION" in conceptos_permitidos_vp:
        secciones.append(("AFC (Renta Exenta)", None, pd.DataFrame(filas_afc)))
    if filas_avfp and "RETENCION" in conceptos_permitidos_vp:
        secciones.append(("AVFP (Renta Exenta)", None, pd.DataFrame(filas_avfp)))
    if filas_anticipo_otros:
        secciones.append(("Anticipos de Otras Deducciones Periódicas por Vacaciones (Cooperativa, Sindical, Otras, AFC/AVFP)", None, pd.DataFrame(filas_anticipo_otros)))

    # --- DEDUCCIONES DE LEY ---
    if filas_salud and "SALUD" in conceptos_permitidos_vp:
        secciones.append(("Salud (Empleado y Patrón)", None, pd.DataFrame(filas_salud)))
    if filas_pension and "PENSION" in conceptos_permitidos_vp:
        secciones.append(("Pensión (Empleado y Patrón)", None, pd.DataFrame(filas_pension)))
    if filas_fsp and "FSP" in conceptos_permitidos_vp:
        secciones.append(("Fondo de Solidaridad y Subsistencia (FSP)", None, pd.DataFrame(filas_fsp)))
    if filas_anticipo_ss:
        secciones.append(("Anticipos de Seguridad Social por Vacaciones (Salud, Pensión, FSP)", None, pd.DataFrame(filas_anticipo_ss)))
    if filas_dependientes and "RETENCION" in conceptos_permitidos_vp:
        secciones.append(("Deducción por Dependientes", None, pd.DataFrame(filas_dependientes)))
    if filas_intereses and "RETENCION" in conceptos_permitidos_vp:
        secciones.append(("Deducción por Intereses de Vivienda", None, pd.DataFrame(filas_intereses)))
    if filas_medicina and "RETENCION" in conceptos_permitidos_vp:
        secciones.append(("Deducción por Medicina Prepagada", None, pd.DataFrame(filas_medicina)))
    if filas_retencion and "RETENCION" in conceptos_permitidos_vp:
        secciones.append(("Retención en la Fuente", None, pd.DataFrame(filas_retencion)))
    if filas_ret_pn and "RETENCION_PN" in conceptos_permitidos_vp:
        secciones.append(("Retención sobre Prima de Navidad", None, pd.DataFrame(filas_ret_pn)))

    # --- APORTES PATRONALES ---
        # --- APORTES PATRONALES ---
    if filas_arl and "ARL" in conceptos_permitidos_vp:
        secciones.append(("ARL (Aporte Patronal)", None, pd.DataFrame(filas_arl)))
    if filas_ccf and "CCF" in conceptos_permitidos_vp:
        secciones.append(("Caja de Compensación Familiar (Aporte Patronal)", None, pd.DataFrame(filas_ccf)))
    if filas_icbf and "ICBF" in conceptos_permitidos_vp:
        secciones.append(("ICBF (Aporte Patronal)", None, pd.DataFrame(filas_icbf)))
    if filas_sena and "SENA" in conceptos_permitidos_vp:
        secciones.append(("SENA (Aporte Patronal)", None, pd.DataFrame(filas_sena)))
    if filas_cesan and "CESAN" in conceptos_permitidos_vp:
        secciones.append(("Cesantías (CESAN)", None, pd.DataFrame(filas_cesan)))

    if not secciones:
        st.info("Ningún concepto tiene novedades para liquidar en este proceso.")
    else:
        for i, (titulo, caption_texto, df_seccion) in enumerate(secciones):
            if i > 0:
                st.markdown("---")
            st.markdown(f"#### 🔎 {titulo} — Total de registros: {len(df_seccion)}")
            if caption_texto:
                st.caption(caption_texto)
            st.dataframe(df_seccion, use_container_width=True, hide_index=True)