# -*- coding: utf-8 -*-
"""Liquidación final de prestaciones sociales (tipo de proceso «Nómina de Prestaciones Sociales»).

Replica el formato manual de liquidación (BSP, prima de servicios, indemnización de vacaciones, prima de
vacaciones, bonificación de recreación, prima de navidad y ajuste de cesantías) usando los datos de SIGEN,
y calcula los ajustes de seguridad social, parafiscales y retención del mes de retiro.
"""
import calendar
from datetime import date, timedelta

import pandas as pd

import core_liquidacion as cl

TIPO_PROCESO = "Nómina de Prestaciones Sociales"

# código del concepto en la nómina -> concepto cuyas casillas de base (salud, ARL, CCF...) se usan
CODIGO_BASE = {"BSP": "BSP", "PS": "PS", "VACRET": "VAC", "PV": "PV", "BR": "BR", "PN": "PN"}
BANDERAS = (("salud", "aplica_salud"), ("arl", "aplica_arl"), ("ccf", "aplica_ccf"),
            ("icbf", "aplica_icbf"), ("sena", "aplica_sena"))
NOMBRES = {
    "BSP": "Bonificación por servicios prestados", "PS": "Prima de servicios",
    "VACRET": "Indemnización de vacaciones", "PV": "Prima de vacaciones",
    "BR": "Bonificación especial de recreación", "PN": "Prima de navidad", "AJCESAN": "Ajuste de cesantías",
}


def _fecha(v):
    try:
        t = pd.to_datetime(v, errors="coerce")
        return None if pd.isna(t) else t.date()
    except Exception:
        return None


def dias360(ini, fin):
    """Días con la regla de 360 (mes de 30 días) contando el día inicial y el final, igual que el formato manual."""
    return (fin.year - ini.year) * 360 + (fin.month - ini.month) * 30 + (fin.day - ini.day) + 1


def _aniversario(ingreso, anio):
    try:
        return ingreso.replace(year=anio)
    except ValueError:
        return ingreso.replace(year=anio, day=28)


# ---------------------------------------------------------------- días hábiles
_FESTIVOS = {}


def _festivos(anio):
    if anio in _FESTIVOS:
        return _FESTIVOS[anio]
    fest = set()
    try:
        con = cl.conectar()
        for (f,) in con.execute("SELECT fecha FROM festivos WHERE substr(fecha,1,4)=?", (str(anio),)):
            d = _fecha(f)
            if d:
                fest.add(d)
        con.close()
    except Exception:
        fest = set()
    if not fest:
        try:
            import holidays
            fest = set(holidays.CO(years=[anio]).keys())
        except Exception:
            fest = set()
    _FESTIVOS[anio] = fest
    return fest


def es_habil(d):
    return d.weekday() < 5 and d not in _festivos(d.year)


def ventana_habil(retiro, n):
    """Días calendario que cubren n días hábiles contados desde el primer día hábil siguiente al retiro."""
    if n <= 0:
        return 0
    x = retiro + timedelta(days=1)
    while not es_habil(x):
        x += timedelta(days=1)
    inicio, cuenta = x, 0
    while True:
        if es_habil(x):
            cuenta += 1
            if cuenta == n:
                return (x - inicio).days + 1
        x += timedelta(days=1)


# ---------------------------------------------------------------- fórmulas del formato manual
def formulas(p):
    """p: ab, gr, pts, pag_bsp, pag_ps, pag_pv, pag_pn, fna, d_bsp, d_ps, d_pn, d_ces, hab, dias_ind,
    br_dias, umbral, pct_alto, pct_bajo. Devuelve los valores de cada concepto y sus bases."""
    rd = cl.redondear
    ab, gr, pts = p["ab"], p["gr"], p["pts"]
    base_bsp = ab + gr + pts
    pct = p["pct_bajo"] if base_bsp > p["umbral"] else p["pct_alto"]
    bsp = rd(base_bsp * pct / 100 / 360 * p["d_bsp"])
    dz_bsp = rd(p["pag_bsp"] / 12) if p["pag_bsp"] > 0 else rd(bsp / 12)
    base_ps = ab + pts + dz_bsp
    ps = rd((base_ps / 2) * p["d_ps"] / 360) if base_ps > 0 else 0
    dz_ps = rd(p["pag_ps"] / 12) if p["pag_ps"] > 0 else rd(ps / 12)
    base_vac = ab + gr + pts + dz_bsp + dz_ps
    vacret = rd(base_vac / 30 * p["dias_ind"])
    pv = rd(base_vac / 30 * p["hab"])
    dz_pv = rd(p["pag_pv"] / 12) if p["pag_pv"] > 0 else rd(pv / 12)
    dias_br = round(p["hab"] * p["br_dias"] / 15, 4)
    br = rd(ab / 30 * dias_br)
    base_pn = ab + gr + pts + dz_bsp + dz_ps + dz_pv
    pn = rd(base_pn / 360 * p["d_pn"])
    dz_pn = rd(p["pag_pn"] / 12) if p["pag_pn"] > 0 else rd(pn / 12)
    base_ces = base_pn + dz_pn
    cesantias = rd(base_ces / 360 * p["d_ces"])
    ajuste = 0 if cesantias < p["fna"] else rd(cesantias - p["fna"])
    return {
        "BSP": bsp, "PS": ps, "VACRET": vacret, "PV": pv, "BR": br, "PN": pn, "AJCESAN": ajuste,
        "pct_bsp": pct, "dz_bsp": dz_bsp, "dz_ps": dz_ps, "dz_pv": dz_pv, "dz_pn": dz_pn,
        "base_bsp": base_bsp, "base_ps": base_ps, "base_vac": base_vac, "base_pn": base_pn, "base_ces": base_ces,
        "dias_br": dias_br, "cesantias": cesantias,
    }


