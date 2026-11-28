# -*- coding: utf-8 -*-
"""Plano de seguridad social (PILA) - SIGEN. Estructura segun Resolucion 2388 de 2016 / Anexo Tecnico 2."""
import io
import sqlite3
import re
import unicodedata
from datetime import date, datetime, timedelta

import pandas as pd

_ENC = [(2, "N"), (1, "N"), (4, "N"), (200, "A"), (2, "A"), (16, "A"), (1, "N"), (1, "A"), (10, "N"),
        (10, "A"), (1, "A"), (10, "A"), (40, "A"), (6, "A"), (7, "A"), (7, "A"), (10, "N"), (10, "A"),
        (5, "N"), (12, "N"), (2, "N"), (2, "N")]
_DET = ([(2, "N"), (5, "N"), (2, "A"), (16, "A"), (2, "N"), (2, "N"), (1, "A"), (1, "A"), (2, "A"), (3, "A"),
         (20, "A"), (30, "A"), (20, "A"), (30, "A")]
        + [(1, "A")] * 15
        + [(2, "N"), (6, "A"), (6, "A"), (6, "A"), (6, "A"), (6, "A"), (2, "N"), (2, "N"), (2, "N"), (2, "N"),
           (9, "N"), (1, "A"), (9, "N"), (9, "N"), (9, "N"), (9, "N"), (7, "N"), (9, "N"), (9, "N"), (9, "N"),
           (9, "N"), (9, "N"), (9, "N"), (9, "N"), (7, "N"), (9, "N"), (9, "N"), (15, "A"), (9, "N"), (15, "A"),
           (9, "N"), (9, "N"), (9, "N"), (9, "N"), (7, "N"), (9, "N"), (7, "N"), (9, "N"), (7, "N"), (9, "N"),
           (7, "N"), (9, "N"), (7, "N"), (9, "N"), (2, "A"), (16, "A"), (1, "A"), (6, "A"), (1, "A"), (1, "A")]
        + [(10, "A")] * 15
        + [(9, "N"), (3, "N"), (10, "A"), (7, "N")])
assert len(_ENC) == 22 and sum(l for l, _ in _ENC) == 359
assert len(_DET) == 98 and sum(l for l, _ in _DET) == 693

PARAMS_DEFECTO = {
    "razon_social": "ADMINISTRADORA DE LOS RECURSOS DEL SISTEMA GENERAL DE SEGURIDAD SOCIAL EN SALUD - ADRES",
    "tipo_planilla": "E",
    "forma_presentacion": "U",
    "codigo_sucursal": "",
    "nombre_sucursal": "",
    "codigo_arl": "14-23",
    "tipo_aportante": "01",
    "codigo_operador": "00",
    "tipo_cotizante": "01",
    "subtipo_cotizante": "00",
    "clase_riesgo": "1",
    "centro_trabajo": "1",
    "actividad_economica": "1841201",
    "exonerado": "N",
    "tipo_salario": "F",
    "codigo_municipio_trabajo": "11001",
}
PARAMS_ETIQUETAS = {
    "razon_social": "Razón social del aportante",
    "tipo_planilla": "Tipo de planilla",
    "forma_presentacion": "Forma de presentación",
    "codigo_sucursal": "Código de sucursal (opcional)",
    "nombre_sucursal": "Nombre de sucursal (opcional)",
    "codigo_arl": "Código de la ARL",
    "tipo_aportante": "Tipo de aportante",
    "codigo_operador": "Código del operador",
    "tipo_cotizante": "Tipo de cotizante",
    "subtipo_cotizante": "Subtipo de cotizante",
    "clase_riesgo": "Clase de riesgo",
    "centro_trabajo": "Centro de trabajo",
    "actividad_economica": "Actividad económica ARL",
    "exonerado": "Exonerado de aportes (S/N)",
    "tipo_salario": "Tipo de salario (F fijo, V variable, X integral)",
    "codigo_municipio_trabajo": "Código DIVIPOLA del lugar de trabajo (5 dígitos, ej. 11001)",
}

TIPOS_AUSENCIA_EXCLUIR = ["Incapacidad", "Licencia No Remunerada", "Permiso Remunerado", "Licencia de Luto"]
PCT_SALUD = 12.5
PCT_PENSION = 16.0
PCT_SALUD_LNR = 8.5
PCT_PENSION_LNR = 12.0


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def dv_nit(nit):
    nit = re.sub(r"\D", "", str(nit or ""))
    pesos = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]
    s = sum(int(d) * p for d, p in zip(reversed(nit), pesos))
    r = s % 11
    return str(r if r < 2 else 11 - r)


def _d(x):
    if x is None or x == "":
        return None
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    try:
        return pd.to_datetime(str(x)).date()
    except Exception:
        return None


def _entero(v):
    try:
        return int(round(float(v or 0)))
    except Exception:
        return 0


def _tarifa(pct, dec=5):
    return ("%0." + str(dec) + "f") % (float(pct) / 100.0)


def _ascii(s):
    s = str(s or "").upper()
    out = []
    for ch in s:
        if ch == "Ñ":
            out.append(ch)
            continue
        n = unicodedata.normalize("NFKD", ch)
        n = "".join(c for c in n if not unicodedata.combining(c))
        out.append(n if all(ord(c) < 128 for c in n) else " ")
    return " ".join("".join(out).split())


_PARTICULAS = {"DE", "DEL", "LA", "LAS", "LOS", "SAN", "SANTA", "Y", "VAN", "VON", "DA", "DI", "MC", "MAC"}


def _partir(primero, segundo, apellido):
    """Si el segundo viene vacio y el primero trae dos palabras, los separa en primero y segundo."""
    p = _ascii(primero)
    s = _ascii(segundo)
    if s or " " not in p:
        return p, s, False
    tok = p.split()
    k = 0
    while k < len(tok) - 1 and tok[k] in _PARTICULAS:
        k += 1
    k += 1
    return " ".join(tok[:k]), " ".join(tok[k:]), bool(tok[k:])


def _armar(layout, valores):
    partes = []
    for i, (lon, tipo) in enumerate(layout, 1):
        v = valores.get(i)
        if v is None:
            v = "0" * lon if tipo == "N" else ""
        if isinstance(v, (int, float)):
            v = str(int(round(v)))
        v = str(v)
        if tipo == "N" and v != "" and not v.strip() == "":
            v = v.rjust(lon, "0")
        v = v[:lon]
        v = v.ljust(lon) if (tipo == "A" or v.strip() == "") else v.rjust(lon, "0")
        partes.append(v)
    linea = "".join(partes)
    assert len(linea) == sum(l for l, _ in layout), "longitud inesperada"
    return linea


def _col(cols, *opciones):
    bajo = {c.lower(): c for c in cols}
    for o in opciones:
        if o.lower() in bajo:
            return bajo[o.lower()]
    for o in opciones:
        toks = o.lower().split("+")
        for cl_, orig in bajo.items():
            if all(t in cl_ for t in toks):
                return orig
    return None


def cargar_parametros(con):
    con.execute("CREATE TABLE IF NOT EXISTS pila_parametros (clave TEXT PRIMARY KEY, valor TEXT)")
    con.commit()
    p = dict(PARAMS_DEFECTO)
    for k, v in con.execute("SELECT clave, valor FROM pila_parametros"):
        if k in p:
            p[k] = "" if v is None else str(v)
    return p


def guardar_parametros(con, params):
    con.execute("CREATE TABLE IF NOT EXISTS pila_parametros (clave TEXT PRIMARY KEY, valor TEXT)")
    for k, v in params.items():
        con.execute("INSERT OR REPLACE INTO pila_parametros (clave, valor) VALUES (?, ?)", (k, str(v)))
    con.commit()


def _catalogo(con):
    try:
        df = pd.read_sql_query("SELECT * FROM catalogos_prestadores", con)
    except Exception:
        return {}
    ct, cn, cc = _col(df.columns, "tipo"), _col(df.columns, "nombre"), _col(df.columns, "codigo")
    cat = {}
    if not (ct and cn and cc):
        return cat
    for _, r in df.iterrows():
        t = str(r[ct] or "").strip().upper()
        cod = str(r[cc] or "").strip()
        nom = _norm(r[cn])
        if t and cod and nom:
            cat.setdefault(t, []).append((nom, cod))
    return cat


