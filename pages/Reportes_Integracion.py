import pandas as pd
import streamlit as st
from datetime import date

import core_liquidacion as _cl
import integracion_erp as ie

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

ie.preparar_tablas()
st.title("🔗 Reportes Integración")
if st.session_state.get("ri_toast"):
    st.toast(st.session_state.pop("ri_toast"), icon="✅")
st.caption("Archivos para la integración con contabilidad (ERP).")
with st.expander("📬 Estado de lo enviado a Financiera (simulado)"):
    try:
        import financiera_sim as _fs0
        _fs0.mostrar_estado_envios()
    except Exception as _e0:
        st.caption("Simulador de Financiera no disponible: %s" % _e0)

if st.session_state.get("ri_ok"):
    st.success(st.session_state.pop("ri_ok"))

con = _cl.conectar()
periodos = pd.read_sql_query("SELECT id, codigo_proceso, nombre_proceso, tipo_proceso, fecha_inicial, fecha_final FROM mes_liquidar ORDER BY fecha_inicial DESC, id DESC", con)
liquidados = {r[0] for r in con.execute("SELECT DISTINCT periodo_id FROM nomina_liquidada").fetchall()}
con.close()
periodos["_fd"] = pd.to_datetime(periodos["fecha_final"], errors="coerce")
periodos = periodos[periodos["_fd"].notna() & (periodos["id"].isin(liquidados) | (st.session_state.get("ri_rep") == "Integración provisiones"))]
if periodos.empty:
    st.info("Aún no hay nóminas liquidadas.")
    st.stop()

reporte = st.selectbox("Reporte", ["Integración nómina", "Integración patronales", "Integración terceros", "Integración provisiones"], key="ri_rep")
c1, c2 = st.columns(2)
anios = sorted({int(a) for a in periodos["_fd"].dt.year}, reverse=True)
anio = c1.selectbox("Año", anios, key="ri_anio")
meses = sorted({int(m) for m in periodos[periodos["_fd"].dt.year == anio]["_fd"].dt.month})
mes = c2.selectbox("Mes", meses, index=len(meses) - 1, format_func=lambda m: MESES[m - 1], key="ri_mes")
pm = periodos[(periodos["_fd"].dt.year == anio) & (periodos["_fd"].dt.month == mes)]
opc = {}
for _, r in pm.iterrows():
    etq = str(r["nombre_proceso"] or "").strip() or ("Periodo " + str(r["id"]))
    if etq in opc:
        etq += " (" + str(r["codigo_proceso"]) + ")"
    opc[etq] = int(r["id"])
sel = st.selectbox("Periodo", list(opc.keys()), index=0 if len(opc) == 1 else None, placeholder="Seleccione un periodo", key="ri_per")
def _volver_ri():
    for _k in ("ri_res", "rt_res", "ri_ok"):
        st.session_state.pop(_k, None)
    st.session_state["ri_per"] = None


if sel:
    st.button("⬅️ Volver", on_click=_volver_ri, key="ri_volver")
fecha = st.date_input("Fecha de transacción (TransDate)", value=date.today(), format="YYYY-MM-DD", key="ri_fecha")

if reporte == "Integración terceros":
    import integracion_terceros as _it
    _it.mostrar(opc.get(sel) if sel else None, sel, fecha)
    st.stop()

if reporte not in ("Integración nómina", "Integración patronales", "Integración provisiones"):
    st.info("Este reporte se construirá en una siguiente etapa. Por ahora están disponibles Integración nómina, patronales y provisiones.")
    st.stop()
