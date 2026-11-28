# -*- coding: utf-8 -*-
from datetime import date, datetime, timedelta
import sqlite3

import pandas as pd
import streamlit as st

import cdp_control as cc
import inicio

cc.preparar_tablas()

if st.session_state.get("pag_inicio") is not None:
    st.page_link(st.session_state["pag_inicio"], label="Volver al inicio", icon=":material/arrow_back:")
st.title("💰 Control de CDP")

vig = st.selectbox("Vigencia (año)", cc.anios_vigencia(date.today().year))
_SEC = ["📊 Reporte CDP", "🧾 Reintegros de incapacidades", "➕ Adiciones y liberaciones"]
st.markdown("<style>"
            ".st-key-cdp_nav div[data-testid='stRadio'] > div {flex-direction: row; gap: 4px; border-bottom: 2px solid #e6e6ef;}"
            ".st-key-cdp_nav div[data-testid='stRadio'] label {background-color: transparent; padding: 8px 20px 10px 20px; border-radius: 0; "
            "border-bottom: 3px solid transparent; margin-bottom: -2px; cursor: pointer;}"
            ".st-key-cdp_nav div[data-testid='stRadio'] label:has(input:checked) {border-bottom: 3px solid #FF4B4B; font-weight: 600;}"
            ".st-key-cdp_nav div[data-testid='stRadio'] label > div:first-child {display: none;}"
            "</style>", unsafe_allow_html=True)


def _ir_reporte():
    st.session_state["cdp_sec"] = _SEC[0]


with st.container(key="cdp_nav"):
    sec = st.radio("Sección", _SEC, horizontal=True, key="cdp_sec", label_visibility="collapsed")
if st.session_state.get("cdp_sec_prev", sec) != sec:
    # Al pasar de una pestaña a otra, los formularios quedan en blanco.
    for _k in ("mov_ver", "re_ver"):
        st.session_state[_k] = st.session_state.get(_k, 0) + 1
    for _k in ("mov_del", "mov_msg", "cdp_msg"):
        st.session_state.pop(_k, None)
st.session_state["cdp_sec_prev"] = sec


def _fecha(s):
    s = str(s or "")
    return "%s/%s/%s" % (s[8:10], s[5:7], s[:4]) if len(s) >= 10 else s