def _resolver(cat, tipo, nombre):
    n = _norm(nombre)
    if not n:
        return None
    lista = cat.get(tipo, [])
    for nom, cod in lista:
        if nom == n:
            return cod
    cand = [(abs(len(nom) - len(n)), cod) for nom, cod in lista if nom and (nom in n or n in nom)]
    if not cand:
        return None
    cand.sort()
    if len(cand) > 1 and cand[0][0] == cand[1][0] and cand[0][1] != cand[1][1]:
        return None
    return cand[0][1]


def _pct_concepto(con, codigo, defecto):
    try:
        r = con.execute("SELECT porcentaje FROM conceptos_nomina WHERE codigo=?", (codigo,)).fetchone()
        if r and r[0] is not None:
            return float(r[0])
    except Exception:
        pass
    return defecto


def _tramo_fsp(con, anio, ibc_total):
    try:
        smmlv = con.execute("SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? "
                            "ORDER BY id DESC LIMIT 1", (anio,)).fetchone()
        if not smmlv:
            return 0.0, 0.0
        n = ibc_total / float(smmlv[0])
        if n < 4:
            return 0.0, 0.0
        sel = None
        for desde, hasta, ps, pb in con.execute(
                "SELECT tope_desde_smmlv, tope_hasta_smmlv, porcentaje_solidaridad, porcentaje_subsistencia "
                "FROM parametros_fsp WHERE vigencia_anio=? ORDER BY tope_desde_smmlv", (anio,)):
            if hasta is None:
                if n >= float(desde):
                    sel = (float(ps), float(pb))
            elif float(desde) <= n < float(hasta):
                sel = (float(ps), float(pb))
                break
        return sel or (0.0, 0.0)
    except Exception:
        return 0.0, 0.0


def _repartir(total, pesos):
    s = float(sum(pesos))
    out, acum = [], 0
    for i, p in enumerate(pesos):
        if i == len(pesos) - 1:
            out.append(int(total) - acum)
        else:
            v = int(round(total * p / s)) if s else 0
            out.append(v)
            acum += v
    return out


def _ubicacion_entidad(con):
    """(departamento, municipio) de la entidad, desde Información de la entidad + tabla divipola_municipios."""
    try:
        r = con.execute("SELECT ciudad, departamento FROM entidad_config LIMIT 1").fetchone()
    except Exception:
        return None
    if not r or not r[0]:
        return None
    ciu, dep = _norm(r[0]), _norm(r[1])
    cand = []
    try:
        for nd, cm, nm in con.execute("SELECT nombre_departamento, codigo_municipio, nombre_municipio FROM divipola_municipios"):
            n = _norm(nm)
            if n and (n == ciu or n in ciu or ciu in n):
                nd = _norm(nd)
                cand.append((0 if n == ciu else 1, 0 if (dep and (nd == dep or dep in nd or nd in dep)) else 1, str(cm)))
    except Exception:
        return None
    if not cand:
        return None
    cand.sort()
    cm = re.sub(r"\D", "", cand[0][2])
    return (cm[:2], cm[2:]) if len(cm) == 5 else None