def _orden_integracion(rep, per_id, etq_p, fecha_p):
    # Orden: terceros (si existen) -> nómina -> patronales -> provisiones.
    # Cada paso exige que Financiera haya APROBADO el anterior. Devuelve el texto del error o "".
    con_o = _cl.conectar()
    u = con_o.execute("SELECT MAX(fecha_ejecucion) FROM nomina_liquidada WHERE periodo_id=?", (int(per_id),)).fetchone()
    con_o.close()
    ult = str((u or [""])[0] or "")[:16]
    if ult:
        try:
            import datetime as _d0
            _seg = (_d0.datetime.now() - _d0.datetime.utcnow()).total_seconds()
            _off = _d0.timedelta(hours=round(_seg / 3600))
            ult = (_d0.datetime.strptime(ult, "%Y-%m-%d %H:%M") + _off).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    try:
        import financiera_sim as _fo
        _l = _fo.lotes()
    except Exception:
        _l = None

    def _ultimo(nombre_rep):
        if _l is None:
            return None
        x = _l[(_l["reporte"] == nombre_rep) & (_l["periodo"].astype(str).str.strip() == str(etq_p).strip())]
        x = x[x["fecha_envio"].astype(str).str.replace("/", "-").str[:16] >= ult]
        return None if x.empty else str(x.iloc[0]["estado"])

    def _exigir(nombre_rep, texto):
        est = _ultimo(nombre_rep)
        if est is None:
            return "Primero debe completar %s y recibir el aprobado de Financiera. El orden es: terceros (si existen), nómina, patronales y provisiones." % texto
        if est == "Devuelto":
            return "Financiera devolvió %s. Corríjala y vuelva a integrarla antes de continuar." % texto
        if est != "Aprobado":
            return "%s está pendiente de aprobación en Financiera (estado: %s). Podrá continuar cuando Financiera la apruebe." % (texto[0].upper() + texto[1:], est)
        return ""

    # Control 1: un periodo cerrado ya no admite integraciones.
    try:
        _c2 = _cl.conectar()
        _fe = _c2.execute("SELECT COALESCE(estado,'') FROM mes_liquidar WHERE id=?", (int(per_id),)).fetchone()
        _c2.close()
        if _fe and str(_fe[0]) == "Cerrado":
            return "Proceso ya cerrado. El periodo %s está Cerrado y no admite nuevas integraciones." % etq_p
    except Exception:
        pass
    # Control 2: si Financiera ya aprobó este reporte del periodo, no se integra de nuevo.
    if rep in ("Integración nómina", "Integración patronales", "Integración provisiones") and _ultimo(rep) == "Aprobado":
        return "Este reporte ya fue aprobado por Financiera para %s. No se puede volver a integrar, salvo que Financiera lo devuelva." % etq_p

    if rep == "Integración nómina":
        try:
            import integracion_terceros as _ot
            n = len(_ot.generar_reporte_terceros(per_id, fecha_p, True)[0])
        except Exception:
            n = 0
        if n or _ultimo("Integración terceros") is not None:
            return _exigir("Integración terceros", "la integración de terceros")
        return ""
    if rep == "Integración patronales":
        return _exigir("Integración nómina", "la integración de nómina")
    if rep == "Integración provisiones":
        return _exigir("Integración patronales", "la integración de patronales")
    return ""  # sin bloqueo


if sel is None:
    st.info("Seleccione un periodo para generar el reporte.")
    st.stop()

_bloq_orden = _orden_integracion(reporte, opc[sel], sel, fecha)

b1, b2, _ = st.columns([1, 1, 4])
if b1.button("📄 Generar", type="primary", key="ri_gen"):
    st.session_state.pop("ri_ok", None)
    if reporte == "Integración provisiones":
        import integracion_provisiones as ipr
        df, avisos, res = ipr.generar_reporte_provisiones(opc[sel], fecha)
    elif reporte == "Integración patronales":
        import integracion_patronales as ip
        df, avisos, res = ip.generar_reporte_patronales(opc[sel], fecha)
    else:
        df, avisos, res = ie.generar_reporte_nomina(opc[sel], fecha)
    import integracion_vigencia as _iv
    df, avisos, res = _iv.aplicar_regla_vigencia(df, avisos, res)
    st.session_state["ri_res"] = (df, avisos, res, sel)
    st.session_state["ri_ctx"] = (reporte, sel)
