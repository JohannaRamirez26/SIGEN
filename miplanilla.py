# -*- coding: utf-8 -*-
"""Consolidacion ADRES vs. PILA (formato MIPLANILLA): una fila por cada linea del plano PILA."""
import io
import os

import pandas as pd


def _cols():
    from openpyxl.utils import column_index_from_string as ci
    return ci


# columnas que el usuario llena con lo que sale del operador (PILA) -> se dejan vacias
COLS_PILA = ["AJ", "AK", "AM", "AU", "AV", "BF", "BG", "BH", "BI", "BM", "BN", "BT", "BU", "BV", "BW"]
MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
         "NOVIEMBRE", "DICIEMBRE"]
FILA_INI, FILA_FIN = 11, 258
ROJO_MARCA = True
COLS_CERO = ["I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "AC", "AH", "BB", "BC"]


def _anticipos(cl, ced, anio_mes):
    """Aportes anticipados (descontados antes) que corresponden a este mes de planilla."""
    out = {"salud": 0.0, "pension": 0.0, "solidaridad": 0.0, "subsistencia": 0.0}
    con = cl.conectar()
    try:
        for conc, val in con.execute(
                "SELECT concepto, valor FROM anticipos_vacaciones WHERE cedula=? AND anio_mes_real=?",
                (str(ced), anio_mes)):
            c = str(conc or "").upper()
            v = float(val or 0)
            if c == "SALUD":
                out["salud"] += v
            elif c == "PENSION":
                out["pension"] += v
            elif "SUBSIS" in c:
                out["subsistencia"] += v
            elif "SOLID" in c or c.startswith("FSP"):
                out["solidaridad"] += v
    except Exception:
        pass
    finally:
        con.close()
    return out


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


def _estados(cl, ini):
    """ACTIVO o RETIRADO segun el ultimo movimiento de vinculacion con fecha hasta el fin del mes."""
    ESTADO_MARCA = True
    from calendar import monthrange
    fin = "%04d-%02d-%02d" % (ini.year, ini.month, monthrange(ini.year, ini.month)[1])
    out = {}
    con = cl.conectar()
    try:
        for ced, tipo, fecha in con.execute(
                "SELECT cedula, tipo_movimiento, fecha_posesion FROM vinculaciones "
                "WHERE tipo_movimiento IN ('Ingreso','Reingreso','Retiro') AND fecha_posesion <= ? "
                "ORDER BY fecha_posesion, id", (fin,)):
            out[str(ced)] = "RETIRADO" if tipo == "Retiro" else "ACTIVO"
    except Exception:
        pass
    finally:
        con.close()
    return out


def armar_filas(cl, res, ini):
    """Convierte las lineas del plano en filas (dict columna -> valor) del formato."""
    filas, avisos = [], []
    ym = "%04d-%02d" % (ini.year, ini.month)
    vistos_w = set()
    estados = _estados(cl, ini)
    por_ced = {}
    for r in res.get("lineas_mp", []):
        por_ced.setdefault(r["ced"], []).append(r)
    ORDEN_MARCA = True
    import unicodedata

    def _clave(nom):
        return "".join(ch for ch in unicodedata.normalize("NFKD", str(nom).upper()) if not unicodedata.combining(ch))

    for ced, lst in sorted(por_ced.items(), key=lambda kv: _clave(kv[1][0]["nombre_largo"])):
        lq = lst[0]["liq"]
        bsp = round(lq.get("BSP", 0))
        pts = round(lq.get("PTS", 0))
        vac = round(lq.get("VAC", 0) + lq.get("VACRET", 0))
        pv = round(lq.get("PV", 0))
        ps = round(lq.get("PS", 0))
        hay_trab = any(r["l"]["tipo"] == "TRAB" for r in lst)
        for k, r in enumerate(lst):
            l = r["l"]
            t = l["tipo"]
            v = {"C": ced, "B": estados.get(ced, "ACTIVO"), "D": r["nombre_largo"], "E": r["cod_eps"], "F": r["nom_eps"],
                 "G": r["cod_afp"], "H": r["nom_afp"]}
            extra = {}
            if t == "TRAB":
                # Se reportan los valores tal cual se liquidaron en la nómina; el formato aplica el tope de 25 SMMLV.
                ab_liq = int(round(lq.get("AB", 0)))
                z1393 = 0
                try:
                    import calendar as _cal
                    import datetime as _dt
                    _fin = _dt.date(ini.year, ini.month, _cal.monthrange(ini.year, ini.month)[1])
                    z1393 = int(round(cl.calcular_excedente_ley_1393(ced, ini, _fin) or 0))
                except Exception:
                    z1393 = 0
                v["I"] = ab_liq
                v["K"], v["L"] = bsp, pts
                if z1393 > 0:
                    v["Z"] = z1393
                tope_ibc = 0.0
                try:
                    _c = cl.conectar()
                    try:
                        _s = _c.execute("SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? "
                                        "ORDER BY id DESC LIMIT 1", (ini.year,)).fetchone()
                        _t = _c.execute("SELECT valor FROM parametros_nomina WHERE clave='TOPE_IBC_SS' AND vigencia_anio=? "
                                        "ORDER BY id DESC LIMIT 1", (ini.year,)).fetchone()
                        tope_ibc = float(_s[0]) * float(_t[0]) if _s and _t else 0.0
                    finally:
                        _c.close()
                except Exception:
                    tope_ibc = 0.0
                suma_ibc = ab_liq + bsp + pts + z1393
                esperado = min(suma_ibc, int(round(tope_ibc))) if tope_ibc else suma_ibc
                if abs(int(l["ibc_sp"]) - esperado) > 1:
                    avisos.append((ced + " " + r["nombre"],
                                   "El IBC del plano (%s) es distinto al esperado (%s) = AB %s + BSP %s + PT %s + Ley 1393 %s "
                                   "= %s, con tope %s."
                                   % (f"{int(l['ibc_sp']):,}", f"{esperado:,}", f"{ab_liq:,}", f"{bsp:,}", f"{pts:,}",
                                      f"{z1393:,}", f"{suma_ibc:,}", f"{int(round(tope_ibc)):,}")))
            elif t in ("IGE", "IRL"):
                comp = l.get("comp") or {}
                mapa = [("INC.ASUM.EPS", "M"), ("INC.ASUM.ENT", "N"), ("INC.ASUM.ARL", "O")]
                partes = [(col, comp.get(cod, 0)) for cod, col in mapa if comp.get(cod, 0) > 0]
                if not partes:
                    partes = [("O" if t == "IRL" else "M", 1)]
                for (col, _), val in zip(partes, _repartir(l["ibc_sp"], [p[1] for p in partes])):
                    v[col] = val
            elif t == "LMA":
                v["R"] = int(l["ibc_sp"])
            elif t == "LPL":
                v["S"] = int(l["ibc_sp"])
            elif t == "LR":
                v["T"] = int(l["ibc_sp"])
                v["V"] = int(l["ibc_ccf"])
            elif t == "VAC":
                v["J"] = int(l["ibc_sp"])
                dv = max(int(l["dias"]), 1)
                for base_m in (round(l["ibc_sp"] * 30.0 / dv), round(l["ibc_sp"] * 30.0 / dv) + 1,
                               round(l["ibc_sp"] * 30.0 / dv) - 1):
                    if round(base_m / 30.0 * dv) == int(l["ibc_sp"]):
                        extra["J"] = "=ROUND((%d/30*%d),0)" % (base_m, dv)
                        break
                if l.get("anticipado"):
                    extra["AY"], extra["AZ"] = 0, 0
                    a = _anticipos(cl, ced, ym)
                    extra["AB"] = 0
                    extra["AC"] = a["salud"]
                    extra["AP"] = a["pension"]
                    extra["BB"] = a["solidaridad"]
                    extra["BC"] = a["subsistencia"]
            elif t == "SLN":
                v["U"] = int(l["ibc_sp"])
                extra.update({"AB": 0, "AO": 0, "AY": 0, "AZ": 0,
                              "AG": "=ROUNDUP((AA{r}*8.5%),-2)", "AT": "=ROUNDUP((AN{r}*12%),-2)"})
            if "AY" not in extra:
                extra["AY"], extra["AZ"] = int(l.get("fsp_s", 0)), int(l.get("fsp_b", 0))
            # prima de vacaciones, sueldo de vacaciones pagado y prima de servicios van en la linea de dias trabajados
            primera_trab = (t == "TRAB") or (not hay_trab and k == 0)
            if primera_trab:
                v["W"], v["X"], v["Y"] = vac, pv, ps
            # control: IBC de parafiscales del formato contra el del plano
            bp = sum(v.get(c, 0) or 0 for c in ("I", "K", "L", "S", "V", "W", "X", "Y"))
            if abs(bp - int(l["ibc_ccf"])) > 1 and t in ("TRAB", "LR", "LPL"):
                avisos.append((ced + " " + r["nombre"], "El IBC de parafiscales del formato (%s) es distinto al del plano (%s)."
                               % (f"{bp:,}", f"{int(l['ibc_ccf']):,}")))
            filas.append((v, extra, t))
    cuenta = {}
    for v, extra, t in filas:
        cuenta[v["C"]] = cuenta.get(v["C"], 0) + 1
    filas = [(v, extra, t, cuenta[v["C"]] > 1 or t != "TRAB") for v, extra, t in filas]
    return filas, avisos


TIPOS = {"TRAB": "Días trabajados", "IGE": "Incapacidad", "IRL": "Incapacidad ARL", "LR": "Permiso remunerado", "LPL": "Licencia por luto", "LMA": "Licencia maternidad/paternidad",
         "VAC": "Vacaciones", "SLN": "Licencia no remunerada"}


def generar_excel(cl, res, ini, ruta_plantilla):
    import openpyxl
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import column_index_from_string as ci, get_column_letter as gl

    filas, avisos = armar_filas(cl, res, ini)
    if len(filas) > FILA_FIN - FILA_INI + 1:
        raise ValueError("Hay %d líneas y el formato solo tiene %d filas (11 a 258)." % (len(filas), FILA_FIN - FILA_INI + 1))
    wb = openpyxl.load_workbook(ruta_plantilla)
    ws = wb.worksheets[0]
    base = {}
    for c in range(ci("A"), ci("BZ") + 1):
        val = ws.cell(FILA_INI + 1, c).value
        if isinstance(val, str) and val.startswith("="):
            base[c] = val
    ws.title = ("%s %d" % (MESES[ini.month - 1], ini.year))[:31]
    ws["A3"] = "%s DE %d" % (MESES[ini.month - 1], ini.year)

    # limpiar filas de datos
    for r in range(FILA_INI, FILA_FIN + 1):
        for c in range(ci("A"), ci("BZ") + 1):
            ws.cell(r, c).value = None

    pila_idx = {ci(x) for x in COLS_PILA}
    from copy import copy
    from openpyxl.styles.colors import Color
    for n, (v, extra, t, rojo) in enumerate(filas):
        r = FILA_INI + n
        for c, f in base.items():
            if c in pila_idx:
                continue
            ws.cell(r, c).value = Translator(f, origin=gl(c) + str(FILA_INI + 1)).translate_formula(gl(c) + str(r))
        ws.cell(r, 1).value = 1 if n == 0 else Translator(base[1], origin="A%d" % (FILA_INI + 1)).translate_formula("A%d" % r)
        for col, val in v.items():
            ws[col + str(r)] = val
        for col, val in extra.items():
            ws[col + str(r)] = val.replace("{r}", str(r)) if isinstance(val, str) else val
        for col in COLS_CERO:
            if ws[col + str(r)].value is None:
                ws[col + str(r)] = 0
        CENTRADO_MARCA = True
        for c in range(1, ci("BZ") + 1):
            cel = ws.cell(r, c)
            f = copy(cel.font)
            f.color = Color(rgb="FFFF0000") if (rojo and c == 4) else Color(rgb="FF000000")
            cel.font = f
            a = copy(cel.alignment)
            a.horizontal = "center"
            cel.alignment = a
    # mostrar solo las filas usadas
    for r in range(FILA_INI + len(filas), FILA_FIN + 1):
        ws.row_dimensions[r].hidden = True
    for r in range(FILA_INI, FILA_INI + len(filas)):
        ws.row_dimensions[r].hidden = False
    return wb, avisos, filas


def mostrar_miplanilla(cl, periodo):
    import streamlit as st
    import pila

    st.subheader("Consolidación ADRES vs. PILA (formato MIPLANILLA)")
    carpeta = os.path.dirname(os.path.abspath(__file__))
    ruta = os.path.join(carpeta, "plantilla_miplanilla.xlsx")
    if not os.path.exists(ruta):
        st.error("No encuentro el archivo plantilla_miplanilla.xlsx en la carpeta de SIGEN.")
        return
    con = cl.conectar()
    try:
        params = pila.cargar_parametros(con)
    finally:
        con.close()
    res = pila.construir_plano(cl, periodo, params)
    if res["errores"]:
        st.error("No se generó el reporte: hay %d dato(s) por corregir (los mismos del plano PILA)." % len(res["errores"]))
        st.dataframe(pd.DataFrame(res["errores"], columns=["Servidor", "Problema"]), use_container_width=True,
                     hide_index=True)
        return
    con = cl.conectar()
    try:
        pid = pila._periodo_id(periodo)
        fi = con.execute("SELECT fecha_inicial FROM mes_liquidar WHERE id=?", (pid,)).fetchone()[0]
    finally:
        con.close()
    ini = pila._d(fi)
    try:
        wb, avisos, filas = generar_excel(cl, res, ini, ruta)
    except Exception as e:
        st.error("No se pudo generar el reporte: %s" % e)
        return
    bio = io.BytesIO()
    wb.save(bio)
    st.success("Reporte listo: %d filas (una por línea del plano)." % len(filas))
    if avisos:
        with st.expander("Avisos (%d) - no impiden generar el reporte" % len(avisos)):
            st.dataframe(pd.DataFrame(avisos, columns=["Servidor", "Aviso"]), use_container_width=True, hide_index=True)
    st.download_button("Descargar Excel MIPLANILLA", bio.getvalue(),
                       file_name="CONSOLIDACION_MIPLANILLA_%s_%d.xlsx" % (MESES[ini.month - 1], ini.year),
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.caption("Las fórmulas se recalculan al abrir el archivo en Excel. Las columnas PILA se llenan con lo que sale del operador.")
    prev = [dict(Cédula=v["C"], Nombre=v["D"], Línea=TIPOS[t], **{k: x for k, x in v.items() if len(k) == 1 and k in "IJKLMNORSTUVWXY"})
            for v, _, t, _r in filas]
    st.dataframe(pd.DataFrame(prev), use_container_width=True, hide_index=True)
