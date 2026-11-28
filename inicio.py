# -*- coding: utf-8 -*-
# Página de Inicio de SIGEN: resumen del estado de la nómina con datos reales de la base.
import html
import os
import base64
import sqlite3
from datetime import date, datetime

import streamlit as st

import estilo

FOTO = '''<svg viewBox="0 0 460 150" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="fd" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#EAF3FC" stop-opacity="0"/><stop offset=".35" stop-color="#F7FBFF"/><stop offset=".8" stop-color="#EDF5FD"/><stop offset="1" stop-color="#EAF3FC" stop-opacity="0"/></linearGradient><linearGradient id="pt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#EAF3FB"/><stop offset="1" stop-color="#BFD3EA"/></linearGradient><linearGradient id="mad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E7D9C3"/><stop offset="1" stop-color="#CDB894"/></linearGradient></defs><rect width="460" height="150" fill="url(#fd)"/><rect x="70" y="0" width="70" height="110" fill="#fff" opacity=".55"/><rect x="150" y="0" width="70" height="110" fill="#fff" opacity=".4"/><rect x="230" y="0" width="70" height="110" fill="#fff" opacity=".55"/><rect x="310" y="0" width="70" height="110" fill="#fff" opacity=".35"/><rect x="0" y="118" width="460" height="32" fill="url(#mad)"/><ellipse cx="190" cy="120" rx="120" ry="5" fill="#000" opacity=".08"/><polygon points="95,112 285,112 297,121 83,121" fill="#9CA7B5"/><polygon points="105,40 275,40 285,112 95,112" fill="#B9C3CF"/><polygon points="110,45 270,45 279,106 101,106" fill="url(#pt)"/><circle cx="190" cy="76" r="9" fill="#fff" opacity=".35"/><rect x="338" y="82" width="38" height="38" rx="5" fill="#fff"/><path d="M376 92 q16 0 16 14 q0 14 -16 14" fill="none" stroke="#fff" stroke-width="6"/><rect x="338" y="82" width="38" height="8" rx="4" fill="#E7EEF7"/><text x="357" y="108" font-family="Arial" font-weight="800" font-size="9" fill="#1B3F8F" text-anchor="middle">ADRES</text><path d="M300 121 l7 -22 h26 l7 22 z" fill="#5E6B7A"/><rect x="296" y="96" width="44" height="6" rx="3" fill="#6F7C8B"/><g fill="#4E9B3A"><ellipse cx="318" cy="70" rx="7" ry="22" transform="rotate(-8 318 70)"/><ellipse cx="304" cy="76" rx="6" ry="19" transform="rotate(-38 304 76)"/><ellipse cx="334" cy="76" rx="6" ry="19" transform="rotate(34 334 76)"/><ellipse cx="312" cy="62" rx="5" ry="17" transform="rotate(-22 312 62)" fill="#6BB454"/><ellipse cx="326" cy="62" rx="5" ry="17" transform="rotate(20 326 62)" fill="#6BB454"/></g></svg>'''

COLORES = ["#1E6FD9", "#1FB28A", "#35A7F2", "#8B5CD6", "#F5923E", "#A9B4C4"]


def _q(sql, params=(), uno=False):
    con = sqlite3.connect("sigen.db")
    try:
        cur = con.execute(sql, params)
        return cur.fetchone() if uno else cur.fetchall()
    except Exception:
        return None if uno else []
    finally:
        con.close()


def _num(v):
    try:
        return int(round(float(v or 0)))
    except Exception:
        return 0


def _pesos(v):
    return "$ " + "{:,.0f}".format(float(v or 0)).replace(",", ".")


def _e(x):
    return html.escape(str(x if x is not None else ""))


def _foto_html():
    # Usa banner.jpg / banner.png (o .jpeg) si está en la carpeta SIGEN; si no, la ilustración.
    carpeta = os.path.dirname(os.path.abspath(__file__))
    for nombre in ("banner.jpg", "banner.jpeg", "banner.png"):
        ruta = os.path.join(carpeta, nombre)
        if os.path.exists(ruta):
            try:
                with open(ruta, "rb") as f:
                    datos = f.read()
                ext = "png" if nombre.endswith("png") else "jpeg"
                return '<img src="data:image/%s;base64,%s">' % (ext, base64.b64encode(datos).decode())
            except Exception:
                pass
    return FOTO