if b2.button("Cancelar", key="ri_can"):
    st.session_state.pop("ri_res", None)
    st.rerun()

if "ri_res" in st.session_state and st.session_state.get("ri_ctx") != (reporte, sel):
    st.session_state.pop("ri_res", None)
if "ri_res" in st.session_state:
    df, avisos, res, etq = st.session_state["ri_res"]
    if df.empty:
        st.warning("El periodo no tiene valores para reportar.")
        st.stop()
    st.toast("Reporte generado correctamente", icon="✅")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Servidores", "{:,}".format(res["servidores"]).replace(",", "."))
    m2.metric("Filas", "{:,}".format(len(df)).replace(",", "."))
    if res.get("tipo") == "PROVISIONES":
        m3.metric("Total provisión del mes", "$ " + "{:,.0f}".format(res["devengos"]).replace(",", "."))
        m4.metric("Conceptos de provisión", str(res.get("conceptos", 0)))
    else:
        m3.metric("Total ingresos (I)", "$ " + "{:,.0f}".format(res["devengos"]).replace(",", "."))
        m4.metric("Total egresos (E)", "$ " + "{:,.0f}".format(res["egresos"]).replace(",", "."))
    if avisos:
        with st.expander("⚠️ Avisos (" + str(len(avisos)) + ")", expanded=True):
            for a in avisos:
                st.write("• " + a)
    if res.get("sin_pago"):
        with st.expander("Servidores sin valores a pagar (no incluidos): " + str(len(res["sin_pago"]))):
            for a in res["sin_pago"]:
                st.write("• " + a)
    st.info("ProcessId de este reporte: **" + res["proceso"] + "**  (no se puede repetir; si ya se envió, el siguiente lleva un punto y consecutivo)")
    if _bloq_orden:
        st.error("⛔ No se puede integrar todavía: " + _bloq_orden)
    _rep_gen = {"PATRONALES": "Integración patronales", "PROVISIONES": "Integración provisiones"}.get(str(res.get("tipo", "NOMINA")), "Integración nómina")
    _desfase = _rep_gen != reporte
    if _desfase:
        st.error("⛔ El reporte generado es «" + _rep_gen + "» pero el seleccionado es «" + reporte + "». Pulse Generar de nuevo con el reporte seleccionado.")
    if st.button("🚀 Integrar", type="primary", disabled=bool(res.get("excede")) or bool(_bloq_orden) or _desfase, key="ri_env"):
        ie.registrar_envio(res["proceso"], etq, res.get("tipo", "NOMINA"))
        try:
            import financiera_sim as _fs
            _lote, _est = _fs.enviar_lote(df, _rep_gen, res["proceso"], etq)
            _msg = "✅ Enviado a Financiera (simulado): ProcessId %s · lote %d · estado: %s." % (res["proceso"], _lote, _est)
        except Exception as _e:
            _msg = "ProcessId %s registrado como enviado, pero no se pudo entregar a Financiera (simulado): %s" % (res["proceso"], _e)
        st.session_state.pop("ri_res", None)
        st.session_state["ri_ok"] = _msg
        st.rerun()
    if res.get("excede"):
        st.error("Hay " + str(res["excede"]) + " valores de Invoice o Numero_doc que superan el límite de caracteres. No se habilita la descarga hasta corregirlos (ver avisos).")
    st.dataframe(df, width="stretch", hide_index=True)
    if res.get("excede"):
        st.stop()
    st.download_button("📥 Descargar Excel", data=(__import__("integracion_provisiones").df_a_excel_bytes(df) if res.get("tipo") == "PROVISIONES" else ie.df_a_excel_bytes(df)),
                       file_name="ERP_" + res.get("tipo", "NOMINA") + "_" + res["proceso"] + ".xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="ri_dl")