# ---------------------------------------------------------------- datos de SIGEN
def retiro_de(cedula):
    con = cl.conectar()
    r = con.execute("SELECT fecha_posesion FROM vinculaciones WHERE cedula=? AND tipo_movimiento='Retiro' "
                    "ORDER BY fecha_posesion DESC LIMIT 1", (str(cedula),)).fetchone()
    con.close()
    return _fecha(r[0]) if r else None


def _pts_en_fecha(cedula, salario, fecha):
    con = cl.conectar()
    r = con.execute(
        "SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial' "
        "AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?) "
        "ORDER BY fecha_inicial DESC LIMIT 1", (str(cedula), str(fecha), str(fecha))).fetchone()
    con.close()
    return salario * float(r[0] or 0) / 100 if r else 0.0


def _pn_proceso_anio(cedula, anio):
    """Prima de navidad del año pagada en el proceso de Nómina Prima de Navidad (0 si no existe)."""
    con = cl.conectar()
    r = con.execute(
        "SELECT COALESCE(SUM(n.valor),0) FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id "
        "WHERE n.cedula=? AND n.codigo_concepto='PN' AND m.tipo_proceso='Nómina Prima de Navidad' "
        "AND substr(m.fecha_final,1,4)=?", (str(cedula), str(anio))).fetchone()
    con.close()
    return float(r[0] or 0) if r else 0.0


def _pn_pagada(cedula, retiro):
    _actual = _pn_proceso_anio(cedula, retiro.year)
    if _actual > 0:
        return _actual
    anio = retiro.year - 1
    con = cl.conectar()
    r = con.execute(
        "SELECT n.valor FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id "
        "WHERE n.cedula=? AND n.codigo_concepto='PN' AND substr(m.fecha_final,1,4)=? ORDER BY m.id DESC LIMIT 1",
        (str(cedula), str(anio))).fetchone()
    con.close()
    if r and r[0]:
        return float(r[0])
    try:
        x = cl.calcular_prima_navidad(cedula, date(anio, 12, 1), date(anio, 12, 31))
        return float(x["valor"]) if x.get("aplica") else 0.0
    except Exception:
        return 0.0


_FNA_ESTIMADOS = {}


def _cesantias_fna(cedula, desde, retiro):
    """Cesantías consignadas al FNA: lo liquidado mes a mes en las nóminas Global y Adicional. Los meses que no tienen
    liquidación de cesantías en SIGEN se calculan internamente (con el salario de ese mes)."""
    total = 0.0
    estimados = []
    con = cl.conectar()
    try:
        fila = con.execute("SELECT asignacion_basica FROM servidores WHERE cedula=?", (str(cedula),)).fetchone()
        sal_act = float(fila[0] or 0) if fila else 0.0
        y, m = desde.year, desde.month
        while (y, m) <= (retiro.year, retiro.month):
            primero = date(y, m, 1)
            ultimo = date(y, m, calendar.monthrange(y, m)[1])
            ini, fin = max(primero, desde), min(ultimo, retiro)
            r = con.execute(
                "SELECT COALESCE(SUM(n.valor),0), COUNT(n.id) FROM nomina_liquidada n JOIN mes_liquidar mm ON mm.id=n.periodo_id "
                "WHERE n.cedula=? AND n.codigo_concepto='CESAN' AND mm.tipo_proceso IN ('Nómina Global','Nómina Adicional') "
                "AND mm.fecha_final >= ? AND mm.fecha_final <= ?", (str(cedula), str(primero), str(ultimo))).fetchone()
            if r and r[1]:
                total += float(r[0] or 0)
            else:
                est = 0.0
                try:
                    c = cl.calcular_cesantias(str(cedula), ini, fin)
                    if c.get("aplica"):
                        est = float(c["valor"])
                        sh = cl.obtener_salario_a_fecha(str(cedula), fin)
                        if sh is not None and sal_act:
                            dias = cl.calcular_dias_trabajados_mes(str(cedula), ini, fin, tipos_ausencia_excluir=["Licencia No Remunerada"],
                                                                   excluir_vacaciones=False)
                            est = max(0.0, est + (float(sh) - sal_act) / 30 * dias / 12)
                except Exception:
                    est = 0.0
                if est > 0:
                    total += est
                    estimados.append("%d-%02d" % (y, m))
            m += 1
            if m > 12:
                y, m = y + 1, 1
    finally:
        con.close()
    _FNA_ESTIMADOS[str(cedula)] = estimados
    return cl.redondear(total)