_VIG = ("(CASE WHEN UPPER(m.tipo_proceso) LIKE '%PRESTACI%' AND substr(m.fecha_inicial,6,2)='01' "
        "THEN CAST(substr(m.fecha_inicial,1,4) AS INTEGER)-1 ELSE CAST(substr(m.fecha_inicial,1,4) AS INTEGER) END)")


def _anios_vigencia():
    # Vigencias con información: el año actual y los años anteriores que tengan nóminas liquidadas.
    # Las prestaciones liquidadas en enero se pagan con el presupuesto del año anterior.
    hoy = date.today().year
    anios = {hoy}
    for (a,) in _q("SELECT DISTINCT " + _VIG + " FROM mes_liquidar m WHERE m.fecha_inicial IS NOT NULL "
                   "AND EXISTS (SELECT 1 FROM nomina_liquidada n WHERE n.periodo_id=m.id)"):
        try:
            if a is not None and int(a) <= hoy:
                anios.add(int(a))
        except Exception:
            pass
    return sorted(anios, reverse=True)


def _rubros(vig):
    # El cálculo está en cdp_control.py (nóminas cerradas, patronales y reintegros de incapacidades).
    import cdp_control
    return cdp_control.resumen_rubros(vig)


def _rubros_antiguo(vig):
    # Rubros y valor del CDP: salen de Parámetros Integración ERP (pestaña Rubros y CDP).
    # Ejecutado: ingresos (I) de las nóminas CERRADAS del año, agrupados por el rubro de su código ERP.
    filas = {}
    for rub, desc, cdp, val in _q("SELECT rubro, COALESCE(descripcion,''), COALESCE(cdp,''), COALESCE(valor_cdp,0) "
                                  "FROM integracion_rubros"):
        k = str(rub).strip()
        filas[k] = {"rubro": k, "desc": str(desc), "cdp": str(cdp), "valor": float(val or 0), "ejec": 0.0}
    ejec = _q("SELECT cd.rubro, SUM(n.valor) FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id "
              "JOIN (SELECT codigo_sigen, MIN(cod_erp) AS cod_erp FROM integracion_conceptos "
              "WHERE tipo_transaccion='I' GROUP BY codigo_sigen) ic ON ic.codigo_sigen=n.codigo_concepto "
              "LEFT JOIN integracion_codigos cd ON cd.cod_erp=ic.cod_erp "
              "WHERE m.estado='Cerrado' AND " + _VIG + "=? GROUP BY cd.rubro", (int(vig),))
    for rub, v in ejec:
        k = str(rub).strip() if rub not in (None, "") else "Sin rubro"
        if k not in filas:
            filas[k] = {"rubro": k, "desc": "Concepto sin rubro en Códigos ERP" if k == "Sin rubro" else "No está en Rubros y CDP",
                        "cdp": "", "valor": 0.0, "ejec": 0.0}
        filas[k]["ejec"] += float(v or 0)
    return [f for _, f in sorted(filas.items()) if f["valor"] > 0 or abs(f["ejec"]) > 0.5]


def _activos_fecha(corte):
    # Servidores que ocupan un cargo en la fecha de corte: el ingreso cuenta desde su fecha de posesión
    # y el retiro desde el día siguiente a su fecha (misma lógica de Provistos y Vacantes).
    c_s = corte.strftime("%Y-%m-%d")
    mov = _q("SELECT cedula, tipo_movimiento, fecha_posesion, id FROM vinculaciones")
    ult = {}
    for ced, tipo, f, i in mov:
        t = str(tipo or "").strip().lower()
        f = str(f or "")[:10]
        if t not in ("ingreso", "retiro") or not f:
            continue
        if (t == "ingreso" and f <= c_s) or (t == "retiro" and f < c_s):
            c = str(ced).strip()
            k = (f, i or 0)
            if c not in ult or k > ult[c][0]:
                ult[c] = (k, t)
    con_mov = {str(x[0]).strip() for x in mov}
    act = {c for c, (k, t) in ult.items() if t == "ingreso"}
    for (ced,) in _q("SELECT cedula FROM servidores WHERE estado='Activo'"):
        if str(ced).strip() not in con_mov:
            act.add(str(ced).strip())
    return act


