import io
import os
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.drawing.image import Image as XLImage

import core_liquidacion as _cl

MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]


def _d(x):
    try:
        if x is None or str(x).strip() in ("", "None", "nan", "NaT"):
            return None
        return pd.to_datetime(x).date()
    except Exception:
        return None


def _f(d):
    return d.strftime("%d/%m/%Y") if d else ""


def _s(x):
    v = "" if x is None else str(x).strip()
    return "" if v.lower() in ("none", "nan", "nat") else v


def _num(x):
    try:
        v = float(x)
        return 0.0 if v != v else v
    except Exception:
        return 0.0


def _en(d, fi, ff):
    return d is not None and fi <= d <= ff


def _solape(a1, a2, b1, b2):
    return max(a1, b1) <= min(a2, b2)


def _dias_solape(a1, a2, b1, b2):
    return max(0, (min(a2, b2) - max(a1, b1)).days + 1)


def _mes(d):
    return (MESES[d.month - 1].capitalize() + " de " + str(d.year)) if d else ""


def _acto(tipo, num, fecha):
    num = _s(num)
    if not num:
        return "NO APLICA"
    t = _s(tipo).upper()
    txt = (t + " No. " + num) if t and t != "NO APLICA" else ("No. " + num)
    fd = _d(fecha)
    if fd:
        txt += " DEL " + _f(fd)
    return txt