def _dias_vacaciones_disfrutados(cedula):
    con = cl.conectar()
    t = con.execute("SELECT COALESCE(SUM(dias),0) FROM vacaciones WHERE cedula=? AND subtipo IN "
                    "('Disfrutar Vacaciones','Reanudar Vacaciones')", (str(cedula),)).fetchone()[0]
    d = con.execute("SELECT COALESCE(SUM(dias),0) FROM vacaciones WHERE cedula=? AND subtipo IN "
                    "('Aplazar Vacaciones','Interrumpir Vacaciones')", (str(cedula),)).fetchone()[0]
    con.close()
    return max(0.0, float(t or 0) - float(d or 0))


def _config_bsp(anio):
    con = cl.conectar()
    c = con.execute("SELECT porcentaje_alto, porcentaje_bajo, tope_smmlv FROM conceptos_nomina WHERE codigo='BSP'").fetchone()
    s = con.execute("SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
                    (anio,)).fetchone()
    br = con.execute("SELECT dias_fijos FROM conceptos_nomina WHERE codigo='BR'").fetchone()
    con.close()
    if not c or not s:
        return None
    return {"pct_alto": float(c[0] or 53), "pct_bajo": float(c[1] or 38), "umbral": float(c[2] or 2) * float(s[0]),
            "br_dias": float(br[0]) if br and br[0] else 3.0}