def _fin_trim(anio, q):
    mes = q * 3
    ult = (date(anio + (mes // 12), mes % 12 + 1, 1) - timedelta(days=1))
    return ult


if sec == _SEC[0]:
    modo = st.radio("Tipo de reporte", ["Año completo", "Trimestral / por fechas"], horizontal=True, key="cdp_modo")
    datos = cc.construir(vig)
    if modo != "Año completo":
        q = st.selectbox("Trimestre", [1, 2, 3, 4, 0], key="cdp_q_%s" % vig,
                         format_func=lambda i: ("Trimestre %d" % i) if i else "Otro rango de fechas")
        if q:
            d_ini, d_fin = date(vig, q * 3 - 2, 1), _fin_trim(vig, q)
        else:
            d_ini, d_fin = date(vig, 1, 1), date(vig, 12, 31)
        a, b = st.columns(2)
        f_ini = a.date_input("Fecha inicial del reporte", value=d_ini, format="DD/MM/YYYY", key="cdp_fi_%s_%s" % (vig, q))
        f_fin = b.date_input("Fecha final del reporte", value=d_fin, format="DD/MM/YYYY", key="cdp_ff_%s_%s" % (vig, q))
        if f_ini > f_fin:
            st.warning("La fecha inicial no puede ser mayor que la fecha final.")
            st.stop()
        datos = cc.aplicar_rango(datos, f_ini, f_fin)
        st.caption("Muestra las nóminas cerradas y los reintegros del %s al %s. El saldo por ejecutar se calcula con lo "
                   "ejecutado acumulado desde enero hasta la fecha final." % (_fecha(f_ini), _fecha(f_fin)))
    if not datos["rubros"]:
        st.info("Aún no hay rubros con valor de CDP. Cárguelos en Parámetros de Nómina, pestaña Rubros y CDP.")
    else:
        filas = cc.filas_reporte(datos)
        tot = filas[-1]
        m1, m2, m3 = st.columns(3)
        m1.metric("Valor de CDP nómina", inicio._pesos(tot["valor"]))
        m2.metric("Total ejecutado" + (" en el periodo" if datos.get("rango") else ""), inicio._pesos(tot["ejec"]))
        m3.metric("Saldo por ejecutar", inicio._pesos(tot["saldo"]))

        def _p(v):
            return inicio._pesos(v) if v is not None and abs(v) > 0.5 else ""

        registros = []
        tipos = []
        tint_col = {}
        QT = ["#E8EEFA", "#E8F5E9", "#FFF3E0", "#F3E5F5"]
        QB = ["#1B3F8F", "#2E7D32", "#B26A00", "#6A1B9A"]
        ini_col = set()
        for f in filas:
            nombre = f["desc"]
            if f["tipo"] == "hoja":
                nombre = "      " + nombre
            d = {"Rubro": f["rubro"], "Concepto": nombre, "CDP": f["cdp"], "Fecha CDP": _fecha(f["fecha"]),
                 "Valor inicial": _p(f["inicial"]), "Adiciones": _p(f["adic"]), "Liberaciones": _p(f["lib"]),
                 "Valor total del CDP": _p(f["valor"])}
            for c in datos["columnas"]:
                nom_c = "T%d · %s" % ((c["mes"] - 1) // 3 + 1, c["titulo"].title())
                tint_col[nom_c] = QT[(c["mes"] - 1) // 3]
                if nom_c[:2] not in [k[:2] for k in tint_col if k != nom_c]:
                    ini_col.add(nom_c)
                d[nom_c] = _p(f["v"].get(c["clave"], 0)) if f["tipo"] != "titulo" else ""
            d["Total ejecutado"] = _p(f["ejec"])
            if datos.get("rango"):
                d["Ejecutado acumulado"] = _p(f["acum"])
            d["Valor por ejecutar"] = inicio._pesos(f["saldo"]) if f["saldo"] is not None else ""
            registros.append(d)
            tipos.append(f["tipo"])
        df = pd.DataFrame(registros)

        def _estilo(fila):
            t = tipos[fila.name]
            if t == "titulo":
                return ["background-color:#1B3F8F;color:#FFFFFF;font-weight:700"] * len(fila)
            if t in ("grupo", "subtotal", "total"):
                return ["background-color:#E6EDF7;font-weight:700"] * len(fila)
            base = "color:#666666;font-style:italic" if t == "hoja" else "font-weight:600"
            return [(base + ";background-color:" + tint_col[k] + ";border-right:1px solid #B0B7C3" +
                     (";border-left:3px solid " + QB[int(k[1]) - 1] if k in ini_col else "")) if k in tint_col else base
                    for k in fila.index]

        try:
            import html as _h
            cols_q = [c for c in df.columns if c in tint_col]
            fijas = [c for c in df.columns if c not in tint_col and df.columns.get_loc(c) < df.columns.get_loc(cols_q[0])] if cols_q else list(df.columns)
            finales = [c for c in df.columns if c not in tint_col and c not in fijas]
            H = ["<div style='overflow:auto;max-height:640px;border:2px solid #000'>",
                 "<table style='border-collapse:collapse;font-size:12px;width:max-content;min-width:100%'>", "<thead>"]
            th = "border:1px solid #000;padding:4px 6px;text-align:center;color:#fff;position:sticky;top:0;z-index:2;"
            H.append("<tr>")
            for c in fijas:
                H.append("<th rowspan='2' style='%sbackground:#1B3F8F;min-width:%dpx'>%s</th>" % (th, 330 if c == "Concepto" else 90, _h.escape(c)))
            i = 0
            while i < len(cols_q):
                q = int(cols_q[i][1]) - 1
                j = i
                while j < len(cols_q) and int(cols_q[j][1]) - 1 == q:
                    j += 1
                H.append("<th colspan='%d' style='%sbackground:%s;border-left:4px solid #000;border-right:3px solid #000'>%s TRIMESTRE</th>"
                         % (j - i, th, QB[q], ["PRIMER", "SEGUNDO", "TERCER", "CUARTO"][q]))
                i = j
            for c in finales:
                H.append("<th rowspan='2' style='%sbackground:#1B3F8F;min-width:110px'>%s</th>" % (th, _h.escape(c)))
            H.append("</tr><tr>")
            for c in cols_q:
                q = int(c[1]) - 1
                H.append("<th style='%sbackground:%s;top:28px;min-width:130px;border-left:%s;border-right:2px solid #000'>%s</th>"
                         % (th, QB[q], "4px solid #000" if c in ini_col else "2px solid #000", _h.escape(c[4:])))
            H.append("</tr></thead><tbody>")
            for ix, rec in enumerate(registros):
                t = tipos[ix]
                if t == "titulo":
                    est = "background:#1B3F8F;color:#fff;font-weight:700"
                elif t in ("grupo", "subtotal", "total"):
                    est = "background:#E6EDF7;font-weight:700"
                elif t == "hoja":
                    est = "color:#666;font-style:italic"
                else:
                    est = "font-weight:600"
                H.append("<tr>")
                for c in df.columns:
                    v = _h.escape(str(rec.get(c, "")))
                    if c == "Concepto":
                        v = "&nbsp;" * 6 + v.strip() if t == "hoja" else v
                    if c in tint_col:
                        bg = "" if t in ("titulo", "grupo", "subtotal", "total") else "background:%s;" % tint_col[c]
                        bd = "border-left:%s;border-right:2px solid #000;" % ("4px solid #000" if c in ini_col else "2px solid #000")
                        H.append("<td style='%s%sborder-top:1px solid #999;border-bottom:1px solid #999;padding:3px 6px;text-align:right;%s'>%s</td>" % (bg, bd, est, v))
                    else:
                        al = "left" if c in ("Rubro", "Concepto", "CDP", "Fecha CDP") else "right"
                        H.append("<td style='border:1px solid #999;padding:3px 6px;text-align:%s;%s'>%s</td>" % (al, est, v))
                H.append("</tr>")
            H.append("</tbody></table></div>")
            st.markdown("".join(H), unsafe_allow_html=True)
        except Exception:
            cfg = {c: st.column_config.TextColumn(alignment="right") for c in df.columns if c not in ("Rubro", "Concepto", "CDP", "Fecha CDP")}
            cfg["Rubro"] = st.column_config.TextColumn("Rubro", width=170)
            cfg["Concepto"] = st.column_config.TextColumn("Concepto", width=420)
            cfg["CDP"] = st.column_config.TextColumn("CDP", width=60)
            for _k, _w in (("Fecha CDP", 95), ("Valor inicial", 140), ("Adiciones", 140), ("Liberaciones", 140), ("Valor total del CDP", 150)):
                cfg[_k] = st.column_config.TextColumn(_k, width=_w, alignment="right" if _k != "Fecha CDP" else "left")
            st.dataframe(df.style.apply(_estilo, axis=1), width="stretch", hide_index=True, column_config=cfg)
        except Exception:
            st.dataframe(df, width="stretch", hide_index=True)
        try:
            nombre_x = "Control_CDP_%s%s.xlsx" % (vig, ("_%s_a_%s" % (datos["rango"][0], datos["rango"][1])) if datos.get("rango") else "")
            st.download_button("📥 Descargar Excel", data=cc.excel_bytes(datos, vig), file_name=nombre_x,
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        except Exception as e:
            st.warning("No se pudo generar el Excel: %s" % e)

if sec == _SEC[1]:
    st.button("⬅️ Volver", on_click=_ir_reporte, key="cdp_volver_2")
    st.caption("Registre los valores que la EPS o la ARL pagó por incapacidades. Se escriben en positivo y en el reporte CDP "
               "aparecen en negativo, porque aumentan el saldo del rubro de salarios. Se aplican en el mes de la fecha de registro.")
    if st.session_state.get("cdp_msg"):
        st.success(st.session_state.pop("cdp_msg"))
    rubros = cc.lista_rubros()
    if not rubros:
        st.info("Primero cargue los rubros en Parámetros de Nómina, pestaña Rubros y CDP.")
    else:
        ver = st.session_state.get("re_ver", 0)
        opciones = [r for r, _ in rubros]
        desc = dict(rubros)
        sal = cc.rubro_salarios()
        servs = cc.servidores()
        por_ced = {s["cedula"]: s for s in servs}
        ced = st.selectbox("Servidor (nombre)", [s["cedula"] for s in servs], index=None, key="re_serv_%d" % ver,
                           placeholder="Escriba o escoja el nombre del servidor",
                           format_func=lambda c: por_ced[c]["nombre"] or c)
        if ced is None:
            st.info("Escoja el servidor al que corresponde la incapacidad.")
        else:
            s = por_ced[ced]
            st.text_input("Cédula", value=ced, disabled=True, key="re_ced_%d_%s" % (ver, ced))
            incs = cc.incapacidades(ced)
            pagos = cc.pagos_incapacidad(ced)

            def _ref(i):
                return "%s|%s" % (str(i["fecha_inicial"] or "")[:10], str(i["fecha_final"] or "")[:10])

            def _estado(i):
                n, tot, comp = pagos.get(_ref(i), (0, 0.0, 0))
                if comp:
                    return " — ✅ Pagada completa"
                if n:
                    return " — 🟡 Pago parcial (%d %s, %s)" % (n, "pago" if n == 1 else "pagos", inicio._pesos(tot))
                return " — Sin pagos"

            inc = None
            if not incs:
                st.info("Este servidor no tiene incapacidades registradas en SIGEN.")
            else:
                por_inc = dict(enumerate(incs))
                inc_id = st.selectbox("Incapacidad registrada en SIGEN", list(por_inc), index=None,
                                      key="re_inc_%d_%s" % (ver, ced), placeholder="Escoja la incapacidad",
                                      format_func=lambda i: "%s al %s (%s días)%s" % (
                                          _fecha(por_inc[i]["fecha_inicial"]), _fecha(por_inc[i]["fecha_final"]),
                                          por_inc[i]["dias_calendario"] or "", (" · " + str(por_inc[i]["codigo_ausencia"]) if por_inc[i]["codigo_ausencia"] else "") + _estado(por_inc[i])))
                inc = por_inc[inc_id] if inc_id is not None else None
            pg = pagos.get(_ref(inc), (0, 0.0, 0)) if inc is not None else (0, 0.0, 0)
            if inc is not None and pg[2]:
                st.success("Esta incapacidad ya está marcada como pagada completa (%d %s por %s). No admite más pagos. "
                           "Si fue un error, elimine el último pago registrado abajo." % (pg[0], "pago" if pg[0] == 1 else "pagos", inicio._pesos(pg[1])))
            elif inc is not None:
                if pg[0]:
                    st.info("Pagos anteriores de esta incapacidad: %d por %s. Registre el siguiente pago." % (pg[0], inicio._pesos(pg[1])))
                sfx = "%d_%s_%s" % (ver, ced, inc_id)

                def _d(txt):
                    try:
                        return datetime.strptime(str(txt)[:10], "%Y-%m-%d").date()
                    except Exception:
                        return date.today()

                c2, c3 = st.columns(2)
                f_ini = c2.date_input("Fecha de inicio de la incapacidad", value=_d(inc["fecha_inicial"]) if inc else date.today(),
                                      format="DD/MM/YYYY", key="re_ini_" + sfx)
                f_fin = c3.date_input("Fecha final de la incapacidad", value=_d(inc["fecha_final"]) if inc else date.today(),
                                      format="DD/MM/YYYY", key="re_fin_" + sfx)
                if f_fin < f_ini:
                    st.warning("La fecha final de la incapacidad es menor que la inicial.")
                total_def = max((f_fin - f_ini).days + 1, 1)
                k2 = "%s_%s_%s" % (sfx, f_ini, f_fin)
                d1, d2, d3 = st.columns(3)
                dias = d1.number_input("Número de días de la incapacidad", min_value=0, step=1, value=int(total_def), key="re_dias_" + k2)
                dias_eps = d2.number_input("Días a cargo de la EPS", min_value=0, step=1, value=int(max(total_def - 2, 0)), key="re_deps_" + k2,
                                           help="Por defecto: total de días menos los 2 primeros, que paga el empleador. Ajústelo si es distinto.")
                opciones_eps = cc.lista_eps()
                if s["eps"] and s["eps"] not in opciones_eps:
                    opciones_eps = [s["eps"]] + opciones_eps
                OTRA = "Otra (escribir)"
                eps_sel = d3.selectbox("EPS que paga", opciones_eps + [OTRA], key="re_eps_" + sfx,
                                       index=opciones_eps.index(s["eps"]) if s["eps"] in opciones_eps else len(opciones_eps),
                                       help="Por defecto, la EPS a la que está afiliado el servidor.")
                eps_final = eps_sel
                if eps_sel == OTRA:
                    eps_final = st.text_input("Nombre de la EPS / ARL que pagó", key="re_epst_" + sfx).strip()

                kv = "re_val_" + sfx
                if kv not in st.session_state:
                    st.session_state[kv] = ""

                def _formatear(k=kv):
                    n = cc.a_numero(st.session_state.get(k, ""))
                    st.session_state[k] = cc.a_pesos(n)

                e1, e2, e3 = st.columns(3)
                e1.text_input("Valor pagado ($, en positivo)", key=kv, on_change=_formatear, placeholder="Ej: 1500000")
                valor = cc.a_numero(st.session_state.get(kv, ""))
                fpago = e2.date_input("Fecha de pago", value=date.today(), format="DD/MM/YYYY", key="re_fp_" + sfx)
                freg = e3.date_input("Fecha de registro", value=date.today(), format="DD/MM/YYYY", key="re_fr_" + sfx,
                                     help="El mes de esta fecha es el mes en que se aplica el reintegro.")
                rubro = st.selectbox("Rubro al que se aplica", opciones, index=opciones.index(sal) if sal in opciones else 0,
                                     key="re_rub_" + sfx, format_func=lambda r: "%s - %s" % (r, desc.get(r, "")))
                obs = st.text_area("Observación (opcional)", key="re_obs_" + sfx, height=110)
                completo = st.checkbox("La incapacidad quedó pagada completa (ya no se registrarán más pagos)", key="re_comp_" + sfx,
                                       help="Déjelo sin marcar si la EPS aún debe valores: podrá registrar los pagos que falten.")
                if st.button("Guardar reintegro", type="primary", key="re_guardar_" + sfx):
                    if valor <= 0:
                        st.warning("Escriba un valor mayor que cero.")
                    elif not eps_final:
                        st.warning("Escriba la EPS o ARL que pagó.")
                    elif dias_eps > dias:
                        st.warning("Los días a cargo de la EPS no pueden ser más que los días de la incapacidad.")
                    else:
                        con = sqlite3.connect("sigen.db")
                        try:
                            con.execute("INSERT INTO cdp_reintegros (fecha_pago, fecha_registro, valor, rubro, entidad, observacion, creado, "
                                        "cedula, servidor, inc_inicio, inc_fin, dias_inc, dias_eps, inc_ref, pago_completo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                        (str(fpago), str(freg), float(valor), rubro, eps_final, obs.strip(),
                                         datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ced, s["nombre"], str(f_ini), str(f_fin),
                                         int(dias), int(dias_eps), _ref(inc), 1 if completo else 0))
                            con.commit()
                        finally:
                            con.close()
                        st.session_state["cdp_msg"] = "Reintegro guardado: %s de %s en %s %s." % (
                            inicio._pesos(valor), s["nombre"], cc.MESES[freg.month - 1], freg.year)
                        st.session_state["re_ver"] = ver + 1
                        st.rerun()

    lista = cc.reintegros(vig)
    st.markdown("**Reintegros registrados en %s**" % vig)
    if not lista:
        st.info("No hay reintegros registrados en esta vigencia.")
    else:
        tabla = pd.DataFrame([{"Servidor": x["servidor"] or "", "Cédula": x["cedula"] or "",
                               "Inicio incapacidad": _fecha(x["inc_inicio"]), "Fin incapacidad": _fecha(x["inc_fin"]),
                               "Días": str(x["dias_inc"]) if x["dias_inc"] is not None else "",
                               "Días EPS": str(x["dias_eps"]) if x["dias_eps"] is not None else "",
                               "EPS / ARL": x["entidad"] or "", "Pago": "Completo" if x["pago_completo"] else "Parcial", "Rubro": x["rubro"],
                               "Fecha de pago": _fecha(x["fecha_pago"]), "Fecha de registro": _fecha(x["fecha_registro"]),
                               "Mes de aplicación": cc.MESES[int(str(x["fecha_registro"])[5:7]) - 1],
                               "Valor pagado": inicio._pesos(x["valor"]), "Observación": x["observacion"] or ""}
                              for x in lista])
        try:
            st.dataframe(tabla, width="stretch", hide_index=True,
                         column_config={"Valor pagado": st.column_config.TextColumn(alignment="right")})
        except TypeError:
            st.dataframe(tabla, width="stretch", hide_index=True)
        st.caption("Total reintegros %s: %s (en el reporte CDP se restan del ejecutado)" % (vig, inicio._pesos(sum(x["valor"] or 0 for x in lista))))
        por_id = {x["id"]: x for x in lista}
        op = st.selectbox("Eliminar un reintegro", list(por_id), index=None, placeholder="Escoja el reintegro",
                          format_func=lambda i: "%s · %s · %s" % (_fecha(por_id[i]["fecha_registro"]), por_id[i]["servidor"] or por_id[i]["entidad"] or "",
                                                                   inicio._pesos(por_id[i]["valor"])))
        if op is not None and st.button("Eliminar reintegro seleccionado"):
            con = sqlite3.connect("sigen.db")
            try:
                con.execute("DELETE FROM cdp_reintegros WHERE id=?", (op,))
                con.commit()
            finally:
                con.close()
            st.session_state["cdp_msg"] = "Reintegro eliminado."
            st.rerun()

if sec == _SEC[2]:
    st.button("⬅️ Volver", on_click=_ir_reporte, key="cdp_volver_3")
    st.caption("Adicione o libere valor del CDP por rubro, las veces que sea necesario. El valor total del CDP del reporte es: "
               "valor inicial + adiciones - liberaciones. El valor inicial se carga en Parámetros de Nómina, pestaña Rubros y CDP.")
    if st.session_state.get("mov_msg"):
        st.success(st.session_state.pop("mov_msg"))
    rubros_m = cc.lista_rubros()
    if not rubros_m:
        st.info("Primero cargue los rubros en Parámetros de Nómina, pestaña Rubros y CDP.")
    else:
        verm = st.session_state.get("mov_ver", 0)
        desc_m = dict(rubros_m)
        a1, a2, a3 = st.columns([3, 1.3, 1.5])
        rub_m = a1.selectbox("Rubro", [r for r, _ in rubros_m], index=None, key="mov_rub_%d" % verm, placeholder="Escoja el rubro",
                             format_func=lambda r: "%s - %s" % (r, desc_m.get(r, "")))
        tipo_m = a2.selectbox("Movimiento", ["Adición", "Liberación"], key="mov_tipo_%d" % verm)
        kv = "mov_val_%d" % verm

        def _fmt_mov(k=kv):
            st.session_state[k] = cc.a_pesos(cc.a_numero(st.session_state.get(k, "")))

        a3.text_input("Valor ($)", key=kv, on_change=_fmt_mov, placeholder="Ej: 50000000")
        b1, b2 = st.columns(2)
        rad_m = b1.text_input("Número de radicado", key="mov_rad_%d" % verm)
        try:
            fec_m = b2.date_input("Fecha del radicado", value=None, format="DD/MM/YYYY", key="mov_fec_%d" % verm)
        except TypeError:
            fec_m = b2.date_input("Fecha del radicado", value=date.today(), format="DD/MM/YYYY", key="mov_fec_%d" % verm)
        obs_m = st.text_area("Observación (opcional)", key="mov_obs_%d" % verm, height=110)
        if st.button("Guardar movimiento", type="primary", key="mov_guardar_%d" % verm):
            val_m = cc.a_numero(st.session_state.get(kv, ""))
            if rub_m is None:
                st.warning("Escoja el rubro.")
            elif val_m <= 0:
                st.warning("Escriba un valor mayor que cero.")
            elif not rad_m.strip():
                st.warning("Escriba el número de radicado.")
            elif fec_m is None:
                st.warning("Escriba la fecha del radicado.")
            else:
                con = sqlite3.connect("sigen.db")
                try:
                    con.execute("INSERT INTO cdp_movimientos (rubro, tipo, valor, fecha, observacion, creado, radicado) VALUES (?,?,?,?,?,?,?)",
                                (rub_m, tipo_m, float(val_m), str(fec_m), obs_m.strip(), datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                 rad_m.strip()))
                    con.commit()
                finally:
                    con.close()
                st.session_state["mov_msg"] = "%s guardada: %s en %s." % (tipo_m, inicio._pesos(val_m), rub_m)
                st.session_state["mov_ver"] = verm + 1
                st.rerun()

    movs = cc.movimientos(vig)
    st.markdown("**Movimientos registrados en %s**" % vig)
    if not movs:
        st.info("No hay adiciones ni liberaciones en esta vigencia.")
    else:
        st.dataframe(pd.DataFrame([{"Radicado": m["radicado"] or "", "Fecha radicado": _fecha(m["fecha"]), "Rubro": "%s - %s" % (m["rubro"], dict(rubros_m).get(m["rubro"], "")), "Movimiento": m["tipo"],
                                    "Valor": inicio._pesos(m["valor"]), "Observación": m["observacion"] or ""} for m in movs]),
                     width="stretch", hide_index=True)
        por_mov = {m["id"]: m for m in movs}
        op_m = st.selectbox("Eliminar un movimiento", list(por_mov), index=None, placeholder="Escoja el movimiento", key="mov_del",
                            format_func=lambda i: "%s · %s · %s · %s" % (por_mov[i]["radicado"] or _fecha(por_mov[i]["fecha"]), por_mov[i]["rubro"], por_mov[i]["tipo"],
                                                                         inicio._pesos(por_mov[i]["valor"])))
        if op_m is not None and st.button("Eliminar movimiento seleccionado"):
            con = sqlite3.connect("sigen.db")
            try:
                con.execute("DELETE FROM cdp_movimientos WHERE id=?", (op_m,))
                con.commit()
            finally:
                con.close()
            st.session_state["mov_msg"] = "Movimiento eliminado."
            st.rerun()