def _mas(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(month=2, day=28, year=d.year + n)


def _periodos_vac(ing):
    hoy = date.today()
    res = []
    n = 1
    while True:
        sig = _mas(ing, n)
        if sig > hoy:
            break
        res.append({"fecha_inicio": _mas(ing, n - 1), "fecha_fin": sig - timedelta(days=1), "dias_generados": 15})
        n += 1
    return res


def _asignar(periodos, disfrutes):
    mapa = {}
    disp = [dict(p, restante=p["dias_generados"]) for p in periodos]
    for rid, dias in disfrutes:
        ini, fin = [], []
        for p in disp:
            if dias <= 0:
                break
            if p["restante"] > 0:
                tomar = min(p["restante"], dias)
                p["restante"] -= tomar
                dias -= tomar
                ini.append(p["fecha_inicio"])
                fin.append(p["fecha_fin"])
        mapa[rid] = (min(ini), max(fin)) if ini else (None, None)
    return mapa


def construir(periodo):
    pid = int(periodo["id"])
    fi = pd.to_datetime(periodo["fecha_inicial"]).date()
    ff = pd.to_datetime(periodo["fecha_final"]).date()

    con = _cl.conectar()
    liq = {}
    for ced, cod, val in con.execute("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", (pid,)).fetchall():
        k = (str(ced), str(cod))
        liq[k] = liq.get(k, 0.0) + _num(val)
    srv = {}
    for r in pd.read_sql_query("SELECT * FROM servidores", con).to_dict("records"):
        srv[str(r["cedula"])] = r
    vinc = pd.read_sql_query("SELECT * FROM vinculaciones", con).to_dict("records")
    aus = pd.read_sql_query("SELECT * FROM ausencias_laborales", con).to_dict("records")
    vac = pd.read_sql_query("SELECT * FROM vacaciones", con).to_dict("records")
    npd = pd.read_sql_query("SELECT * FROM novedades_periodicas", con).to_dict("records")
    ant = pd.read_sql_query("SELECT * FROM anticipos_vacaciones WHERE periodo_id_anticipo=?", con, params=(pid,)).to_dict("records")
    treg = pd.read_sql_query("SELECT * FROM tributaria_registros", con).to_dict("records")
    tdep = pd.read_sql_query("SELECT * FROM tributaria_dependientes", con).to_dict("records")
    trex = pd.read_sql_query("SELECT * FROM tributaria_rentas_exentas", con).to_dict("records")
    try:
        cnov = pd.read_sql_query("SELECT nombre, grupo, tercero FROM conceptos_novedades", con).to_dict("records")
    except Exception:
        cnov = []
    con.close()

    def nombre(ced):
        s = srv.get(ced)
        if not s:
            return "(servidor no encontrado)"
        return (_s(s.get("apellidos")) + " " + _s(s.get("nombres"))).strip().upper()

    def liq_val(ced, pref, cod_aus=""):
        if cod_aus and (ced, pref + "_" + cod_aus) in liq:
            return liq[(ced, pref + "_" + cod_aus)]
        if (ced, pref) in liq:
            return liq[(ced, pref)]
        return ""

    eventos = {}

    def add(ced, ev):
        eventos.setdefault(ced, []).append(ev)

    # ---- Movimientos de personal (ingresos, retiros, etc.) ----
    for v in vinc:
        ced = str(v["cedula"])
        mov = _s(v.get("tipo_movimiento"))
        es_ret = "retiro" in mov.lower()
        fe = _d(v.get("ultimo_dia_laborado")) or _d(v.get("fecha_fin_movimiento")) if es_ret else _d(v.get("fecha_posesion"))
        if not _en(fe, fi, ff):
            continue
        desc = (mov + " " + _s(v.get("tipo_vinculacion"))).upper() + " EN EL EMPLEO DE " + _s(v.get("cargo")).upper()
        desc += ", CÓDIGO " + _s(v.get("codigo_cargo")) + ", GRADO " + _s(v.get("grado"))
        if _s(v.get("dependencia")):
            desc += ", EN " + _s(v.get("dependencia")).upper()
        desc += (", HASTA EL " if es_ret else ", A PARTIR DEL ") + _f(fe) + "."
        acto = _acto(v.get("tipo_acto_administrativo"), v.get("numero_acto_administrativo"), v.get("fecha_acto_administrativo"))
        if _s(v.get("numero_acta_posesion")) and not es_ret:
            acto += "\nACTA DE POSESIÓN No. " + _s(v.get("numero_acta_posesion")) + " DEL " + _f(fe)
        lineas = []
        if not es_ret and mov.lower().startswith("ingreso"):
            s = srv.get(ced, {})
            lineas.append(("EPS", "SOLO INFORMATIVO", 0, _s(s.get("eps")).upper()))
            lineas.append(("FONDO DE PENSION", "SOLO INFORMATIVO", 0, _s(s.get("fondo_pension")).upper()))
            lineas.append(("CERTIFICACION BANCARIA: " + _s(s.get("banco")).upper(), "SOLO INFORMATIVO", 0,
                           "CTA No. " + _s(s.get("numero_cuenta")) + " DE " + _s(s.get("tipo_cuenta")).upper()))
            lineas.append(("CERTIFICACION TRIBUTARIA", "SOLO INFORMATIVO", 0, "SOLO INFORMATIVO"))
            tipo = "sal"
        else:
            lineas.append(("NO APLICA", "SOLO INFORMATIVO", 0, "SOLO INFORMATIVO"))
            tipo = "otro"
        add(ced, {"desc": desc, "acto": acto, "lineas": lineas, "tipo": tipo})

    # ---- Ausencias laborales ----
    for a in aus:
        ced = str(a["cedula"])
        d1 = _d(a.get("fecha_liquidacion_inicial")) or _d(a.get("fecha_inicial"))
        d2 = _d(a.get("fecha_liquidacion_final")) or _d(a.get("fecha_final"))
        if not d1 or not d2 or not _solape(d1, d2, fi, ff):
            continue
        dias = int(_num(a.get("dias_liquidacion"))) if (d1 >= fi and d2 <= ff and _num(a.get("dias_liquidacion")) > 0) else _dias_solape(d1, d2, fi, ff)
        tipo_a = _s(a.get("ausencia_tipo"))
        sub = _s(a.get("ausencia_subtipo"))
        cod_a = _s(a.get("codigo_ausencia"))
        desc = sub.upper()
        if _s(a.get("numero_incapacidad")):
            desc += " No. " + _s(a.get("numero_incapacidad"))
        desc += " POR " + str(int(_num(a.get("dias_calendario")))) + " DIAS, DEL " + _f(_d(a.get("fecha_inicial"))) + " AL " + _f(_d(a.get("fecha_final")))
        if _s(a.get("codigo_diagnostico")):
            desc += "\nDIAGNÓSTICO: " + _s(a.get("codigo_diagnostico")) + " " + _s(a.get("concepto_diagnostico")).upper()
        acto = _acto(a.get("tipo_acto_administrativo"), a.get("numero_acto_administrativo"), a.get("fecha_acto_administrativo"))
        low = (tipo_a + " " + sub).lower()
        lineas = []
        if tipo_a == "Incapacidad" and "maternidad" in low:
            lineas.append(("NO APLICA", "LICENCIA POR MATERNIDAD", dias, liq_val(ced, "LM", cod_a)))
        elif tipo_a == "Incapacidad" and "paternidad" in low:
            lineas.append(("NO APLICA", "LICENCIA POR PATERNIDAD", dias, liq_val(ced, "LP", cod_a)))
        elif tipo_a == "Incapacidad":
            ent = 0 if _s(a.get("prorroga")).lower() in ("sí", "si") else min(2, dias)
            if ent:
                lineas.append(("NO APLICA", "INC. ENFERMEDAD COMUN ASUMIDA", ent, liq_val(ced, "INC.ASUM.ENT", cod_a)))
            if dias - ent > 0:
                lineas.append(("NO APLICA", "INC. POR ENFERMEDAD COMUN", dias - ent, liq_val(ced, "INC.ASUM.EPS", cod_a)))
        elif "no remunerada" in low:
            lineas.append(("NO APLICA", "LICENCIA NO REMUNERADA", dias, liq_val(ced, "LNR", cod_a)))
        elif "luto" in low:
            lineas.append(("NO APLICA", "LICENCIA POR LUTO", dias, liq_val(ced, "LPL", cod_a)))
        elif tipo_a == "Permiso" and "remunerado" in low:
            lineas.append(("NO APLICA", "PERMISO REMUNERADO", dias, liq_val(ced, "PR_NOMINA", cod_a)))
        else:
            lineas.append(("NO APLICA", "SOLO INFORMATIVO", 0, "SOLO INFORMATIVO"))
        add(ced, {"desc": desc, "acto": acto, "lineas": lineas, "tipo": "sal"})

    def causado_de(ced, v):
        s = srv.get(ced, {})
        ing = _d(s.get("fecha_ingreso"))
        if ing is None:
            fs = [_d(x.get("fecha_posesion")) for x in vinc if str(x["cedula"]) == ced and _d(x.get("fecha_posesion"))]
            ing = min(fs) if fs else None
        if ing is None:
            return ""
        pers = _periodos_vac(ing)
        dis = sorted((x["id"], int(_num(x.get("dias")))) for x in vac
                     if str(x["cedula"]) == ced and _s(x.get("subtipo")) in ("Disfrutar Vacaciones", "Reanudar Vacaciones"))
        mapa = _asignar(pers, dis)
        o = _num(v.get("registro_origen_id"))
        a, b = mapa.get(int(o) if o else v["id"], (None, None))
        return (_f(a) + " A " + _f(b)) if a and b else ""

    # ---- Vacaciones ----
    for v in vac:
        ced = str(v["cedula"])
        subv = _s(v.get("subtipo"))
        d1 = _d(v.get("fecha_inicial"))
        d2 = _d(v.get("fecha_final")) or d1
        if not d1 or not _solape(d1, d2, fi, ff):
            continue
        dias_h = str(int(_num(v.get("dias")))) + " DÍAS HÁBILES"
        pc = causado_de(ced, v)
        base = ("VACACIONES DEL PERIODO DE SERVICIOS CAUSADO DEL " + pc) if pc else "VACACIONES"
        acto = _acto(v.get("acto_administrativo"), v.get("numero_acto_administrativo"), v.get("fecha_acto_administrativo"))
        if subv in ("Disfrutar Vacaciones", "Reanudar Vacaciones"):
            dd = min(30, _dias_solape(d1, d2, fi, ff))
            pref_v = "REANUDACIÓN DE " if subv.startswith("Reanudar") else ""
            desc = pref_v + base + ", DEL " + _f(d1) + " AL " + _f(d2) + " (" + dias_h + ")"
            lineas = [("NO APLICA", "SUELDO DE VACACIONES", dd, liq_val(ced, "VAC"))]
            if liq_val(ced, "PV") not in ("", 0, 0.0):
                lineas.append(("NO APLICA", "PRIMA DE VACACIONES", "", liq_val(ced, "PV")))
            if liq_val(ced, "BR") not in ("", 0, 0.0):
                lineas.append(("NO APLICA", "BONIFICACIÓN DE RECREACIÓN", "", liq_val(ced, "BR")))
        else:
            verbo = "APLAZAMIENTO" if subv.startswith("Aplazar") else "INTERRUPCIÓN"
            desc = "DÍAS TRABAJADOS POR " + verbo + " DE " + base + ", A PARTIR DEL " + _f(d1) + " (" + dias_h + ")"
            lineas = []
        add(ced, {"desc": desc, "acto": acto, "lineas": lineas, "tipo": "sal"})

    # ---- Anticipos de seguridad social por vacaciones ----
    grupos = {}
    for r in ant:
        grupos.setdefault((str(r["cedula"]), r["anio_mes_real"], int(r["indice"])), []).append(r)
    por_ced = {}
    for (ced, ym, idx), rows in sorted(grupos.items()):
        por_ced.setdefault(ced, []).append((ym, idx, rows))
    for ced, lst in por_ced.items():
        lineas = []
        n_s = n_f = 0
        for ym, idx, rows in lst:
            try:
                y, m = int(ym[:4]), int(ym[5:7])
                obs = "MES " + MESES[m - 1] + " DE " + str(y)
            except Exception:
                obs = str(ym)
            for r in rows:
                c = _s(r.get("concepto")).upper()
                if c.startswith("SALUD"):
                    n_s += 1
                    lineas.append((obs, "SALUD / PENSIÓN EMPLEADO ANTICIPADO " + str(n_s), int(_num(r.get("dias"))), _num(r.get("valor"))))
                elif c.startswith("PENSION"):
                    continue
                else:
                    n_f += 1
                    lineas.append((obs, "FONDO DE SOLIDARIDAD ANTICIPADO " + str(n_f), int(_num(r.get("dias"))), _num(r.get("valor"))))
        if lineas:
            add(ced, {"desc": "DESCUENTOS ANTICIPADOS DE SEGURIDAD SOCIAL", "acto": "NO APLICA", "lineas": lineas, "tipo": "ant", "tercero": "SEGURIDAD SOCIAL (EPS Y FONDO DE PENSIÓN)"})

    clase_conc = {}
    for c_ in cnov:
        clase_conc[_s(c_.get("nombre")).lower()] = (_s(c_.get("grupo")).lower(), _s(c_.get("tercero")))

    def es_deduccion(concepto):
        g = clase_conc.get(_s(concepto).lower(), ("", ""))[0]
        if any(p in g for p in ("deduc", "descuent")):
            return True
        if any(p in g for p in ("deven", "pago", "bonific")):
            return False
        c = _s(concepto).lower()
        return not any(p in c for p in ("prima", "bonific", "reconoc", "devengo", "subsidio", "auxilio"))

    def tercero_de(n):
        for k_ in ("entidad", "banco_libranza", "fuero_sindical", "demandante", "juzgado"):
            v_ = _s(n.get(k_))
            if v_ and v_.lower() != "otro":
                return v_.upper()
        tt = clase_conc.get(_s(n.get("concepto")).lower(), ("", ""))[1]
        return tt.upper() if tt else "SIN TERCERO"

    # ---- Novedades periódicas que inician o terminan en el periodo ----
    for n in npd:
        ced = str(n["cedula"])
        i1, i2 = _d(n.get("fecha_inicial")), _d(n.get("fecha_final"))
        ini, fin = _en(i1, fi, ff), _en(i2, fi, ff)
        if not ini and not fin:
            continue
        conc = _s(n.get("concepto")).upper()
        ent = _s(n.get("entidad")) or _s(n.get("banco_libranza"))
        desc = conc + ((" " + ent.upper()) if ent else "")
        if i1:
            desc += ", A PARTIR DEL " + _f(i1)
        if i2:
            desc += ", HASTA EL " + _f(i2)
        if _s(n.get("numero_acto_administrativo")):
            acto = _acto(n.get("acto_administrativo"), n.get("numero_acto_administrativo"), n.get("fecha_acto_administrativo"))
        elif _s(n.get("numero_documento_soporte")):
            acto = _acto(n.get("tipo_documento_soporte"), n.get("numero_documento_soporte"), n.get("fecha_documento_soporte"))
        else:
            acto = "NO APLICA"
        obs = ("INICIO" if ini else "TERMINACIÓN")
        if _s(n.get("observaciones")):
            obs += ": " + _s(n.get("observaciones"))
        pref = _s(n.get("codigo_novedad")).split("-")[0].upper()
        if pref in ("LIB", "NOV", "SIND", "EMB", "RETV") or (not pref and es_deduccion(n.get("concepto"))):
            continue
        add(ced, {"desc": desc, "acto": acto, "lineas": [(obs, conc, "", _num(n.get("valor")))], "tipo": "otro"})

    # ---- Línea de días trabajados / salario ----
    for ced, evs in eventos.items():
        con_sal = [e for e in evs if e["tipo"] == "sal"]
        if not con_sal:
            continue
        try:
            r_ab = _cl.calcular_asignacion_basica(ced, fi, ff)
            dias_t = r_ab.get("dias_trabajados", 0) if r_ab.get("aplica") else 0
        except Exception:
            dias_t = 0
        if dias_t:
            con_sal[0]["lineas"].append(("DIAS TRABAJADOS", "SALARIO", dias_t, liq_val(ced, "AB")))

    for ced in list(eventos.keys()):
        evs = eventos[ced]
        devs = [e for e in evs if e["tipo"] not in ("ded", "ded1")] + [e for e in evs if e["tipo"] == "ded1"]
        por_t = {}
        for e in evs:
            if e["tipo"] == "ded":
                por_t.setdefault(e.get("tercero") or "SIN TERCERO", []).append(e)
        deds = []
        for terc in sorted(por_t):
            es = por_t[terc]
            actos, descs, lineas = [], [], []
            for e in es:
                if e["acto"] != "NO APLICA" and e["acto"] not in actos:
                    actos.append(e["acto"])
                if e["desc"] not in descs:
                    descs.append(e["desc"])
                lineas.extend(e["lineas"])
            deds.append({"desc": "DEDUCCIONES A FAVOR DE " + terc + "\n" + "\n".join(descs),
                         "acto": "\n".join(actos) if actos else "NO APLICA", "lineas": lineas, "tipo": "ded"})
        eventos[ced] = devs + deds

    def prima(ced, clave):
        tot = 0.0
        for n in npd:
            if str(n["cedula"]) != ced:
                continue
            c = _s(n.get("concepto")).lower()
            if clave not in c:
                continue
            i1, i2 = _d(n.get("fecha_inicial")), _d(n.get("fecha_final"))
            if i1 and i1 <= ff and (i2 is None or i2 >= fi):
                tot += _num(n.get("valor"))
        return tot

    filas = []
    for ced in sorted(eventos.keys(), key=lambda c: (nombre(c), c)):
        s = srv.get(ced, {})
        primero = True
        for ev in eventos[ced]:
            for j, (obs, nov, dias, val) in enumerate(ev["lineas"] or [("NO APLICA", "SOLO INFORMATIVO", 0, "SOLO INFORMATIVO")]):
                fila = {
                    "DOCUMENTO": ced if primero else "", "NOMBRE": nombre(ced) if primero else "",
                    "SALARIO": _num(s.get("asignacion_basica")) if primero else "",
                    "PRIMA TECNICA SALARIAL": (prima(ced, "técnica salarial") or "") if primero else "",
                    "PRIMA TECNICA NO SALARIAL": (prima(ced, "no salarial") or "") if primero else "",
                    "PRIMA DE COORDINACION": (prima(ced, "coordinaci") or "") if primero else "",
                    "DESCRIPCION": ev["desc"] if j == 0 else "",
                    "ACTO ADMINISTRATIVO Y/O DOCUMENTO SOPORTE": ev["acto"] if j == 0 else "",
                    "OBSERVACION": obs, "NOVEDAD": nov, "DIAS A LIQUIDAR": dias, "VALOR A PAGAR": val,
                    "_s": ced, "_e": id(ev),
                }
                filas.append(fila)
                primero = False

    # ---- Deducciones por tercero (todas las vigentes en el periodo) ----
    SEC_ORDEN = ["EMBARGOS", "RETENCIÓN VOLUNTARIA", "AFC Y AVFP", "LIBRANZAS", "AHORROS, APORTES Y CUOTAS",
                 "PLANES FUNERARIOS Y PÓLIZAS", "PLANES COMPLEMENTARIOS DE SALUD", "SINDICATOS"]
    SEC_TITULO = {"AFC Y AVFP": "AHORROS PARA EL FOMENTO DE LA CONSTRUCCIÓN (AFC) Y APORTES VOLUNTARIOS DE PENSIÓN (AVFP)"}
    SEC_TOTAL = {"AFC Y AVFP": "TOTAL CUENTAS AFC Y AHORROS VOLUNTARIOS A FONDOS DE PENSIONES"}
    SEC_X = {"LIBRANZAS": "NUMERO DEL CREDITO O LIBRANZA", "AFC Y AVFP": "NUMERO DE CUENTA AFC / AVFP", "RETENCIÓN VOLUNTARIA": "OFICIO"}
    H_BASE = ["DOCUMENTO", "NOMBRE", "SALARIO", "NUMERO DE CUOTAS TOTALES", "NUMERO DE CUOTAS PAGAS A LA FECHA",
              "NUMERO DE CUOTAS PENDIENTES A LA FECHA", "DESCRIPCIÓN", "{X}", "OBSERVACION", "NOVEDAD", "DIAS", "VALOR A DESCONTAR"]
    H_EMB = ["DOCUMENTO", "NOMBRE", "SALARIO", "LIMITE DE CUANTIA", "VALOR PAGADO A LA FECHA", "VALOR PENDIENTE POR PAGAR",
             "DESCRIPCIÓN", "OFICIO", "CUOTAS PAGAS A LA FECHA", "NOVEDAD", "DIAS", "VALOR A DESCONTAR"]
    acum = {}

    def guardar(sec, titulo, ced, fila):
        acum.setdefault(sec, {}).setdefault(titulo, []).append((nombre(ced), ced, fila))

    def activa(i1, i2):
        return i1 is not None and i1 <= ff and (i2 is None or i2 >= fi)

    def meses_antes(i1):
        return max(0, (fi.year - i1.year) * 12 + fi.month - i1.month) if i1 else 0

    def seccion_de(n2):
        pf = _s(n2.get("codigo_novedad")).split("-")[0].upper()
        c = _s(n2.get("concepto")).lower()
        if pf == "EMB":
            return "EMBARGOS"
        if pf == "RETV":
            return "RETENCIÓN VOLUNTARIA"
        if pf == "LIB":
            return "LIBRANZAS"
        if pf == "SIND":
            return "SINDICATOS"
        if pf in ("PTS", "PTN", "PDC"):
            return None
        if any(p in c for p in ("funerari", "proexequial", "póliza", "poliza")):
            return "PLANES FUNERARIOS Y PÓLIZAS"
        if any(p in c for p in ("plan colectivo", "emermedica", "emermédica", "plan de salud")):
            return "PLANES COMPLEMENTARIOS DE SALUD"
        if pf == "NOV" or (not pf and es_deduccion(n2.get("concepto"))):
            return "AHORROS, APORTES Y CUOTAS"
        return None

    for n2 in npd:
        ced = str(n2["cedula"])
        i1, i2 = _d(n2.get("fecha_inicial")), _d(n2.get("fecha_final"))
        if not activa(i1, i2):
            continue
        sec = seccion_de(n2)
        if not sec:
            continue
        s_ = srv.get(ced, {})
        sal = _num(s_.get("asignacion_basica"))
        conc = _s(n2.get("concepto"))
        ent_n = (_s(n2.get("entidad")) or _s(n2.get("banco_libranza"))).upper()
        cod = _s(n2.get("codigo_novedad"))
        valor = None
        for p_ in ("LIBRANZA_", "COOP_", "OTRANOV_", "SINDICAL_", "EMBARGO_"):
            if (ced, p_ + cod) in liq:
                valor = liq[(ced, p_ + cod)]
                break
        if valor is None:
            valor = _num(n2.get("valor"))
        tot = int(_num(n2.get("cuotas")))
        pag = int(_num(n2.get("cuotas_pagadas")))
        nov_txt = _s(n2.get("novedad_calculada")).upper() or conc.upper()
        obs = _s(n2.get("observaciones")).upper() or "NO APLICA"
        if sec == "EMBARGOS":
            lim = _num(n2.get("monto_embargar"))
            pagado = _num(n2.get("valor_acumulado"))
            desc = "SOLICITUD DE EMBARGO"
            if _s(n2.get("juzgado")):
                desc += " DEL " + _s(n2.get("juzgado")).upper()
            if _s(n2.get("demandante")):
                desc += ", DEMANDANTE " + _s(n2.get("demandante")).upper()
            ofi = "OFICIO"
            if _s(n2.get("numero_oficio")):
                ofi += " No. " + _s(n2.get("numero_oficio"))
            if _d(n2.get("fecha_oficio")):
                ofi += " DEL " + _f(_d(n2.get("fecha_oficio")))
            if _s(n2.get("radicado")):
                ofi += "\nRADICADO DE ADRES No. " + _s(n2.get("radicado"))
            guardar(sec, "", ced, [ced, nombre(ced), sal, lim, pagado, max(0.0, lim - pagado), desc, ofi, pag, "EMBARGO", 30, valor])
            continue
        if sec == "LIBRANZAS":
            titulo = "LIBRANZA " + (ent_n or "SIN TERCERO")
            desc = _s(n2.get("linea_libranza")).upper() or "CUOTA FIJA"
            x = _s(n2.get("numero_credito")) or "NO APLICA"
        elif sec == "SINDICATOS":
            titulo = (_s(n2.get("fuero_sindical")) or ent_n or "SIN TERCERO").upper()
            desc = "CUOTA FIJA"
            x = "NO APLICA"
        elif sec == "RETENCIÓN VOLUNTARIA":
            titulo = ""
            desc = "SOLICITUD RETENCION VOLUNTARIA, A PARTIR DEL " + _f(i1)
            x = "NO APLICA"
            if _s(n2.get("numero_documento_soporte")):
                x = _acto(n2.get("tipo_documento_soporte"), n2.get("numero_documento_soporte"), n2.get("fecha_documento_soporte"))
        else:
            grupo_c = clase_conc.get(conc.lower(), ("", ""))[0]
            if "cooperativa" in grupo_c:
                titulo = (ent_n + " " + conc.upper().replace("APORTE", "").strip()).strip() or conc.upper()
            else:
                titulo = conc.upper()
            desc = "PORCENTAJE" if _s(n2.get("modo_calculo")).lower().startswith("porc") else "CUOTA FIJA"
            x = (("%g" % _num(n2.get("porcentaje"))) + "%") if _num(n2.get("porcentaje")) > 0 else "NO APLICA"
        guardar(sec, titulo, ced, [ced, nombre(ced), sal, tot if tot > 0 else "INDEFINIDO", pag,
                                   (tot - pag) if tot > 0 else "NO APLICA", desc, x, obs, nov_txt, 30, valor])

    for x2 in trex:
        ced = str(x2["cedula"])
        i1, i2 = _d(x2.get("fecha_inicio")), _d(x2.get("fecha_final"))
        if not activa(i1, i2):
            continue
        tot = int(_num(x2.get("cuotas")))
        pag = meses_antes(i1)
        if tot > 0 and pag >= tot:
            continue
        tipo_r = _s(x2.get("tipo_renta_exenta")).upper()
        ent_r = _s(x2.get("entidad")).upper()
        cta = _s(x2.get("numero_cuenta"))
        valor = liq.get((ced, "RENTAEXENTA_" + tipo_r + "_" + cta), _num(x2.get("valor_mensual")))
        titulo = ("AFC " if tipo_r == "AFC" else "APORTES VOLUNTARIOS DE PENSIÓN ") + ent_r
        obs = "INICIO EL DESCUENTO EN " + MESES[i1.month - 1] + " DE " + str(i1.year)
        guardar("AFC Y AVFP", titulo, ced, [ced, nombre(ced), _num(srv.get(ced, {}).get("asignacion_basica")),
                                            tot if tot > 0 else "INDEFINIDO", min(pag, tot) if tot > 0 else pag,
                                            (tot - pag) if tot > 0 else "NO APLICA", "CUOTA FIJA", "CUENTA No. " + cta, obs,
                                            tipo_r + " " + ent_r, 30, valor])

    ded = []
    for sec in SEC_ORDEN:
        if sec not in acum:
            continue
        hdr = H_EMB if sec == "EMBARGOS" else [h.replace("{X}", SEC_X.get(sec, "PORCENTAJE")) for h in H_BASE]
        bloques = []
        for titulo in sorted(acum[sec]):
            bloques.append({"titulo": titulo, "headers": hdr,
                            "filas": [r_[2] for r_ in sorted(acum[sec][titulo], key=lambda r_: (r_[0], r_[1]))]})
        ded.append({"seccion": SEC_TITULO.get(sec, sec), "total": SEC_TOTAL.get(sec, ""), "bloques": bloques})

    # ---- Certificaciones tributarias ----
    dep_por = {}
    for d in tdep:
        dep_por.setdefault(d["tributaria_id"], []).append(d)
    regs, rexs = {}, {}
    for r in treg:
        if _en(_d(r.get("fecha_radicado")), fi, ff) or _en(_d(r.get("fecha_inicio")), fi, ff) or _en(_d(str(r.get("fecha_registro"))[:10]), fi, ff):
            regs.setdefault(str(r["cedula"]), []).append(r)
    for r in trex:
        if _en(_d(r.get("fecha_radicado")), fi, ff) or _en(_d(r.get("fecha_inicio")), fi, ff):
            rexs.setdefault(str(r["cedula"]), []).append(r)
    trib = []
    ceds = sorted(set(regs) | set(rexs), key=lambda c: (nombre(c), c))
    for item, ced in enumerate(ceds, start=1):
        lr, lx = regs.get(ced, []), rexs.get(ced, [])
        for k in range(max(len(lr), len(lx), 1)):
            r = lr[k] if k < len(lr) else None
            x = lx[k] if k < len(lx) else None
            deps = dep_por.get(r["id"], []) if r else []
            planes = _num(r.get("valor_medicina_prepagada")) if r else 0.0
            intereses = _num(r.get("valor_intereses_hipotecarios")) if r else 0.0
            nov = bool(deps) or planes > 0 or intereses > 0 or (r is not None and _num(r.get("porcentaje_retencion")) > 0) or x is not None or (r is None)
            tipos = ", ".join(sorted({_s(d.get("tipo_dependiente")) for d in deps if _s(d.get("tipo_dependiente"))}))
            trib.append({
                "_s": ced, "ITEM": item if k == 0 else "", "DOCUMENTO": ced if k == 0 else "", "NOMBRE": nombre(ced) if k == 0 else "",
                "SOLO INFORMATIVO": "" if nov else "X", "CON NOVEDAD": "X" if nov else "",
                "DEPENDIENTES SI (CANTIDAD)": len(deps) if deps else "", "DEPENDIENTES NO": "" if (deps or r is None) else "X",
                "TIPO DEPENDIENTE": tipos,
                "PLANES COMPLEMENTARIOS ENTIDAD": "", "PLANES COMPLEMENTARIOS VALOR MENSUAL": planes or "",
                "INTERESES HIPOTECARIOS ENTIDAD": "", "INTERESES HIPOTECARIOS VALOR MENSUAL": intereses or "",
                "AFC O AVFP BANCO": (_s(x.get("tipo_renta_exenta")) + " " + _s(x.get("entidad"))).strip() if x else "",
                "NUMERO DE CUENTA": _s(x.get("numero_cuenta")) if x else "",
                "VALOR A DESCONTAR": _num(x.get("valor_mensual")) if x else "",
                "NUMERO DE CUOTAS": (int(_num(x.get("cuotas"))) if _num(x.get("cuotas")) else "") if x else "",
                "RADICADO": _s(r.get("numero_radicado")) if r else (_s(x.get("numero_radicado")) if x else ""),
                "NOMINA": _mes(_d(r.get("fecha_inicio"))) if r else (_mes(_d(x.get("fecha_inicio"))) if x else ""),
            })
    return filas, trib, fi, ff, ded


def _agrupar(lista, clave):
    res = []
    n = len(lista)
    a = 0
    for k in range(1, n + 1):
        if k == n or lista[k][clave] != lista[a][clave]:
            res.append((a, k - 1))
            a = k
    return res if n else []


def _entidad():
    try:
        con = _cl.conectar()
        f = con.execute("SELECT nombre_entidad, logo FROM entidad_config LIMIT 1").fetchone()
        con.close()
        return {"nombre": f[0], "logo": f[1]} if f else {}
    except Exception:
        return {}


def _logo(ws, ent, celda):
    logo = ent.get("logo")
    datos = None
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos = fl.read()
    if datos:
        try:
            img = XLImage(io.BytesIO(datos))
            esc = 90.0 / img.height
            img.height = 90
            img.width = int(img.width * esc)
            ws.add_image(img, celda)
        except Exception:
            pass


def _encabezado(ws, ent, ncols, titulo):
    fino = Side(style="thin")
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 36
    _logo(ws, ent, "A1")
    c = ws.cell(row=1, column=4, value=str(ent.get("nombre") or ""))
    c.font = Font(bold=True, size=14)
    c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=4, end_row=2, end_column=ncols)
    ws.cell(row=3, column=1, value=titulo)
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=ncols)
    ws.cell(row=3, column=1).font = Font(bold=True, size=14)
    ws.cell(row=3, column=1).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for j in range(1, ncols + 1):
        ws.cell(row=3, column=j).border = Border(left=fino, right=fino, top=fino, bottom=fino)