def lineas_servidor(cl, con, ced, ini, fin, pcts, avisos):
    ra = cl.redondear_arriba_centena
    rr = cl.redondear
    anio = ini.year
    ls, err = cl.calcular_ibc_lineas(ced, ini, fin, bandera="aplica_salud")
    if err:
        raise ValueError(err)
    la, err = cl.calcular_ibc_lineas(ced, ini, fin, bandera="aplica_arl")
    if err:
        raise ValueError(err)
    lc, err = cl.calcular_ibc_lineas(ced, ini, fin, bandera="aplica_ccf")
    if err:
        raise ValueError(err)

    lineas = []

    inc = cl.calcular_incapacidad(ced, ini, fin)
    grupos = {}
    for n in inc.get("novedades", []):
        k = n.get("codigo_ausencia") or "INC"
        g = grupos.setdefault(k, {"dias": 0, "valor": 0.0, "irl": False,
                                  "fi": _d(n.get("fecha_liq_inicial")), "ff": _d(n.get("fecha_liq_final"))})
        g["dias"] += int(n.get("dias") or 0)
        g["valor"] += float(n.get("valor") or 0)
        g.setdefault("comp", {})
        _cc = n.get("codigo_concepto")
        g["comp"][_cc] = g["comp"].get(_cc, 0) + int(n.get("dias") or 0)
        if n.get("codigo_concepto") == "INC.ASUM.ARL":
            g["irl"] = True
        if n.get("codigo_concepto") in ("LM", "LP"):
            g["lma"] = True
    ibc_inc = _entero(ls.get("incapacidad", 0))
    lista_inc = list(grupos.values())
    if lista_inc and ibc_inc > 0:
        partes = _repartir(ibc_inc, [g["valor"] for g in lista_inc])
    else:
        partes = [0] * len(lista_inc)
    for g, ibc in zip(lista_inc, partes):
        fi = max(g["fi"] or ini, ini)
        ff = min(g["ff"] or fin, fin)
        lineas.append({"tipo": "LMA" if g.get("lma") else ("IRL" if g["irl"] else "IGE"), "dias": g["dias"], "ibc_sp": ibc, "ibc_arl": ibc,
                       "ibc_ccf": 0, "fi": fi, "ff": ff, "orden": fi, "comp": g.get("comp", {})})

    permisos = []
    for r in con.execute(
            "SELECT fecha_liquidacion_inicial, dias_calendario FROM ausencias_laborales "
            "WHERE cedula=? AND ausencia_subtipo IN ('Permiso Remunerado', 'Calamidad Doméstica') "
            "AND fecha_liquidacion_inicial >= ? AND fecha_liquidacion_inicial <= ? ORDER BY fecha_liquidacion_inicial",
            (ced, str(ini), str(fin))):
        dd = int(r[1] or 0)
        fi = _d(r[0])
        if dd > 0 and fi:
            permisos.append((fi, dd))
    ibc_pr_s = _entero(ls.get("permiso", 0))
    ibc_pr_c = _entero(lc.get("permiso", 0))
    if permisos:
        ps = _repartir(ibc_pr_s, [p[1] for p in permisos])
        pc = _repartir(ibc_pr_c, [p[1] for p in permisos])
        for (fi, dd), a, b in zip(permisos, ps, pc):
            ff = min(fi + timedelta(days=dd - 1), fin)
            lineas.append({"tipo": "LR", "dias": dd, "ibc_sp": a, "ibc_arl": a, "ibc_ccf": b,
                           "fi": fi, "ff": ff, "orden": fi})
    elif ibc_pr_s > 0 or ibc_pr_c > 0:
        avisos.append("Tiene IBC de permiso remunerado pero no encontré el permiso en Novedades periódicas.")

    lutos = []
    for r in con.execute(
            "SELECT COALESCE(NULLIF(fecha_liquidacion_inicial, ''), fecha_inicial), dias_calendario FROM ausencias_laborales "
            "WHERE cedula=? AND ausencia_subtipo='Licencia de Luto' "
            "AND COALESCE(NULLIF(fecha_liquidacion_inicial, ''), fecha_inicial) >= ? "
            "AND COALESCE(NULLIF(fecha_liquidacion_inicial, ''), fecha_inicial) <= ? ORDER BY 1",
            (ced, str(ini), str(fin))):
        dd = int(r[1] or 0)
        fi = _d(r[0])
        if dd > 0 and fi:
            lutos.append((fi, dd))
    ibc_lu_s = _entero(ls.get("luto", 0))
    ibc_lu_c = _entero(lc.get("luto", 0))
    if lutos:
        lus = _repartir(ibc_lu_s, [p[1] for p in lutos])
        luc = _repartir(ibc_lu_c, [p[1] for p in lutos])
        for (fi, dd), a, b in zip(lutos, lus, luc):
            ff = min(fi + timedelta(days=dd - 1), fin)
            lineas.append({"tipo": "LPL", "dias": dd, "ibc_sp": a, "ibc_arl": a, "ibc_ccf": b,
                           "fi": fi, "ff": ff, "orden": fi})
    elif ibc_lu_s > 0 or ibc_lu_c > 0:
        avisos.append("Tiene IBC de licencia por luto pero no encontré la licencia en Novedades periódicas.")

    vac = cl.obtener_linea_vacaciones_mes(ced, ini, fin)
    vac_ibc = 0
    vac_anticipado = False
    if vac and vac.get("aplica") and int(vac.get("dias") or 0) > 0:
        vac_ibc = _entero(vac["ibc"])
        vac_anticipado = bool(vac.get("ya_anticipado"))
        fi_v, ff_v = None, None
        for r in con.execute("SELECT fecha_inicial, fecha_final FROM vacaciones WHERE cedula=? AND subtipo IN "
                             "('Disfrutar Vacaciones','Reanudar Vacaciones') ORDER BY fecha_inicial", (ced,)):
            a, b = _d(r[0]), _d(r[1])
            if a and b and a <= fin and b >= ini:
                fi_v, ff_v = max(a, ini), min(b, fin)
                break
        if not fi_v:
            raise ValueError("Tiene vacaciones en el mes pero no encontré sus fechas en Vacaciones.")
        lineas.append({"tipo": "VAC", "dias": int(vac["dias"]), "ibc_sp": vac_ibc, "ibc_arl": vac_ibc,
                       "ibc_ccf": 0, "fi": fi_v, "ff": ff_v, "orden": fi_v, "anticipado": vac_anticipado})

    dias_lnr, f_real = cl.calcular_dias_lnr_periodo(ced, ini, fin)
    if dias_lnr > 0:
        base = cl.obtener_ibc_base_lnr(ced, f_real)
        nov = cl.calcular_licencia_no_remunerada(ced, ini, fin).get("novedades", [])
        for n in nov:
            fi, ff = _d(n["fecha_liquidacion_inicial"]), _d(n["fecha_liquidacion_final"])
            dd = cl.dias_solapados(fi, ff, ini, fin)
            if dd <= 0:
                continue
            lineas.append({"tipo": "SLN", "dias": dd, "ibc_sp": rr(base / 30.0 * dd) if base else 0,
                           "ibc_arl": rr(base / 30.0 * dd) if base else 0, "ibc_ccf": 0,
                           "fi": max(fi, ini), "ff": min(ff, fin), "orden": max(fi, ini), "lnr_base": base})

    lineas.sort(key=lambda x: x["orden"])

    dias_t = cl.calcular_dias_trabajados_mes(ced, ini, fin, TIPOS_AUSENCIA_EXCLUIR)
    ibc_t_sp = _entero(ls.get("salario", 0))
    ibc_t_arl = _entero(la.get("salario", 0))
    ibc_t_ccf = _entero(lc.get("salario", 0))
    if dias_t > 0 and ibc_t_arl != ibc_t_sp:
        avisos.append("El IBC de ARL (%s) es distinto al de salud/pensión (%s) en la línea de días trabajados; "
                      "el plano reporta el de salud/pensión." % (f"{ibc_t_arl:,}", f"{ibc_t_sp:,}"))
    if dias_t > 0:
        lineas.insert(0, {"tipo": "TRAB", "dias": int(dias_t), "ibc_sp": ibc_t_sp, "ibc_arl": ibc_t_arl,
                          "ibc_ccf": ibc_t_ccf, "fi": ini, "ff": fin, "orden": ini})
    elif ibc_t_sp > 0 or ibc_t_ccf > 0:
        avisos.append("No tiene días trabajados pero sí IBC de salario (%s); revise ese mes." % ibc_t_sp)

    ibc_umbral = sum(l["ibc_sp"] for l in lineas if l["tipo"] in ("TRAB", "IGE", "IRL", "LMA", "LR", "LPL"))
    if vac_ibc:
        ibc_umbral_fsp = ibc_umbral + (0 if vac_anticipado else vac_ibc)
    else:
        ibc_umbral_fsp = ibc_umbral
    ps_, pb_ = _tramo_fsp(con, anio, ibc_umbral_fsp)
    if vac_ibc and vac_anticipado and ps_ == 0 and pb_ == 0:
        ps_, pb_ = _tramo_fsp(con, anio, ibc_umbral + vac_ibc)
    for l in lineas:
        t = l["tipo"]
        if t == "SLN":
            base = l["lnr_base"] or 0
            l["tp"], l["ts"] = PCT_PENSION_LNR, PCT_SALUD_LNR
            l["pension"] = ra(base * PCT_PENSION_LNR / 100.0 / 30.0 * l["dias"]) if base else 0
            l["salud"] = ra(base * PCT_SALUD_LNR / 100.0 / 30.0 * l["dias"]) if base else 0
            l["fsp_s"] = l["fsp_b"] = 0
        else:
            l["tp"], l["ts"] = PCT_PENSION, PCT_SALUD
            l["pension"] = ra(l["ibc_sp"] * PCT_PENSION / 100.0) if l["ibc_sp"] > 0 else 0
            l["salud"] = ra(l["ibc_sp"] * PCT_SALUD / 100.0) if l["ibc_sp"] > 0 else 0
            l["fsp_s"] = ra(l["ibc_sp"] * ps_ / 100.0) if (l["ibc_sp"] > 0 and ps_) else 0
            l["fsp_b"] = ra(l["ibc_sp"] * pb_ / 100.0) if (l["ibc_sp"] > 0 and pb_) else 0
        aplica_arl = t == "TRAB"
        l["arl"] = ra(l["ibc_arl"] * pcts["ARL"] / 100.0) if (aplica_arl and l["ibc_arl"] > 0) else 0
        l["ccf"] = ra(l["ibc_ccf"] * pcts["CCF"] / 100.0) if l["ibc_ccf"] > 0 else 0
        l["sena"] = ra(l["ibc_ccf"] * pcts["SENA"] / 100.0) if l["ibc_ccf"] > 0 else 0
        l["icbf"] = ra(l["ibc_ccf"] * pcts["ICBF"] / 100.0) if l["ibc_ccf"] > 0 else 0

    # Seguridad social: siempre 30 días. El día 31 cuenta para calcular las bases (IBC y aportes no cambian),
    # pero no se reporta como día: se descuenta a la línea que cubre el día 31.
    if sum(l["dias"] for l in lineas) == 31:
        cand = [l for l in lineas if l["tipo"] != "TRAB" and l.get("fi") and l.get("ff")
                and l["fi"] <= fin <= l["ff"] and l["dias"] > 1]
        if cand:
            cand.sort(key=lambda x: x["fi"])
            cand[-1]["dias"] -= 1
        else:
            for l in lineas:
                if l["tipo"] == "TRAB" and l["dias"] > 1:
                    l["dias"] -= 1
                    break
    return lineas


def _periodo_id(periodo):
    if isinstance(periodo, (int, float)):
        return int(periodo)
    for acceso in (lambda p: p["id"], lambda p: p["periodo_id"], lambda p: p.id, lambda p: p.periodo_id):
        try:
            v = acceso(periodo)
            if v is not None:
                return int(v)
        except Exception:
            continue
    try:
        return int(str(periodo).strip())
    except Exception:
        return None


MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
         "NOVIEMBRE", "DICIEMBRE"]