def _datos():
    d = {}
    d["activos_set"] = _activos_fecha(date.today())
    d["activos"] = len(d["activos_set"])
    cargos = _q("SELECT COALESCE(SUM(cantidad_cargos),0) FROM planta_personal", uno=True)
    d["cargos"] = _num(cargos[0]) if cargos else 0
    per = _q("SELECT id, nombre_proceso, tipo_proceso, fecha_inicial, fecha_final, fecha_liquidacion, COALESCE(estado,'') "
             "FROM mes_liquidar ORDER BY (estado='Abierto') DESC, fecha_inicial DESC, id DESC LIMIT 1", uno=True)
    d["periodo"] = per
    d["abiertas"] = _num((_q("SELECT COUNT(*) FROM mes_liquidar WHERE estado='Abierto'", uno=True) or [0])[0])
    anio = str(date.today().year)
    d["del_anio"] = _num((_q("SELECT COUNT(*) FROM mes_liquidar WHERE substr(fecha_inicial,1,4)=?", (anio,), uno=True) or [0])[0])
    d["liquidados"] = 0
    d["conceptos"] = []
    d["periodo_liq"] = None
    liq = _q("SELECT m.id, m.nombre_proceso, COALESCE(m.estado,'') FROM mes_liquidar m WHERE EXISTS (SELECT 1 FROM nomina_liquidada n WHERE n.periodo_id=m.id) "
             "ORDER BY (m.estado='Abierto') DESC, m.fecha_inicial DESC, m.id DESC LIMIT 1", uno=True)
    if liq:
        d["periodo_liq"] = liq
        # Si hay nóminas abiertas ya liquidadas, se cuentan todas; si no, solo la última liquidada.
        if str(liq[2]) == "Abierto":
            ids = [x[0] for x in _q("SELECT m.id FROM mes_liquidar m WHERE m.estado='Abierto' AND EXISTS (SELECT 1 FROM nomina_liquidada n WHERE n.periodo_id=m.id)")] or [liq[0]]
        else:
            ids = [liq[0]]
        marcas = ",".join("?" * len(ids))
        d["liquidados"] = _num((_q("SELECT COUNT(DISTINCT cedula) FROM nomina_liquidada WHERE periodo_id IN (%s)" % marcas, tuple(ids), uno=True) or [0])[0])
        # liquidados que ya no están activos (por ejemplo, retirados con liquidación final)
        _ced_liq = [str(x[0]).strip() for x in _q("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id IN (%s)" % marcas, tuple(ids))]
        d["liq_inact"] = len([c_ for c_ in _ced_liq if c_ not in d["activos_set"]])
        # Resumen: nómina (devengos sin cesantías), aportes del patrono y cesantías.
        r_ = _q("SELECT SUM(CASE WHEN c.tipo='Devengo' AND n.codigo_concepto<>'CESAN' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='SALUD_PAT' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='PENSION_PAT' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='ARL' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='CCF' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='ICBF' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='SENA' THEN n.valor ELSE 0 END), "
                "SUM(CASE WHEN n.codigo_concepto='CESAN' THEN n.valor ELSE 0 END) "
                "FROM nomina_liquidada n LEFT JOIN conceptos_nomina c ON c.codigo=n.codigo_concepto "
                "WHERE n.periodo_id IN (%s)" % marcas, tuple(ids), uno=True)
        etiquetas = ["Nómina", "Salud patrono", "Pensión patrono", "ARL", "CCF", "ICBF", "SENA", "Cesantías"]
        d["conceptos"] = [(e_, float(v_)) for e_, v_ in zip(etiquetas, r_ or []) if v_ and float(v_) > 0]
    # Novedades y ausencias que aplican a la(s) nómina(s) abierta(s): se cruzan sus fechas con las del periodo.
    abiertos = _q("SELECT MIN(fecha_inicial), MAX(fecha_final) FROM mes_liquidar WHERE estado='Abierto'", uno=True)
    if (not abiertos or not abiertos[0]) and per:
        abiertos = (per[3], per[4])
    n_per = 0
    if abiertos and abiertos[0] and abiertos[1]:
        fi, ff = str(abiertos[0]), str(abiertos[1])
        n1 = _q("SELECT COUNT(*) FROM novedades_periodicas WHERE COALESCE(NULLIF(fecha_inicial,''),'0000-00-00')<=? "
                "AND COALESCE(NULLIF(fecha_final,''),'9999-12-31')>=?", (ff, fi), uno=True)
        n2 = _q("SELECT COUNT(*) FROM ausencias_laborales WHERE COALESCE(NULLIF(fecha_liquidacion_inicial,''),NULLIF(fecha_inicial,''),'0000-00-00')<=? "
                "AND COALESCE(NULLIF(fecha_liquidacion_final,''),NULLIF(fecha_final,''),'9999-12-31')>=?", (ff, fi), uno=True)
        n_per = _num(n1[0] if n1 else 0) + _num(n2[0] if n2 else 0)
    tot = _q("SELECT COUNT(*) FROM novedades_periodicas", uno=True)
    d["nov_mes"] = n_per
    d["nov_tot"] = _num(tot[0]) if tot else 0
    d["aus_tot"] = _num((_q("SELECT COUNT(*) FROM ausencias_laborales", uno=True) or [0])[0])
    d["novedades_hay"] = d["nov_tot"] + d["aus_tot"] > 0
    hoy = str(date.today())
    prox = []
    for nombre, fl, ff in _q("SELECT nombre_proceso, fecha_liquidacion, fecha_final FROM mes_liquidar WHERE estado='Abierto'"):
        if fl and str(fl) >= hoy:
            prox.append((str(fl), "Liquidación %s" % nombre, "#1FB28A"))
        if ff and str(ff) >= hoy:
            prox.append((str(ff), "Cierre del periodo %s" % nombre, "#F5923E"))
    d["proximas"] = sorted(prox)[:5]
    vig = str(date.today().year)
    d["vigencia"] = vig
    d["rubros"] = _rubros(vig)
    d["cdp"] = sum(r["valor"] for r in d["rubros"])
    d["ejecutado"] = sum(r["ejec"] for r in d["rubros"])
    return d