def _estilo_enc(ws, filas_enc, ncols):
    fino = Side(style="thin")
    relleno = PatternFill("solid", fgColor="D9E1F2")
    for fe in filas_enc:
        for j in range(1, ncols + 1):
            c = ws.cell(row=fe, column=j)
            c.font = Font(bold=True)
            c.fill = relleno
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = Border(left=fino, right=fino, top=fino, bottom=fino)


def _pie(ws, fila, usuario):
    ws.cell(row=fila, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = Font(bold=True)
    ws.cell(row=fila + 1, column=1, value="Generado por: " + str(usuario)).font = Font(bold=True)


def generar_excel(filas, trib, fi, ff, ded, usuario=""):
    mes = MESES[ff.month - 1]
    ent = _entidad()
    fino = Side(style="thin")
    medio = Side(style="medium")
    relleno = PatternFill("solid", fgColor="D9E1F2")
    relleno2 = PatternFill("solid", fgColor="F2F2F2")
    wb = Workbook()

    # ---------------- Hoja del mes ----------------
    ws = wb.active
    ws.title = mes
    cols = ["DOCUMENTO", "NOMBRE", "SALARIO", "PRIMA TECNICA SALARIAL", "PRIMA TECNICA NO SALARIAL", "PRIMA DE COORDINACION",
            "DESCRIPCION", "ACTO ADMINISTRATIVO Y/O DOCUMENTO SOPORTE", "OBSERVACION", "NOVEDAD", "DIAS A LIQUIDAR", "VALOR A PAGAR"]
    anchos = [14, 34, 15, 15, 15, 15, 55, 40, 28, 38, 10, 16]
    n = len(cols)
    _encabezado(ws, ent, n, "NOVEDADES DE NÓMINA Y/O PRESTACIONES SOCIALES - " + mes + " DE " + str(ff.year) + " (GETH-FR49)")

    def banda(rw, texto, fondo, tam=11):
        ws.cell(row=rw, column=1, value=texto)
        ws.merge_cells(start_row=rw, start_column=1, end_row=rw, end_column=n)
        for j in range(1, n + 1):
            c = ws.cell(row=rw, column=j)
            c.fill = fondo
            c.border = Border(left=fino, right=fino, top=fino, bottom=fino)
        ws.cell(row=rw, column=1).font = Font(bold=True, size=tam)
        ws.cell(row=rw, column=1).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    banda(4, "DEVENGOS", relleno, 12)
    ws.cell(row=5, column=1, value="DATOS BÁSICOS")
    ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=6)
    ws.cell(row=5, column=7, value="NOVEDADES")
    ws.merge_cells(start_row=5, start_column=7, end_row=5, end_column=n)
    for i, h in enumerate(cols, start=1):
        ws.cell(row=6, column=i, value=h)
        ws.column_dimensions[get_column_letter(i)].width = anchos[i - 1]
    ws.row_dimensions[6].height = 40
    r0 = 7
    for k, f in enumerate(filas):
        for i, h in enumerate(cols, start=1):
            v = f[h]
            c = ws.cell(row=r0 + k, column=i, value=v if v != "" else None)
            c.alignment = Alignment(vertical="center", wrap_text=i in (7, 8, 9, 10), horizontal="right" if i in (3, 4, 5, 6, 11, 12) else None)
            if isinstance(v, (int, float)) and i in (3, 4, 5, 6, 12):
                c.number_format = "#,##0"
    for a, b in _agrupar(filas, "_e"):
        if b > a:
            for col in (7, 8):
                ws.merge_cells(start_row=r0 + a, start_column=col, end_row=r0 + b, end_column=col)
    grupos = _agrupar(filas, "_s")
    for a, b in grupos:
        if b > a:
            for col in range(1, 7):
                ws.merge_cells(start_row=r0 + a, start_column=col, end_row=r0 + b, end_column=col)
        for col in range(1, 7):
            ws.cell(row=r0 + a, column=col).alignment = Alignment(vertical="center", horizontal="right" if col in (3, 4, 5, 6) else None, wrap_text=True)
    fin_srv = {r0 + b for a, b in grupos}
    for fila_x in range(r0, r0 + len(filas)):
        for col in range(1, n + 1):
            ws.cell(row=fila_x, column=col).border = Border(left=fino, right=fino, top=fino, bottom=medio if fila_x in fin_srv else fino)
    _estilo_enc(ws, (5, 6), n)

    # ---------------- DEDUCCIONES por tercero ----------------
    rr = r0 + len(filas) + 1
    if ded:
        banda(rr, "DEDUCCIONES", relleno, 12)
        rr += 1
        for sec in ded:
            banda(rr, sec["seccion"], relleno, 11)
            rr += 1
            subtot = []
            for b in sec["bloques"]:
                if b["titulo"]:
                    banda(rr, b["titulo"], relleno2, 10)
                    rr += 1
                for j, h in enumerate(b["headers"], start=1):
                    ws.cell(row=rr, column=j, value=h)
                _estilo_enc(ws, (rr,), n)
                ws.row_dimensions[rr].height = 40
                rr += 1
                a_ = rr
                for fila in b["filas"]:
                    for j, v in enumerate(fila, start=1):
                        c = ws.cell(row=rr, column=j, value=v if v != "" else None)
                        c.border = Border(left=fino, right=fino, top=fino, bottom=fino)
                        c.alignment = Alignment(vertical="center", wrap_text=j in (7, 8, 9, 10), horizontal="right" if j in (3, 4, 5, 6, 11, 12) else None)
                        if isinstance(v, (int, float)) and j in (3, 4, 5, 6, 12):
                            c.number_format = "#,##0"
                    rr += 1
                z_ = rr - 1
                ws.cell(row=rr, column=1, value="TOTAL " + (b["titulo"] or sec["seccion"]))
                ws.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=11)
                ws.cell(row=rr, column=12, value="=SUM(L%d:L%d)" % (a_, z_) if z_ >= a_ else 0)
                for j in range(1, n + 1):
                    c = ws.cell(row=rr, column=j)
                    c.font = Font(bold=True)
                    c.fill = relleno
                    c.border = Border(left=fino, right=fino, top=fino, bottom=fino)
                ws.cell(row=rr, column=12).number_format = "#,##0"
                ws.cell(row=rr, column=1).alignment = Alignment(horizontal="right", vertical="center")
                subtot.append(rr)
                rr += 1
            if len(sec["bloques"]) > 1 or sec["total"]:
                ws.cell(row=rr, column=1, value=sec["total"] or ("TOTAL " + sec["seccion"]))
                ws.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=11)
                ws.cell(row=rr, column=12, value="=" + "+".join("L%d" % x for x in subtot))
                for j in range(1, n + 1):
                    c = ws.cell(row=rr, column=j)
                    c.font = Font(bold=True)
                    c.fill = relleno
                    c.border = Border(left=fino, right=fino, top=medio, bottom=medio)
                ws.cell(row=rr, column=12).number_format = "#,##0"
                ws.cell(row=rr, column=1).alignment = Alignment(horizontal="right", vertical="center")
                rr += 1
    _pie(ws, rr + 1, usuario)
    ws.freeze_panes = "A7"

    # ---------------- Hoja de certificaciones tributarias ----------------
    wt = wb.create_sheet("CERTIFICACIONES TRIBUTARIAS")
    tc = ["ITEM", "DOCUMENTO", "NOMBRE", "SOLO INFORMATIVO", "CON NOVEDAD", "DEPENDIENTES SI (CANTIDAD)", "DEPENDIENTES NO",
          "TIPO DEPENDIENTE", "PLANES COMPLEMENTARIOS ENTIDAD", "PLANES COMPLEMENTARIOS VALOR MENSUAL",
          "INTERESES HIPOTECARIOS ENTIDAD", "INTERESES HIPOTECARIOS VALOR MENSUAL", "AFC O AVFP BANCO", "NUMERO DE CUENTA",
          "VALOR A DESCONTAR", "NUMERO DE CUOTAS", "RADICADO", "NOMINA"]
    sub = ["ITEM", "DOCUMENTO", "NOMBRE", "SOLO INFORMATIVO", "CON NOVEDAD", "SI (CANTIDAD)", "NO", "TIPO DEPENDIENTE",
           "ENTIDAD", "VALOR MENSUAL", "ENTIDAD", "VALOR MENSUAL", "BANCO", "NUMERO DE CUENTA", "VALOR A DESCONTAR",
           "NUMERO DE CUOTAS", "RADICADO", "NOMINA"]
    ta = [7, 14, 34, 13, 13, 13, 9, 26, 20, 16, 20, 16, 28, 18, 16, 11, 16, 22]
    nt = len(tc)
    _encabezado(wt, ent, nt, "CERTIFICACIONES TRIBUTARIAS AÑO " + str(ff.year))
    for c0, c1, texto in [(4, 5, "CERTIFICADO TRIBUTARIO"), (6, 8, "DEPENDIENTES"), (9, 10, "PLANES COMPLEMENTARIOS DE SALUD"),
                          (11, 12, "INTERESES HIPOTECARIOS"), (13, 16, "AFC O AVFP")]:
        wt.cell(row=4, column=c0, value=texto)
        wt.merge_cells(start_row=4, start_column=c0, end_row=4, end_column=c1)
    for i, h in enumerate(sub, start=1):
        wt.cell(row=5, column=i, value=h)
        wt.column_dimensions[get_column_letter(i)].width = ta[i - 1]
    for col in (1, 2, 3, 17, 18):
        wt.cell(row=4, column=col, value=sub[col - 1])
        wt.cell(row=5, column=col, value=None)
        wt.merge_cells(start_row=4, start_column=col, end_row=5, end_column=col)
    wt.row_dimensions[5].height = 40
    t0 = 6
    for k, f in enumerate(trib):
        for i, h in enumerate(tc, start=1):
            v = f[h]
            c = wt.cell(row=t0 + k, column=i, value=v if v != "" else None)
            c.alignment = Alignment(vertical="center", wrap_text=True)
            if isinstance(v, (int, float)) and i in (10, 12, 15):
                c.number_format = "#,##0"
    gt = _agrupar(trib, "_s")
    for a, b in gt:
        if b > a:
            for col in (1, 2, 3):
                wt.merge_cells(start_row=t0 + a, start_column=col, end_row=t0 + b, end_column=col)
    fin_t = {t0 + b for a, b in gt}
    for fila_x in range(t0, t0 + len(trib)):
        for col in range(1, nt + 1):
            wt.cell(row=fila_x, column=col).border = Border(left=fino, right=fino, top=fino, bottom=medio if fila_x in fin_t else fino)
    _estilo_enc(wt, (4, 5), nt)
    _pie(wt, t0 + len(trib) + 2, usuario)
    wt.freeze_panes = "A6"

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def mostrar(periodo):
    st.subheader("Novedades de nómina")
    st.caption("Formato GETH-FR49: hoja del mes con las novedades y hoja de certificaciones tributarias.")
    try:
        filas, trib, fi, ff, ded = construir(periodo)
    except Exception as e:
        st.error("No se pudo generar el reporte: %s" % e)
        return
    if not filas and not trib and not ded:
        st.info("No hay novedades ni certificaciones tributarias para este periodo.")
        return
    try:
        usuario = str(st.session_state.usuario_autenticado["nombre"])
    except Exception:
        usuario = ""
    st.markdown("**Novedades del mes** (%d servidores)" % len({f["DOCUMENTO"] for f in filas if f["DOCUMENTO"]}))
    if filas:
        st.dataframe(pd.DataFrame(filas).drop(columns=["_s", "_e"]), use_container_width=True, hide_index=True)
    for sec in ded:
        st.markdown("**Deducciones - " + sec["seccion"] + "**")
        for b in sec["bloques"]:
            if b["titulo"]:
                st.caption(b["titulo"])
            st.dataframe(pd.DataFrame(b["filas"], columns=b["headers"]), use_container_width=True, hide_index=True)
    st.markdown("**Certificaciones tributarias**")
    if trib:
        st.dataframe(pd.DataFrame(trib).drop(columns=["_s"]), use_container_width=True, hide_index=True)
    else:
        st.caption("Sin certificaciones tributarias radicadas en este periodo.")
    st.download_button("📥 Descargar Excel", data=generar_excel(filas, trib, fi, ff, ded, usuario),
                       file_name="Novedades_%s_%d.xlsx" % (MESES[ff.month - 1].capitalize(), ff.year),
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="nn_excel")