def calcular_prestaciones(cedula, retiro=None):
    """Calcula la liquidación final de un servidor. Devuelve un dict con 'error' o con las líneas y periodos."""
    cedula = str(cedula)
    con = cl.conectar()
    emp = con.execute("SELECT nombres, apellidos, fecha_ingreso, asignacion_basica FROM servidores WHERE cedula=?",
                      (cedula,)).fetchone()
    con.close()
    if not emp:
        return {"error": "El servidor no existe."}
    ingreso = _fecha(emp[2])
    if ingreso is None:
        return {"error": "El servidor no tiene fecha de ingreso."}
    retiro = retiro or retiro_de(cedula)
    if retiro is None:
        return {"error": "El servidor no tiene un retiro registrado en Movimiento de Personal."}
    if retiro < ingreso:
        return {"error": "La fecha de retiro es anterior a la de ingreso."}
    cfg = _config_bsp(retiro.year)
    if cfg is None:
        return {"error": "Falta el concepto BSP o el SMMLV del año %d." % retiro.year}

    ab = float(emp[3] or 0)
    pts = _pts_en_fecha(cedula, ab, retiro)

    # periodos
    aniv = None
    for a in range(ingreso.year, retiro.year + 1):
        c = _aniversario(ingreso, a)
        if ingreso < c <= retiro:
            aniv = c
    ini_bsp = aniv or ingreso
    anio_ps = retiro.year if retiro >= date(retiro.year, 7, 1) else retiro.year - 1
    ini_ps = max(ingreso, date(anio_ps, 7, 1))
    ini_anio = max(ingreso, date(retiro.year, 1, 1))

    causadas = round(dias360(ingreso, retiro) * 15 / 360, 2)
    disfrutadas = _dias_vacaciones_disfrutados(cedula)
    hab = round(max(0.0, causadas - disfrutadas), 2)
    n = int(hab)
    dias_ind = round(ventana_habil(retiro, n) + (hab - n), 2) if hab > 0 else 0.0
    # inicio informativo del periodo de vacaciones pendiente
    periodos_completos = int(disfrutadas // 15)
    ini_vac = _aniversario(ingreso, ingreso.year + periodos_completos)
    if ini_vac > retiro:
        ini_vac = ingreso

    pag = {
        "pag_bsp": cl.obtener_ultima_bsp_pagada(cedula, retiro),
        "pag_ps": cl.obtener_ultima_ps_pagada(cedula, retiro),
        "pag_pv": cl.obtener_ultima_pv_pagada(cedula, retiro),
        "pag_pn": _pn_pagada(cedula, retiro),
    }
    fna = _cesantias_fna(cedula, ini_anio, retiro)

    p = dict(ab=ab, gr=0.0, pts=pts, fna=fna, d_bsp=dias360(ini_bsp, retiro), d_ps=dias360(ini_ps, retiro),
             d_pn=dias360(ini_anio, retiro), d_ces=dias360(ini_anio, retiro), hab=hab, dias_ind=dias_ind,
             br_dias=cfg["br_dias"], umbral=cfg["umbral"], pct_alto=cfg["pct_alto"], pct_bajo=cfg["pct_bajo"], **pag)
    f = formulas(p)

    def per(a, b):
        return "Del %s al %s" % (a.strftime("%d/%m/%Y"), b.strftime("%d/%m/%Y"))

    lineas = [
        {"codigo": "BSP", "concepto": NOMBRES["BSP"], "periodo": per(ini_bsp, retiro), "base": f["base_bsp"], "dias": p["d_bsp"], "valor": f["BSP"]},
        {"codigo": "PS", "concepto": NOMBRES["PS"], "periodo": per(ini_ps, retiro), "base": f["base_ps"], "dias": p["d_ps"], "valor": f["PS"]},
        {"codigo": "VACRET", "concepto": NOMBRES["VACRET"], "periodo": per(ini_vac, retiro) + " (%.2f días calendario)" % dias_ind,
         "base": f["base_vac"], "dias": dias_ind, "valor": f["VACRET"]},
        {"codigo": "PV", "concepto": NOMBRES["PV"], "periodo": per(ini_vac, retiro) + " (%.2f días)" % hab, "base": f["base_vac"], "dias": hab, "valor": f["PV"]},
        {"codigo": "BR", "concepto": NOMBRES["BR"], "periodo": per(ini_vac, retiro) + " (%.2f días)" % f["dias_br"], "base": ab, "dias": f["dias_br"], "valor": f["BR"]},
        {"codigo": "PN", "concepto": NOMBRES["PN"], "periodo": per(ini_anio, retiro), "base": f["base_pn"], "dias": p["d_pn"], "valor": f["PN"]},
        {"codigo": "AJCESAN", "concepto": NOMBRES["AJCESAN"], "periodo": per(ini_anio, retiro), "base": f["base_ces"], "dias": p["d_ces"], "valor": f["AJCESAN"]},
    ]
    pn_proceso = _pn_proceso_anio(cedula, retiro.year)
    if pn_proceso > 0:
        for l in lineas:
            if l["codigo"] == "PN":
                l["valor"] = 0
                l["dias"] = 0
                l["periodo"] = per(ini_anio, retiro) + " (Pagada con la Prima de Navidad %d)" % retiro.year
    _cand = {"BSP": ini_bsp, "PS": ini_ps, "VACRET": ini_vac, "PV": ini_vac, "BR": ini_vac, "PN": ini_anio, "AJCESAN": ini_anio}
    _fechas = [_cand[l["codigo"]] for l in lineas if l["valor"] and l["valor"] > 0 and l["codigo"] in _cand]
    ini_min = min(_fechas) if _fechas else retiro
    return {
        "ini_min": ini_min, "error": None, "cedula": cedula, "fna_estimados": list(_FNA_ESTIMADOS.get(cedula, [])), "pn_proceso": pn_proceso, "nombre": "%s %s" % (emp[0], emp[1]), "ingreso": ingreso, "retiro": retiro,
        "asignacion": ab, "pts": pts, "entradas": p, "calculo": f, "lineas": lineas,
        "cesantias_calculadas": f["cesantias"], "cesantias_fna": fna,
        "total": sum(l["valor"] for l in lineas),
        "vac": {"causadas": causadas, "disfrutadas": disfrutadas, "pendientes": hab, "inicio": ini_vac},
    }


# ---------------------------------------------------------------- seguridad social, parafiscales y retención
def _casilla(codigo, columna):
    """'Sí'/'No' de la casilla; None si el concepto no existe o la casilla está vacía."""
    con = cl.conectar()
    try:
        r = con.execute("SELECT %s FROM conceptos_nomina WHERE codigo=?" % columna, (codigo,)).fetchone()
    except Exception:
        r = None
    con.close()
    if not r or r[0] is None or str(r[0]).strip() == "":
        return None
    return str(r[0]).strip() == "Sí"


def _casilla_concepto(codigo, columna):
    """La indemnización de vacaciones usa las casillas de VACRET y, si están vacías, las de VAC."""
    v = _casilla(codigo, columna)
    if v is None and codigo == "VACRET":
        v = _casilla("VAC", columna)
    return bool(v)


def _pagado_en_mes(cedula, mes_ini, mes_fin):
    """Valores ya liquidados en las nóminas Global/Adicional del mes de retiro."""
    con = cl.conectar()
    rows = con.execute(
        "SELECT n.codigo_concepto, COALESCE(SUM(n.valor),0) FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id "
        "WHERE n.cedula=? AND m.tipo_proceso IN ('Nómina Global','Nómina Adicional') AND m.fecha_inicial <= ? AND m.fecha_final >= ? "
        "AND n.codigo_concepto IN ('SALUD_EMP','SALUD_PAT','PENSION_EMP','PENSION_PAT','FSP','ARL','CCF','ICBF','SENA') "
        "GROUP BY n.codigo_concepto", (str(cedula), str(mes_fin), str(mes_ini))).fetchall()
    try:
        ibc = con.execute(
            "SELECT COALESCE(SUM(i.ibc_salud),0), COALESCE(SUM(i.ibc_arl),0), COALESCE(SUM(i.ibc_ccf),0), "
            "COALESCE(SUM(i.ibc_icbf),0), COALESCE(SUM(i.ibc_sena),0) FROM ibc_detalle i JOIN mes_liquidar m ON m.id=i.periodo_id "
            "WHERE i.cedula=? AND m.tipo_proceso IN ('Nómina Global','Nómina Adicional') AND m.fecha_inicial <= ? AND m.fecha_final >= ?",
            (str(cedula), str(mes_fin), str(mes_ini))).fetchone()
    except Exception:
        ibc = None
    con.close()
    return {k: float(v) for k, v in rows}, ibc


def ajustes_seguridad_social(cedula, retiro, valores):
    """Recalcula el mes de retiro sumando las prestaciones que hacen base y resta lo ya liquidado."""
    mes_ini = date(retiro.year, retiro.month, 1)
    mes_fin = date(retiro.year, retiro.month, calendar.monthrange(retiro.year, retiro.month)[1])
    extras = {}
    for _, col in BANDERAS:
        extras[col] = sum(float(valores.get(cod, 0) or 0) for cod in CODIGO_BASE if _casilla_concepto(cod, col))
    pagado, ibc_pag = _pagado_en_mes(cedula, mes_ini, mes_fin)
    avisos = []
    if not pagado:
        avisos.append("El mes de retiro no tiene nómina liquidada; se calculó el mes completo con las prestaciones.")
    ced = str(cedula)
    for col, v in extras.items():
        cl._IBC_EXTRA[(ced, col)] = v
    try:
        r_s = cl.calcular_salud(ced, mes_ini, mes_fin)
        r_p = cl.calcular_pension(ced, mes_ini, mes_fin)
        r_f = cl.calcular_fsp(ced, mes_ini, mes_fin)
        r_arl = cl.calcular_arl(ced, mes_ini, mes_fin)
        r_ccf = cl.calcular_ccf(ced, mes_ini, mes_fin)
        r_icbf = cl.calcular_icbf(ced, mes_ini, mes_fin)
        r_sena = cl.calcular_sena(ced, mes_ini, mes_fin)
    finally:
        for col in extras:
            cl._IBC_EXTRA.pop((ced, col), None)

    def ok(r):
        return r and r.get("aplica") and not r.get("error")

    nuevo = {
        "SALUD_EMP": r_s.get("valor_empleado", 0.0) if ok(r_s) else 0.0,
        "SALUD_PAT": r_s.get("valor_patron", 0.0) if ok(r_s) else 0.0,
        "PENSION_EMP": r_p.get("valor_empleado", 0.0) if ok(r_p) else 0.0,
        "PENSION_PAT": r_p.get("valor_patron", 0.0) if ok(r_p) else 0.0,
        "FSP": r_f.get("valor", 0.0) if ok(r_f) else 0.0,
        "ARL": r_arl.get("valor", 0.0) if ok(r_arl) else 0.0,
        "CCF": r_ccf.get("valor", 0.0) if ok(r_ccf) else 0.0,
        "ICBF": r_icbf.get("valor", 0.0) if ok(r_icbf) else 0.0,
        "SENA": r_sena.get("valor", 0.0) if ok(r_sena) else 0.0,
    }
    for r, nom in ((r_s, "salud"), (r_p, "pensión"), (r_f, "solidaridad"), (r_arl, "ARL"), (r_ccf, "CCF"), (r_icbf, "ICBF"), (r_sena, "SENA")):
        if r and r.get("error"):
            avisos.append("No se pudo calcular %s: %s" % (nom, r["error"]))
    delta = {}
    for cod, val in nuevo.items():
        d = float(val or 0) - pagado.get(cod, 0.0)
        if d > 0:
            delta[cod] = cl.redondear(d)
        elif d < 0:
            avisos.append("%s: lo ya liquidado (%s) es mayor que el recálculo (%s); no se genera ajuste." %
                          (cod, f"{pagado.get(cod, 0.0):,.0f}", f"{float(val or 0):,.0f}"))
    nuevo_ibc = {"salud": r_s.get("ibc", 0) if ok(r_s) else 0, "arl": r_arl.get("ibc", 0) if ok(r_arl) else 0,
                 "ccf": r_ccf.get("ibc", 0) if ok(r_ccf) else 0, "icbf": r_icbf.get("ibc", 0) if ok(r_icbf) else 0,
                 "sena": r_sena.get("ibc", 0) if ok(r_sena) else 0}
    pag_ibc = dict(zip(("salud", "arl", "ccf", "icbf", "sena"), [float(x or 0) for x in (ibc_pag or (0, 0, 0, 0, 0))]))
    ibc_adic = {"pension": 0.0}
    for k in nuevo_ibc:
        ibc_adic[k] = max(0.0, float(nuevo_ibc[k] or 0) - pag_ibc.get(k, 0.0))
    ibc_adic["pension"] = ibc_adic["salud"]
    return {"delta": delta, "extras": extras, "pagado": pagado, "ibc": ibc_adic, "avisos": avisos}


def retencion_prestaciones(cedula, ini, fin, valores, delta_ss):
    """Retención en la fuente calculada con el procedimiento normal, sobre los valores de las prestaciones."""
    ced = str(cedula)
    ctx = {k: float(valores.get(k, 0) or 0) for k in ("BSP", "PS", "VACRET", "PV", "BR", "PN")}
    ctx["SALUD_EMP"] = float(delta_ss.get("SALUD_EMP", 0) or 0)
    ctx["PENSION_EMP"] = float(delta_ss.get("PENSION_EMP", 0) or 0)
    ctx["FSP"] = float(delta_ss.get("FSP", 0) or 0)
    cl._CTX_PRESTACIONES[ced] = ctx
    try:
        det = {}
        r = cl.calcular_retencion_fuente(ced, ini, fin, det)
        if not r.get("aplica") or r.get("error"):
            return 0.0, None, r.get("error")
        for k in ("ingreso_gravado_uvt", "impuesto_uvt", "rango_uvt", "porcentaje_tramo", "tarifa_marginal_uvt"):
            if r.get(k) is not None:
                det[k] = r.get(k)
        sin_ben = r.get("valor", 0.0)
        if float(det.get("afc") or 0) + float(det.get("avfp") or 0) > 0:
            r_sb = cl.calcular_retencion_fuente(ced, ini, fin, None, True)
            if r_sb.get("aplica") and not r_sb.get("error"):
                sin_ben = r_sb.get("valor", 0.0)
        det["valor_retencion_sin_beneficio"] = sin_ben
        det["valor_retencion"] = r.get("valor", 0.0)
        return r.get("valor", 0.0), det, None
    finally:
        cl._CTX_PRESTACIONES.pop(ced, None)


def nominas_abiertas(cedula, ingreso, retiro):
    """Nóminas Global/Adicional anteriores al retiro (o que lo contienen) que aún no están cerradas."""
    con = cl.conectar()
    rows = con.execute(
        "SELECT tipo_proceso, fecha_inicial, fecha_final, COALESCE(estado,'') FROM mes_liquidar "
        "WHERE tipo_proceso IN ('Nómina Global','Nómina Adicional','Nómina Prima de Servicios','Nómina Prima de Navidad') "
        "AND fecha_inicial <= ? AND fecha_final >= ? "
        "AND COALESCE(estado,'') <> 'Cerrado' ORDER BY fecha_inicial", (str(retiro), str(ingreso))).fetchall()
    con.close()
    return rows


def bloqueo_nominas_abiertas(cedulas):
    """Mensaje de bloqueo si a algún servidor elegido le faltan nóminas por cerrar; None si todo está cerrado."""
    for ced in (cedulas or []):
        con = cl.conectar()
        emp = con.execute("SELECT nombres, apellidos, fecha_ingreso FROM servidores WHERE cedula=?", (str(ced),)).fetchone()
        con.close()
        ingreso, retiro = (_fecha(emp[2]) if emp else None), retiro_de(ced)
        if not emp or ingreso is None or retiro is None:
            continue
        ab = nominas_abiertas(ced, ingreso, retiro)
        if ab:
            meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
            nombres = []
            for t, i, f, e in ab[:6]:
                d = _fecha(i)
                if not d:
                    nombres.append("%s %s a %s" % (t, i, f))
                elif t in ("Nómina Prima de Navidad", "Nómina Prima de Servicios"):
                    nombres.append("%s %d" % (t, d.year))
                elif t == "Nómina Adicional":
                    nombres.append("Nómina Adicional %s de %d" % (meses[d.month - 1], d.year))
                else:
                    nombres.append("Nómina %s de %d" % (meses[d.month - 1], d.year))
            if len(nombres) == 1:
                return "No se puede realizar el proceso de liquidación porque la %s está abierta." % nombres[0]
            return "No se puede realizar el proceso de liquidación porque las siguientes nóminas están abiertas: %s." % ", ".join(nombres)
    return None


def liquidar_servidor(cedula, ini, fin):
    """Todo lo que se guarda en nomina_liquidada para un servidor en la nómina de prestaciones."""
    r = calcular_prestaciones(cedula)
    if r.get("error"):
        return {"error": r["error"]}
    _ab = nominas_abiertas(cedula, r["ingreso"], r["retiro"])
    if _ab:
        _txt = "; ".join("%s %s a %s (%s)" % (t, i, f, e or "sin estado") for t, i, f, e in _ab[:6])
        return {"error": "Para liquidar las prestaciones sociales deben estar cerradas las nóminas anteriores al retiro y la del mes de retiro. Faltan por cerrar: " + _txt}
    valores = {l["codigo"]: l["valor"] for l in r["lineas"]}
    resultados = [(cod, float(v)) for cod, v in valores.items() if v and v > 0]
    ss = ajustes_seguridad_social(cedula, r["retiro"], valores)
    for cod, v in ss["delta"].items():
        resultados.append((cod, float(v)))
    _m_ini = date(r["retiro"].year, r["retiro"].month, 1)
    _m_fin = date(r["retiro"].year, r["retiro"].month, calendar.monthrange(r["retiro"].year, r["retiro"].month)[1])
    ret_val, ret_det, ret_err = retencion_prestaciones(cedula, _m_ini, _m_fin, valores, ss["delta"])
    avisos = list(ss["avisos"])
    if ret_err:
        avisos.append("Retención: " + str(ret_err))
    if ret_val and ret_val > 0:
        resultados.append(("RETENCION", float(ret_val)))
    return {"error": None, "resultados": resultados, "retencion_detalle": ret_det, "ibc": ss["ibc"], "avisos": avisos,
            "detalle": r, "ss": ss, "retencion": ret_val}


# ---------------------------------------------------------------- vista previa y Excel informativo
def _fmt(v):
    try:
        return "{:,.0f}".format(float(v or 0)).replace(",", ".")
    except Exception:
        return str(v)


def _liquidado(cedula, periodo_id):
    con = cl.conectar()
    rows = con.execute("SELECT codigo_concepto, COALESCE(SUM(valor),0) FROM nomina_liquidada WHERE periodo_id=? AND cedula=? "
                       "GROUP BY codigo_concepto", (int(periodo_id), str(cedula))).fetchall()
    con.close()
    return {k: float(v) for k, v in rows}


DEVENGOS = ("BSP", "PS", "VACRET", "PV", "BR", "PN", "AJCESAN")
DEDUCCIONES = (("RETENCION", "Retención en la fuente prestaciones sociales"), ("SALUD_EMP", "Descuento de salud"),
               ("PENSION_EMP", "Descuento de pensión"), ("FSP", "Descuento de solidaridad"))


def datos_informe(cedula, periodo_id):
    r = calcular_prestaciones(cedula)
    if r.get("error"):
        return {"error": r["error"]}
    liq = _liquidado(cedula, periodo_id)
    lineas = []
    for l in r["lineas"]:
        guardado = liq.get(l["codigo"], 0.0)
        lineas.append(dict(l, guardado=guardado, igual=abs(guardado - float(l["valor"] or 0)) < 1))
    total_dev = sum(liq.get(c, 0.0) for c in DEVENGOS)
    ded = [(nom, liq.get(c, 0.0)) for c, nom in DEDUCCIONES]
    total_ded = sum(v for _, v in ded)
    _f = lambda x: x.strftime("%d/%m/%Y")
    _mes = "Del %s al %s" % (_f(date(r["retiro"].year, r["retiro"].month, 1)), _f(r["retiro"]))
    _ret = "Del %s al %s" % (_f(r["ini_min"]), _f(r["retiro"]))
    per_dev = {l["codigo"]: l["periodo"] for l in r["lineas"]}
    per_ded = [_ret if c == "RETENCION" else _mes for c, _n in DEDUCCIONES]
    r.update({"per_dev": per_dev, "per_ded": per_ded, "lineas": lineas, "liq": liq, "total_dev": total_dev, "ded": ded, "total_ded": total_ded,
              "neto": total_dev - total_ded})
    return r


def excel_informativo(cedula, periodo_id):
    """Excel informativo con el mismo formato del cálculo manual. Devuelve los bytes del archivo."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    d = datos_informe(cedula, periodo_id)
    if d.get("error"):
        raise ValueError(d["error"])
    p, f = d["entradas"], d["calculo"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Liquidación"
    neg = Font(bold=True)
    gris = PatternFill("solid", fgColor="E8EAF0")
    borde = Border(*(Side(style="thin", color="999999"),) * 4)
    num = '#,##0'

    def fila(r, valores, negrita=False, fondo=False, formato=None):
        for j, v in enumerate(valores, start=1):
            c = ws.cell(row=r, column=j, value=v)
            if negrita:
                c.font = neg
            if fondo:
                c.fill = gris
            if formato and isinstance(v, (int, float)):
                c.number_format = formato
            if v not in (None, ""):
                c.border = borde

    r = 1
    ws.cell(row=r, column=1, value="LIQUIDACIÓN DE PRESTACIONES SOCIALES").font = Font(bold=True, size=13)
    r += 1
    ws.cell(row=r, column=1, value=d["nombre"] + " - C.C. " + d["cedula"]).font = neg
    r += 2
    fila(r, ["DATOS", "VALOR"], True, True); r += 1
    for nom, val, fmt in (
        ("Fecha de ingreso", d["ingreso"].strftime("%d/%m/%Y"), None), ("Fecha de retiro", d["retiro"].strftime("%d/%m/%Y"), None),
        ("Asignación básica", p["ab"], num), ("Prima técnica salarial", p["pts"], num), ("Gastos de representación", p["gr"], num),
        ("Bonificación por servicios prestados pagada", p["pag_bsp"], num), ("1/12 BSP", f["dz_bsp"], num),
        ("Prima de servicios pagada", p["pag_ps"], num), ("1/12 Prima de servicios", f["dz_ps"], num),
        ("Prima de vacaciones pagada", p["pag_pv"], num), ("1/12 Prima de vacaciones", f["dz_pv"], num),
        ("Prima de navidad pagada", p["pag_pn"], num), ("1/12 Prima de navidad", f["dz_pn"], num),
        ("Cesantías consignadas al FNA", p["fna"], num)):
        fila(r, [nom, val], formato=fmt); r += 1
    r += 1
    v = d["vac"]
    fila(r, ["VACACIONES (REGLA DE 3)", "VALOR"], True, True); r += 1
    for nom, val in (("Días laborados desde el ingreso (360)", dias360(d["ingreso"], d["retiro"])),
                     ("Días hábiles causados (×15÷360)", v["causadas"]), ("Días hábiles disfrutados", v["disfrutadas"]),
                     ("Días hábiles pendientes", v["pendientes"]), ("Días calendario de indemnización", p["dias_ind"]),
                     ("Días hábiles de recreación", f["dias_br"])):
        fila(r, [nom, val]); r += 1
    r += 1
    fila(r, ["CONCEPTO", "PERIODO POR RECONOCER", "BASE", "DÍAS", "VALOR"], True, True); r += 1
    for l in d["lineas"]:
        fila(r, [l["concepto"], l["periodo"], l["base"], l["dias"], l["valor"]], formato=num); r += 1
    fila(r, ["TOTAL LIQUIDACIÓN", "", "", "", sum(float(l["valor"] or 0) for l in d["lineas"])], True, formato=num); r += 1
    fila(r, ["Cesantías calculadas", "", "", "", f["cesantias"]], formato=num); r += 2
    fila(r, ["CONCEPTO LIQUIDADO EN SIGEN", "PERIODO POR RECONOCER", "VALOR"], True, True); r += 1
    for c in DEVENGOS:
        fila(r, [NOMBRES[c], d["per_dev"].get(c, ""), d["liq"].get(c, 0.0)], formato=num); r += 1
    fila(r, ["TOTAL DEVENGOS", "", d["total_dev"]], True, formato=num); r += 2
    fila(r, ["DEDUCCIONES", "PERIODO POR RECONOCER", "VALOR"], True, True); r += 1
    for (nom, val), per_ in zip(d["ded"], d["per_ded"]):
        fila(r, [nom, per_, val], formato=num); r += 1
    fila(r, ["TOTAL DEDUCCIONES", "", d["total_ded"]], True, formato=num); r += 2
    fila(r, ["TOTAL A GIRAR", "", d["neto"]], True, True, formato=num)
    for col, ancho in zip("ABCDE", (46, 42, 16, 12, 16)):
        ws.column_dimensions[col].width = ancho
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def vista_previa(st, periodo, servidores_df):
    """Pantalla de vista previa de la nómina de prestaciones sociales (un servidor a la vez)."""
    import pandas as pd
    con = cl.conectar()
    ceds = [r[0] for r in con.execute("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (int(periodo["id"]),))]
    nombres = {str(r[0]): "%s %s" % (r[1], r[2]) for r in con.execute("SELECT cedula, nombres, apellidos FROM servidores")}
    con.close()
    if not ceds:
        st.info("Este periodo aún no tiene servidores liquidados. Ejecute la liquidación para ver la Vista Previa.")
        return
    opciones = {"%s - %s" % (c, nombres.get(str(c), "")): str(c) for c in ceds}
    sel = st.selectbox("Servidor liquidado", list(opciones.keys()), index=None, placeholder="Escoja una opción", key="liq_vp_prest_srv")
    if sel is not None:
        ced = opciones[sel]
        d = datos_informe(ced, periodo["id"])
        if d.get("error"):
            st.error(d["error"])
            return
        p, f, v = d["entradas"], d["calculo"], d["vac"]
        st.markdown("**%s** · Ingreso: %s · Retiro: %s · Asignación básica: $%s" %
                    (d["nombre"], d["ingreso"].strftime("%d/%m/%Y"), d["retiro"].strftime("%d/%m/%Y"), _fmt(p["ab"])))
        if any(not l["igual"] for l in d["lineas"]):
            st.warning("Los datos de SIGEN cambiaron después de liquidar: algún valor recalculado difiere del liquidado. "
                       "Vuelva a liquidar para actualizarlo.")
        if d.get("fna_estimados"):
            st.warning("Los meses %s no tienen cesantías liquidadas en SIGEN; para las cesantías consignadas al FNA se calcularon internamente." %
                       ", ".join(d["fna_estimados"]))
        if d.get("pn_proceso"):
            st.info("La prima de navidad de %d ($%s) ya se pagó en el proceso de Prima de Navidad; no se liquida en prestaciones." %
                    (d["retiro"].year, _fmt(d["pn_proceso"])))
        elif d["retiro"].month == 12:
            st.warning("El retiro es en diciembre y no se encontró la prima de navidad en el proceso de Prima de Navidad; se liquidó aquí.")
        st.markdown("#### Datos para las bases")
        st.dataframe(pd.DataFrame([
            ["Bonificación por servicios prestados pagada", _fmt(p["pag_bsp"]), _fmt(f["dz_bsp"])],
            ["Prima de servicios pagada", _fmt(p["pag_ps"]), _fmt(f["dz_ps"])],
            ["Prima de vacaciones pagada", _fmt(p["pag_pv"]), _fmt(f["dz_pv"])],
            ["Prima de navidad pagada", _fmt(p["pag_pn"]), _fmt(f["dz_pn"])],
            ["Cesantías consignadas al FNA", _fmt(p["fna"]), ""]], columns=["Concepto", "Valor pagado", "Doceava (1/12)"]),
            hide_index=True, use_container_width=True)
        st.markdown("#### Vacaciones")
        st.dataframe(pd.DataFrame([[
            dias360(d["ingreso"], d["retiro"]), v["causadas"], v["disfrutadas"], v["pendientes"], p["dias_ind"], f["dias_br"]]],
            columns=["Días laborados (360)", "Días hábiles causados", "Días hábiles disfrutados", "Días hábiles pendientes",
                     "Días calendario indemnización", "Días hábiles recreación"]), hide_index=True, use_container_width=True)
        st.markdown("#### Liquidación por concepto")
        st.dataframe(pd.DataFrame([[l["concepto"], l["periodo"], _fmt(l["base"]), l["dias"], _fmt(l["valor"]), _fmt(l["guardado"])]
                                   for l in d["lineas"]],
                                  columns=["Concepto", "Periodo por reconocer", "Base", "Días", "Valor calculado", "Valor liquidado"]),
                     hide_index=True, use_container_width=True)
        st.caption("Cesantías calculadas: $%s · Consignadas al FNA: $%s" % (_fmt(f["cesantias"]), _fmt(p["fna"])))
        c1, c2, c3 = st.columns(3)
        c1.metric("Total devengos", "$" + _fmt(d["total_dev"]))
        c2.metric("Total deducciones", "$" + _fmt(d["total_ded"]))
        c3.metric("Total a girar", "$" + _fmt(d["neto"]))
        st.dataframe(pd.DataFrame([[n, pr, _fmt(x)] for (n, x), pr in zip(d["ded"], d["per_ded"])],
                                  columns=["Deducción", "Periodo por reconocer", "Valor"]),
                     hide_index=True, use_container_width=True)
        try:
            st.download_button("📥 Descargar Excel informativo", data=excel_informativo(ced, periodo["id"]),
                               file_name="liquidacion_prestaciones_%s.xlsx" % ced,
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="liq_vp_prest_xlsx")
        except Exception as e:
            st.error("No se pudo generar el Excel: " + str(e))