def _fmt_fecha(s):
    try:
        x = datetime.strptime(str(s)[:10], "%Y-%m-%d")
        return "%02d %s %d" % (x.day, estilo._MESES[x.month - 1][:3], x.year)
    except Exception:
        return str(s)


def _kpi(clave, icono, color_fondo, color, titulo, valor, sub, pct, pagina, etiqueta="Ver detalle"):
    with st.container(key="card_" + clave):
        st.markdown(
            '<div class="sg-kpi"><div class="sg-ico" style="background:%s;color:%s">%s</div><div>'
            '<div class="t">%s</div><div class="v">%s</div><div class="s">%s</div></div></div>'
            '<div class="sg-bar"><div style="width:%d%%;background:%s"></div></div>'
            % (color_fondo, color, icono, _e(titulo), _e(valor), _e(sub), max(0, min(100, pct)), color),
            unsafe_allow_html=True)
        if pagina is not None:
            st.page_link(pagina, label=etiqueta, icon=":material/arrow_right_alt:")


def _estados_html(d):
    pl = d["periodo_liq"]
    es_prima = False
    es_prest_i = False
    if pl:
        _tpp = _q("SELECT tipo_proceso FROM mes_liquidar WHERE id=?", (pl[0],), uno=True)
        es_prest_i = bool(_tpp) and "PRESTACI" in str(_tpp[0] or "").upper()
        es_prima = bool(_tpp) and ("PRIMA" in str(_tpp[0] or "").upper() or es_prest_i)
    filas = [("Estado terceros", "m"), ("Estado de la nómina", "f"), ("Estado patronales", "m"), ("Estado provisiones", "m")]
    liquidada, lotes_p, tiene_terc = False, [], False
    if pl:
        u = _q("SELECT MAX(fecha_ejecucion) FROM nomina_liquidada WHERE periodo_id=?", (pl[0],), uno=True)
        ult = str((u or [""])[0] or "")[:16]
        if ult:
            try:
                import datetime as _d0
                _seg = (_d0.datetime.now() - _d0.datetime.utcnow()).total_seconds()
                _off = _d0.timedelta(hours=-5)  # hora de Colombia fija (la nube corre en UTC)
                ult = (_d0.datetime.strptime(ult, "%Y-%m-%d %H:%M") + _off).strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
        liquidada = bool(ult)
        try:
            import financiera_sim as _fs
            _l = _fs.lotes()
            nom = str(pl[1]).strip()
            _l = _l[_l["periodo"].astype(str).str.strip().str.startswith(nom)]
            for _, r in _l.iterrows():
                f = str(r["fecha_envio"]).replace("/", "-")[:16]
                cat = {"PROVISIONES": "prov", "TERCEROS": "terc"}.get(str(r["tipo"]), "pat" if "patron" in str(r["reporte"]).lower() else "nom")
                lotes_p.append((cat, f, str(r["estado"]), int(r["id"])))
        except Exception:
            lotes_p = []
        if liquidada:
            lotes_p = [x for x in lotes_p if x[1] >= ult]
        else:
            lotes_p = []
        tiene_terc = any(c == "terc" for c, _, _, _ in lotes_p)
        if liquidada and not tiene_terc and not es_prima:
            try:
                import datetime as _dt
                import integracion_terceros as _it
                _df_t = _it.generar_reporte_terceros(pl[0], _dt.date.today(), True)[0]
                tiene_terc = len(_df_t) > 0
            except Exception:
                tiene_terc = False
    mal = {"bad": "background:#D93025;box-shadow:0 0 0 4px rgba(217,48,37,.15)", "warn": "background:#E8920C;box-shadow:0 0 0 4px rgba(232,146,12,.15)"}
    html = ""
    for n, (titulo, g) in enumerate(filas):
        cat = ["terc", "nom", "pat", "prov"][n]
        if es_prima and (cat == "prov" or (cat == "pat" and not es_prest_i)):
            continue
        if cat == "terc" and not tiene_terc:
            html += '<div style="text-align:center;font-weight:700;color:#1B2B48;margin:10px 0 0">%s</div><div style="text-align:center;color:#5B7298;margin:4px 0 14px">No hay terceros para integrar y aprobar</div>' % titulo
            continue
        integ = "Integrada" if g == "f" else "Integrado"
        aprob = "Aprobada" if g == "f" else "Aprobado"
        rech = "Rechazada" if g == "f" else "Rechazado"
        mios = sorted([x for x in lotes_p if x[0] == cat], key=lambda x: x[3])
        ultimo = mios[-1][2] if mios else None
        if any(x[2] == "Aprobado" for x in mios):
            ultimo = "Aprobado"
        pasos = []
        if cat == "nom":
            pasos.append(("Liquidada", "ok" if liquidada else ""))
        pasos.append((integ, "ok" if mios else ""))
        if ultimo == "Aprobado":
            pasos.append((aprob, "ok"))
        elif ultimo == "Devuelto":
            pasos.append((rech, "bad"))
        elif ultimo == "Observado":
            pasos.append(("Observada" if g == "f" else "Observado", "warn"))
        elif ultimo == "Con errores":
            pasos.append(("Con errores", "bad"))
        else:
            pasos.append((aprob, ""))
        h = ""
        for i, (txt, c) in enumerate(pasos, 1):
            if c in mal:
                h += '<div class="sg-step"><div class="c" style="%s">%s</div>%s</div>' % (mal[c], "✕" if c == "bad" else "!", txt)
            else:
                h += '<div class="sg-step %s"><div class="c">%d</div>%s</div>' % (c, i, txt)
        tit = "" if (cat == "nom" and not html) else '<div style="text-align:center;font-weight:700;color:#1B2B48;margin:10px 0 0">%s</div>' % titulo
        html += tit + '<div class="sg-steps">%s</div>' % h
    return html or "<div>Sin nómina liquidada.</div>"