def construir_plano(cl, periodo, params):
    res = {"errores": [], "avisos": [], "texto": None, "detalle": [], "nombre_archivo": "PLANO_PILA.txt",
           "cotizantes": 0}
    con = cl.conectar()
    try:
        pid = _periodo_id(periodo)
        if pid is None:
            res["errores"].append(("General", "No pude identificar el periodo seleccionado."))
            return res
        per = con.execute("SELECT id, fecha_inicial, fecha_final, nombre_proceso, tipo_proceso FROM mes_liquidar WHERE id=?",
                          (pid,)).fetchone()
        if not per:
            res["errores"].append(("General", "No encontré el periodo %s." % pid))
            return res
        ini, fin = _d(per[1]), _d(per[2])
        if "PRESTACI" in _norm(per[4]):
            return _construir_correccion(cl, con, pid, params, res)
        ced_rows = con.execute("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (pid,)).fetchall()
        if not ced_rows:
            res["errores"].append(("General", "El periodo no está liquidado: no hay nómina para generar el plano."))
            return res
        cedulas = sorted({str(r[0]) for r in ced_rows}, key=lambda c: (len(c), c))
        try:
            cedulas = sorted(cedulas, key=lambda c: int(re.sub(r"\D", "", c) or 0))
        except Exception:
            pass

        ent = con.execute("SELECT nit FROM entidad_config LIMIT 1").fetchone()
        nit = re.sub(r"\D", "", str(ent[0] if ent else ""))
        if not nit:
            res["errores"].append(("General", "Falta el NIT en Información de la entidad."))
        pcts = {"ARL": _pct_concepto(con, "ARL", 0.522), "CCF": _pct_concepto(con, "CCF", 4.0),
                "ICBF": _pct_concepto(con, "ICBF", 3.0), "SENA": _pct_concepto(con, "SENA", 2.0)}

        scols = [r[1] for r in con.execute("PRAGMA table_info(servidores)")]
        c = {"ced": _col(scols, "cedula"), "tdoc": _col(scols, "tipo_documento", "tipo+doc"),
             "pn": _col(scols, "primer_nombre", "primer+nombre"), "sn": _col(scols, "segundo_nombre", "segundo+nombre"),
             "pa": _col(scols, "primer_apellido", "primer+apellido"),
             "sa": _col(scols, "segundo_apellido", "segundo+apellido"),
             "eps": _col(scols, "eps"), "afp": _col(scols, "fondo_pension", "pension"),
             "ccf": _col(scols, "caja_compensacion", "caja"), "dep": _col(scols, "codigo_departamento"),
             "mun": _col(scols, "codigo_municipio"), "sal": _col(scols, "asignacion_basica")}
        faltan = [k for k in ("ced", "tdoc", "pn", "pa", "eps", "afp", "ccf", "sal") if not c[k]]
        if faltan:
            res["errores"].append(("General", "No encontré estas columnas en servidores: %s. Columnas existentes: %s"
                                   % (", ".join(faltan), ", ".join(scols))))
            return res
        sdf = pd.read_sql_query("SELECT * FROM servidores", con)
        sdf["_ced"] = sdf[c["ced"]].astype(str).str.strip()
        sdf = sdf.drop_duplicates("_ced", keep="last").set_index("_ced")
        sdf = sdf.astype(object).where(sdf.notna(), "")
        cat = _catalogo(con)
        ubic_ent = _ubicacion_entidad(con)

        vinc = pd.read_sql_query("SELECT cedula, tipo_movimiento, fecha_posesion FROM vinculaciones", con)
        vinc["cedula"] = vinc["cedula"].astype(str).str.strip()

        filas = []
        sec = 0
        vst_cedulas = {str(r[0]) for r in con.execute(
            "SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=? AND codigo_concepto IN "
            "('VAC','PV','VACRET') AND valor>0", (pid,))}
        liq = {}
        for cedu, cod, val in con.execute(
                "SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", (pid,)):
            liq.setdefault(str(cedu), {})
            liq[str(cedu)][cod] = liq[str(cedu)].get(cod, 0.0) + float(val or 0)
        # Seguridad social de vacaciones que ya se pagó por anticipado en un periodo anterior:
        # cuenta como aportada en este mes (no está en la nómina de este periodo).
        antic = {}
        try:
            for cedu, conc, val in con.execute(
                    "SELECT cedula, concepto, valor FROM anticipos_vacaciones WHERE anio_mes_real=? ORDER BY rowid",
                    ("%04d-%02d" % (ini.year, ini.month),)):
                antic.setdefault((str(cedu), str(conc)), float(val or 0))
        except Exception:
            antic = {}

        ya_vistos = set()
        for ced in cedulas:
            if ced not in sdf.index:
                res["errores"].append((ced, "La cédula tiene nómina pero no está en Servidores."))
                continue
            s = sdf.loc[ced]
            nombre = " ".join(str(s[c[k]] or "").strip() for k in ("pn", "sn", "pa", "sa") if c[k]).strip()
            errs = []
            tdoc = str(s[c["tdoc"]] or "").split(" - ")[0].strip().upper()
            if not tdoc:
                errs.append("Falta el tipo de documento.")
            if not str(s[c["pn"]] or "").strip() or not str(s[c["pa"]] or "").strip():
                errs.append("Falta el primer nombre o el primer apellido.")
            cod_eps = _resolver(cat, "EPS", s[c["eps"]])
            cod_afp = _resolver(cat, "AFP", s[c["afp"]])
            cod_ccf = _resolver(cat, "CCF", s[c["ccf"]])
            if not cod_eps:
                errs.append("No encuentro el código de la EPS «%s» en el catálogo." % (s[c["eps"]] or ""))
            if not cod_afp:
                errs.append("No encuentro el código del fondo de pensión «%s» en el catálogo." % (s[c["afp"]] or ""))
            if not cod_ccf:
                errs.append("No encuentro el código de la caja «%s» en el catálogo." % (s[c["ccf"]] or ""))
            lugar = re.sub(r"\D", "", str(params.get("codigo_municipio_trabajo", "")))
            if len(lugar) != 5:
                errs.append("El código del lugar de trabajo debe tener 5 dígitos (Parametrización > Parámetros PILA).")
            dep, mun = lugar[:2], lugar[2:]
            salario = _entero(s[c["sal"]])
            if salario <= 0:
                errs.append("Falta la asignación básica.")
            avisos_s = []
            lineas = []
            if not errs:
                try:
                    lineas = lineas_servidor(cl, con, ced, ini, fin, pcts, avisos_s)
                except Exception as e:
                    errs.append("Error calculando el IBC: %s" % e)
            for e in errs:
                res["errores"].append((ced + " " + nombre, e))
            if errs:
                continue
            if not lineas:
                res["avisos"].append((ced + " " + nombre, "No generó ninguna línea (sin días ni IBC)."))
                continue
            for a in avisos_s:
                res["avisos"].append((ced + " " + nombre, a))

            v = vinc[vinc["cedula"] == ced]
            f_ing = f_ret = None
            for _, r in v.iterrows():
                fp = _d(r["fecha_posesion"])
                if not fp or not (ini <= fp <= fin):
                    continue
                if r["tipo_movimiento"] in ("Ingreso", "Reingreso"):
                    f_ing = fp
                elif r["tipo_movimiento"] == "Retiro":
                    f_ret = fp
            dias_tot = sum(l["dias"] for l in lineas)
            if dias_tot != 30 and not f_ing and not f_ret:
                res["avisos"].append((ced + " " + nombre, "Los días del mes suman %d y no 30; revise las novedades." % dias_tot))
            lq = liq.get(ced, {})
            for etq, calc, ref in (
                    ("salud", sum(l["salud"] for l in lineas), lq.get("SALUD_EMP", 0) + lq.get("SALUD_PAT", 0) + antic.get((ced, "SALUD"), 0)),
                    ("pensión", sum(l["pension"] for l in lineas), lq.get("PENSION_EMP", 0) + lq.get("PENSION_PAT", 0) + antic.get((ced, "PENSION"), 0)),
                    ("ARL", sum(l["arl"] for l in lineas), lq.get("ARL", 0)),
                    ("CCF", sum(l["ccf"] for l in lineas), lq.get("CCF", 0))):
                if abs(calc - ref) > 1:
                    res["avisos"].append((ced + " " + nombre, "El plano suma %s de %s y la nómina liquidada tiene %s."
                                          % (f"{int(calc):,}", etq, f"{int(ref):,}")))

            _pa = s[c["pa"]]
            _sa = s[c["sa"]] if c["sa"] else ""
            _pn = s[c["pn"]]
            _sn = s[c["sn"]] if c["sn"] else ""
            ap1, ap2, sep_a = _partir(_pa, _sa, True)
            nom1, nom2, sep_n = _partir(_pn, _sn, False)
            if sep_a or sep_n:
                res["avisos"].append((ced + " " + nombre, "Apellidos/nombres separados automáticamente (venían juntos en un solo campo); conviene corregirlos en Servidores."))
            for i, l in enumerate(lineas):
                sec += 1
                trab = l["tipo"] == "TRAB"
                f = {1: "02", 2: sec, 3: tdoc, 4: ced, 5: params["tipo_cotizante"], 6: params["subtipo_cotizante"],
                     9: dep, 10: mun, 11: ap1, 12: ap2,
                     13: nom1, 14: nom2}
                es_primera = i == 0
                es_ultima = i == len(lineas) - 1
                tiene_trab = lineas[0]["tipo"] == "TRAB"
                if f_ing and ((trab) or (not tiene_trab and es_primera)):
                    f[15] = "X"
                    f[80] = str(f_ing)
                if f_ret and ((trab) or (not tiene_trab and es_ultima)):
                    f[16] = "X"
                    f[81] = str(f_ret)
                if trab and ced in vst_cedulas:
                    f[23] = "X"
                t = l["tipo"]
                if t == "SLN":
                    f[24], f[83], f[84] = "X", str(l["fi"]), str(l["ff"])
                elif t == "IGE":
                    f[25], f[85], f[86] = "X", str(l["fi"]), str(l["ff"])
                elif t == "LMA":
                    f[26], f[87], f[88] = "X", str(l["fi"]), str(l["ff"])
                elif t == "IRL":
                    f[30] = "%02d" % min(l["dias"], 30)
                    f[93], f[94] = str(l["fi"]), str(l["ff"])
                elif t in ("LR", "LPL"):
                    f[27], f[89], f[90] = "L", str(l["fi"]), str(l["ff"])
                elif t == "VAC":
                    f[27], f[89], f[90] = "X", str(l["fi"]), str(l["ff"])
                d2 = "%02d" % min(l["dias"], 30)
                dias_ccf = d2
                f.update({31: cod_afp, 33: cod_eps, 35: cod_ccf, 36: d2, 37: d2, 38: d2, 39: dias_ccf,
                          40: salario, 41: params["tipo_salario"],
                          42: l["ibc_sp"], 43: l["ibc_sp"], 44: l["ibc_sp"], 45: l["ibc_ccf"],
                          46: _tarifa(l["tp"]), 47: l["pension"], 51: l["fsp_s"], 52: l["fsp_b"],
                          54: _tarifa(l["ts"]), 55: l["salud"],
                          61: _tarifa(pcts["ARL"] if l["arl"] > 0 else 0, 7),
                          62: params["centro_trabajo"], 63: l["arl"],
                          64: _tarifa(pcts["CCF"] if l["ccf"] > 0 else 0), 65: l["ccf"],
                          66: _tarifa(pcts["SENA"] if l["sena"] > 0 else 0), 67: l["sena"],
                          68: _tarifa(pcts["ICBF"] if l["icbf"] > 0 else 0), 69: l["icbf"],
                          70: _tarifa(0), 72: _tarifa(0),
                          76: params["exonerado"], 77: params["codigo_arl"], 78: params["clase_riesgo"],
                          95: l["ibc_ccf"], 96: (l["dias"] * 8 if trab else 0), 98: params["actividad_economica"]})
                filas.append(_armar(_DET, f))
                res["detalle"].append({
                    "Cédula": ced, "Nombre": nombre, "Tipo de línea": {"TRAB": "Días trabajados", "IGE": "Incapacidad (IGE)",
                    "IRL": "Incapacidad laboral (IRL)", "LMA": "Licencia de maternidad/paternidad (LMA)", "LR": "Permiso/licencia remunerada (VAC-LR L)", "LPL": "Licencia por luto (VAC-LR L)",
                    "VAC": "Vacaciones (VAC-LR X)", "SLN": "Licencia no remunerada (SLN)"}[t],
                    "Desde": str(l["fi"]), "Hasta": str(l["ff"]), "Días": l["dias"],
                    "IBC salud/pensión": l["ibc_sp"], "IBC ARL": l["ibc_sp"], "IBC CCF": l["ibc_ccf"],
                    "Pensión": l["pension"], "Solidaridad": l["fsp_s"], "Subsistencia": l["fsp_b"],
                    "Salud": l["salud"], "ARL": l["arl"], "CCF": l["ccf"], "SENA": l["sena"], "ICBF": l["icbf"]})
            _nl = " ".join(x for x in (ap1, ap2, nom1, nom2) if x)
            _est = str(s.get("estado", "") or "ACTIVO").upper() if hasattr(s, "get") else "ACTIVO"
            for l in lineas:
                res.setdefault("lineas_mp", []).append({
                    "ced": ced, "nombre": nombre, "nombre_largo": _nl, "estado": _est, "cod_eps": cod_eps,
                    "nom_eps": str(s[c["eps"]] or ""), "cod_afp": cod_afp, "nom_afp": str(s[c["afp"]] or ""),
                    "liq": lq, "l": l})
            ya_vistos.add(ced)

        if res["errores"] or not filas:
            if not filas and not res["errores"]:
                res["errores"].append(("General", "No se generó ninguna línea."))
            return res

        total_ibc = sum(int(re.sub(r"\D", "", ln[228:237]) or 0) for ln in filas)
        mes = ini.month
        sig = date(ini.year + (mes // 12), mes % 12 + 1, 1)
        enc = {1: "01", 2: "1", 3: "0001", 4: _ascii(params["razon_social"]), 5: "NI", 6: nit, 7: dv_nit(nit),
               8: params["tipo_planilla"], 9: "", 10: "", 11: params["forma_presentacion"],
               12: params["codigo_sucursal"], 13: params["nombre_sucursal"], 14: params["codigo_arl"],
               15: "%04d-%02d" % (ini.year, ini.month), 16: "%04d-%02d" % (sig.year, sig.month),
               17: "0", 18: "", 19: len(ya_vistos), 20: total_ibc, 21: params["tipo_aportante"],
               22: params["codigo_operador"]}
        res["texto"] = "\r\n".join([_armar(_ENC, enc)] + filas)
        res["cotizantes"] = len(ya_vistos)
        res["nombre_archivo"] = "PLANO_PILA_%s_%d_MIPLANILLA.txt" % (MESES[ini.month - 1], ini.year)
        return res
    finally:
        try:
            con.close()
        except Exception:
            pass


def _mes_retiro(con, ced):
    r = con.execute("SELECT fecha_posesion FROM vinculaciones WHERE cedula=? AND tipo_movimiento='Retiro' "
                    "ORDER BY fecha_posesion DESC LIMIT 1", (str(ced),)).fetchone()
    return _d(r[0]) if r else None


def _tabla_planillas(con):
    con.execute("CREATE TABLE IF NOT EXISTS pila_planillas (periodo_id INTEGER PRIMARY KEY, numero TEXT, fecha_pago TEXT)")
    cols = [r[1] for r in con.execute("PRAGMA table_info(pila_planillas)")]
    for nom, tipo in (("archivo", "BLOB"), ("nombre_archivo", "TEXT")):
        if nom not in cols:
            con.execute("ALTER TABLE pila_planillas ADD COLUMN %s %s" % (nom, tipo))
    con.commit()


def _archivo_planilla(con, pid):
    try:
        r = con.execute("SELECT nombre_archivo, archivo FROM pila_planillas WHERE periodo_id=?", (pid,)).fetchone()
    except Exception:
        r = None
    return (r[0], bytes(r[1])) if r and r[0] and r[1] else (None, None)


def _planilla_periodo(con, pid):
    try:
        r = con.execute("SELECT numero, fecha_pago FROM pila_planillas WHERE periodo_id=?", (pid,)).fetchone()
    except Exception:
        r = None
    return (str(r[0] or ""), str(r[1] or "")) if r else ("", "")


def _planilla_mes(con, ini, fin):
    # Planilla registrada para la nómina (Global primero, luego Adicional) que cubre ese mes.
    try:
        r = con.execute(
            "SELECT p.numero, p.fecha_pago FROM pila_planillas p JOIN mes_liquidar m ON m.id=p.periodo_id "
            "WHERE m.tipo_proceso IN ('Nómina Global','Nómina Adicional') AND m.fecha_inicial <= ? AND m.fecha_final >= ? "
            "AND COALESCE(p.numero,'') <> '' ORDER BY (m.tipo_proceso='Nómina Global') DESC, m.fecha_inicial LIMIT 1",
            (str(fin), str(ini))).fetchone()
    except Exception:
        r = None
    return (str(r[0] or ""), str(r[1] or "")) if r else ("", "")


def _mes_retiro_periodo(con, pid):
    # Mes (ini, fin) en que se retiraron los servidores de una nómina de prestaciones.
    import calendar
    cuenta = {}
    for (ced,) in con.execute("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (pid,)).fetchall():
        r = _mes_retiro(con, ced)
        if r:
            cuenta[(r.year, r.month)] = cuenta.get((r.year, r.month), 0) + 1
    if not cuenta:
        return None
    ym = sorted(cuenta, key=lambda k: (-cuenta[k], k))[0]
    return date(ym[0], ym[1], 1), date(ym[0], ym[1], calendar.monthrange(ym[0], ym[1])[1])


def _planillas_mes(con, ini, fin):
    # Todas las planillas registradas de las nóminas Global/Adicional que cubren ese mes (Global primero).
    try:
        rows = con.execute(
            "SELECT m.nombre_proceso, m.tipo_proceso, p.numero, p.fecha_pago FROM pila_planillas p "
            "JOIN mes_liquidar m ON m.id=p.periodo_id "
            "WHERE m.tipo_proceso IN ('Nómina Global','Nómina Adicional') AND m.fecha_inicial <= ? AND m.fecha_final >= ? "
            "AND COALESCE(p.numero,'') <> '' ORDER BY (m.tipo_proceso='Nómina Global') DESC, m.fecha_inicial",
            (str(fin), str(ini))).fetchall()
    except Exception:
        rows = []
    return [(str(a or b or ""), str(c or ""), str(d or "")) for a, b, c, d in rows]


def _panel_planillas(cl, periodo, params):
    import streamlit as st
    pid = _periodo_id(periodo)
    if pid is None:
        return params
    con = cl.conectar()
    try:
        _tabla_planillas(con)
        num, fec = _planilla_periodo(con, pid)
        nom_arch, dato_arch = _archivo_planilla(con, pid)
        r = con.execute("SELECT tipo_proceso FROM mes_liquidar WHERE id=?", (pid,)).fetchone()
        es_prest = bool(r) and "PRESTACI" in _norm(r[0])
        lista, mes_txt = [], ""
        if es_prest:
            mm = _mes_retiro_periodo(con, pid)
            if mm:
                lista = _planillas_mes(con, mm[0], mm[1])
                mes_txt = "%s %d" % (MESES[mm[0].month - 1].lower(), mm[0].year)
    finally:
        con.close()
    with st.expander("Planilla con la que se pagó la seguridad social de este periodo", expanded=not num):
        c1, c2 = st.columns(2)
        n = c1.text_input("Número de la planilla", value=num, key="pl_n_%s_%s" % (pid, num))
        f = c2.text_input("Fecha de pago (AAAA-MM-DD)", value=fec, key="pl_f_%s_%s" % (pid, fec))
        subido = st.file_uploader("Cargar la planilla pagada (PDF, imagen o Excel) - opcional", key="pl_u_%s_%s" % (pid, nom_arch),
                                  type=["pdf", "png", "jpg", "jpeg", "xlsx", "xls", "txt"])
        if nom_arch:
            st.caption("Planilla cargada: %s (si carga otra, reemplaza esta)." % nom_arch)
            st.download_button("Descargar la planilla cargada", dato_arch, file_name=nom_arch, key="pl_d_%s" % pid)
        if st.button("Guardar planilla", key="pl_b_%s" % pid):
            if f.strip() and not _d(f.strip()):
                st.error("La fecha debe tener el formato AAAA-MM-DD.")
            else:
                con2 = cl.conectar()
                try:
                    _tabla_planillas(con2)
                    con2.execute("INSERT OR IGNORE INTO pila_planillas (periodo_id, numero, fecha_pago) VALUES (?, '', '')", (pid,))
                    con2.execute("UPDATE pila_planillas SET numero=?, fecha_pago=? WHERE periodo_id=?",
                                 (n.strip(), str(_d(f.strip()) or ""), pid))
                    if subido is not None:
                        con2.execute("UPDATE pila_planillas SET archivo=?, nombre_archivo=? WHERE periodo_id=?",
                                     (sqlite3.Binary(subido.getvalue()), subido.name, pid))
                    con2.commit()
                finally:
                    con2.close()
                st.rerun()
    if es_prest:
        st.markdown("**Planilla que se corrige** (planillas de %s registradas en sus nóminas)" % (mes_txt or "el mes de retiro"))
        if lista:
            idx = st.selectbox("Escoja la planilla que se corrige", list(range(len(lista))),
                               format_func=lambda i: "%s - planilla %s" % (lista[i][0], lista[i][1]),
                               index=None, placeholder="Escoja una planilla", key="pc_s_%s_%s" % (pid, len(lista)))
            n2 = lista[idx][1] if idx is not None else ""
            f2 = st.text_input("Fecha de pago de esa planilla (AAAA-MM-DD)", value=(lista[idx][2] if idx is not None else ""),
                               key="pc_f_%s_%s_%s" % (pid, idx, (lista[idx][2] if idx is not None else "")))
        else:
            st.info("No hay planillas registradas para %s. Registre el número en la nómina de ese mes (Reportes > PILA) "
                    "o escríbalo aquí." % (mes_txt or "el mes de retiro"))
            c3, c4 = st.columns(2)
            n2 = c3.text_input("Número de la planilla que se corrige", key="pc_n_%s" % pid)
            f2 = c4.text_input("Fecha de pago de esa planilla (AAAA-MM-DD)", key="pc_f_%s" % pid)
        params = dict(params)
        params["planilla_asociada"], params["fecha_pago_asociada"] = str(n2).strip(), str(f2).strip()
    return params


def _aportes_correccion(cl, con, lineas, anio, pcts):
    # Recalcula los aportes de las lineas (mismos criterios de lineas_servidor).
    ra = cl.redondear_arriba_centena
    ibc_umbral = sum(l["ibc_sp"] for l in lineas if l["tipo"] in ("TRAB", "IGE", "IRL", "LMA", "LR", "LPL"))
    vac_ibc = sum(l["ibc_sp"] for l in lineas if l["tipo"] == "VAC")
    vac_ant = any(l.get("anticipado") for l in lineas if l["tipo"] == "VAC")
    umbral = ibc_umbral + (0 if vac_ant else vac_ibc) if vac_ibc else ibc_umbral
    ps_, pb_ = _tramo_fsp(con, anio, umbral)
    if vac_ibc and vac_ant and ps_ == 0 and pb_ == 0:
        ps_, pb_ = _tramo_fsp(con, anio, ibc_umbral + vac_ibc)
    for l in lineas:
        if l["tipo"] == "SLN":
            base = l.get("lnr_base") or 0
            l["pension"] = ra(base * PCT_PENSION_LNR / 100.0 / 30.0 * l["dias"]) if base else 0
            l["salud"] = ra(base * PCT_SALUD_LNR / 100.0 / 30.0 * l["dias"]) if base else 0
            l["fsp_s"] = l["fsp_b"] = 0
        else:
            l["pension"] = ra(l["ibc_sp"] * PCT_PENSION / 100.0) if l["ibc_sp"] > 0 else 0
            l["salud"] = ra(l["ibc_sp"] * PCT_SALUD / 100.0) if l["ibc_sp"] > 0 else 0
            l["fsp_s"] = ra(l["ibc_sp"] * ps_ / 100.0) if (l["ibc_sp"] > 0 and ps_) else 0
            l["fsp_b"] = ra(l["ibc_sp"] * pb_ / 100.0) if (l["ibc_sp"] > 0 and pb_) else 0
        l["arl"] = ra(l["ibc_arl"] * pcts["ARL"] / 100.0) if (l["tipo"] == "TRAB" and l["ibc_arl"] > 0) else 0
        l["ccf"] = ra(l["ibc_ccf"] * pcts["CCF"] / 100.0) if l["ibc_ccf"] > 0 else 0
        l["sena"] = ra(l["ibc_ccf"] * pcts["SENA"] / 100.0) if l["ibc_ccf"] > 0 else 0
        l["icbf"] = ra(l["ibc_ccf"] * pcts["ICBF"] / 100.0) if l["ibc_ccf"] > 0 else 0


def _construir_correccion(cl, con, pid, params, res):
    # Planilla tipo N: corrige el mes de retiro con el IBC adicional de las prestaciones sociales.
    import calendar
    import copy
    res["correccion"] = True
    ced_rows = con.execute("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (pid,)).fetchall()
    if not ced_rows:
        res["errores"].append(("General", "El periodo no está liquidado: no hay nómina para generar el plano."))
        return res
    cedulas = sorted({str(r[0]) for r in ced_rows})
    try:
        cedulas = sorted(cedulas, key=lambda c: int(re.sub(r"\D", "", c) or 0))
    except Exception:
        pass
    retiros = {c: _mes_retiro(con, c) for c in cedulas}
    cuenta = {}
    for c, r in retiros.items():
        if r:
            cuenta[(r.year, r.month)] = cuenta.get((r.year, r.month), 0) + 1
    if not cuenta:
        res["errores"].append(("General", "Ningún servidor del periodo tiene novedad de Retiro en Vinculaciones."))
        return res
    ym = sorted(cuenta, key=lambda k: (-cuenta[k], k))[0]
    ini = date(ym[0], ym[1], 1)
    fin = date(ym[0], ym[1], calendar.monthrange(ym[0], ym[1])[1])

    ent = con.execute("SELECT nit FROM entidad_config LIMIT 1").fetchone()
    nit = re.sub(r"\D", "", str(ent[0] if ent else ""))
    if not nit:
        res["errores"].append(("General", "Falta el NIT en Información de la entidad."))
    if not str(params.get("planilla_asociada", "")).strip():
        n_, f_ = _planilla_mes(con, ini, fin)
        params = dict(params)
        params["planilla_asociada"], params["fecha_pago_asociada"] = n_, f_
    if not str(params.get("planilla_asociada", "")).strip() or not str(params.get("fecha_pago_asociada", "")).strip():
        res["avisos"].append(("General", "Falta el número y la fecha de pago de la planilla de %s que se corrige; "
                              "escríbalos en el recuadro «Planilla que se corrige» arriba del plano (el operador los exige en la tipo N)."
                              % MESES[ini.month - 1].lower()))
    pcts = {"ARL": _pct_concepto(con, "ARL", 0.522), "CCF": _pct_concepto(con, "CCF", 4.0),
            "ICBF": _pct_concepto(con, "ICBF", 3.0), "SENA": _pct_concepto(con, "SENA", 2.0)}
    scols = [r[1] for r in con.execute("PRAGMA table_info(servidores)")]
    c = {"ced": _col(scols, "cedula"), "tdoc": _col(scols, "tipo_documento", "tipo+doc"),
         "pn": _col(scols, "primer_nombre", "primer+nombre"), "sn": _col(scols, "segundo_nombre", "segundo+nombre"),
         "pa": _col(scols, "primer_apellido", "primer+apellido"),
         "sa": _col(scols, "segundo_apellido", "segundo+apellido"),
         "eps": _col(scols, "eps"), "afp": _col(scols, "fondo_pension", "pension"),
         "ccf": _col(scols, "caja_compensacion", "caja"), "sal": _col(scols, "asignacion_basica")}
    faltan = [k for k in ("ced", "tdoc", "pn", "pa", "eps", "afp", "ccf", "sal") if not c[k]]
    if faltan:
        res["errores"].append(("General", "No encontré estas columnas en servidores: %s." % ", ".join(faltan)))
        return res
    sdf = pd.read_sql_query("SELECT * FROM servidores", con)
    sdf["_ced"] = sdf[c["ced"]].astype(str).str.strip()
    sdf = sdf.drop_duplicates("_ced", keep="last").set_index("_ced")
    sdf = sdf.astype(object).where(sdf.notna(), "")
    cat = _catalogo(con)
    vinc = pd.read_sql_query("SELECT cedula, tipo_movimiento, fecha_posesion FROM vinculaciones", con)
    vinc["cedula"] = vinc["cedula"].astype(str).str.strip()

    liq = {}
    for cedu, cod, val in con.execute("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", (pid,)):
        liq.setdefault(str(cedu), {})
        liq[str(cedu)][cod] = liq[str(cedu)].get(cod, 0.0) + float(val or 0)

    filas = []
    sec = 0
    total_ibc = 0
    hechos = 0
    for ced in cedulas:
        if not retiros.get(ced):
            res["errores"].append((ced, "No encontré la novedad de Retiro en Vinculaciones."))
            continue
        if (retiros[ced].year, retiros[ced].month) != ym:
            res["errores"].append((ced, "Su retiro (%s) es de otro mes distinto a %s %d; genere su corrección en una nómina de prestaciones aparte."
                                   % (retiros[ced], MESES[ini.month - 1].lower(), ini.year)))
            continue
        if ced not in sdf.index:
            res["errores"].append((ced, "La cédula tiene nómina pero no está en Servidores."))
            continue
        s = sdf.loc[ced]
        nombre = " ".join(str(s[c[k]] or "").strip() for k in ("pn", "sn", "pa", "sa") if c[k]).strip()
        errs = []
        tdoc = str(s[c["tdoc"]] or "").split(" - ")[0].strip().upper()
        if not tdoc:
            errs.append("Falta el tipo de documento.")
        if not str(s[c["pn"]] or "").strip() or not str(s[c["pa"]] or "").strip():
            errs.append("Falta el primer nombre o el primer apellido.")
        cod_eps = _resolver(cat, "EPS", s[c["eps"]])
        cod_afp = _resolver(cat, "AFP", s[c["afp"]])
        cod_ccf = _resolver(cat, "CCF", s[c["ccf"]])
        if not cod_eps:
            errs.append("No encuentro el código de la EPS «%s» en el catálogo." % (s[c["eps"]] or ""))
        if not cod_afp:
            errs.append("No encuentro el código del fondo de pensión «%s» en el catálogo." % (s[c["afp"]] or ""))
        if not cod_ccf:
            errs.append("No encuentro el código de la caja «%s» en el catálogo." % (s[c["ccf"]] or ""))
        lugar = re.sub(r"\D", "", str(params.get("codigo_municipio_trabajo", "")))
        if len(lugar) != 5:
            errs.append("El código del lugar de trabajo debe tener 5 dígitos (Parametrización > Parámetros PILA).")
        dep, mun = lugar[:2], lugar[2:]
        salario = _entero(s[c["sal"]])
        if salario <= 0:
            errs.append("Falta la asignación básica.")
        avisos_s = []
        A = []
        if not errs:
            try:
                A = lineas_servidor(cl, con, ced, ini, fin, pcts, avisos_s)
            except Exception as e:
                errs.append("Error calculando el IBC original de %s: %s" % (MESES[ini.month - 1].lower(), e))
        for e in errs:
            res["errores"].append((ced + " " + nombre, e))
        if errs:
            continue
        if not A:
            res["avisos"].append((ced + " " + nombre, "El mes de retiro no tiene líneas (sin días ni IBC); no se generó corrección."))
            continue
        for a in avisos_s:
            res["avisos"].append((ced + " " + nombre, a))
        try:
            adic = con.execute("SELECT COALESCE(SUM(ibc_salud),0), COALESCE(SUM(ibc_arl),0), COALESCE(SUM(ibc_ccf),0) "
                               "FROM ibc_detalle WHERE periodo_id=? AND cedula=?", (pid, ced)).fetchone()
        except Exception:
            adic = (0, 0, 0)
        a_sp, a_arl, a_ccf = [_entero(x) for x in adic]
        if a_sp <= 0 and a_arl <= 0 and a_ccf <= 0:
            res["avisos"].append((ced + " " + nombre, "No tiene IBC adicional en esta nómina de prestaciones; no genera corrección."))
            continue
        C = copy.deepcopy(A)
        tgt = next((l for l in C if l["tipo"] == "TRAB"), C[-1])
        tgt["ibc_sp"] += a_sp
        tgt["ibc_arl"] += a_arl
        tgt["ibc_ccf"] += a_ccf
        _aportes_correccion(cl, con, C, ini.year, pcts)

        # control contra lo liquidado en la nómina de prestaciones
        lq = liq.get(ced, {})
        for etq, dif, ref in (
                ("salud", sum(l["salud"] for l in C) - sum(l["salud"] for l in A), lq.get("SALUD_EMP", 0) + lq.get("SALUD_PAT", 0)),
                ("pensión", sum(l["pension"] for l in C) - sum(l["pension"] for l in A), lq.get("PENSION_EMP", 0) + lq.get("PENSION_PAT", 0)),
                ("solidaridad", sum(l["fsp_s"] + l["fsp_b"] for l in C) - sum(l["fsp_s"] + l["fsp_b"] for l in A), lq.get("FSP", 0)),
                ("ARL", sum(l["arl"] for l in C) - sum(l["arl"] for l in A), lq.get("ARL", 0)),
                ("CCF", sum(l["ccf"] for l in C) - sum(l["ccf"] for l in A), lq.get("CCF", 0)),
                ("ICBF", sum(l["icbf"] for l in C) - sum(l["icbf"] for l in A), lq.get("ICBF", 0)),
                ("SENA", sum(l["sena"] for l in C) - sum(l["sena"] for l in A), lq.get("SENA", 0))):
            if abs(dif - ref) > 1:
                res["avisos"].append((ced + " " + nombre, "La corrección suma %s de %s y la nómina de prestaciones liquidó %s."
                                      % (f"{int(dif):,}", etq, f"{int(ref):,}")))

        v = vinc[vinc["cedula"] == ced]
        f_ing = f_ret = None
        for _, r in v.iterrows():
            fp = _d(r["fecha_posesion"])
            if not fp or not (ini <= fp <= fin):
                continue
            if r["tipo_movimiento"] in ("Ingreso", "Reingreso"):
                f_ing = fp
            elif r["tipo_movimiento"] == "Retiro":
                f_ret = fp
        vst_a = con.execute(
            "SELECT 1 FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id WHERE n.cedula=? "
            "AND m.tipo_proceso IN ('Nómina Global','Nómina Adicional') AND m.fecha_inicial <= ? AND m.fecha_final >= ? "
            "AND n.codigo_concepto IN ('VAC','PV','VACRET') AND n.valor>0 LIMIT 1", (ced, str(fin), str(ini))).fetchone() is not None
        vst_c = vst_a or any(lq.get(k, 0) > 0 for k in ("VAC", "PV", "VACRET"))

        ap1, ap2, sep_a = _partir(s[c["pa"]], s[c["sa"]] if c["sa"] else "", True)
        nom1, nom2, sep_n = _partir(s[c["pn"]], s[c["sn"]] if c["sn"] else "", False)
        for marca, lineas in (("A", A), ("C", C)):
            vst = vst_a if marca == "A" else vst_c
            for i, l in enumerate(lineas):
                sec += 1
                trab = l["tipo"] == "TRAB"
                f = {1: "02", 2: sec, 3: tdoc, 4: ced, 5: params["tipo_cotizante"], 6: params["subtipo_cotizante"],
                     9: dep, 10: mun, 11: ap1, 12: ap2, 13: nom1, 14: nom2, 22: marca}
                es_primera = i == 0
                es_ultima = i == len(lineas) - 1
                tiene_trab = lineas[0]["tipo"] == "TRAB"
                if f_ing and (trab or (not tiene_trab and es_primera)):
                    f[15] = "X"
                    f[80] = str(f_ing)
                if f_ret and (trab or (not tiene_trab and es_ultima)):
                    f[16] = "X"
                    f[81] = str(f_ret)
                if trab and vst:
                    f[23] = "X"
                t = l["tipo"]
                if t == "SLN":
                    f[24], f[83], f[84] = "X", str(l["fi"]), str(l["ff"])
                elif t == "IGE":
                    f[25], f[85], f[86] = "X", str(l["fi"]), str(l["ff"])
                elif t == "LMA":
                    f[26], f[87], f[88] = "X", str(l["fi"]), str(l["ff"])
                elif t == "IRL":
                    f[30] = "%02d" % min(l["dias"], 30)
                    f[93], f[94] = str(l["fi"]), str(l["ff"])
                elif t in ("LR", "LPL"):
                    f[27], f[89], f[90] = "L", str(l["fi"]), str(l["ff"])
                elif t == "VAC":
                    f[27], f[89], f[90] = "X", str(l["fi"]), str(l["ff"])
                d2 = "%02d" % min(l["dias"], 30)
                f.update({31: cod_afp, 33: cod_eps, 35: cod_ccf, 36: d2, 37: d2, 38: d2, 39: d2,
                          40: salario, 41: params["tipo_salario"],
                          42: l["ibc_sp"], 43: l["ibc_sp"], 44: l["ibc_sp"], 45: l["ibc_ccf"],
                          46: _tarifa(l["tp"]) if "tp" in l else _tarifa(PCT_PENSION), 47: l["pension"],
                          51: l["fsp_s"], 52: l["fsp_b"],
                          54: _tarifa(l["ts"]) if "ts" in l else _tarifa(PCT_SALUD), 55: l["salud"],
                          61: _tarifa(pcts["ARL"] if l["arl"] > 0 else 0, 7),
                          62: params["centro_trabajo"], 63: l["arl"],
                          64: _tarifa(pcts["CCF"] if l["ccf"] > 0 else 0), 65: l["ccf"],
                          66: _tarifa(pcts["SENA"] if l["sena"] > 0 else 0), 67: l["sena"],
                          68: _tarifa(pcts["ICBF"] if l["icbf"] > 0 else 0), 69: l["icbf"],
                          70: _tarifa(0), 72: _tarifa(0),
                          76: params["exonerado"], 77: params["codigo_arl"], 78: params["clase_riesgo"],
                          95: l["ibc_ccf"], 96: (l["dias"] * 8 if trab else 0), 98: params["actividad_economica"]})
                filas.append(_armar(_DET, f))
                if marca == "C":
                    total_ibc += int(l["ibc_sp"])
                res["detalle"].append({
                    "Cédula": ced, "Nombre": nombre, "Registro": marca,
                    "Tipo de línea": {"TRAB": "Días trabajados", "IGE": "Incapacidad (IGE)", "IRL": "Incapacidad laboral (IRL)",
                                      "LMA": "Licencia de maternidad/paternidad (LMA)", "LR": "Permiso/licencia remunerada",
                                      "LPL": "Licencia por luto", "VAC": "Vacaciones", "SLN": "Licencia no remunerada (SLN)"}[t],
                    "Desde": str(l["fi"]), "Hasta": str(l["ff"]), "Días": l["dias"],
                    "IBC salud/pensión": l["ibc_sp"], "IBC ARL": l["ibc_arl"], "IBC CCF": l["ibc_ccf"],
                    "Pensión": l["pension"], "Solidaridad": l["fsp_s"], "Subsistencia": l["fsp_b"],
                    "Salud": l["salud"], "ARL": l["arl"], "CCF": l["ccf"], "SENA": l["sena"], "ICBF": l["icbf"]})
        hechos += 1

    if res["errores"] or not filas:
        if not filas and not res["errores"]:
            res["errores"].append(("General", "No se generó ninguna línea de corrección."))
        return res
    sig = date(ini.year + (ini.month // 12), ini.month % 12 + 1, 1)
    enc = {1: "01", 2: "1", 3: "0001", 4: _ascii(params["razon_social"]), 5: "NI", 6: nit, 7: dv_nit(nit),
           8: "N", 9: str(params.get("planilla_asociada", "")).strip(), 10: str(params.get("fecha_pago_asociada", "")).strip(),
           11: params["forma_presentacion"], 12: params["codigo_sucursal"], 13: params["nombre_sucursal"],
           14: params["codigo_arl"], 15: "%04d-%02d" % (ini.year, ini.month), 16: "%04d-%02d" % (sig.year, sig.month),
           17: "0", 18: "", 19: hechos, 20: total_ibc, 21: params["tipo_aportante"], 22: params["codigo_operador"]}
    res["texto"] = "\r\n".join([_armar(_ENC, enc)] + filas)
    res["cotizantes"] = hechos
    res["nombre_archivo"] = "PLANO_PILA_CORRECCION_%s_%d_MIPLANILLA.txt" % (MESES[ini.month - 1], ini.year)
    return res


def mostrar_plano_pila(cl, periodo):
    import streamlit as st

    st.subheader("Archivo plano - Seguridad social (PILA)")
    con = cl.conectar()
    try:
        params = cargar_parametros(con)
    finally:
        con.close()

    params = _panel_planillas(cl, periodo, params)
    res = construir_plano(cl, periodo, params)

    if res["errores"]:
        st.error("No se generó el plano: hay %d dato(s) por corregir." % len(res["errores"]))
        edf = pd.DataFrame(res["errores"], columns=["Servidor", "Problema"])
        st.dataframe(edf, use_container_width=True, hide_index=True)
        bio = io.BytesIO()
        edf.to_excel(bio, index=False, sheet_name="Errores PILA")
        st.download_button("Descargar errores en Excel", bio.getvalue(), file_name="Errores_plano_PILA.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return

    if res.get("correccion"):
        st.info("Planilla tipo N (corrección): por cada servidor va el registro A (como se reportó) y el C (con el IBC de las prestaciones).")
    st.success("Plano listo: %d cotizantes y %d líneas." % (res["cotizantes"], len(res["detalle"])))
    if res["avisos"]:
        with st.expander("Avisos (%d) - no impiden generar el plano" % len(res["avisos"])):
            st.dataframe(pd.DataFrame(res["avisos"], columns=["Servidor", "Aviso"]), use_container_width=True,
                         hide_index=True)
    ddf = pd.DataFrame(res["detalle"])
    c1, c2 = st.columns(2)
    c1.download_button("Descargar plano (.txt)", res["texto"].encode("latin-1", errors="replace"),
                       file_name=res["nombre_archivo"], mime="text/plain")
    bio = io.BytesIO()
    ddf.to_excel(bio, index=False, sheet_name="Detalle PILA")
    c2.download_button("Descargar detalle para validar (Excel)", bio.getvalue(),
                       file_name=res["nombre_archivo"].replace(".txt", "_DETALLE.xlsx"),
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.dataframe(ddf, use_container_width=True, hide_index=True)