def mostrar(pag):
    d = _datos()
    usuario = st.session_state.get("usuario_autenticado") or {}
    primer = (str(usuario.get("nombre", "")).split() or [""])
    saludo = " ".join(primer[:2])

    st.markdown(
        '<div class="sg-banner"><div style="flex:none"><h2>Bienvenido(a), %s</h2><p>Aquí encontrarás un resumen del estado de la nómina<br>'
        'y las acciones pendientes.</p></div><div class="foto">%s</div><div class="lema">Procesos más simples,<br>mejores resultados<i></i></div></div>'
        % (_e(saludo), _foto_html()), unsafe_allow_html=True)

    izq, der = st.columns([3.6, 1.2], gap="medium")

    with izq:
        k = st.columns(4, gap="small")
        with k[0]:
            _kpi("k1", "👥", "#E2EEFC", "#1E6FD9", "Servidores activos", d["activos"],
                 "de %d cargos en planta" % d["cargos"] if d["cargos"] else "servidores registrados",
                 int(100 * d["activos"] / d["cargos"]) if d["cargos"] else 100, pag.get("empleados"))
        with k[1]:
            _ina = d.get("liq_inact", 0)
            _kpi("k2", "🧑‍🤝‍🧑", "#DDF3EA", "#1F9D6B", "Servidores en nómina", d["liquidados"],
                 ("%d activos + %d retirado(s)" % (d["liquidados"] - _ina, _ina)) if _ina else "de %d activos" % d["activos"],
                 int(100 * (d["liquidados"] - _ina) / d["activos"]) if d["activos"] else 0,
                 pag.get("liquidacion"))
        with k[2]:
            _kpi("k3", "📄", "#EBE2F8", "#7C4DCC", "Nóminas en proceso", d["abiertas"],
                 "de %d del año" % d["del_anio"], int(100 * d["abiertas"] / d["del_anio"]) if d["del_anio"] else 0,
                 pag.get("mes"))
        with k[3]:
            v = d["nov_mes"]
            _kpi("k4", "⚠️", "#FDE6DC", "#F26B3A", "Novedades registradas", v,
                 "en la nómina abierta (de %d en total)" % (d["nov_tot"] + d["aus_tot"]),
                 int(100 * v / (d["nov_tot"] + d["aus_tot"])) if (d["nov_tot"] + d["aus_tot"]) else 0, pag.get("novedades"))

        c1, c2 = st.columns([1, 1.12], gap="small")
        with c1:
            with st.container(key="card_estado"):
                st.markdown('<div class="sg-card-t">🗓️ Estado de la nómina</div>' + _estados_html(d), unsafe_allow_html=True)
        with c2:
            with st.container(key="card_conceptos"):
                cons = d["conceptos"]
                if cons:
                    total = sum(float(v or 0) for _, v in cons)
                    filas = [(n, float(v)) for n, v in cons]
                    acum, tramos, ley = 0.0, [], ""
                    for i, (n, v) in enumerate(filas):
                        p = 100.0 * v / total
                        col = (COLORES + ["#E4572E", "#7BC96F"])[i % 8]
                        tramos.append("%s %.2f%% %.2f%%" % (col, acum, acum + p))
                        acum += p
                        ley += '<div class="f"><span><i style="background:%s"></i>%s</span><b>%s %%</b></div>' % (
                            col, _e(n), ("%.1f" % p).replace(".", ","))
                    st.markdown(
                        '<div class="sg-card-t">Resumen de conceptos <span style="font-weight:500;color:#5B7298;font-size:.8rem">· %s</span></div>'
                        '<div class="sg-donut-wrap"><div class="sg-donut" style="background:conic-gradient(%s)">'
                        '<div class="c">Total<b>%s</b></div></div><div class="sg-leyenda">%s</div></div>'
                        % (_e(d["periodo_liq"][1]), ", ".join(tramos), _pesos(total), ley), unsafe_allow_html=True)
                else:
                    st.markdown('<div class="sg-card-t">Resumen de conceptos</div>'
                                '<div class="sg-aviso az">ℹ️ <div>Cuando liquides una nómina verás aquí el resumen de devengos.</div></div>',
                                unsafe_allow_html=True)

        with st.container(key="card_cdp"):
            cdp, ejec = d["cdp"], d["ejecutado"]
            saldo = cdp - ejec
            pct_e = 100.0 * ejec / cdp if cdp > 0 else 0.0
            pct_s = max(0.0, 100.0 - pct_e)
            ang = max(0.0, min(100.0, pct_e)) * 3.6
            color_saldo = "#D64545" if saldo < 0 else "#1F9D6B"
            if cdp > 0:
                torta = (
                    '<div style="display:flex;align-items:center;gap:28px;flex-wrap:wrap;margin-top:14px">'
                    '<div style="width:150px;height:150px;border-radius:50%%;flex:none;border:2px solid #FFFFFF;'
                    'box-shadow:0 0 0 1px #C9D5E8;background:conic-gradient(#1E6FD9 0deg %.1fdeg, #1F9D6B %.1fdeg 360deg)"></div>'
                    '<div style="font-size:.9rem;line-height:1.9">'
                    '<div><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:#1E6FD9;margin-right:8px"></span>'
                    '<b>Ejecutado:</b> %.1f %%</div>'
                    '<div><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:#1F9D6B;margin-right:8px"></span>'
                    '<b>Por ejecutar:</b> %.1f %%</div>%s</div></div>'
                    % (ang, ang, pct_e, pct_s,
                       ('<div style="color:#D64545">⚠️ La ejecución supera el valor del CDP.</div>' if saldo < 0 else "")))
            else:
                torta = '<div class="sg-cdpp">Sin valor de CDP cargado en Parámetros de Nómina → Rubros y CDP.</div>'
            st.markdown(
                '<div class="sg-card-t">💰 CDP de nómina <span style="font-weight:500;color:#5B7298;font-size:.8rem">· Vigencia %s</span></div>'
                '<div class="sg-cdp">'
                '<div><div class="l">Valor de CDP nómina</div><div class="n">%s</div></div>'
                '<div><div class="l">Total ejecutado</div><div class="n">%s</div><div class="u">al cierre de las nóminas</div></div>'
                '<div><div class="l">Saldo por ejecutar</div><div class="n" style="color:%s">%s</div></div></div>%s'
                % (d["vigencia"], _pesos(cdp), _pesos(ejec), color_saldo, _pesos(saldo), torta),
                unsafe_allow_html=True)
            if pag.get("cdp") is not None:
                st.page_link(pag["cdp"], label="Ver detalle por rubro", icon=":material/arrow_right_alt:")

        with st.container():
            with st.container(key="card_info"):
                vac = max(d["cargos"] - d["activos"], 0)
                st.markdown(
                    '<div class="sg-card-t">Información clave</div><div class="sg-info">'
                    '<div>🏛️<div><div class="l">Cargos en planta</div><div class="n">%d</div><div class="u">cargos</div></div></div>'
                    '<div>👥<div><div class="l">Total de activos</div><div class="n">%d</div><div class="u">servidores</div></div></div>'
                    '<div>📈<div><div class="l">Cargos vacantes</div><div class="n">%d</div><div class="u">sin proveer</div></div></div>'
                    '<div>🗓️<div><div class="l">Actualizado</div><div class="n" style="font-size:.95rem">%s</div>'
                    '<div class="u">%s</div></div></div></div>'
                    % (d["cargos"], d["activos"], vac, datetime.now().strftime("%d/%m/%Y"), datetime.now().strftime("%I:%M %p").lower()),
                    unsafe_allow_html=True)
    with der:
        with st.container(key="card_accesos"):
            st.markdown('<div class="sg-card-t">⚡ Accesos rápidos</div>', unsafe_allow_html=True)
            for clave, etq, ico in (("empleados", "Crear empleado", "👤"), ("novedades", "Registrar novedad", "📝"),
                                    ("liquidacion", "Liquidar nómina", "🧮"), ("reportes", "Generar reportes", "📊"),
                                    ("cdp", "Control de CDP", "💰"),
                                    ("config", "Configuración", "⚙️")):
                if pag.get(clave) is not None:
                    st.page_link(pag[clave], label=etq, icon=ico)
        with st.container(key="card_notif"):
            st.markdown('<div class="sg-card-t">🔔 Últimas notificaciones</div>', unsafe_allow_html=True)
            nots = []
            if d["periodo_liq"]:
                nots.append(('<div class="f"><span class="d" style="width:9px;height:9px;border-radius:50%%;background:#1FB28A;margin-top:6px;flex:none"></span>'
                             '<div><div class="t">Liquidación completada</div><div class="s">%s – %d servidores</div></div></div>'
                             % (_e(d["periodo_liq"][1]), d["liquidados"]), pag.get("liquidacion"), "Ver liquidación"))
            if d["abiertas"]:
                nots.append(('<div class="f"><span style="width:9px;height:9px;border-radius:50%%;background:#F5B73B;margin-top:6px;flex:none"></span>'
                             '<div><div class="t">Nóminas abiertas</div><div class="s">%d pendiente(s) de cierre</div></div></div>' % d["abiertas"],
                             pag.get("mes"), "Ver nóminas abiertas"))
            try:
                import financiera_sim as _fs_n
                _dl = _fs_n.lotes()
                if len(_dl):
                    _dl = _dl.sort_values("id")
                    _dl["_b"] = _dl["process_id"].map(_fs_n._base_proceso)
                    _dev, _obs, _err, _apr = [], [], [], []
                    _fil = _dl.to_dict("records")
                    for _r in _fil:
                        _mis = [x for x in _fil if x["_b"] == _r["_b"]]
                        _post = [x["estado"] for x in _mis if x["id"] > _r["id"]]
                        _vivo = any(x["estado"] in ("En revisión", "Aprobado", "Observado") for x in _mis)
                        _reemp = any(x in ("En revisión", "Aprobado", "Observado") for x in _post)
                        if _r["estado"] == "Devuelto" and not _reemp:
                            _dev.append(str(_r["process_id"]))
                        elif _r["estado"] == "Observado":
                            _obs.append(str(_r["process_id"]))
                        elif _r["estado"] == "Con errores" and not _vivo and not _reemp:
                            _err.append(str(_r["process_id"]))
                        elif _r["estado"] == "Aprobado":
                            _apr.append((int(_r["id"]), str(_r["process_id"]), str(_r["numero_aprobacion"] or "")))
                    for _lista, _col, _tit, _sub in (
                            (_dev, "#E8590C", "Financiera devolvió el proceso", "Corrija en SIGEN y vuelva a integrar"),
                            (_obs, "#7C4DFF", "Financiera observó el proceso", "Revise la observación"),
                            (_err, "#D93025", "Proceso con errores en Financiera", "Descargue el informe de inconsistencias")):
                        if _lista:
                            nots.append(('<div class="f"><span style="width:9px;height:9px;border-radius:50%%;background:%s;margin-top:6px;flex:none"></span>'
                                         '<div><div class="t">%s</div><div class="s">%s · %s</div></div></div>'
                                         % (_col, _tit, _e(", ".join(_lista[:4])), _sub), "pages/Reportes_Integracion.py", "Ir a Reportes Integración"))
                    if _apr:
                        _a = max(_apr)
                        nots.append(('<div class="f"><span style="width:9px;height:9px;border-radius:50%%;background:#1FB28A;margin-top:6px;flex:none"></span>'
                                     '<div><div class="t">Aprobado en Financiera</div><div class="s">%s · comprobante %s</div></div></div>'
                                     % (_e(_a[1]), _e(_a[2])), "pages/Lotes_Aprobados.py", "Ver lotes aprobados"))
            except Exception:
                pass
            if not nots:
                st.markdown('<div class="sg-notif"><div class="s" style="color:#5B7298">Sin novedades por ahora.</div></div>', unsafe_allow_html=True)
            _extras = {
                "Ver liquidación": {"ir_vista_previa": d["periodo_liq"][1] if d["periodo_liq"] else ""},
                "Ver nóminas abiertas": {"mes_filtro_estado": "Abierto", "vista_mes": "lista"},
            }
            for _n, (_h, _dest, _lab) in enumerate(nots):
                st.markdown('<div class="sg-notif">%s</div>' % _h, unsafe_allow_html=True)
                if _dest is None:
                    continue
                if _lab in _extras:
                    if st.button(_lab, key="not_ir_%d" % _n, icon=":material/arrow_right_alt:"):
                        st.session_state.update(_extras[_lab])
                        st.switch_page(_dest)
                else:
                    try:
                        st.page_link(_dest, label=_lab, icon=":material/arrow_right_alt:")
                    except Exception:
                        pass
