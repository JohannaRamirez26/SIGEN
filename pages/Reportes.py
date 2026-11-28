import io
import json
import os
import re
import unicodedata
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.drawing.image import Image as XLImage
from openpyxl.utils import get_column_letter

import core_liquidacion as _cl

MESES_ABREV = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

DEV_FIJOS = {
    "AB": (1, "SALARIO"),
    "BD": (2, "BONIFICACIÓN DE DIRECCIÓN"),
    "BR": (3, "BONIFICACIÓN DE RECREACIÓN"),
    "BSP": (4, "BONIFICACIÓN SERV PREST."),
    "INC.ASUM.ENT": (5, "INC. ENFERMEDAD COMUN ASUMIDA"),
    "INC.ASUM.EPS": (6, "INC. POR ENFERMEDAD COMUN"),
    "INC.ASUM.ARL": (7, "INC. ENFERMEDAD PROFESIONAL"),
    "LPL": (8, "LICENCIA POR LUTO"),
    "LM": (9, "LICENCIA POR MATERNIDAD"),
    "LP": (10, "LICENCIA POR PATERNIDAD"),
    "PR_NOMINA": (11, "PERMISO REMUNERADO"),
    "RPC": (12, "RECONOCIMIENTO POR COORDINACIÓN"),
    "PV": (13, "PRIMA DE VACACIONES"),
    "PTN": (14, "PRIMA TECNICA (N.C.S.)"),
    "PTS": (15, "PRIMA TECNICA (BASE SAL.)"),
    "VAC": (20, "SUELDO DE VACACIONES"),
    "VACRET": (21, "SUELDO DE VACACIONES POR RETIRO"),
    "PS": (22, "PRIMA DE SERVICIOS"),
    "PN": (23, "PRIMA DE NAVIDAD"),
    "CESAN": (24, "CESANTÍAS"),
    "AJUSCESAN": (25, "AJUSTE DE CESANTÍAS"),
    "AJCESAN": (25, "AJUSTE DE CESANTÍAS"),
}

SKIP_CODIGOS = {"SALUD_PAT", "PENSION_PAT", "ARL", "CCF", "ICBF", "SENA", "PR_SEGSOCIAL", "CESAN", "AJUSCESAN"}
SOBRAN = {"BANCO", "S", "A", "SA", "DE", "LA", "COLOMBIA"}
RE_ANT_SS = re.compile(r"^ANTICIPO_(SALUD|PENSION|FSP)_VAC_(\d{4})-(\d{2})$")
RE_ANT_OTRO = re.compile(r"^ANTICIPO_(.+)_(\d{4})-(\d{2})$")

FIJOS_KEYS = ["ITEM", "NIT EPS", "NOMBRE EPS", "NIT FONDO", "NOMBRE FONDO DE PENSION", "CEDULA", "NOMBRE", "CARGO",
              "CODIGO", "GRADO", "DEPENDENCIA", "CORREO ELECTRONICO", "NUMERO DE CUENTA", "CODIGO BANCO",
              "NOMBRE BANCO", "ASIGNACION BASICA", "DIAS TRABAJADOS"]
FIJOS_EXCEL = ["ITEM", "NIT", "NOMBRE EPS", "NIT", "NOMBRE FONDO DE PENSION", "CEDULA", "NOMBRE", "CARGO",
               "CODIGO", "GRADO", "DEPENDENCIA", "CORREO ELECTRONICO", "NUMERO DE CUENTA", "CODIGO BANCO",
               "NOMBRE BANCO", "ASIGNACION BASICA", "DIAS TRABAJADOS"]
ANCHOS_FIJOS = [6, 12, 28, 12, 26, 14, 34, 28, 9, 7, 34, 32, 18, 10, 20, 16, 10]
N_FIJOS = len(FIJOS_KEYS)


def tokens(texto):
    t = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode().upper()
    t = re.sub(r"[^A-Z0-9]+", " ", t)
    return {x for x in t.split() if x not in SOBRAN}


def codigo_banco(nombre_banco, bancos):
    tb = tokens(nombre_banco)
    if not tb:
        return ""
    cand = [c for n, c in bancos if tb <= tokens(n) or tokens(n) <= tb]
    return cand[0] if len(cand) == 1 else ""


def cargar_catalogos(con):
    nov = {}
    for r in con.execute("SELECT codigo_novedad, concepto, entidad, banco_libranza, linea_libranza FROM novedades_periodicas"):
        nov[str(r[0])] = r[1:]
    rex = {}
    for r in con.execute("SELECT cedula, tipo_renta_exenta, entidad, numero_cuenta FROM tributaria_rentas_exentas"):
        ced, tipo, ent, cta = str(r[0]), str(r[1] or ""), str(r[2] or ""), str(r[3] or "")
        rex[(ced, tipo, cta)] = ent
        rex[(ced, tipo, ent)] = ent
    ent_nit = {}
    for r in con.execute("SELECT tipo, nit, nombre FROM catalogos_prestadores"):
        ent_nit[(str(r[0]).upper(), str(r[2] or "").strip().lower())] = str(r[1] or "")
    bancos = [(r[0], r[1]) for r in con.execute("SELECT nombre, codigo FROM bancos_catalogo")]
    return nov, rex, ent_nit, bancos


def titulo_nov(r):
    t = str(r[0] or "").upper()
    ent = str(r[1] or "").strip().upper()
    if ent and ent not in t:
        t += " " + ent
    return t


def clasif_ded(cedula, cod, nov, rex):
    if cod == "FSP":
        return (10, "FONDO DE SOLIDARIDAD")
    if cod == "PENSION_EMP":
        return (20, "PENSION EMPLEADO")
    if cod == "RETENCION":
        return (30, "RETENCIÓN EN LA FUENTE")
    if cod == "RETENCION_PN":
        return (31, "RETENCIÓN EN LA FUENTE PRIMA DE NAVIDAD")
    if cod == "SALUD_EMP":
        return (40, "SALUD EMPLEADO")
    if cod.startswith("EMBARGO_"):
        return (50, "EMBARGO JUDICIAL")
    if cod.startswith("RENTAEXENTA_"):
        partes = cod.split("_", 2)
        tipo = partes[1] if len(partes) > 1 else ""
        ref = partes[2] if len(partes) > 2 else ""
        ent = rex.get((cedula, tipo, ref), "").strip().upper() or ref.upper()
        if tipo == "AVFP":
            return (70, "APORTE VOLUNTARIO PENSIÓN " + ent)
        return (60, tipo + " " + ent)
    if cod.startswith("LIBRANZA_"):
        r = nov.get(cod[len("LIBRANZA_"):])
        banco = ""
        if r:
            banco = str(r[2] or r[3] or "").strip().upper()
        return (80, "LIBRANZA " + (banco or cod[len("LIBRANZA_"):]))
    for pref in ("COOP_", "SINDICAL_", "OTRANOV_"):
        if cod.startswith(pref):
            r = nov.get(cod[len(pref):])
            return (90, titulo_nov(r) if r else cod)
    return None


def clasificar(cedula, cod, nov, rex):
    if cod.startswith("LNR_"):
        return ("DEV", 16, "LICENCIA NO REMUNERADA", "")
    if cod in SKIP_CODIGOS:
        return ("SKIP", 0, "", "")
    m = RE_ANT_SS.match(cod)
    if m:
        base = {"SALUD": (40, "SALUD EMPLEADO"), "PENSION": (20, "PENSION EMPLEADO"), "FSP": (10, "FONDO DE SOLIDARIDAD")}[m.group(1)]
        return ("DED", base[0] + 1, base[1], m.group(2) + "-" + m.group(3))
    m = RE_ANT_OTRO.match(cod)
    if m:
        r = clasif_ded(cedula, m.group(1), nov, rex)
        if r:
            return ("DED", r[0], r[1], "")
        return ("SIN", 0, cod, "")
    base_dev = cod if cod in DEV_FIJOS else cod.split("_")[0]
    if base_dev in DEV_FIJOS:
        return ("DEV", DEV_FIJOS[base_dev][0], DEV_FIJOS[base_dev][1], "")
    r = clasif_ded(cedula, cod, nov, rex)
    if r:
        return ("DED", r[0], r[1], "")
    return ("SIN", 0, cod, "")


def construir_reporte(periodo, con_dias=True):
    pid = int(periodo["id"])
    fi = pd.to_datetime(periodo["fecha_inicial"]).date()
    ff = pd.to_datetime(periodo["fecha_final"]).date()
    tipo_proc = str(periodo.get("tipo_proceso") or "").strip()

    con = _cl.conectar()
    liq = pd.read_sql_query("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", con, params=(pid,))
    srv = pd.read_sql_query(
        "SELECT cedula, nombres, apellidos, cargo, codigo_cargo, grado, dependencia, correo_institucional, numero_cuenta, banco, asignacion_basica, eps, fondo_pension FROM servidores", con)
    nov, rex, ent_nit, bancos = cargar_catalogos(con)
    try:
        for _k, _f in con.execute("SELECT codigo_novedad, fuero_sindical FROM novedades_periodicas "
                                  "WHERE fuero_sindical IS NOT NULL AND TRIM(fuero_sindical) <> '' AND fuero_sindical <> 'Otro'").fetchall():
            _r = nov.get(_k)
            if _r is not None and not str(_r[1] or "").strip():
                _r = list(_r)
                _r[1] = _f
                nov[_k] = tuple(_r)
    except Exception:
        pass
    con.close()

    liq["cedula"] = liq["cedula"].astype(str)
    srv["cedula"] = srv["cedula"].astype(str)
    srv_por_ced = {r["cedula"]: r for _, r in srv.iterrows()}

    valores = {}
    codigos = {}
    ncuotas = {}
    claves_dev, claves_ded, sin = set(), set(), set()
    for ced, cod, val in zip(liq["cedula"].tolist(), liq["codigo_concepto"].tolist(), liq["valor"].tolist()):
        val = float(val or 0)
        tipo, orden, texto, mes = clasificar(ced, str(cod), nov, rex)
        if val == 0 and not str(cod).startswith("LNR"):
            continue
        if tipo == "SKIP":
            continue
        if tipo == "SIN":
            if val != 0:
                sin.add(texto)
            continue
        clave = (tipo, orden, texto, mes)
        codigos.setdefault(ced, {}).setdefault(clave, str(cod))
        ncuotas.setdefault(ced, {})
        ncuotas[ced][clave] = ncuotas[ced].get(clave, 0) + 1
        valores.setdefault(ced, {})
        valores[ced][clave] = valores[ced].get(clave, 0.0) + val
        (claves_dev if tipo == "DEV" else claves_ded).add(clave)

    dev_cols = [{"header": c[2], "sub": "", "clave": c} for c in sorted(claves_dev, key=lambda c: (c[1], c[2]))]
    ded_cols = []
    contador = {}
    for c in sorted(claves_ded, key=lambda c: (c[1], c[2], c[3])):
        if c[3]:
            k = (c[1], c[2])
            contador[k] = contador.get(k, 0) + 1
            sub = "(" + MESES_ABREV[int(c[3][5:7]) - 1] + ")-"
            ded_cols.append({"header": c[2] + " ANTICIPADO " + str(contador[k]), "sub": sub, "clave": c})
        else:
            ded_cols.append({"header": c[2], "sub": "", "clave": c})

    def clave_orden(ced):
        s = srv_por_ced.get(ced)
        if s is None:
            return ("ZZZ", "", ced)
        return ((str(s["apellidos"] or "").strip() + " " + str(s["nombres"] or "").strip()).upper(), "", ced)

    filas = []
    for i, ced in enumerate(sorted(valores.keys(), key=clave_orden), start=1):
        s = srv_por_ced.get(ced)
        if s is not None:
            eps = str(s["eps"] or "").strip()
            fondo = str(s["fondo_pension"] or "").strip()
            dias = ""
            if con_dias:
                try:
                    if tipo_proc == "Nómina Prima de Navidad":
                        r_dias = _cl.calcular_prima_navidad(ced, fi, ff)
                        dias = r_dias.get("dias_causados", 0) if r_dias.get("aplica") else 0
                    elif tipo_proc == "Nómina Prima de Servicios":
                        r_dias = _cl.calcular_prima_servicios(ced, fi, ff)
                        dias = r_dias.get("dias_causados", 0) if r_dias.get("aplica") else 0
                    elif tipo_proc == "Nómina de Prestaciones Sociales":
                        import liquidacion_final as _lfd
                        _rp = _lfd.calcular_prestaciones(ced)
                        dias = _lfd.dias360(_rp["ingreso"], _rp["retiro"]) if not _rp.get("error") else 0
                    else:
                        r_ab = _cl.calcular_asignacion_basica(ced, fi, ff)
                        dias = r_ab.get("dias_trabajados", 0) if r_ab.get("aplica") else 0
                except Exception:
                    dias = ""
            fijos = [
                i, ent_nit.get(("EPS", eps.lower()), ""), eps,
                ent_nit.get(("AFP", fondo.lower()), ""), fondo,
                ced, (str(s["apellidos"] or "") + " " + str(s["nombres"] or "")).strip().upper(),
                str(s["cargo"] or ""), str(s["codigo_cargo"] or ""), str(s["grado"] or ""),
                str(s["dependencia"] or ""), str(s["correo_institucional"] or ""),
                str(s["numero_cuenta"] or ""), codigo_banco(s["banco"], bancos), str(s["banco"] or ""),
                float(s["asignacion_basica"] or 0), dias,
            ]
        else:
            fijos = [i, "", "", "", "", ced, "(servidor no encontrado)", "", "", "", "", "", "", "", "", 0.0, ""]
        fijos = [(0.0 if j == 15 else "") if ((isinstance(x, float) and x != x) or str(x).strip().lower() in ("nan", "none", "nat")) else x for j, x in enumerate(fijos)]
        filas.append({"fijos": fijos, "vals": valores[ced], "cods": codigos.get(ced, {}), "cnt": ncuotas.get(ced, {})})

    nombre = str(periodo.get("nombre_proceso") or "").upper()
    anio = str(ff.year)
    titulo = nombre if anio in nombre else (nombre + " DE " + anio)
    return {"titulo": titulo, "dev_cols": dev_cols, "ded_cols": ded_cols, "filas": filas, "sin": sorted(sin)}


def a_dataframe(rep):
    filas = []
    for f in rep["filas"]:
        fila = dict(zip(FIJOS_KEYS, f["fijos"]))
        td = 0.0
        for c in [x for x in rep["dev_cols"] if "LICENCIA NO REMUNERADA" not in str(x["header"]).upper()]:
            v = f["vals"].get(c["clave"], 0.0)
            fila[c["header"]] = v
            td += v
        fila["TOTAL DEVENGOS"] = td
        tdd = 0.0
        for c in rep["ded_cols"]:
            v = f["vals"].get(c["clave"], 0.0)
            nombre_col = c["header"] + (" " + c["sub"] if c["sub"] else "")
            fila[nombre_col] = v
            tdd += v
        fila["TOTAL DEDUCCIONES"] = tdd
        fila["NETO A GIRAR"] = td - tdd
        filas.append(fila)
    return pd.DataFrame(filas)


def _hoja_a_pdf(ws, c_pdf, offset, total_paginas, vertical=False):
    """Convierte el Excel de un reporte en PDF (oficio horizontal): mismo contenido, colores, combinados y negrillas."""
    from datetime import datetime as _dt
    from reportlab.lib.pagesizes import legal, landscape
    from reportlab.pdfgen import canvas as _cv
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.lib.utils import ImageReader
    from reportlab.lib import colors as _col
    from openpyxl import load_workbook
    from openpyxl.utils import column_index_from_string as _CI

    max_r, max_c = ws.max_row, ws.max_column
    FS, MIN_FS, ESC = 6.5, 2.5, 4.0
    PW, PH = legal if vertical else landscape(legal)
    M = 22.0
    TOP, BOT = PH - M, M + 10

    # ---------- valores y formulas ----------
    cache = {}

    def num(r, c):
        v = val(r, c)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0

    def _ref(ref):
        m = re.match(r"([A-Z]+)(\d+)$", ref.strip())
        return int(m.group(2)), _CI(m.group(1))

    def _sum(args):
        t = 0.0
        for a in args.split(","):
            a = a.strip()
            if ":" in a:
                a1, a2 = a.split(":")
                (r1, c1), (r2, c2) = _ref(a1), _ref(a2)
                for rr in range(min(r1, r2), max(r1, r2) + 1):
                    for cc in range(min(c1, c2), max(c1, c2) + 1):
                        t += num(rr, cc)
            elif a:
                t += num(*_ref(a))
        return t

    def _eval(expr):
        e = re.sub(r"SUM\(([^)]*)\)", lambda m: repr(_sum(m.group(1))), expr)
        e = re.sub(r"\b([A-Z]{1,3}\d+)\b", lambda m: repr(num(*_ref(m.group(1)))), e)
        if not re.match(r"^[0-9eE+\-*/(). ]+$", e):
            return ""
        return eval(e, {"__builtins__": {}}, {})

    def val(r, c):
        k = (r, c)
        if k in cache:
            return cache[k]
        v = ws.cell(row=r, column=c).value
        if isinstance(v, str) and v.startswith("="):
            cache[k] = 0.0
            try:
                v = _eval(v[1:])
            except Exception:
                v = ""
        cache[k] = v
        return v

    def texto(v, nf):
        if v is None or v == "":
            return ""
        if isinstance(v, _dt):
            return v.strftime("%d/%m/%Y")
        if isinstance(v, bool):
            return str(v)
        if isinstance(v, (int, float)):
            nf = nf or "General"
            if nf == "@":
                return str(v)
            if "%" in nf:
                dec = len(re.sub(r"[^0#]", "", nf.split(".")[1])) if "." in nf else 0
                return ("{:,.%df}%%" % dec).format(v * 100)
            if ("0" in nf or "#" in nf) and nf != "General":
                dec = len(re.sub(r"[^0#]", "", nf.split(".")[1])) if "." in nf else 0
                return (("{:,.%df}" if "," in nf else "{:.%df}") % dec).format(v)
            if float(v) == int(v):
                return str(int(v))
            return ("{:.4f}".format(v)).rstrip("0").rstrip(".")
        return str(v)

    # ---------- geometria ----------
    ancho = {}
    for c in range(1, max_c + 1):
        w = ws.column_dimensions[get_column_letter(c)].width
        ancho[c] = (w if w else 8.43) * ESC
    _hs = 1.0
    _tot_w = sum(ancho.values())
    _disp_w = PW - 2 * M
    if _tot_w > _disp_w:
        _s = _disp_w / _tot_w
        for c in ancho:
            ancho[c] = ancho[c] * _s
        FS = max(3.0, 6.5 * _s)
        _hs = max(_s, 0.6)
    merges = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]
    cubierta = {}
    for (r1, c1, r2, c2) in merges:
        for rr in range(r1, r2 + 1):
            for cc in range(c1, c2 + 1):
                cubierta[(rr, cc)] = (r1, c1)

    def estilo(cel):
        bold = bool(cel.font and cel.font.b)
        return ("Helvetica-Bold" if bold else "Helvetica")

    def envuelve(cel, v):
        if not isinstance(v, str) or v == "":
            return False
        if cel.alignment is not None and cel.alignment.wrap_text:
            return True
        b = cel.border
        return bool(b is not None and any(getattr(x, "style", None) for x in (b.left, b.right, b.top, b.bottom)))

    def fs_para(txt, fuente, ancho_px):
        pals = [p for par in str(txt).split("\n") for p in par.split(" ") if p]
        mw = max([stringWidth(p, fuente, 1.0) for p in pals] or [0.0])
        if mw <= 0:
            return FS
        return max(MIN_FS, min(FS, ancho_px / mw))

    def partir(txt, fuente, ancho_px, fsz=None):
        fsz = fsz or FS
        lineas = []
        for parrafo in str(txt).split("\n"):
            actual = ""
            for pal in parrafo.split(" "):
                prueba = (actual + " " + pal).strip()
                if stringWidth(prueba, fuente, fsz) <= ancho_px or not actual:
                    actual = prueba
                else:
                    lineas.append(actual)
                    actual = pal
            lineas.append(actual)
        return lineas

    def ancho_celda(r, c):
        if (r, c) in cubierta and cubierta[(r, c)] == (r, c):
            for (r1, c1, r2, c2) in merges:
                if (r1, c1) == (r, c):
                    return sum(ancho[k] for k in range(c1, c2 + 1))
        return ancho[c]

    alto = {}
    ultima = 0
    for r in range(1, max_r + 1):
        if any(ws.cell(row=r, column=c).value not in (None, "") for c in range(1, max_c + 1)):
            ultima = r
    if ultima == 0:
        return 0
    for r in range(1, ultima + 1):
        d = ws.row_dimensions[r].height
        h = d * 0.8 * _hs if d else 12.5 * _hs
        vacia = not any(ws.cell(row=r, column=c).value not in (None, "") for c in range(1, max_c + 1))
        if vacia:
            h = 6.0
        for c in range(1, max_c + 1):
            cel = ws.cell(row=r, column=c)
            if cel.value not in (None, "") and ((cel.alignment is not None and cel.alignment.wrap_text) or envuelve(cel, val(r, c))):
                if (r, c) in cubierta:
                    continue
                _tx = texto(val(r, c), cel.number_format)
                _fw = fs_para(_tx, estilo(cel), ancho_celda(r, c) - 4)
                n = len(partir(_tx, estilo(cel), ancho_celda(r, c) - 4, _fw))
                h = max(h, n * (_fw + 1.5) + 4)
        alto[r] = h
    for (r1, c1, r2, c2) in merges:
        if r1 > ultima:
            continue
        _cm = ws.cell(row=r1, column=c1)
        if _cm.value in (None, "") or not (_cm.alignment is not None and _cm.alignment.wrap_text):
            continue
        _rr2 = min(r2, ultima)
        _tx = texto(val(r1, c1), _cm.number_format)
        _fw = fs_para(_tx, estilo(_cm), ancho_celda(r1, c1) - 4)
        _nec = len(partir(_tx, estilo(_cm), ancho_celda(r1, c1) - 4, _fw)) * (_fw + 1.5) + 4
        _act = sum(alto[k] for k in range(r1, _rr2 + 1))
        if _nec > _act:
            alto[_rr2] += _nec - _act

    # ---------- encabezado repetido, columnas clave, pie ----------
    def rellena(cel):
        return cel.fill is not None and cel.fill.fill_type == "solid"

    filas_enc = []
    for r in range(1, ultima + 1):
        if any(rellena(ws.cell(row=r, column=c)) for c in range(1, max_c + 1)):
            filas_enc.append(r)
        elif filas_enc:
            break
    if len(filas_enc) > 6:
        filas_enc = []
    pie = [r for r in range(1, ultima + 1) if str(ws.cell(row=r, column=1).value or "").startswith(("Fecha de generación", "Generado por"))]

    disp = PW - 2 * M
    claves = []
    if filas_enc:
        total_k = 0.0
        for c in range(1, min(max_c, 10) + 1):
            hdr = " ".join(str(val(r, c) or "") for r in filas_enc).upper()
            if any(p in hdr for p in ("NOMBRE", "CEDULA", "CÉDULA", "IDENTIFICACION", "IDENTIFICACIÓN", "ITEM", "SERVIDOR")):
                if total_k + ancho[c] <= disp * 0.30:
                    claves.append(c)
                    total_k += ancho[c]
    resto = [c for c in range(1, max_c + 1) if c not in claves]
    grupos, actual, usado = [], [], sum(ancho[c] for c in claves)
    for c in resto:
        if actual and usado + ancho[c] > disp:
            grupos.append(actual)
            actual, usado = [], sum(ancho[k] for k in claves)
        actual.append(c)
        usado += ancho[c]
    if actual:
        grupos.append(actual)
    if not grupos:
        grupos = [[]]
    claves = []
    grupos = [list(range(1, max_c + 1))]

    imagenes = []
    for im in getattr(ws, "_images", []):
        try:
            d = im._data()
            a = im.anchor._from
            imagenes.append((d, a.col, a.row, im.width, im.height))
        except Exception:
            pass

    # ---------- dibujo ----------
    def dibujar(c_pdf, total_paginas):
        pag = [offset]

        def nueva():
            if pag[0]:
                c_pdf.showPage()
            pag[0] += 1
            c_pdf.setFont("Helvetica", 6)
            c_pdf.setFillColor(_col.black)
            c_pdf.drawRightString(PW - M, M - 4, "Página %d de %d" % (pag[0], total_paginas))

        def celda(r, c, x0, x1, y_top, h, cel):
            fill = rellena(cel)
            if fill:
                rgb = str(cel.fill.fgColor.rgb or "")[-6:]
                try:
                    c_pdf.setFillColor(_col.HexColor("#" + rgb))
                except Exception:
                    c_pdf.setFillColor(_col.white)
                c_pdf.rect(x0, y_top - h, x1 - x0, h, stroke=0, fill=1)
            b = cel.border
            lados = []
            if b is not None:
                lados = [(b.left, (x0, y_top, x0, y_top - h)), (b.right, (x1, y_top, x1, y_top - h)),
                         (b.top, (x0, y_top, x1, y_top)), (b.bottom, (x0, y_top - h, x1, y_top - h))]
            tiene_borde = False
            c_pdf.setStrokeColor(_col.black)
            c_pdf.setLineWidth(0.4)
            for lado, (a, bb, cc, dd) in lados:
                if lado is not None and lado.style:
                    tiene_borde = True
                    c_pdf.line(a, bb, cc, dd)
            v = val(r, c)
            t = texto(v, cel.number_format)
            if t == "":
                return
            fuente = estilo(cel)
            col_t = _col.black
            try:
                if cel.font and cel.font.color is not None and cel.font.color.rgb and isinstance(cel.font.color.rgb, str):
                    col_t = _col.HexColor("#" + cel.font.color.rgb[-6:])
            except Exception:
                pass
            c_pdf.setFillColor(col_t)
            al = cel.alignment
            horiz = al.horizontal if al is not None else None
            if horiz is None:
                horiz = "right" if isinstance(v, (int, float)) and not isinstance(v, bool) else "left"
            wrap = bool(al is not None and al.wrap_text) or (isinstance(v, str) and tiene_borde)
            libre = not (tiene_borde or fill)
            ancho_t = (x1 - x0) - 4
            if wrap:
                fsw = fs_para(t, fuente, ancho_t)
                lineas = partir(t, fuente, ancho_t, fsw)
                alto_t = len(lineas) * (fsw + 1.5)
                y = y_top - (h - alto_t) / 2 - fsw
                c_pdf.setFont(fuente, fsw)
                for ln in lineas:
                    if horiz == "center":
                        c_pdf.drawCentredString((x0 + x1) / 2, y, ln)
                    elif horiz == "right":
                        c_pdf.drawRightString(x1 - 2, y, ln)
                    else:
                        c_pdf.drawString(x0 + 2, y, ln)
                    y -= fsw + 1.5
                return
            fs = FS
            if not libre:
                while fs > MIN_FS and stringWidth(t, fuente, fs) > ancho_t:
                    fs -= 0.25
                while len(t) > 1 and stringWidth(t, fuente, fs) > ancho_t:
                    t = t[:-1]
            c_pdf.setFont(fuente, fs)
            y = y_top - h / 2 - fs * 0.35
            if horiz == "center":
                c_pdf.drawCentredString((x0 + x1) / 2, y, t)
            elif horiz == "right":
                c_pdf.drawRightString(x1 - 2, y, t)
            else:
                c_pdf.drawString(x0 + 2, y, t)

        def fila(r, vis, xs, y_top):
            h = alto[r]
            for (r1, c1, r2, c2) in merges:
                if r1 != r:
                    continue
                v2 = [c for c in vis if c1 <= c <= c2]
                if not v2:
                    continue
                hh = sum(alto[k] for k in range(r1, min(r2, ultima) + 1))
                celda(r1, c1, xs[v2[0]], xs[v2[-1]] + ancho[v2[-1]], y_top, hh, ws.cell(row=r1, column=c1))
            for c in vis:
                if (r, c) in cubierta:
                    continue
                celda(r, c, xs[c], xs[c] + ancho[c], y_top, h, ws.cell(row=r, column=c))
            return h

        for gi, grupo in enumerate(grupos):
            vis = sorted(set(claves + grupo))
            xs, x = {}, M
            for c in vis:
                xs[c] = x
                x += ancho[c]
            nueva()
            y = TOP
            ultimo_grupo = gi == len(grupos) - 1
            for r in range(1, ultima + 1):
                if r in pie and not ultimo_grupo:
                    continue
                if y - alto[r] < BOT and r > 1:
                    nueva()
                    y = TOP
                    if filas_enc and r > filas_enc[-1]:
                        for re_ in filas_enc:
                            y -= fila(re_, vis, xs, y)
                y -= fila(r, vis, xs, y)
                if r == 1:
                    for (dat, ci, ri, iw, ih) in imagenes:
                        if ci == 0 and ri == 0:
                            try:
                                _w0, _h0 = max(iw * 0.6, 1.0), max(ih * 0.6, 1.0)
                                _k_logo = min(1.0, 95.0 / _w0, 36.0 / _h0)
                                c_pdf.drawImage(ImageReader(io.BytesIO(dat)), M, TOP - _h0 * _k_logo, width=_w0 * _k_logo, height=_h0 * _k_logo, mask="auto")
                            except Exception:
                                pass
        return pag[0]

    return dibujar(c_pdf, total_paginas)


def excel_a_pdf(xlsx_bytes, vertical=False):
    """Convierte el Excel (todas sus hojas) en un solo PDF oficio."""
    from reportlab.lib.pagesizes import legal, landscape
    from reportlab.pdfgen import canvas as _cv2
    from openpyxl import load_workbook as _lw
    wb = _lw(io.BytesIO(xlsx_bytes))
    tam = legal if vertical else landscape(legal)
    c0 = _cv2.Canvas(io.BytesIO(), pagesize=tam)
    total = 0
    for _ws in wb.worksheets:
        total = _hoja_a_pdf(_ws, c0, total, 0, vertical) or total
    salida = io.BytesIO()
    c1 = _cv2.Canvas(salida, pagesize=tam)
    pg = 0
    for _ws in wb.worksheets:
        pg = _hoja_a_pdf(_ws, c1, pg, total, vertical) or pg
    c1.save()
    return salida.getvalue()

def _pdf_o_vacio(xlsx_bytes, vertical=False):
    try:
        return excel_a_pdf(xlsx_bytes, vertical)
    except Exception:
        return b""


def generar_excel(rep, nombre_hoja, entidad=None, usuario=""):
    wb = Workbook()
    ws = wb.active
    ws.title = nombre_hoja

    entidad = entidad or {}
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 36
    logo = entidad.get("logo")
    datos_logo = None
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos_logo = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos_logo = fl.read()
    if datos_logo:
        try:
            img = XLImage(io.BytesIO(datos_logo))
            escala = 90.0 / img.height
            img.height = 90
            img.width = int(img.width * escala)
            ws.add_image(img, "A1")
        except Exception:
            pass
    celda_ent = ws.cell(row=1, column=7, value=str(entidad.get("nombre") or ""))
    celda_ent.font = Font(bold=True, size=14)
    celda_ent.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=7, end_row=2, end_column=17)
    borde = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    relleno = PatternFill("solid", fgColor="D9E1F2")
    relleno_total = PatternFill("solid", fgColor="D9E1F2")
    negrita = Font(bold=True)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)

    dev_cols, ded_cols, filas = [x for x in rep["dev_cols"] if "LICENCIA NO REMUNERADA" not in str(x["header"]).upper()], rep["ded_cols"], rep["filas"]
    dev_ini = N_FIJOS + 1
    dev_fin = N_FIJOS + len(dev_cols)
    col_tdev = dev_fin + 1
    ded_ini = col_tdev + 1
    ded_fin = col_tdev + len(ded_cols)
    col_tded = ded_fin + 1
    col_neto = col_tded + 1
    L = get_column_letter

    ws.cell(row=3, column=dev_ini, value=rep["titulo"])
    ws.merge_cells(start_row=3, start_column=dev_ini, end_row=3, end_column=col_neto)
    ws.cell(row=3, column=dev_ini).font = Font(bold=True, size=14)
    ws.cell(row=3, column=dev_ini).alignment = centro
    for j_t in range(dev_ini, col_neto + 1):
        ws.cell(row=3, column=j_t).border = borde

    grupos = [(1, 1, "ITEM"), (2, 3, "EPS"), (4, 5, "FONDO DE PENSION Y SOLIDARIDAD"), (6, 17, "DATOS "),
              (dev_ini, col_tdev, "DEVENGOS"), (ded_ini, col_tded, "DEDUCCIONES")]
    for c0, c1, texto in grupos:
        ws.cell(row=4, column=c0, value=texto)
        if c1 > c0:
            ws.merge_cells(start_row=4, start_column=c0, end_row=4, end_column=c1)
    ws.merge_cells(start_row=4, start_column=1, end_row=5, end_column=1)

    encabezados = list(FIJOS_EXCEL) + [c["header"] for c in dev_cols] + ["TOTAL DEVENGOS"] + \
                  [c["header"] for c in ded_cols] + ["TOTAL DEDUCCIONES", "NETO A GIRAR"]
    for j, texto in enumerate(encabezados, start=1):
        if j > 1:
            ws.cell(row=5, column=j, value=texto)
    for j, c in enumerate(ded_cols, start=ded_ini):
        if c["sub"]:
            ws.cell(row=6, column=j, value=c["sub"])

    for fila_enc in (4, 5, 6):
        for j in range(1, col_neto + 1):
            celda = ws.cell(row=fila_enc, column=j)
            celda.alignment = centro
            celda.font = negrita
            celda.fill = relleno
            celda.border = borde

    formato = "#,##0"
    r0 = 7
    for k, f in enumerate(filas):
        r = r0 + k
        for j, v in enumerate(f["fijos"], start=1):
            ws.cell(row=r, column=j, value=v).border = borde
        ws.cell(row=r, column=16).number_format = formato
        for j, c in enumerate(dev_cols, start=dev_ini):
            v = f["vals"].get(c["clave"], 0.0)
            celda = ws.cell(row=r, column=j, value=v)
            celda.number_format = formato
            celda.border = borde
        celda = ws.cell(row=r, column=col_tdev, value="=SUM(" + L(dev_ini) + str(r) + ":" + L(dev_fin) + str(r) + ")")
        celda.number_format, celda.border, celda.font = formato, borde, negrita
        for j, c in enumerate(ded_cols, start=ded_ini):
            v = f["vals"].get(c["clave"], 0.0)
            celda = ws.cell(row=r, column=j, value=v)
            celda.number_format = formato
            celda.border = borde
        celda = ws.cell(row=r, column=col_tded, value=("=SUM(" + L(ded_ini) + str(r) + ":" + L(ded_fin) + str(r) + ")") if ded_cols else 0)
        celda.number_format, celda.border, celda.font = formato, borde, negrita
        celda = ws.cell(row=r, column=col_neto, value="=" + L(col_tdev) + str(r) + "-" + L(col_tded) + str(r))
        celda.number_format, celda.border, celda.font = formato, borde, negrita

    if filas:
        r_tot = r0 + len(filas)
        celda_tot = ws.cell(row=r_tot, column=N_FIJOS, value="TOTALES")
        celda_tot.font = negrita
        celda_tot.fill = relleno
        celda_tot.border = borde
        celda_tot.alignment = centro
        for j in range(dev_ini, col_neto + 1):
            celda = ws.cell(row=r_tot, column=j, value="=SUM(" + L(j) + str(r0) + ":" + L(j) + str(r_tot - 1) + ")")
            celda.number_format, celda.font, celda.fill, celda.border = formato, negrita, relleno_total, borde

    r_pie = r0 + len(filas) + 2
    ws.cell(row=r_pie, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = negrita
    ws.cell(row=r_pie + 1, column=1, value="Generado por: " + str(usuario)).font = negrita

    for j in range(1, col_neto + 1):
        ws.column_dimensions[L(j)].width = ANCHOS_FIJOS[j - 1] if j <= N_FIJOS else 18
    ws.row_dimensions[5].height = 52

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


st.title("📊 Reportes")


def cargar_entidad():
    con = _cl.conectar()
    fila = con.execute("SELECT nombre_entidad, nit, sigla, logo FROM entidad_config LIMIT 1").fetchone()
    con.close()
    if not fila:
        return {}
    return {"nombre": fila[0], "nit": fila[1], "sigla": fila[2], "logo": fila[3]}


def usuario_actual():
    try:
        return str(st.session_state.usuario_autenticado["nombre"])
    except Exception:
        return ""


def fmt(x):
    return "{:,.0f}".format(x)


def etiqueta_periodo(r):
    nombre = str(r["nombre_proceso"] or "").strip()
    anio = str(pd.to_datetime(r["fecha_final"]).year)
    return nombre if anio in nombre else (nombre + " de " + anio)


con_p = _cl.conectar()
periodos = pd.read_sql_query(
    "SELECT id, codigo_proceso, nombre_proceso, tipo_proceso, fecha_inicial, fecha_final, estado FROM mes_liquidar "
    "ORDER BY fecha_inicial DESC, id DESC", con_p)
ids_liquidados = {r[0] for r in con_p.execute("SELECT DISTINCT periodo_id FROM nomina_liquidada").fetchall()}
con_p.close()

# ---------------- Informacion general ----------------
def color_serie(slot):
    try:
        oscuro = st.context.theme.type == "dark"
    except Exception:
        oscuro = False
    azul = "#3987e5" if oscuro else "#2a78d6"
    naranja = "#d95926" if oscuro else "#eb6834"
    return azul if slot == 1 else naranja


def barras_horizontales(datos, color):
    if datos.empty:
        st.caption("Sin datos para este gráfico.")
        return
    vmax = float(datos["Valor"].max()) or 1.0
    alto = max(110, 34 * len(datos) + 16)
    base = alt.Chart(datos).encode(
        y=alt.Y("Concepto:N", sort="-x", title=None, axis=alt.Axis(labelLimit=240, ticks=False, domain=False)))
    barras = base.mark_bar(size=16, cornerRadiusEnd=4, color=color).encode(
        x=alt.X("Valor:Q", title=None, axis=None, scale=alt.Scale(domain=[0, vmax * 1.3])),
        tooltip=[alt.Tooltip("Concepto:N"), alt.Tooltip("Valor:Q", format=",.0f")])
    textos = base.mark_text(align="left", dx=5, fontSize=12).encode(
        x=alt.X("Valor:Q", scale=alt.Scale(domain=[0, vmax * 1.3])),
        text=alt.Text("Valor:Q", format=",.0f"))
    st.altair_chart((barras + textos).properties(height=alto), use_container_width=True)


def dashboard_general(rep, df):
    filas_dev = [{"Concepto": c["header"], "Valor": float(df[c["header"]].sum())} for c in [x for x in rep["dev_cols"] if "LICENCIA NO REMUNERADA" not in str(x["header"]).upper()]]
    filas_ded = []
    for c in rep["ded_cols"]:
        nombre_col = c["header"] + (" " + c["sub"] if c["sub"] else "")
        filas_ded.append({"Concepto": nombre_col, "Valor": float(df[nombre_col].sum())})
    df_dev = pd.DataFrame(filas_dev, columns=["Concepto", "Valor"])
    df_ded = pd.DataFrame(filas_ded, columns=["Concepto", "Valor"])
    df_dev = df_dev[df_dev["Valor"] > 0].sort_values("Valor", ascending=False)
    df_ded = df_ded[df_ded["Valor"] > 0].sort_values("Valor", ascending=False)

    df_comp = pd.DataFrame({
        "Concepto": ["Devengos", "Deducciones", "Neto a girar"],
        "Valor": [float(df["TOTAL DEVENGOS"].sum()), float(df["TOTAL DEDUCCIONES"].sum()), float(df["NETO A GIRAR"].sum())]})

    dep = df.copy()
    dep["DEPENDENCIA"] = dep["DEPENDENCIA"].replace("", "Sin dependencia")
    df_dep = dep.groupby("DEPENDENCIA")["NETO A GIRAR"].sum().reset_index()
    df_dep.columns = ["Concepto", "Valor"]
    df_dep = df_dep[df_dep["Valor"] > 0].sort_values("Valor", ascending=False).head(10)

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Devengos por concepto**")
        barras_horizontales(df_dev, color_serie(1))
    with g2:
        st.markdown("**Deducciones por concepto**")
        barras_horizontales(df_ded, color_serie(2))
    g3, g4 = st.columns(2)
    with g3:
        st.markdown("**Composición del pago**")
        barras_horizontales(df_comp, color_serie(1))
    with g4:
        st.markdown("**Neto a girar por dependencia (10 mayores)**")
        barras_horizontales(df_dep, color_serie(1))

    with st.expander("Ver datos de los gráficos"):
        t1, t2 = st.columns(2)
        with t1:
            st.caption("Devengos por concepto")
            st.dataframe(df_dev.style.format({"Valor": "{:,.0f}"}), hide_index=True, use_container_width=True)
            st.caption("Composición del pago")
            st.dataframe(df_comp.style.format({"Valor": "{:,.0f}"}), hide_index=True, use_container_width=True)
        with t2:
            st.caption("Deducciones por concepto")
            st.dataframe(df_ded.style.format({"Valor": "{:,.0f}"}), hide_index=True, use_container_width=True)
            st.caption("Neto a girar por dependencia")
            st.dataframe(df_dep.style.format({"Valor": "{:,.0f}"}), hide_index=True, use_container_width=True)


RET_ING = [
    ("SALARIO", "AB"),
    ("BONIFICACIÓN DE DIRECCIÓN", "BD"),
    ("BONIFICACIÓN DE RECREACIÓN", "BR"),
    ("BONIFICACIÓN SERV PREST.", "BSP"),
    ("INC. ENFERMEDAD COMUN ASUMIDA", "INC.ASUM.ENT"),
    ("INC. POR ENFERMEDAD COMUN", "INC.ASUM.EPS"),
    ("INC. ENFERMEDAD PROFESIONAL", "INC.ASUM.ARL"),
    ("LICENCIA POR LUTO", "LPL"),
    ("LICENCIA POR MATERNIDAD", "LM"),
    ("LICENCIA POR PATERNIDAD", "LP"),
    ("PERMISO REMUNERADO", "PR"),
    ("RECONOCIMIENTO POR COORDINACIÓN", "RPC"),
    ("PRIMA DE VACACIONES", "PV"),
    ("PRIMA TECNICA (N.C.S.)", "PTN"),
    ("PRIMA TECNICA (BASE SAL.)", "PTS"),
    ("RELIQUIDACIÓN BONIFICACIÓN POR RECREACIÓN", "RBR"),
    ("RELIQUIDACIÓN PRIMA DE VACACIONES", "RPV"),
    ("RELIQUIDACIÓN SUELDO DE VACACIONES", "RSV"),
    ("SUELDO DE VACACIONES", "VAC"),
    ("PRIMA DE SERVICIOS", "PS"),
    ("PRIMA DE NAVIDAD", "PN"),
]

RET_GRUPOS = [
    ("(-) INGRESOS NO CONSTITUTIVOS RENTA NI GANANCIA OCASIONAL", [
        ("APORTE DE SALUD", "aporte_salud", "#,##0"),
        ("APORTE DE PENSION", "aporte_pension", "#,##0"),
        ("FONDO DE SOLIDARIDAD", "aporte_fsp", "#,##0"),
        ("TOTAL INGRESOS NO CONSTITUTIVOS", "total_no_constitutivos", "#,##0"),
        ("Subtotal 1 (TOTAL INGRESOS NETOS)", "subtotal_1", "#,##0"),
    ]),
    ("DEDUCCIONES", [
        ("INTERESES DE VIVIENDA O LEASING HABITACIONAL.", "intereses", "#,##0"),
        ("DEDUCCION POR DEPENDIENTES (10%)", "dependientes", "#,##0"),
        ("MEDICINA PREPAGADA.", "medicina", "#,##0"),
        ("TOTAL DEDUCCIONES", "total_deducciones", "#,##0"),
        ("Subtotal 2 (TOTAL INGRESOS NETOS - TOTAL DEDUCCIONES)", "subtotal_2", "#,##0"),
    ]),
    ("RENTAS EXENTAS", [
        ("(B) APORTES VOLUNTARIOS DEL EMPLEADOR FONDO PENSIONES (Art 126 -1 E.T.)", "avfp", "#,##0"),
        ("(C) CUENTAS AFC (Art 126 - 4 E.T.)", "afc", "#,##0"),
        ("TOTAL RENTAS EXENTAS", "total_rentas_exentas", "#,##0"),
        ("SUBTOTAL 3", "subtotal_3", "#,##0"),
    ]),
    ("CONTROL DEL 25%", [
        ("MENOS 25% RENTA EXENTA", "renta_25", "#,##0"),
        ("SUBTOTAL 4 (SUBTOTAL 3 - 25% RENTA EXENTA)", "subtotal_4", "#,##0"),
    ]),
    ("CONTROL DEL 40%", [
        ("CONTROL DEDUCCIONES Y RENTAS EXENTAS 40% (LO MAXIMO QUE SE PODRIA TOMAR)", "control_40", "#,##0"),
        ("TOTAL DEDUCCIONES Y RENTAS EXENTAS", "total_deducciones_y_rentas", "#,##0"),
    ]),
    ("INGRESO LABORAL", [
        ("INGRESO LABORAL MENSUAL BASE RETENCION EN LA FUENTE", "base_retencion", "#,##0"),
    ]),
    ("TABLA ARTICULO 383", [
        ("VALOR UVT", "uvt", "#,##0"),
        ("INGRESO LABORAL GRAVADO EN UVT", "ingreso_gravado_uvt", "0.00"),
        ("IMPUESTO", "impuesto_uvt", "0.00"),
        ("RANGO UVT", "rango_uvt", "0.0000"),
        ("TARIFA MARGINAL O PORCENTAJE DE RETENCION", "__tarifa__", None),
    ]),
]


def _es_proc2(f):
    return str(f["d"].get("procedimiento") or "").strip().lower() == "procedimiento 2"


def _valor_tarifa(f):
    d = f["d"]
    if _es_proc2(f):
        return float(d.get("porcentaje_proc2") or 0) / 100.0
    return float(d.get("tarifa_marginal_uvt") or 0)


def columnas_retencion(hay_pn):
    cols = []
    fijos = ["ITEM", "PROCEDIMIENTO", "CEDULA", "FUNCIONARIO", "CARGO", "CODIGO", "GRADO"]
    for i, h in enumerate(fijos):
        cols.append({"grupo": None, "header": h, "get": (lambda f, i=i: f["fijos"][i]), "fmt": None})
    g_ing = "INGRESOS LABORALES"
    for h, code in RET_ING:
        if code == "PN" and not hay_pn:
            continue
        cols.append({"grupo": g_ing, "header": h,
                     "get": (lambda f, c=code: (f["d"].get("ingresos") or {}).get(c, 0) or 0), "fmt": "#,##0"})
    cols.append({"grupo": g_ing, "header": "TOTAL INGRESOS LABORALES",
                 "get": (lambda f: f["d"].get("ingresos_laborales", 0) or 0), "fmt": "#,##0"})
    for grupo, items in RET_GRUPOS:
        for h, k, fmt in items:
            if k == "__tarifa__":
                cols.append({"grupo": grupo, "header": h, "get": _valor_tarifa,
                             "fmt": (lambda f: "0.00%" if _es_proc2(f) else "0.0000")})
            else:
                cols.append({"grupo": grupo, "header": h, "get": (lambda f, k=k: f["d"].get(k, 0) or 0), "fmt": fmt})
    cols.append({"grupo": None, "header": "VALOR RETENCION",
                 "get": (lambda f: f["d"].get("valor_retencion", 0) or 0), "fmt": "#,##0"})
    return cols


def cargar_detalle_retencion(periodo_id):
    con = _cl.conectar()
    try:
        filas = con.execute("SELECT cedula, detalle_json FROM retencion_detalle WHERE periodo_id=?", (int(periodo_id),)).fetchall()
    except Exception:
        filas = []
    srv = pd.read_sql_query("SELECT cedula, nombres, apellidos, cargo, codigo_cargo, grado FROM servidores", con)
    srv = srv.astype(object).where(pd.notna(srv), "")
    con.close()
    srv["cedula"] = srv["cedula"].astype(str)
    por_ced = {r["cedula"]: r for _, r in srv.iterrows()}

    registros = []
    for ced, js in filas:
        ced = str(ced)
        try:
            d = json.loads(js)
        except Exception:
            continue
        s = por_ced.get(ced)
        nombre = (str(s["apellidos"] or "") + " " + str(s["nombres"] or "")).strip().upper() if s is not None else "(servidor no encontrado)"
        registros.append({
            "orden": (nombre, ced),
            "cedula": ced,
            "nombre": nombre,
            "cargo": str(s["cargo"] or "") if s is not None else "",
            "codigo": str(s["codigo_cargo"] or "") if s is not None else "",
            "grado": str(s["grado"] or "") if s is not None else "",
            "d": d,
        })
    registros.sort(key=lambda r: r["orden"])
    resultado = []
    for i, r in enumerate(registros, start=1):
        proc = str(r["d"].get("procedimiento") or "").upper()
        resultado.append({"fijos": [i, proc, r["cedula"], r["nombre"], r["cargo"], r["codigo"], r["grado"]], "d": r["d"]})
    return resultado


def generar_excel_retencion(titulo, filas, hay_pn, entidad=None, usuario=""):
    wb = Workbook()
    ws = wb.active
    ws.title = "Retención"
    borde = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    relleno = PatternFill("solid", fgColor="D9E1F2")
    negrita = Font(bold=True)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)

    cols = columnas_retencion(hay_pn)
    n = len(cols)
    L = get_column_letter

    # Encabezado de la entidad (logo, nombre)
    entidad = entidad or {}
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 36
    logo = entidad.get("logo")
    datos_logo = None
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos_logo = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos_logo = fl.read()
    if datos_logo:
        try:
            img = XLImage(io.BytesIO(datos_logo))
            escala = 90.0 / img.height
            img.height = 90
            img.width = int(img.width * escala)
            ws.add_image(img, "A1")
        except Exception:
            pass
    celda_ent = ws.cell(row=1, column=8, value=str(entidad.get("nombre") or ""))
    celda_ent.font = Font(bold=True, size=14)
    celda_ent.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=8, end_row=2, end_column=18)

    # Titulo del reporte (recuadro)
    ws.cell(row=3, column=8, value=titulo)
    ws.merge_cells(start_row=3, start_column=8, end_row=3, end_column=n)
    ws.cell(row=3, column=8).font = Font(bold=True, size=14)
    ws.cell(row=3, column=8).alignment = centro
    for j in range(8, n + 1):
        ws.cell(row=3, column=j).border = borde

    # Grupos (fila 4) y encabezados (fila 5)
    j = 0
    while j < n:
        c = cols[j]
        if c["grupo"] is None:
            ws.cell(row=4, column=j + 1, value=c["header"])
            ws.merge_cells(start_row=4, start_column=j + 1, end_row=5, end_column=j + 1)
            j += 1
        else:
            k = j
            while k + 1 < n and cols[k + 1]["grupo"] == c["grupo"]:
                k += 1
            ws.cell(row=4, column=j + 1, value=c["grupo"])
            if k > j:
                ws.merge_cells(start_row=4, start_column=j + 1, end_row=4, end_column=k + 1)
            for m in range(j, k + 1):
                ws.cell(row=5, column=m + 1, value=cols[m]["header"])
            j = k + 1
    for fila_enc in (4, 5):
        for m in range(1, n + 1):
            celda = ws.cell(row=fila_enc, column=m)
            celda.alignment = centro
            celda.font = negrita
            celda.fill = relleno
            celda.border = borde

    r0 = 6
    for i, f in enumerate(filas):
        r = r0 + i
        for m, c in enumerate(cols, start=1):
            valor = c["get"](f)
            celda = ws.cell(row=r, column=m, value=valor)
            celda.border = borde
            fmt = c["fmt"](f) if callable(c["fmt"]) else c["fmt"]
            if fmt:
                celda.number_format = fmt

    # TOTALES RETENCION
    r_tot_ret = r0 + len(filas)
    no_sumar = {"VALOR UVT", "INGRESO LABORAL GRAVADO EN UVT", "IMPUESTO", "RANGO UVT",
                "TARIFA MARGINAL O PORCENTAJE DE RETENCION"}
    for m, c in enumerate(cols, start=1):
        celda = ws.cell(row=r_tot_ret, column=m)
        celda.fill = relleno
        celda.font = negrita
        celda.border = borde
        if m > 7 and c["header"] not in no_sumar:
            total_col = 0.0
            for f in filas:
                try:
                    total_col += float(c["get"](f) or 0)
                except Exception:
                    pass
            celda.value = total_col
            celda.number_format = "#,##0"
    ws.cell(row=r_tot_ret, column=1, value="TOTALES")
    ws.merge_cells(start_row=r_tot_ret, start_column=1, end_row=r_tot_ret, end_column=4)
    ws.cell(row=r_tot_ret, column=1).alignment = centro

    r_pie = r_tot_ret + 2
    ws.cell(row=r_pie, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = negrita
    ws.cell(row=r_pie + 1, column=1, value="Generado por: " + str(usuario)).font = negrita

    anchos_fijos = [6, 18, 14, 34, 28, 9, 7]
    for m in range(1, n + 1):
        ws.column_dimensions[L(m)].width = anchos_fijos[m - 1] if m <= 7 else 18
    ws.row_dimensions[5].height = 78

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


SS_ICBF = ("899999239", "ICBF")
SS_SENA = ("899999034", "SENA")

SS_TITULOS = {
    "Seguridad social - Salud": ("salud", "SALUD", "REPORTE DE SALUD"),
    "Seguridad social - Pensión y fondo de solidaridad": ("pension", "PENSION", "REPORTE DE PENSIÓN Y FONDO DE SOLIDARIDAD"),
    "Seguridad social - ARL": ("arl", "ARL", "REPORTE DE ARL"),
    "Parafiscales (CCF, ICBF, SENA)": ("parafiscales", "PARAFISCALES", "REPORTE DE PARAFISCALES"),
}


def _negrilla_ultima_fila(df):
    ultima = df.index[-1]
    def _f(v):
        if v is None or (isinstance(v, float) and v != v):
            return ""
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return v
        if float(v) == int(v):
            return "{:,.0f}".format(v)
        return ("{:.4f}".format(v)).rstrip("0").rstrip(".")
    return df.style.apply(lambda fila: ["font-weight: bold" if fila.name == ultima else "" for _ in fila], axis=1).format(_f)


def _ss_norm(x):
    return " ".join(str(x or "").upper().split())


def _ss_resolver(valor, catalogo):
    v = _ss_norm(valor)
    if not v:
        return ("", "")
    for c in catalogo:
        if v in (_ss_norm(c["nombre"]), _ss_norm(c["codigo"]), _ss_norm(c["nit"])):
            return (str(c["nit"] or ""), str(c["nombre"] or ""))
    # NOMBRE PARECIDO: si no hay coincidencia exacta, busca un nombre del catalogo que lo contenga (solo si hay un unico NIT)
    parecidos = [c for c in catalogo
                 if v in _ss_norm(c["nombre"]) or (_ss_norm(c["nombre"]) and _ss_norm(c["nombre"]) in v)]
    if len({str(c["nit"]) for c in parecidos}) == 1:
        return (str(parecidos[0]["nit"] or ""), str(valor or ""))
    return ("", str(valor or ""))


def cargar_datos_ss(periodo):
    con = _cl.conectar()
    pid = int(periodo["id"])
    ym = pd.to_datetime(periodo["fecha_final"]).strftime("%Y-%m")
    try:
        ibc = pd.read_sql_query("SELECT * FROM ibc_detalle WHERE periodo_id=?", con, params=(pid,))
    except Exception:
        ibc = pd.DataFrame()
    cods = ["SALUD_EMP", "SALUD_PAT", "PENSION_EMP", "PENSION_PAT", "FSP", "ARL", "CCF", "ICBF", "SENA"]
    val = pd.read_sql_query(
        "SELECT cedula, codigo_concepto, SUM(valor) AS v FROM nomina_liquidada WHERE periodo_id=? AND codigo_concepto IN (%s) GROUP BY cedula, codigo_concepto" % ",".join("?" * len(cods)),
        con, params=[pid] + cods)
    cods_ant = ["ANTICIPO_SALUD_VAC_" + ym, "ANTICIPO_PENSION_VAC_" + ym, "ANTICIPO_FSP_VAC_" + ym]
    ant = pd.read_sql_query(
        "SELECT cedula, codigo_concepto, SUM(valor) AS v FROM nomina_liquidada WHERE codigo_concepto IN (?,?,?) GROUP BY cedula, codigo_concepto",
        con, params=cods_ant)
    srv = pd.read_sql_query(
        "SELECT cedula, nombres, apellidos, cargo, codigo_cargo, grado, dependencia, eps, fondo_pension, arl, caja_compensacion FROM servidores", con)
    srv = srv.astype(object).where(pd.notna(srv), "")  # SIN NAN
    try:
        liq_ceds = set(str(x) for x in pd.read_sql_query("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", con, params=(pid,))["cedula"])
    except Exception:
        liq_ceds = set()
    try:
        cat = pd.read_sql_query("SELECT nit, nombre, codigo FROM catalogos_prestadores", con).fillna("").to_dict("records")
    except Exception:
        cat = []
    try:
        ent = con.execute("SELECT arl, caja_compensacion, arl_nit, caja_compensacion_nit, icbf_nombre, icbf_nit, sena_nombre, sena_nit FROM entidad_config LIMIT 1").fetchone() or ("", "", "", "", "", "", "", "")
    except Exception:
        ent = ("", "", "", "", "", "", "", "")
    ent = tuple(("" if x is None else x) for x in ent)
    ICBF_E = (ent[5] or SS_ICBF[0], ent[4] or SS_ICBF[1])
    SENA_E = (ent[7] or SS_SENA[0], ent[6] or SS_SENA[1])
    con.close()

    for d in (ibc, val, ant, srv):
        if "cedula" in d.columns:
            d["cedula"] = d["cedula"].astype(str)
    tiene_ibc = not ibc.empty
    mv = {}
    for _, r in val.iterrows():
        mv.setdefault(r["cedula"], {})[r["codigo_concepto"]] = float(r["v"] or 0)
    ma = {}
    for _, r in ant.iterrows():
        ma.setdefault(r["cedula"], {})[r["codigo_concepto"]] = float(r["v"] or 0)
    mi = {}
    for _, r in ibc.iterrows():
        mi[r["cedula"]] = r
    try:
        _tp_ss = str(periodo["tipo_proceso"]).upper()
    except Exception:
        _tp_ss = ""
    if "PRESTACIONES" in _tp_ss or "PRIMA" in _tp_ss:
        ma = {}
    ceds = set(mi) | set(ma) | liq_ceds
    por_ced = {r["cedula"]: r for _, r in srv.iterrows()}

    filas = []
    for ced in ceds:
        s = por_ced.get(ced)
        i = mi.get(ced)
        v = mv.get(ced, {})
        a = ma.get(ced, {})

        def gi(k):
            return float(i[k] or 0) if i is not None and k in i.index else 0.0
        nombre = (str(s["apellidos"] or "") + " " + str(s["nombres"] or "")).strip().upper() if s is not None else "(servidor no encontrado)"
        eps = _ss_resolver(s["eps"] if s is not None else "", cat)
        afp = _ss_resolver(s["fondo_pension"] if s is not None else "", cat)
        arl_v = (s["arl"] if s is not None else "") or ent[0]
        ccf_v = (s["caja_compensacion"] if s is not None else "") or ent[1]
        arl = _ss_resolver(arl_v, cat)
        ccf = _ss_resolver(ccf_v, cat)
        if ent[2] and _ss_norm(arl_v) == _ss_norm(ent[0]):
            arl = (str(ent[2]), str(arl_v))
        if ent[3] and _ss_norm(ccf_v) == _ss_norm(ent[1]):
            ccf = (str(ent[3]), str(ccf_v))
        filas.append({
            "cedula": ced, "nombre": nombre,
            "cargo": str(s["cargo"] or "") if s is not None else "",
            "codigo": str(s["codigo_cargo"] or "") if s is not None else "",
            "grado": str(s["grado"] or "") if s is not None else "",
            "dependencia": str(s["dependencia"] or "") if s is not None else "",
            "eps_nit": eps[0], "eps_nombre": eps[1], "afp_nit": afp[0], "afp_nombre": afp[1],
            "arl_nit": arl[0], "arl_nombre": arl[1], "ccf_nit": ccf[0], "ccf_nombre": ccf[1],
            "ibc_salud": gi("ibc_salud"), "ibc_pension": gi("ibc_pension"), "ibc_arl": gi("ibc_arl"), "ibc_ccf": gi("ibc_ccf"),
            "salud_emp": v.get("SALUD_EMP", 0.0), "salud_ant": a.get("ANTICIPO_SALUD_VAC_" + ym, 0.0), "salud_pat": v.get("SALUD_PAT", 0.0),
            "pension_emp": v.get("PENSION_EMP", 0.0), "pension_ant": a.get("ANTICIPO_PENSION_VAC_" + ym, 0.0), "pension_pat": v.get("PENSION_PAT", 0.0),
            "fsp": v.get("FSP", 0.0), "fsp_ant": a.get("ANTICIPO_FSP_VAC_" + ym, 0.0),
            "arl": v.get("ARL", 0.0), "ccf": v.get("CCF", 0.0), "icbf": v.get("ICBF", 0.0), "sena": v.get("SENA", 0.0),
            "icbf_nit": ICBF_E[0], "icbf_nombre": ICBF_E[1], "sena_nit": SENA_E[0], "sena_nombre": SENA_E[1],
        })
    filas.sort(key=lambda r: (r["nombre"], r["cedula"]))
    return filas, tiene_ibc


def _ss_filtrar(clave, filas):
    reglas = {
        "salud": ("ibc_salud", ["salud_emp", "salud_ant", "salud_pat"]),
        "pension": ("ibc_pension", ["pension_emp", "pension_ant", "pension_pat", "fsp", "fsp_ant"]),
        "arl": ("ibc_arl", ["arl"]),
        "parafiscales": ("ibc_ccf", ["ccf", "icbf", "sena"]),
    }
    k_ibc, ks = reglas[clave]
    if clave in ("arl", "parafiscales"):
        res = list(filas)  # muestra tambien a quien tiene aporte en 0
    else:
        res = [f for f in filas if f[k_ibc] > 0 or any(f[k] > 0 for k in ks)]
    for n, f in enumerate(res, start=1):
        f["item"] = n
    return res


def columnas_ss(clave):
    def g(k):
        return lambda f: f[k]
    base = [
        {"header": "ITEM", "get": g("item"), "fmt": None, "sum": False},
        {"header": "CÉDULA", "get": g("cedula"), "fmt": None, "sum": False},
        {"header": "APELLIDOS Y NOMBRES", "get": g("nombre"), "fmt": None, "sum": False},
        {"header": "CARGO", "get": g("cargo"), "fmt": None, "sum": False},
        {"header": "CODIGO", "get": g("codigo"), "fmt": None, "sum": False},
        {"header": "GRADO", "get": g("grado"), "fmt": None, "sum": False},
        {"header": "DEPENDENCIA", "get": g("dependencia"), "fmt": None, "sum": False},
    ]
    m = "#,##0"

    def v(h, fn):
        return {"header": h, "get": fn, "fmt": m, "sum": True}

    def t(h, fn):
        return {"header": h, "get": fn, "fmt": None, "sum": False}
    if clave == "salud":
        return base + [t("NIT", g("eps_nit")), t("EPS", g("eps_nombre")), v("IBC MES ACTUAL", g("ibc_salud")),
                       v("SALUD EMPLEADO MES ACTUAL", g("salud_emp")), v("SALUD EMPLEADO MES ANTERIOR", g("salud_ant")),
                       v("SALUD PATRONO ACTUAL", g("salud_pat")), v("UPC ADICIONAL EMPLEADO", lambda f: 0),
                       dict(v("TOTAL SALUD", lambda f: f["salud_emp"] + f["salud_ant"] + f["salud_pat"]), suma_de=["SALUD EMPLEADO MES ACTUAL", "SALUD EMPLEADO MES ANTERIOR", "SALUD PATRONO ACTUAL", "UPC ADICIONAL EMPLEADO"])]
    if clave == "pension":
        return base + [t("NIT", g("afp_nit")), t("FONDO DE PENSIÓN", g("afp_nombre")), v("IBC MES ACTUAL", g("ibc_pension")),
                       v("PENSION EMPLEADO MES ACTUAL", g("pension_emp")), v("PENSION EMPLEADO MES ANTERIOR", g("pension_ant")),
                       v("PENSION PATRONO ACTUAL", g("pension_pat")), v("FONDO SOLIDARIDAD MES ACTUAL", g("fsp")),
                       v("FONDO SOLIDARIDAD MES ANTERIOR", g("fsp_ant")),
                       dict(v("TOTAL PENSION + SOLIDARIDAD", lambda f: f["pension_emp"] + f["pension_ant"] + f["pension_pat"] + f["fsp"] + f["fsp_ant"]), suma_de=["PENSION EMPLEADO MES ACTUAL", "PENSION EMPLEADO MES ANTERIOR", "PENSION PATRONO ACTUAL", "FONDO SOLIDARIDAD MES ACTUAL", "FONDO SOLIDARIDAD MES ANTERIOR"])]
    if clave == "arl":
        return base + [t("NIT", g("arl_nit")), t("ARL", g("arl_nombre")), v("IBC MES ACTUAL", g("ibc_arl")),
                       v("APORTE ARL PATRON", g("arl"))]
    return base + [t("NIT CCF", g("ccf_nit")), t("NOMBRE", g("ccf_nombre")), v("IBC PARAFISCALES MES ACTUAL", g("ibc_ccf")),
                   v("APORTE CCF", g("ccf")),
                   t("NIT ICBF", g("icbf_nit")), t("NOMBRE ICBF", g("icbf_nombre")), v("APORTE ICBF", g("icbf")),
                   t("NIT SENA", g("sena_nit")), t("NOMBRE SENA", g("sena_nombre")), v("APORTE SENA", g("sena")),
                   dict(v("TOTAL PARAFISCALES", lambda f: f["ccf"] + f["icbf"] + f["sena"]), suma_de=["APORTE CCF", "APORTE ICBF", "APORTE SENA"])]


def _formula_suma(cols, headers, fila):
    idx = sorted(i for i, c in enumerate(cols, start=1) if c["header"] in headers)
    letras = [get_column_letter(i) + str(fila) for i in idx]
    if idx and idx[-1] - idx[0] == len(idx) - 1:
        return "=SUM(" + letras[0] + ":" + letras[-1] + ")"
    return "=" + "+".join(letras)


def generar_excel_ss(titulo, hoja, cols, filas, entidad=None, usuario="", agrupar=None):
    wb = Workbook()
    ws = wb.active
    ws.title = hoja
    borde = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    relleno = PatternFill("solid", fgColor="D9E1F2")
    negrita = Font(bold=True)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    n = len(cols)
    L = get_column_letter

    entidad = entidad or {}
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 36
    logo = entidad.get("logo")
    datos_logo = None
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos_logo = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos_logo = fl.read()
    if datos_logo:
        try:
            img = XLImage(io.BytesIO(datos_logo))
            escala = 90.0 / img.height
            img.height = 90
            img.width = int(img.width * escala)
            ws.add_image(img, "A1")
        except Exception:
            pass
    celda_ent = ws.cell(row=1, column=4, value=str(entidad.get("nombre") or ""))
    celda_ent.font = Font(bold=True, size=14)
    celda_ent.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=4, end_row=2, end_column=n)

    ws.cell(row=3, column=4, value=titulo)
    ws.merge_cells(start_row=3, start_column=4, end_row=3, end_column=n)
    ws.cell(row=3, column=4).font = Font(bold=True, size=14)
    ws.cell(row=3, column=4).alignment = centro
    for j in range(4, n + 1):
        ws.cell(row=3, column=j).border = borde

    for m, c in enumerate(cols, start=1):
        ws.cell(row=4, column=m, value=c["header"])
        ws.merge_cells(start_row=4, start_column=m, end_row=5, end_column=m)
    for fila_enc in (4, 5):
        for m in range(1, n + 1):
            celda = ws.cell(row=fila_enc, column=m)
            celda.alignment = centro
            celda.font = negrita
            celda.fill = relleno
            celda.border = borde

    r0 = 6
    if agrupar is None:
        for i, f in enumerate(filas):
            for m, c in enumerate(cols, start=1):
                _val = c["get"](f)
                if c.get("suma_de"):
                    _val = _formula_suma(cols, c["suma_de"], r0 + i)
                celda = ws.cell(row=r0 + i, column=m, value=_val)
                if c.get("suma_de"):  # TOTAL EN NEGRILLA
                    celda.font = Font(bold=True)
                celda.border = borde
                if c["fmt"]:
                    celda.number_format = c["fmt"]

        r_t = r0 + len(filas)
        for m, c in enumerate(cols, start=1):
            celda = ws.cell(row=r_t, column=m)
            celda.fill = relleno
            celda.font = negrita
            celda.border = borde
            if c["sum"]:
                celda.value = "=SUM(" + L(m) + str(r0) + ":" + L(m) + str(r_t - 1) + ")"
                celda.number_format = "#,##0"
        ws.cell(row=r_t, column=1, value="TOTALES")
        ws.merge_cells(start_row=r_t, start_column=1, end_row=r_t, end_column=4)
        ws.cell(row=r_t, column=1).alignment = centro
    else:
        _grupos_ss = []
        for _f in filas:
            _lab = agrupar(_f)
            if not _grupos_ss or _grupos_ss[-1][0] != _lab:
                _grupos_ss.append((_lab, []))
            _grupos_ss[-1][1].append(_f)
        r = r0
        _subt = []
        for _lab, _fs in _grupos_ss:
            ws.cell(row=r, column=1, value=_lab).font = negrita
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
            for m in range(1, n + 1):
                ws.cell(row=r, column=m).border = borde
            r += 1
            _ri = r
            for _f in _fs:
                for m, c in enumerate(cols, start=1):
                    _val = c["get"](_f)
                    if c.get("suma_de"):
                        _val = _formula_suma(cols, c["suma_de"], r)
                    celda = ws.cell(row=r, column=m, value=_val)
                    if c.get("suma_de"):
                        celda.font = Font(bold=True)
                    celda.border = borde
                    if c["fmt"]:
                        celda.number_format = c["fmt"]
                r += 1
            _rf = r - 1
            for m, c in enumerate(cols, start=1):
                celda = ws.cell(row=r, column=m)
                celda.fill = relleno
                celda.font = negrita
                celda.border = borde
                if c["sum"]:
                    celda.value = "=SUM(" + L(m) + str(_ri) + ":" + L(m) + str(_rf) + ")"
                    celda.number_format = "#,##0"
            ws.cell(row=r, column=1, value="TOTAL " + str(_lab))
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
            ws.cell(row=r, column=1).alignment = Alignment(horizontal="left", vertical="center")
            _subt.append(r)
            r += 1
        r_t = r
        for m, c in enumerate(cols, start=1):
            celda = ws.cell(row=r_t, column=m)
            celda.fill = relleno
            celda.font = negrita
            celda.border = borde
            if c["sum"]:
                celda.value = "=" + "+".join(L(m) + str(x) for x in _subt)
                celda.number_format = "#,##0"
        ws.cell(row=r_t, column=1, value="TOTAL GENERAL")
        ws.merge_cells(start_row=r_t, start_column=1, end_row=r_t, end_column=4)
        ws.cell(row=r_t, column=1).alignment = Alignment(horizontal="left", vertical="center")

    r_pie = r_t + 2
    ws.cell(row=r_pie, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = negrita
    ws.cell(row=r_pie + 1, column=1, value="Generado por: " + str(usuario)).font = negrita

    anchos = {"ITEM": 6, "CÉDULA": 14, "APELLIDOS Y NOMBRES": 34, "CARGO": 28, "CODIGO": 9, "GRADO": 7, "DEPENDENCIA": 40}
    for m, c in enumerate(cols, start=1):
        ws.column_dimensions[L(m)].width = anchos.get(c["header"], 20)
    ws.row_dimensions[5].height = 40

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _ccf_corto(x):
    s = str(x or "")
    return "CCF Colsubsidio" if "colsubsidio" in s.lower() else s


def mostrar_reporte_ss(periodo, tipo_reporte):
    clave, hoja, nombre_rep = SS_TITULOS[tipo_reporte]
    filas, tiene_ibc = cargar_datos_ss(periodo)
    if not tiene_ibc:
        st.warning("Este periodo no tiene el IBC guardado. Vuelva a ejecutar la liquidación del periodo para generarlo.")
        return
    filas = _ss_filtrar(clave, filas)
    if not filas:
        st.info("No hay servidores con aportes de " + hoja.lower() + " en este periodo.")
        return
    cols = columnas_ss(clave)
    _agrupar = None
    _sufijo_ss = ""
    _res_ter = None
    if clave in ("salud", "pension"):
        _kt = "eps_nombre" if clave == "salud" else "afp_nombre"
        _etq_t = "EPS" if clave == "salud" else "Fondo de pensión"

        def _lab_t(f, _kt=_kt):
            return str(f[_kt] or "").strip() or "(SIN ASIGNAR)"
        _terceros_ss = sorted({_lab_t(f) for f in filas}, key=lambda x: x.upper())
        _modo_ss = st.radio("Presentar el reporte", ["Todos los servidores", "Todos, agrupado por tercero", "Un solo tercero"],
                            horizontal=True, key="rep_ss_modo_" + clave)
        if _modo_ss == "Un solo tercero":
            _sel_t = st.selectbox(_etq_t, _terceros_ss, index=None, placeholder="Escoja uno", key="rep_ss_tercero_" + clave)
            filas = [f for f in filas if _lab_t(f) == _sel_t]
            _sufijo_ss = "_" + "".join(ch for ch in (_sel_t or "") if ch.isalnum())[:25]
        elif _modo_ss == "Todos, agrupado por tercero":
            filas = sorted(filas, key=lambda f: (_lab_t(f).upper(), str(f["nombre"]), str(f["cedula"])))
            _agrupar = _lab_t
            _sufijo_ss = "_por_tercero"
        filas = [dict(f, item=i) for i, f in enumerate(filas, start=1)]
        if _agrupar is not None:
            _res_ter = []
            for _nom_t in dict.fromkeys(_lab_t(f) for f in filas):
                _fs_t = [f for f in filas if _lab_t(f) == _nom_t]
                _fila = {_etq_t: _nom_t, "Servidores": len(_fs_t)}
                for _c in cols:
                    if _c["sum"]:
                        _fila[_c["header"]] = sum(float(_c["get"](f) or 0) for f in _fs_t)
                _res_ter.append(_fila)
            _fila = {_etq_t: "TOTAL GENERAL", "Servidores": len(filas)}
            for _c in cols:
                if _c["sum"]:
                    _fila[_c["header"]] = sum(float(_c["get"](f) or 0) for f in filas)
            _res_ter.append(_fila)
    titulo = nombre_rep + " NÓMINA " + etiqueta_periodo(periodo).upper()

    datos = [{c["header"]: c["get"](f) for c in cols} for f in filas]
    fila_tot = {}
    for m, c in enumerate(cols, start=1):
        if m == 3:
            fila_tot[c["header"]] = "TOTALES"
        elif c["sum"]:
            fila_tot[c["header"]] = sum(float(c["get"](f) or 0) for f in filas)
        else:
            fila_tot[c["header"]] = None
    col_total = cols[-1]["header"] if clave in ("salud", "pension") else None
    m1, m2 = st.columns(2)
    m1.metric("Servidores", len(filas))
    if col_total:
        m2.metric(col_total.title(), fmt(fila_tot[col_total]))
    else:
        m2.metric("Total aportes", fmt(sum(v for k, v in fila_tot.items() if k.startswith("APORTE") and v)))
    datos.append(fila_tot)
    st.dataframe(_negrilla_ultima_fila(pd.DataFrame(datos).astype(object)), use_container_width=True, hide_index=True)
    if _res_ter:
        st.markdown("**Totales por tercero**")
        st.dataframe(_negrilla_ultima_fila(pd.DataFrame(_res_ter).astype(object)), use_container_width=True, hide_index=True)

    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_ss(titulo, hoja, cols, filas, cargar_entidad(), usuario_actual(), _agrupar),
        file_name="Reporte_" + hoja.title() + "_" + str(periodo["codigo_proceso"]) + _sufijo_ss + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar_ss",
    )
    _pc2.download_button(
        "⬇️ Descargar PDF",
        data=_pdf_o_vacio(generar_excel_ss(titulo, hoja, ([dict(c, get=(lambda f, g0=c["get"]: _ccf_corto(g0(f)))) if c["header"] == "NOMBRE" else c for c in cols] if clave == "parafiscales" else cols), filas, cargar_entidad(), usuario_actual(), _agrupar)),
        file_name=("Reporte_" + hoja.title() + "_" + str(periodo["codigo_proceso"]) + _sufijo_ss + ".xlsx").replace(".xlsx", ".pdf"),
        mime="application/pdf",
        type="primary",
        key="rep_descargar_ss_pdf",
    )


def cargar_datos_cesantias(periodo):
    con = _cl.conectar()
    pid = int(periodo["id"])
    try:
        det = pd.read_sql_query("SELECT * FROM cesantias_detalle WHERE periodo_id=?", con, params=(pid,))
    except Exception:
        det = pd.DataFrame()
    srv = pd.read_sql_query(
        "SELECT cedula, nombres, apellidos, cargo, codigo_cargo, grado, dependencia, asignacion_basica FROM servidores", con)
    srv = srv.astype(object).where(pd.notna(srv), "")
    try:
        ent = con.execute("SELECT fondo_cesantias, fondo_cesantias_nit FROM entidad_config LIMIT 1").fetchone() or ("", "")
    except Exception:
        ent = ("", "")
    ent = tuple(("" if x is None else x) for x in ent)
    # NIT FONDO CESANTIAS: si no esta en la entidad, se busca en el catalogo por nombre
    if not str(ent[1]).strip() and str(ent[0]).strip():
        try:
            cat = con.execute("SELECT nombre, nit FROM catalogos_prestadores WHERE nit IS NOT NULL AND TRIM(nit)<>''").fetchall()
        except Exception:
            cat = []
        nom = str(ent[0]).strip().lower()
        nit_hall = ""
        for n, nt in cat:
            if str(n or "").strip().lower() == nom:
                nit_hall = str(nt).strip()
                break
        if not nit_hall:
            for n, nt in cat:
                nn = str(n or "").strip().lower()
                if nn and (nn in nom or nom in nn):
                    nit_hall = str(nt).strip()
                    break
        ent = (ent[0], nit_hall)
    con.close()
    if det.empty:
        return []
    det["cedula"] = det["cedula"].astype(str)
    srv["cedula"] = srv["cedula"].astype(str)
    por_ced = {r["cedula"]: r for _, r in srv.iterrows()}
    filas = []
    for _, d in det.iterrows():
        s = por_ced.get(d["cedula"])
        filas.append({
            "cedula": d["cedula"],
            "nombre": (str(s["apellidos"] or "") + " " + str(s["nombres"] or "")).strip().upper() if s is not None else "(servidor no encontrado)",
            "cargo": str(s["cargo"] or "") if s is not None else "",
            "codigo": str(s["codigo_cargo"] or "") if s is not None else "",
            "grado": str(s["grado"] or "") if s is not None else "",
            "dependencia": str(s["dependencia"] or "") if s is not None else "",
            "asignacion": float(s["asignacion_basica"] or 0) if s is not None else 0.0,
            "fondo_nit": str(ent[1]), "fondo_nombre": str(ent[0]),
            "salario_mes": float(d["salario_mes"] or 0), "bsp": float(d["bsp"] or 0), "lic": 0.0,
            "ps": float(d["ps"] or 0), "pv": float(d["pv"] or 0), "pts": float(d["pts"] or 0),
            "pn": float(d["pn"] or 0), "valor": float(d["valor"] or 0),
        })
    filas.sort(key=lambda r: (r["nombre"], r["cedula"]))
    for n, f in enumerate(filas, start=1):
        f["item"] = n
    return filas


def columnas_cesantias(hay_pn):
    def g(k):
        return lambda f: f[k]

    def t(h, k):
        return {"header": h, "get": g(k), "fmt": None, "sum": False}

    def v(h, k):
        return {"header": h, "get": g(k), "fmt": "#,##0", "sum": True}
    cols = [t("ITEM", "item"), t("CÉDULA", "cedula"), t("APELLIDOS Y NOMBRES", "nombre"), t("CARGO", "cargo"),
            t("CODIGO", "codigo"), t("GRADO", "grado"),
            {"header": "ASIGNACION BASICA", "get": g("asignacion"), "fmt": "#,##0", "sum": False},
            t("DEPENDENCIA", "dependencia"), t("NIT FONDO CESANTÍAS", "fondo_nit"), t("NOMBRE FONDO CESANTÍAS", "fondo_nombre"),
            v("SALARIO", "salario_mes"), v("BONIFICACION POR SERVICIOS PRESTADOS", "bsp"),
            v("LICENCIA POR MATERNIDAD/ PATERNIDAD", "lic"), v("PRIMA DE SERVICIOS", "ps"),
            v("PRIMA DE VACACIONES", "pv"), v("PRIMA TÉCNICA SALARIAL", "pts")]
    fuentes = ["SALARIO", "BONIFICACION POR SERVICIOS PRESTADOS", "LICENCIA POR MATERNIDAD/ PATERNIDAD",
               "PRIMA DE SERVICIOS", "PRIMA DE VACACIONES", "PRIMA TÉCNICA SALARIAL"]
    if hay_pn:
        cols.append(v("PRIMA DE NAVIDAD", "pn"))
        fuentes.append("PRIMA DE NAVIDAD")
    base = v("BASE CESANTIAS", "salario_mes")
    base["get"] = lambda f, h=hay_pn: f["salario_mes"] + f["bsp"] + f["lic"] + f["ps"] + f["pv"] + f["pts"] + (f["pn"] if h else 0)
    base["suma_de"] = fuentes
    cols.append(base)
    cols.append(v("CESANTIAS CONSIGNADAS", "valor"))
    return cols


def mostrar_reporte_cesantias(periodo):
    filas = cargar_datos_cesantias(periodo)
    if not filas:
        st.warning("Este periodo no tiene el detalle de cesantías guardado. Vuelva a ejecutar la liquidación del periodo para generarlo.")
        return
    hay_pn = any(f["pn"] > 0 for f in filas)
    cols = columnas_cesantias(hay_pn)
    titulo = "CESANTÍAS NÓMINA " + etiqueta_periodo(periodo).upper()

    datos = [{c["header"]: c["get"](f) for c in cols} for f in filas]
    fila_tot = {}
    for m, c in enumerate(cols, start=1):
        if m == 3:
            fila_tot[c["header"]] = "TOTALES"
        elif c["sum"]:
            fila_tot[c["header"]] = sum(float(c["get"](f) or 0) for f in filas)
        else:
            fila_tot[c["header"]] = None
    m1, m2, m3 = st.columns(3)
    m1.metric("Servidores", len(filas))
    m2.metric("Base cesantías", fmt(fila_tot["BASE CESANTIAS"]))
    m3.metric("Cesantías consignadas", fmt(fila_tot["CESANTIAS CONSIGNADAS"]))
    datos.append(fila_tot)
    st.dataframe(_negrilla_ultima_fila(pd.DataFrame(datos).astype(object)), use_container_width=True, hide_index=True)

    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_ss(titulo, "CESANTIAS", cols, filas, cargar_entidad(), usuario_actual()),
        file_name="Reporte_Cesantias_" + str(periodo["codigo_proceso"]) + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar_ces",
    )
    _pc2.download_button(
        "⬇️ Descargar PDF",
        data=_pdf_o_vacio(generar_excel_ss(titulo, "CESANTIAS", cols, filas, cargar_entidad(), usuario_actual())),
        file_name=("Reporte_Cesantias_" + str(periodo["codigo_proceso"]) + ".xlsx").replace(".xlsx", ".pdf"),
        mime="application/pdf",
        type="primary",
        key="rep_descargar_ces_pdf",
    )


def generar_excel_provisiones(titulo, mes_txt, filas, par, entidad=None, usuario="", con_formulas=True):
    # Excel de provisiones con las fórmulas de la hoja de cálculo (o solo valores, para el PDF)
    wb = Workbook()
    ws = wb.active
    ws.title = "PROVISIONES"
    borde = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    negrita = Font(bold=True)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    L = get_column_letter
    n = 23
    pct = _cl_num(par.get("prov_pct_bsp"), 38)
    d_vac = _cl_num(par.get("prov_dias_vacaciones"), 22)
    d_pv = _cl_num(par.get("prov_dias_prima_vac"), 15)
    d_rec = _cl_num(par.get("prov_dias_recreacion"), 3)
    f_dir = _cl_num(par.get("prov_factor_direccion"), 4)
    cargo_dir = str(par.get("prov_cargo_direccion", "DIRECTOR GENERAL")).strip().upper()

    entidad = entidad or {}
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 36
    logo = entidad.get("logo")
    datos_logo = None
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos_logo = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos_logo = fl.read()
    if datos_logo:
        try:
            img = XLImage(io.BytesIO(datos_logo))
            escala = 90.0 / img.height
            img.height = 90
            img.width = int(img.width * escala)
            ws.add_image(img, "A1")
        except Exception:
            pass
    celda_ent = ws.cell(row=1, column=4, value=str(entidad.get("nombre") or ""))
    celda_ent.font = Font(bold=True, size=14)
    celda_ent.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=4, end_row=2, end_column=n)
    ws.cell(row=3, column=4, value=titulo)
    ws.merge_cells(start_row=3, start_column=4, end_row=3, end_column=n)
    ws.cell(row=3, column=4).font = Font(bold=True, size=14)
    ws.cell(row=3, column=4).alignment = centro
    for j in range(4, n + 1):
        ws.cell(row=3, column=j).border = borde

    # fila 4: títulos de grupo (cada grupo con su color); fila 5: encabezados de columna
    grupos = [(1, 6, "DATOS", "D9E1F2"), (7, 8, "FACTORES SALARIALES", "E2EFDA"),
              (9, 15, "CÁLCULOS TOTALES", "FFF2CC"), (16, 16, "DIAS CALCULADOS AL MES", "D9D9D9"),
              (17, 23, "PROVISIÓN DEL MES DE " + mes_txt, "F8CBAD")]
    encab = ["ITEM", "DOCUMENTO", "NOMBRE", "CARGO", "CODIGO", "GRADO", "SALARIO ACTUAL", "PRIMA TÉCNICA SALARIAL",
             "BONIFICACION SERVICOS PRESTADOS", "PRIMA DE SERVICIOS", "VACACIONES", "PRIMA DE VACACIONES",
             "BONIFICACION RECREACION", "PRIMA NAVIDAD", "BONIFICACION DE DIRECCION", "DIAS CALCULADOS AL MES",
             "PROVISION BONIFICACION SERVICOS PRESTADOS", "PROVISION PRIMA DE SERVICIOS", "PROVISION VACACIONES",
             "PROVISION PRIMA DE VACACIONES", "PROVISION BONIFICACION RECREACION", "PROVISION PRIMA NAVIDAD",
             "PROVISION BONIFICACION DE DIRECCION"]
    for c1, c2, txt, color in grupos:
        relleno = PatternFill("solid", fgColor=color)
        if c1 == c2:
            ws.cell(row=4, column=c1, value=txt)
            ws.merge_cells(start_row=4, start_column=c1, end_row=5, end_column=c1)
        else:
            ws.cell(row=4, column=c1, value=txt)
            ws.merge_cells(start_row=4, start_column=c1, end_row=4, end_column=c2)
            for m in range(c1, c2 + 1):
                ws.cell(row=5, column=m, value=encab[m - 1])
        for fila_enc in (4, 5):
            for m in range(c1, c2 + 1):
                celda = ws.cell(row=fila_enc, column=m)
                celda.alignment = centro
                celda.font = negrita
                celda.fill = relleno
                celda.border = borde
    ws.row_dimensions[5].height = 52

    r0 = 6
    claves = ["BSP", "PS", "VAC", "PV", "REC", "PN", "DIR"]
    for i, f in enumerate(filas):
        r = r0 + i
        v = [f["item"], f["cedula"], f["nombre"], f["cargo"], f["codigo"], f["grado"], f["salario"], f["pts"]]
        if con_formulas:
            S = "G%d+H%d" % (r, r)
            # ROUND(ROUND(x,6),0): el redondeo interno a 6 decimales evita errores de coma flotante en los empates de 0,5
            v += ["=ROUND(ROUND((%s)*%d/100,6),0)" % (S, pct),
                  "=ROUND(ROUND((%s+I%d/12)/2,6),0)" % (S, r),
                  "=ROUND(ROUND(ROUND(%s+I%d/12+J%d/12,6),0)/30*%d,0)" % (S, r, r, d_vac),
                  "=ROUND(ROUND(ROUND(%s+I%d/12+J%d/12,6),0)/30*%d,0)" % (S, r, r, d_pv),
                  "=ROUND(ROUND(G%d/30*%d,6),0)" % (r, d_rec),
                  "=ROUND(ROUND(%s+I%d/12+J%d/12+L%d/12,6),0)" % (S, r, r, r),
                  '=IF(UPPER(TRIM(D%d))="%s",(%s)*%d,0)' % (r, cargo_dir, S, f_dir),
                  f["dias"]]
            for k, col in enumerate("IJKLMN"):
                v.append("=ROUND(ROUND(%s%d/12/30*P%d,6),0)" % (col, r, r))
            v.append("=IF(P%d<30,0,ROUND(ROUND(O%d/12/30*P%d,6),0))" % (r, r, r))
        else:
            v += [f["factores"][k] for k in claves] + [f["dias"]] + [f["prov"][k] for k in claves]
        for m, val in enumerate(v, start=1):
            celda = ws.cell(row=r, column=m, value=val)
            celda.border = borde
            if m >= 7 and m != 16:
                celda.number_format = "#,##0"
    r_t = r0 + len(filas)
    relleno_t = PatternFill("solid", fgColor="D9E1F2")
    for m in range(1, n + 1):
        celda = ws.cell(row=r_t, column=m)
        celda.fill = relleno_t
        celda.font = negrita
        celda.border = borde
        if m >= 7 and m != 16:
            celda.value = "=SUM(" + L(m) + str(r0) + ":" + L(m) + str(r_t - 1) + ")"
            celda.number_format = "#,##0"
    ws.cell(row=r_t, column=1, value="TOTALES")
    ws.merge_cells(start_row=r_t, start_column=1, end_row=r_t, end_column=4)
    ws.cell(row=r_t, column=1).alignment = centro
    r_pie = r_t + 2
    ws.cell(row=r_pie, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = negrita
    ws.cell(row=r_pie + 1, column=1, value="Generado por: " + str(usuario)).font = negrita
    for m in range(1, n + 1):
        ws.column_dimensions[L(m)].width = {1: 6, 2: 14, 3: 34, 4: 28, 5: 9, 6: 7, 16: 12}.get(m, 18)
    ws.freeze_panes = "D6"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _cl_num(x, defecto=0):
    try:
        return int(float(x))
    except Exception:
        return defecto


def columnas_provisiones():
    def g(k):
        return lambda f: f[k]

    def t(h, k):
        return {"header": h, "get": g(k), "fmt": None, "sum": False}

    def v(h, k, suma=True):
        return {"header": h, "get": g(k), "fmt": "#,##0", "sum": suma}
    nombres = [("BSP", "BONIFICACION SERVICOS PRESTADOS"), ("PS", "PRIMA DE SERVICIOS"), ("VAC", "VACACIONES"),
               ("PV", "PRIMA DE VACACIONES"), ("REC", "BONIFICACION RECREACION"), ("PN", "PRIMA NAVIDAD"),
               ("DIR", "BONIFICACION DE DIRECCION")]
    cols = [t("ITEM", "item"), t("DOCUMENTO", "cedula"), t("NOMBRE", "nombre"), t("CARGO", "cargo"),
            t("CODIGO", "codigo"), t("GRADO", "grado"), v("SALARIO ACTUAL", "salario"), v("PRIMA TÉCNICA SALARIAL", "pts")]
    for k, n in nombres:
        cols.append(v(n, "f_" + k))
    cols.append(t("DIAS CALCULADOS AL MES", "dias"))
    for k, n in nombres:
        cols.append(v("PROVISION " + n, "p_" + k))
    return cols


def mostrar_reporte_provisiones(periodo):
    import integracion_provisiones as _ipv
    calc, ctx = _ipv.calcular_servidores(int(periodo["id"]))
    if not calc:
        st.info("No hay servidores con provisión en este mes.")
        return
    filas = []
    for c in calc:
        f = {"item": c["item"], "cedula": c["cedula"], "nombre": c["nombre"], "cargo": c["cargo"], "codigo": c["codigo"],
             "grado": c["grado"], "salario": c["salario"], "pts": c["pts"], "dias": c["dias"]}
        for k, val in c["factores"].items():
            f["f_" + k] = val
        for k, val in c["prov"].items():
            f["p_" + k] = val
        filas.append(f)
    cols = columnas_provisiones()
    titulo = "CÁLCULO DE PROVISIONES " + etiqueta_periodo(periodo).upper()
    datos = [{c["header"]: c["get"](f) for c in cols} for f in filas]
    fila_tot = {}
    for m, c in enumerate(cols, start=1):
        if m == 3:
            fila_tot[c["header"]] = "TOTALES"
        elif c["sum"]:
            fila_tot[c["header"]] = sum(float(c["get"](f) or 0) for f in filas)
        else:
            fila_tot[c["header"]] = None
    total_prov = sum(sum(float(f["p_" + k]) for k in ("BSP", "PS", "VAC", "PV", "REC", "PN", "DIR")) for f in filas)
    m1, m2, m3 = st.columns(3)
    m1.metric("Servidores", len(filas))
    m2.metric("Provisión mensual total", fmt(total_prov))
    m3.metric("Servidores con días ajustados", sum(1 for f in filas if f["dias"] < 30))
    datos.append(fila_tot)
    st.dataframe(_negrilla_ultima_fila(pd.DataFrame(datos).astype(object)), use_container_width=True, hide_index=True)

    _meses = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
    _mes_txt = _meses[ctx["mes"] - 1] + " DE " + str(ctx["anio"])
    _xlsx = generar_excel_provisiones(titulo, _mes_txt, calc, ctx["par"], cargar_entidad(), usuario_actual(), True)
    _xlsx_pdf = generar_excel_provisiones(titulo, _mes_txt, calc, ctx["par"], cargar_entidad(), usuario_actual(), False)
    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=_xlsx,
        file_name="Reporte_Provisiones_" + str(periodo["codigo_proceso"]) + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar_prov",
    )
    _pc2.download_button(
        "⬇️ Descargar PDF",
        data=_pdf_o_vacio(_xlsx_pdf),
        file_name="Reporte_Provisiones_" + str(periodo["codigo_proceso"]) + ".pdf",
        mime="application/pdf",
        type="primary",
        key="rep_descargar_prov_pdf",
    )


AFC_ORDEN_TIPO = {"AFC": 0, "AVC": 1, "AVFP": 2}


def _afc_titulo_grupo(tipo, ent):
    ent = str(ent or "").strip().upper()
    if tipo == "AVFP":
        return "AHORRO VOLUNTARIO A FONDO DE PENSIONES " + ent
    return (tipo + " " + ent).strip()


def _afc_etiqueta_columna(tipo, ent):
    ent = str(ent or "").strip().upper()
    if tipo == "AVFP":
        return "APOR. VOL. " + ent
    return (tipo + " " + ent).strip()


def cargar_datos_afc(periodo):
    con = _cl.conectar()
    pid = int(periodo["id"])
    mes_real = str(periodo["fecha_final"])[:7]
    nl = pd.read_sql_query(
        "SELECT periodo_id, cedula, codigo_concepto, valor FROM nomina_liquidada "
        "WHERE codigo_concepto LIKE 'RENTAEXENTA\\_%' ESCAPE '\\' OR codigo_concepto LIKE 'ANTICIPO\\_RENTAEXENTA\\_%' ESCAPE '\\'", con)
    srv = pd.read_sql_query("SELECT * FROM servidores", con)
    try:
        rex = pd.read_sql_query("SELECT cedula, tipo_renta_exenta, entidad, numero_cuenta FROM tributaria_rentas_exentas", con)
    except Exception:
        rex = pd.DataFrame(columns=["cedula", "tipo_renta_exenta", "entidad", "numero_cuenta"])
    try:
        ret = pd.read_sql_query("SELECT cedula, valor_retencion, detalle_json FROM retencion_detalle WHERE periodo_id=?", con, params=(pid,))
    except Exception:
        ret = pd.DataFrame(columns=["cedula", "valor_retencion", "detalle_json"])
    con.close()
    import json as _json_afc
    ret_de = {}
    for _, r in ret.iterrows():
        try:
            dj = _json_afc.loads(r["detalle_json"] or "{}")
        except Exception:
            dj = {}
        ret_de[str(r["cedula"])] = (float(r["valor_retencion"] or 0), dj.get("valor_retencion_sin_beneficio"))
    srv = srv.astype(object).where(pd.notna(srv), "")
    col_grupo = None
    for c in srv.columns:
        if "grupo" in str(c).lower():
            col_grupo = c
            break
    por_ced = {str(r["cedula"]): r for _, r in srv.iterrows()}
    ent_de = {}
    for _, r in rex.iterrows():
        ent_de[(str(r["cedula"]), str(r["tipo_renta_exenta"]), str(r["numero_cuenta"]))] = str(r["entidad"] or "")

    acum = {}
    for _, r in nl.iterrows():
        cod = str(r["codigo_concepto"])
        if cod.startswith("ANTICIPO_RENTAEXENTA_"):
            resto = cod[len("ANTICIPO_RENTAEXENTA_"):]
            partes = resto.rsplit("_", 1)
            if len(partes) != 2 or int(r["periodo_id"]) != pid:  # APORTE TOTAL DESCONTADO
                continue
            resto = partes[0]
        elif cod.startswith("RENTAEXENTA_"):
            if int(r["periodo_id"]) != pid:
                continue
            resto = cod[len("RENTAEXENTA_"):]
        else:
            continue
        p = resto.split("_", 1)
        if len(p) != 2:
            continue
        tipo, cuenta = p[0], p[1]
        clave = (str(r["cedula"]), tipo, cuenta)
        acum[clave] = acum.get(clave, 0.0) + float(r["valor"] or 0)

    filas = []
    for (ced, tipo, cuenta), valor in acum.items():
        if valor <= 0:
            continue
        s = por_ced.get(ced)
        ent = ent_de.get((ced, tipo, cuenta), "")
        filas.append({
            "cedula": ced,
            "nombre": (str(s["apellidos"] or "") + " " + str(s["nombres"] or "")).strip().upper() if s is not None else "(servidor no encontrado)",
            "cargo": str(s["cargo"] or "") if s is not None else "",
            "codigo": str(s["codigo_cargo"] or "") if s is not None else "",
            "grado": str(s["grado"] or "") if s is not None else "",
            "dependencia": str(s["dependencia"] or "") if s is not None else "",
            "grupo": str(s[col_grupo] or "") if (s is not None and col_grupo) else "",
            "tipo": tipo, "entidad": ent,
            "etiqueta": _afc_etiqueta_columna(tipo, ent),
            "titulo_grupo": _afc_titulo_grupo(tipo, ent),
            "cuenta": cuenta,
            "aporte": valor,
            "ret_sin": 0.0, "ret_apl": 0.0, "beneficio": 0.0,
        })
    filas.sort(key=lambda r: (AFC_ORDEN_TIPO.get(r["tipo"], 9), r["entidad"].upper(), r["nombre"], r["cedula"]))
    vistos = set()
    for n, f in enumerate(filas, start=1):
        f["item"] = n
        # la retencion es por persona: se muestra en la primera cuenta de cada servidor
        if f["cedula"] in vistos:
            continue
        vistos.add(f["cedula"])
        apl, sin = ret_de.get(f["cedula"], (0.0, None))
        if sin is None:
            if f["cedula"] in ret_de:
                f["falta_sin"] = True
            sin = apl
        f["ret_apl"] = float(apl)
        f["ret_sin"] = float(sin)
        f["beneficio"] = float(sin) - float(apl)
    return filas


AFC_COLS = [
    ("ITEM", "item", None), ("DOCUMENTO", "cedula", None), ("NOMBRE", "nombre", None), ("CARGO", "cargo", None),
    ("CODIGO", "codigo", None), ("GRADO", "grado", None), ("DEPENDENCIA", "dependencia", None),
    ("GRUPO DE TRABAJO", "grupo", None), ("AFC", "etiqueta", None), ("No. CUENTA", "cuenta", None),
    ("VALOR APORTE", "aporte", "#,##0"), ("RETENCION SIN BENEFICIO", "ret_sin", "#,##0"),
    ("RETENCION APLICADA", "ret_apl", "#,##0"), ("BENEFICIO O RETENCION CONTINGENTE", "beneficio", "#,##0"),
]


def generar_excel_afc(titulo, filas, entidad=None, usuario=""):
    wb = Workbook()
    ws = wb.active
    ws.title = "CUENTAS AFC"
    borde = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    relleno = PatternFill("solid", fgColor="D9E1F2")
    negrita = Font(bold=True)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    n = len(AFC_COLS)
    L = get_column_letter
    COL_V = 11  # primera columna de valores (K)

    entidad = entidad or {}
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 36
    logo = entidad.get("logo")
    datos_logo = None
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos_logo = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos_logo = fl.read()
    if datos_logo:
        try:
            img = XLImage(io.BytesIO(datos_logo))
            escala = 90.0 / img.height
            img.height = 90
            img.width = int(img.width * escala)
            ws.add_image(img, "A1")
        except Exception:
            pass
    celda_ent = ws.cell(row=1, column=4, value=str(entidad.get("nombre") or ""))
    celda_ent.font = Font(bold=True, size=14)
    celda_ent.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=4, end_row=2, end_column=n)

    ws.cell(row=3, column=4, value=titulo)
    ws.merge_cells(start_row=3, start_column=4, end_row=3, end_column=n)
    ws.cell(row=3, column=4).font = Font(bold=True, size=14)
    ws.cell(row=3, column=4).alignment = centro
    for j in range(4, n + 1):
        ws.cell(row=3, column=j).border = borde

    for m, (h, k, f) in enumerate(AFC_COLS, start=1):
        ws.cell(row=4, column=m, value=h)
        ws.merge_cells(start_row=4, start_column=m, end_row=5, end_column=m)
    for fila_enc in (4, 5):
        for m in range(1, n + 1):
            celda = ws.cell(row=fila_enc, column=m)
            celda.alignment = centro
            celda.font = negrita
            celda.fill = relleno
            celda.border = borde

    r = 6
    subtotales = []
    grupos = []
    for f in filas:
        if not grupos or grupos[-1][0] != f["titulo_grupo"]:
            grupos.append((f["titulo_grupo"], []))
        grupos[-1][1].append(f)
    for titulo_g, fs in grupos:
        ws.cell(row=r, column=1, value=titulo_g).font = negrita
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
        for m in range(1, n + 1):
            ws.cell(row=r, column=m).border = borde
        r += 1
        r_ini = r
        for f in fs:
            for m, (h, k, fm) in enumerate(AFC_COLS, start=1):
                celda = ws.cell(row=r, column=m, value=f[k])
                celda.border = borde
                if fm:
                    celda.number_format = fm
            r += 1
        r_fin = r - 1
        ws.cell(row=r, column=1, value="TOTAL " + titulo_g)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=COL_V - 1)
        for m in range(1, n + 1):
            c = ws.cell(row=r, column=m)
            c.fill = relleno
            c.font = negrita
            c.border = borde
            if m >= COL_V:
                c.value = "=SUM(" + L(m) + str(r_ini) + ":" + L(m) + str(r_fin) + ")"
                c.number_format = "#,##0"
        ws.cell(row=r, column=1).alignment = Alignment(horizontal="left", vertical="center")
        subtotales.append(r)
        r += 1

    ws.cell(row=r, column=1, value="TOTAL CUENTAS AFC, AVC Y AVFP")
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=COL_V - 1)
    for m in range(1, n + 1):
        c = ws.cell(row=r, column=m)
        c.fill = relleno
        c.font = negrita
        c.border = borde
        if m >= COL_V:
            c.value = "=" + "+".join(L(m) + str(x) for x in subtotales)
            c.number_format = "#,##0"
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="left", vertical="center")

    r_pie = r + 2
    ws.cell(row=r_pie, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = negrita
    ws.cell(row=r_pie + 1, column=1, value="Generado por: " + str(usuario)).font = negrita

    anchos = {"ITEM": 6, "DOCUMENTO": 14, "NOMBRE": 34, "CARGO": 28, "CODIGO": 9, "GRADO": 7, "DEPENDENCIA": 40, "AFC": 30}
    for m, (h, k, fm) in enumerate(AFC_COLS, start=1):
        ws.column_dimensions[L(m)].width = anchos.get(h, 20)
    ws.row_dimensions[5].height = 40

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _afc_filtrar(filas, sel):
    if sel == "Todas las cuentas":
        return filas
    sub = [dict(f) for f in filas if f["titulo_grupo"] == sel]
    ret = {}
    for f in filas:
        ret.setdefault(f["cedula"], (f["ret_sin"], f["ret_apl"], f["beneficio"], f.get("falta_sin")))
    vistos = set()
    for n, f in enumerate(sub, start=1):
        f["item"] = n
        if f["cedula"] in vistos:
            f["ret_sin"] = f["ret_apl"] = f["beneficio"] = 0.0
            f.pop("falta_sin", None)
            continue
        vistos.add(f["cedula"])
        f["ret_sin"], f["ret_apl"], f["beneficio"], _fs = ret[f["cedula"]]
        if _fs:
            f["falta_sin"] = True
        else:
            f.pop("falta_sin", None)
    return sub


def mostrar_reporte_afc(periodo):
    filas = cargar_datos_afc(periodo)
    if not filas:
        st.info("No hay aportes a cuentas AFC, AVC o AVFP en este periodo.")
        return
    titulo = "CUENTAS AFC, AVC Y AVFP NÓMINA " + etiqueta_periodo(periodo).upper()
    _opc_afc = ["Todas las cuentas"] + list(dict.fromkeys(f["titulo_grupo"] for f in filas))
    _sel_afc = st.selectbox("Cuenta", _opc_afc, key="rep_afc_cuenta")
    filas = _afc_filtrar(filas, _sel_afc)
    _sufijo = "" if _sel_afc == "Todas las cuentas" else "_" + "".join(ch for ch in _sel_afc if ch.isalnum())[:25]
    datos = [{h: f[k] for (h, k, fm) in AFC_COLS} for f in filas]
    fila_tot = {}
    for m, (h, k, fm) in enumerate(AFC_COLS, start=1):
        if m == 3:
            fila_tot[h] = "TOTALES"
        elif fm:
            fila_tot[h] = sum(float(f[k] or 0) for f in filas)
        else:
            fila_tot[h] = None
    if any(f.get("falta_sin") for f in filas):
        st.warning("Este periodo se liquidó antes de este ajuste: la retención sin beneficio aparece igual a la aplicada. Vuelva a ejecutar la liquidación del periodo.")
    m1, m2 = st.columns(2)
    m1.metric("Cuentas con aporte", len(filas))
    m2.metric("Total aportes", fmt(fila_tot["VALOR APORTE"]))
    datos.append(fila_tot)
    st.dataframe(_negrilla_ultima_fila(pd.DataFrame(datos).astype(object)), use_container_width=True, hide_index=True)

    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_afc(titulo, filas, cargar_entidad(), usuario_actual()),
        file_name="Reporte_Cuentas_AFC_" + str(periodo["codigo_proceso"]) + _sufijo + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar_afc",
    )
    _pc2.download_button(
        "⬇️ Descargar PDF",
        data=_pdf_o_vacio(generar_excel_afc(titulo, filas, cargar_entidad(), usuario_actual())),
        file_name=("Reporte_Cuentas_AFC_" + str(periodo["codigo_proceso"]) + _sufijo + ".xlsx").replace(".xlsx", ".pdf"),
        mime="application/pdf",
        type="primary",
        key="rep_descargar_afc_pdf",
    )


import unicodedata

LIB_MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]


def _lib_mes(ym):
    try:
        return LIB_MESES[int(str(ym)[5:7]) - 1]
    except Exception:
        return str(ym)


def _lib_norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").upper()
    s = "".join(ch if ch.isalnum() else " " for ch in s)
    return " ".join(p for p in s.split() if p not in ("BANCO", "S", "A", "SAS"))


def _lib_nit(nit, dv):
    d = "".join(ch for ch in str(nit or "") if ch.isdigit())
    if not d:
        return ""
    txt = "{:,}".format(int(d)).replace(",", ".")
    dv = str(dv or "").strip()
    return txt + ("-" + dv if dv else "")


def _lib_buscar_tercero(nombre, terceros):
    nn = _lib_norm(nombre)
    if not nn:
        return None
    exactos = [t for t in terceros if _lib_norm(t["nombre"]) == nn]
    if len(exactos) == 1:
        return exactos[0]
    parecidos = [t for t in terceros if _lib_norm(t["nombre"]) and (nn in _lib_norm(t["nombre"]) or _lib_norm(t["nombre"]) in nn)]
    if len(parecidos) == 1:
        return parecidos[0]
    return None


def cargar_datos_libranzas(periodo):
    con = _cl.conectar()
    pid = int(periodo["id"])
    mes_real = str(periodo["fecha_final"])[:7]
    nl = pd.read_sql_query("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id = ?", con, params=(pid,))
    sal = pd.read_sql_query("SELECT cedula, valor FROM nomina_liquidada WHERE periodo_id = ? AND codigo_concepto = 'AB'", con, params=(pid,))
    srv = pd.read_sql_query("SELECT * FROM servidores", con)
    nov = pd.read_sql_query("SELECT codigo_novedad, concepto, entidad, linea_libranza, banco_libranza, numero_credito, fuero_sindical FROM novedades_periodicas", con)
    try:
        ter = pd.read_sql_query("SELECT * FROM terceros", con)
    except Exception:
        ter = pd.DataFrame(columns=["nit", "dv", "nit_pago", "dv_pago", "nombre", "tipo_cuenta", "numero_cuenta", "banco"])
    con.close()
    srv = srv.astype(object).where(pd.notna(srv), "")
    nov = nov.astype(object).where(pd.notna(nov), "")
    ter = ter.astype(object).where(pd.notna(ter), "")
    por_ced = {str(r["cedula"]): r for _, r in srv.iterrows()}
    salario = {str(r["cedula"]): float(r["valor"] or 0) for _, r in sal.iterrows()}
    por_nov = {str(r["codigo_novedad"]): r for _, r in nov.iterrows()}
    terceros = [dict(r) for _, r in ter.iterrows()]

    bloques = {}
    for _, r in nl.iterrows():
        cod = str(r["codigo_concepto"])
        valor = float(r["valor"] or 0)
        if valor == 0:
            continue
        tipo_c, codnov = _pt_parse(cod)
        if tipo_c is None:
            continue
        ym = cod.rsplit("_", 1)[1] if cod.startswith("ANTICIPO_") else mes_real
        es_lib = tipo_c == "LIBRANZA"
        n = por_nov.get(codnov)
        entidad = str(n["entidad"]).strip() if n is not None else ""
        banco = str(n["banco_libranza"]).strip() if n is not None else ""
        concepto = str(n["concepto"]).strip() if n is not None else ""
        fuero = str(n["fuero_sindical"]).strip() if n is not None else ""
        if es_lib:
            nombre_ter = banco or entidad
            titulo_tabla_aux = "LIBRANZA"
            descripcion = "LIBRANZA"
            linea = str(n["linea_libranza"]).upper() if n is not None else ""
            credito = str(n["numero_credito"]) if n is not None else ""
        else:
            nombre_ter = (fuero or entidad) if tipo_c == "SINDICAL" else entidad
            descripcion = (concepto + " " + nombre_ter).strip().upper()
            titulo_tabla_aux = descripcion
            linea = "NO APLICA"
            credito = "0"
        t = _pt_buscar(nombre_ter, terceros)
        clave = ("T", str(t["nombre"])) if t is not None else ("S", nombre_ter.upper() or "SIN NOMBRE")
        b = bloques.setdefault(clave, {"tercero": t, "nombre": (str(t["nombre"]) if t is not None else (nombre_ter.upper() or "SIN NOMBRE")), "tablas": {}})
        ced = str(r["cedula"])
        s = por_ced.get(ced)
        b["tablas"].setdefault(titulo_tabla_aux, []).append({
            "cedula": ced,
            "nombre": (str(s["apellidos"] or "") + " " + str(s["nombres"] or "")).strip().upper() if s is not None else "(servidor no encontrado)",
            "cargo": str(s["cargo"] or "") if s is not None else "",
            "codigo": str(s["codigo_cargo"] or "") if s is not None else "",
            "grado": str(s["grado"] or "") if s is not None else "",
            "salario": salario.get(ced, 0.0),
            "dependencia": str(s["dependencia"] or "") if s is not None else "",
            "descripcion": descripcion, "linea": linea, "credito": credito,
            "valor": valor, "mes": _lib_mes(ym), "ym": ym,
        })
    salida = []
    for clave, b in sorted(bloques.items(), key=lambda kv: (kv[0][0] != "T", kv[1]["nombre"])):
        tablas = []
        for tit in sorted(b["tablas"].keys(), key=lambda x: (x != "LIBRANZA", x)):
            filas = sorted(b["tablas"][tit], key=lambda f: (f["nombre"], f["cedula"], f["ym"], f["credito"]))
            tablas.append(("LIBRANZA " + b["nombre"] if tit == "LIBRANZA" else tit, filas))
        salida.append({"nombre": b["nombre"], "tercero": b["tercero"], "tablas": tablas})
    return salida


LIB_COLS = [
    ("DOCUMENTO", "cedula", None), ("NOMBRE", "nombre", None), ("CARGO", "cargo", None), ("CODIGO", "codigo", None),
    ("GRADO", "grado", None), ("SALARIO", "salario", "#,##0"), ("DEPENDENCIA", "dependencia", None),
    ("DESCRIPCION DEL DESCUENTO", "descripcion", None), ("LINEA DEL DESCUENTO", "linea", None),
    ("NUMERO DEL CREDITO", "credito", None), ("VALOR CUOTA", "valor", "#,##0"), ("MES AL QUE CORRESPONDE EL DESCUENTO", "mes", None),
]


def generar_excel_libranzas(titulo, bloques, entidad=None, usuario=""):
    wb = Workbook()
    wb.remove(wb.active)
    borde = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    relleno = PatternFill("solid", fgColor="D9E1F2")
    negrita = Font(bold=True)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    n = len(LIB_COLS)
    COL_V = 11
    L = get_column_letter
    entidad = entidad or {}
    datos_logo = None
    logo = entidad.get("logo")
    if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
        datos_logo = bytes(logo)
    elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
        with open(logo.strip(), "rb") as fl:
            datos_logo = fl.read()

    usados = set()
    for b in bloques:
        base = "".join(ch for ch in b["nombre"] if ch not in "[]:*?/\\")[:28].strip() or "TERCERO"
        nom, k = base, 2
        while nom.upper() in usados:
            nom = base[:25] + " " + str(k)
            k += 1
        usados.add(nom.upper())
        ws = wb.create_sheet(nom)
        ws.row_dimensions[1].height = 36
        ws.row_dimensions[2].height = 36
        if datos_logo:
            try:
                img = XLImage(io.BytesIO(datos_logo))
                escala = 90.0 / img.height
                img.height = 90
                img.width = int(img.width * escala)
                ws.add_image(img, "A1")
            except Exception:
                pass
        c = ws.cell(row=1, column=4, value=str(entidad.get("nombre") or ""))
        c.font = Font(bold=True, size=14)
        c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.merge_cells(start_row=1, start_column=4, end_row=2, end_column=n)
        ws.cell(row=3, column=4, value=titulo)
        ws.merge_cells(start_row=3, start_column=4, end_row=3, end_column=n)
        ws.cell(row=3, column=4).font = Font(bold=True, size=14)
        ws.cell(row=3, column=4).alignment = centro
        for j in range(4, n + 1):
            ws.cell(row=3, column=j).border = borde

        t = b["tercero"]
        r = 5
        ws.cell(row=r, column=1, value=b["nombre"]).font = Font(bold=True, size=12)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
        r += 1
        if t is not None:
            nit_txt = _lib_nit(t.get("nit"), t.get("dv"))
            ws.cell(row=r, column=1, value="NIT. " + nit_txt).font = negrita
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
            r += 1
            if str(t.get("nit_pago") or "").strip():
                ws.cell(row=r, column=1, value="NIT DE PAGO. " + _lib_nit(t.get("nit_pago"), t.get("dv_pago"))).font = negrita
                ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
                r += 1
            r += 1
            ws.cell(row=r, column=1, value=("CUENTA " + str(t.get("tipo_cuenta") or "")).upper())
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            ws.cell(row=r, column=3, value=("BANCO " + str(t.get("banco") or "")).upper())
            ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=n - 1)
            ws.cell(row=r, column=n, value="No. " + str(t.get("numero_cuenta") or ""))
            for m in range(1, n + 1):
                ws.cell(row=r, column=m).font = negrita
                ws.cell(row=r, column=m).border = borde
            r += 1
        else:
            ws.cell(row=r, column=1, value="(Tercero no creado en Parametrización > Terceros)").font = Font(bold=True, color="C00000")
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
            r += 1
        r += 1

        totales = []
        for titulo_t, filas in b["tablas"]:
            ws.cell(row=r, column=1, value=titulo_t).font = negrita
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
            r += 1
            for m, (h, k, fm) in enumerate(LIB_COLS, start=1):
                cel = ws.cell(row=r, column=m, value=h)
                cel.alignment = centro
                cel.font = negrita
                cel.fill = relleno
                cel.border = borde
            ws.row_dimensions[r].height = 40
            r += 1
            r_ini = r
            for f in filas:
                for m, (h, k, fm) in enumerate(LIB_COLS, start=1):
                    cel = ws.cell(row=r, column=m, value=f[k])
                    cel.border = borde
                    if fm:
                        cel.number_format = fm
                r += 1
            r_fin = r - 1
            ws.cell(row=r, column=1, value="TOTAL")
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            for m in range(1, n + 1):
                cel = ws.cell(row=r, column=m)
                cel.fill = relleno
                cel.font = negrita
                cel.border = borde
            ws.cell(row=r, column=COL_V, value="=SUM(" + L(COL_V) + str(r_ini) + ":" + L(COL_V) + str(r_fin) + ")").number_format = "#,##0"
            totales.append(r)
            r += 2

        ws.cell(row=r, column=1, value="TOTAL GENERAL")
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        for m in range(1, n + 1):
            cel = ws.cell(row=r, column=m)
            cel.fill = relleno
            cel.font = negrita
            cel.border = borde
        ws.cell(row=r, column=COL_V, value="=" + "+".join(L(COL_V) + str(x) for x in totales)).number_format = "#,##0"
        r += 2
        ws.cell(row=r, column=1, value="Fecha de generación: " + datetime.now().strftime("%d/%m/%Y %H:%M")).font = negrita
        ws.cell(row=r + 1, column=1, value="Generado por: " + str(usuario)).font = negrita
        anchos = {"DOCUMENTO": 14, "NOMBRE": 34, "CARGO": 28, "CODIGO": 9, "GRADO": 7, "SALARIO": 14, "DEPENDENCIA": 40,
                  "DESCRIPCION DEL DESCUENTO": 32, "LINEA DEL DESCUENTO": 22, "NUMERO DEL CREDITO": 16, "VALOR CUOTA": 16}
        for m, (h, k, fm) in enumerate(LIB_COLS, start=1):
            ws.column_dimensions[L(m)].width = anchos.get(h, 20)
    if not wb.sheetnames:
        wb.create_sheet("LIBRANZAS")
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def mostrar_reporte_libranzas(periodo):
    bloques = cargar_datos_libranzas(periodo)
    if not bloques:
        st.info("No hay libranzas ni aportes a terceros liquidados en este periodo.")
        return
    sin = [b["nombre"] for b in bloques if b["tercero"] is None]
    if sin:
        st.warning("Estos nombres no coinciden con ningún tercero creado en Parametrización > Terceros: "
                   + ", ".join(sin) + ". Salen en el reporte sin NIT ni cuenta.")
    opciones = ["Todos los terceros"] + [b["nombre"] for b in bloques]
    sel = st.selectbox("Tercero", opciones, key="rep_lib_tercero")
    elegidos = bloques if sel == "Todos los terceros" else [b for b in bloques if b["nombre"] == sel]
    total = sum(f["valor"] for b in elegidos for _, fs in b["tablas"] for f in fs)
    m1, m2 = st.columns(2)
    m1.metric("Terceros", len(elegidos))
    m2.metric("Total descuentos", fmt(total))
    for b in elegidos:
        with st.expander(b["nombre"], expanded=(len(elegidos) == 1)):
            t = b["tercero"]
            if t is not None:
                st.caption("NIT " + _lib_nit(t.get("nit"), t.get("dv")) + "  ·  " + str(t.get("tipo_cuenta") or "")
                           + " " + str(t.get("banco") or "") + "  ·  No. " + str(t.get("numero_cuenta") or ""))
            for titulo_t, filas in b["tablas"]:
                st.markdown("**" + titulo_t + "**")
                datos = [{h: f[k] for (h, k, fm) in LIB_COLS} for f in filas]
                fila_tot = {h: None for (h, k, fm) in LIB_COLS}
                fila_tot["NOMBRE"] = "TOTAL"
                fila_tot["VALOR CUOTA"] = sum(f["valor"] for f in filas)
                datos.append(fila_tot)
                st.dataframe(_negrilla_ultima_fila(pd.DataFrame(datos).astype(object)), use_container_width=True, hide_index=True)
    titulo = "LIBRANZAS Y DESCUENTOS A TERCEROS NÓMINA " + etiqueta_periodo(periodo).upper()
    sufijo = "" if sel == "Todos los terceros" else "_" + "".join(ch for ch in sel if ch.isalnum())[:20]
    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_libranzas(titulo, elegidos, cargar_entidad(), usuario_actual()),
        file_name="Reporte_Libranzas_" + str(periodo["codigo_proceso"]) + sufijo + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar_libranzas",
    )
    _pc2.download_button(
        "⬇️ Descargar PDF",
        data=_pdf_o_vacio(generar_excel_libranzas(titulo, elegidos, cargar_entidad(), usuario_actual())),
        file_name=("Reporte_Libranzas_" + str(periodo["codigo_proceso"]) + sufijo + ".xlsx").replace(".xlsx", ".pdf"),
        mime="application/pdf",
        type="primary",
        key="rep_descargar_libranzas_pdf",
    )


# ---------------------------------------------------------------------------
# Archivos de pagos (nomina y terceros) - formato "DATOS DE LOS PAGOS"
# ---------------------------------------------------------------------------
PAGO_COLS = ["No. REGISTRO", "IDENTIFICACION", "TIPO DE IDENTIFICACION", "PRODUCTO DESTINO",
             "TIPO DE PRODUCTO", "CODIGO DEL BANCO", "VALOR DEL TRASLADO"]


def _pago_tipo_producto(tipo_cuenta):
    return {"AHORROS": "CA", "CORRIENTE": "CC"}.get(str(tipo_cuenta or "").strip().upper(), "")


def _pago_solo_digitos(x):
    return "".join(ch for ch in str(x or "") if ch.isdigit())


def cargar_pago_nomina(periodo, rep):
    con = _cl.conectar()
    srv = pd.read_sql_query("SELECT cedula, banco, numero_cuenta, tipo_cuenta FROM servidores", con)
    con.close()
    srv = srv.astype(object).where(pd.notna(srv), "")
    por = {str(r["cedula"]): r for _, r in srv.iterrows()}
    netos = None
    try:
        _df = a_dataframe(rep)
        if len(_df) == len(rep["filas"]):
            netos = [float(x or 0) for x in _df["NETO A GIRAR"].tolist()]
    except Exception:
        netos = None
    registros, avisos = [], []
    for i, f in enumerate(rep["filas"]):
        ced = str(f["fijos"][5])
        nombre = str(f["fijos"][6])
        if netos is not None:
            neto = netos[i]
        else:
            neto = sum(v for k, v in f["vals"].items() if k[0] == "DEV") - sum(v for k, v in f["vals"].items() if k[0] == "DED")
        s = por.get(ced)
        cuenta = str(f["fijos"][12] or "").strip()
        cod_banco = str(f["fijos"][13] or "").strip()
        tprod = _pago_tipo_producto(s["tipo_cuenta"] if s is not None else "")
        faltan = []
        if not cuenta:
            faltan.append("número de cuenta")
        if not tprod:
            faltan.append("tipo de cuenta")
        if not cod_banco:
            faltan.append("banco (o su código)")
        if faltan:
            avisos.append(nombre + " (" + ced + "): falta " + ", ".join(faltan))
        registros.append({"id": ced, "tipo_id": "2", "cuenta": cuenta, "tipo_prod": tprod,
                          "banco": cod_banco, "valor": neto, "nombre": nombre})
    return registros, avisos


def _pt_parse(cod):
    c = str(cod)
    ant = c.startswith("ANTICIPO_")
    if ant:
        c = c[len("ANTICIPO_"):]
    for pref in ("LIBRANZA_", "COOP_", "SINDICAL_", "OTRANOV_"):
        if c.startswith(pref):
            resto = c[len(pref):]
            if ant:
                resto = resto.rsplit("_", 1)[0]
            return pref[:-1], resto
    return None, None


def _pt_buscar(valor, terceros):
    v = str(valor or "").strip()
    if v.isdigit():
        for t in terceros:
            if v == _pago_solo_digitos(t.get("nit")) or (t.get("nit_pago") and v == _pago_solo_digitos(t.get("nit_pago"))):
                return t
        return None
    return _lib_buscar_tercero(v, terceros)


def cargar_pago_terceros(periodo):
    pid = int(periodo["id"])
    con = _cl.conectar()
    nl = pd.read_sql_query("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id = ?", con, params=(pid,))
    nov = pd.read_sql_query("SELECT codigo_novedad, concepto, entidad, banco_libranza, fuero_sindical FROM novedades_periodicas", con)
    try:
        cn = pd.read_sql_query("SELECT nombre, tercero FROM conceptos_novedades", con)
    except Exception:
        cn = pd.DataFrame(columns=["nombre", "tercero"])
    ter = pd.read_sql_query("SELECT * FROM terceros", con)
    _n, _r, _e, bancos = cargar_catalogos(con)
    con.close()
    nov = nov.astype(object).where(pd.notna(nov), "")
    cn = cn.astype(object).where(pd.notna(cn), "")
    ter = ter.astype(object).where(pd.notna(ter), "")
    por_nov = {str(r["codigo_novedad"]): r for _, r in nov.iterrows()}
    ter_concepto = {str(r["nombre"]).strip().lower(): str(r["tercero"]).strip() for _, r in cn.iterrows()}
    terceros = [dict(r) for _, r in ter.iterrows()]

    grupos = {}
    sin_tercero = {}
    for cod, val in zip(nl["codigo_concepto"].tolist(), nl["valor"].tolist()):
        tipo, codnov = _pt_parse(cod)
        v = float(val or 0)
        if tipo is None or v == 0:
            continue
        n = por_nov.get(codnov)
        if n is None:
            sin_tercero["Novedad no encontrada (" + str(codnov) + ")"] = sin_tercero.get("Novedad no encontrada (" + str(codnov) + ")", 0.0) + v
            continue
        concepto = str(n["concepto"]).strip()
        entidad = str(n["entidad"]).strip()
        banco = str(n["banco_libranza"]).strip()
        fuero = str(n["fuero_sindical"]).strip()
        t_conc = ter_concepto.get(concepto.lower(), "")
        if tipo == "LIBRANZA":
            nombre_ter = banco or entidad or t_conc
        elif tipo == "OTRANOV":
            nombre_ter = entidad or t_conc
        elif tipo == "SINDICAL":
            nombre_ter = fuero or entidad or t_conc
        else:
            nombre_ter = entidad or t_conc
        t = _pt_buscar(nombre_ter, terceros)
        if t is None:
            etq = concepto + (" - " + nombre_ter if nombre_ter else " - (sin tercero asignado)")
            sin_tercero[etq] = sin_tercero.get(etq, 0.0) + v
            continue
        g = grupos.setdefault(str(t["id"]), {"t": t, "total": 0.0, "detalle": {}})
        g["total"] += v
        g["detalle"][concepto] = g["detalle"].get(concepto, 0.0) + v

    registros, avisos = [], []
    for g in sorted(grupos.values(), key=lambda g: str(g["t"]["nombre"]).upper()):
        t = g["t"]
        nit = _pago_solo_digitos(t.get("nit_pago")) or _pago_solo_digitos(t.get("nit"))
        cuenta = str(t.get("numero_cuenta") or "").strip()
        tprod = _pago_tipo_producto(t.get("tipo_cuenta"))
        cod_banco = str(t.get("codigo_banco") or "").strip() or codigo_banco(t.get("banco"), bancos)
        faltan = []
        if not nit:
            faltan.append("NIT")
        if not cuenta:
            faltan.append("número de cuenta")
        if not tprod:
            faltan.append("tipo de cuenta")
        if not cod_banco:
            faltan.append("código de banco")
        if faltan:
            avisos.append(str(t["nombre"]) + ": falta " + ", ".join(faltan) + " en Parametrización > Terceros")
        registros.append({"id": nit, "tipo_id": "1", "cuenta": cuenta, "tipo_prod": tprod, "banco": cod_banco,
                          "valor": g["total"], "nombre": str(t["nombre"]),
                          "detalle": ", ".join(k + " " + "{:,.0f}".format(v) for k, v in sorted(g["detalle"].items()))})
    return registros, avisos, sin_tercero


def generar_excel_pagos(registros, titulo=None):
    import io
    import openpyxl
    from openpyxl.styles import Font, Alignment
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hoja1"
    if titulo:
        ws.merge_cells("A1:G1")
        ws["A1"] = titulo
        ws["A1"].font = Font(bold=True, size=12)
        ws["A1"].alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:G2")
    ws["A2"] = "DATOS DE LOS PAGOS"
    ws["A2"].font = Font(bold=True)
    ws["A2"].alignment = Alignment(horizontal="center")
    for j, h in enumerate(PAGO_COLS, start=1):
        c = ws.cell(row=3, column=j, value=h)
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="center")
    for i, r in enumerate(registros, start=1):
        fila = 3 + i
        ws.cell(row=fila, column=1, value=i).alignment = Alignment(horizontal="center")
        ident = r["id"]
        c = ws.cell(row=fila, column=2, value=int(ident) if str(ident).isdigit() else ident)
        c.alignment = Alignment(horizontal="center")
        ws.cell(row=fila, column=3, value=r["tipo_id"]).alignment = Alignment(horizontal="center")
        c = ws.cell(row=fila, column=4, value=str(r["cuenta"]))
        c.number_format = "@"
        ws.cell(row=fila, column=5, value=r["tipo_prod"]).alignment = Alignment(horizontal="center")
        cb = str(r["banco"])
        ws.cell(row=fila, column=6, value=int(cb) if cb.isdigit() else cb).alignment = Alignment(horizontal="center")
        c = ws.cell(row=fila, column=7, value=float(r["valor"]))
        c.number_format = "#,##0.00"
    ult = 3 + len(registros)
    tot = ult + 1
    ws.cell(row=tot, column=2, value="TOTAL").font = Font(bold=True)
    ws.cell(row=tot, column=2).alignment = Alignment(horizontal="center")
    c = ws.cell(row=tot, column=7, value="=SUM(G4:G" + str(max(ult, 4)) + ")")
    c.font = Font(bold=True)
    c.number_format = "#,##0.00"
    for col, w in zip("ABCDEFG", [14.7, 18.7, 24.9, 26.0, 24.1, 25.0, 23.7]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A4"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _pago_tabla(registros):
    return pd.DataFrame([{
        "No. REGISTRO": i, "IDENTIFICACION": r["id"], "TIPO DE IDENTIFICACION": r["tipo_id"],
        "PRODUCTO DESTINO": r["cuenta"], "TIPO DE PRODUCTO": r["tipo_prod"], "CODIGO DEL BANCO": r["banco"],
        "VALOR DEL TRASLADO": r["valor"], "NOMBRE (solo en pantalla)": r["nombre"],
    } for i, r in enumerate(registros, start=1)])


def _dv_nit(n):
    pesos = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]
    s = 0
    for i, ch in enumerate(reversed(str(n))):
        s += int(ch) * pesos[i]
    r = s % 11
    return str(r if r < 2 else 11 - r)


def _fecha_pago_pantalla(periodo, clave):
    """Selector de la fecha de pago del archivo plano (por defecto, la fecha de liquidación del periodo)."""
    from datetime import date as _date
    por_defecto = _date.today()
    try:
        _c = _cl.conectar()
        _f = _c.execute("SELECT fecha_liquidacion FROM mes_liquidar WHERE id=?", (int(periodo["id"]),)).fetchone()
        _c.close()
        por_defecto = pd.to_datetime(_f[0]).date()
    except Exception:
        pass
    return st.date_input("Fecha de pago (es la que lleva el archivo plano)", value=por_defecto, format="DD/MM/YYYY",
                         key=clave + "_" + str(periodo["id"]))


def generar_plano_pagos(registros, periodo, fecha_pago=None):
    """Archivo plano de pagos: 1 encabezado (RC) + 1 registro (TR) por pago. Devuelve (bytes o None, lista de errores)."""
    errores = []
    con = _cl.conectar()
    ent = con.execute("SELECT nit, banco_pagador, banco_principal, tipo_cuenta, numero_cuenta FROM entidad_config LIMIT 1").fetchone()
    _n, _r, _e, bancos = cargar_catalogos(con)
    con.close()
    if not ent:
        return None, ["No hay datos de la entidad en Parametrización > Entidad."]
    nit_ent = _pago_solo_digitos(ent[0])
    cta_ent = _pago_solo_digitos(ent[4])
    prod_ent = _pago_tipo_producto(ent[3])
    cod_ent = codigo_banco(ent[1] or ent[2], bancos)
    if not nit_ent:
        errores.append("Falta el NIT de la entidad (Parametrización > Entidad).")
    if not cta_ent:
        errores.append("Falta el número de cuenta de la entidad (Parametrización > Entidad).")
    if not prod_ent:
        errores.append("Falta el tipo de cuenta de la entidad (Ahorros o Corriente).")
    if not str(cod_ent or "").isdigit():
        errores.append("No se encontró el código del banco pagador de la entidad.")
    try:
        _con2 = _cl.conectar()
        _f = _con2.execute("SELECT fecha_liquidacion FROM mes_liquidar WHERE id=?", (int(periodo["id"]),)).fetchone()
        _con2.close()
        fecha = pd.to_datetime(fecha_pago if fecha_pago else _f[0]).strftime("%Y%m%d")
    except Exception:
        errores.append("El periodo no tiene fecha de liquidación.")
        fecha = ""
    lineas = []
    total = 0
    for r in registros:
        ident = _pago_solo_digitos(r["id"])
        cuenta = _pago_solo_digitos(r["cuenta"])
        banco = str(r["banco"] or "").strip()
        valor = int(round(float(r["valor"] or 0)))
        tipo = str(r["tipo_id"])
        if tipo == "1" and ident:
            ident = ident + _dv_nit(ident)
        if not ident or len(ident) > 16:
            errores.append(str(r["nombre"]) + ": identificación no válida")
        if not cuenta or len(cuenta) > 32:
            errores.append(str(r["nombre"]) + ": número de cuenta no válido")
        if r["tipo_prod"] not in ("CA", "CC"):
            errores.append(str(r["nombre"]) + ": tipo de cuenta no válido")
        if not banco.isdigit():
            errores.append(str(r["nombre"]) + ": código de banco no válido")
        if errores:
            continue
        total += valor
        cola = ("000000000" + tipo + "19999").ljust(96, "0")
        lineas.append("TR" + ident.zfill(16) + cuenta.zfill(32) + r["tipo_prod"] + banco.zfill(6) + str(valor).zfill(16) + cola)
    if errores:
        return None, errores
    cabecera = ("RC" + (nit_ent + _dv_nit(nit_ent)).zfill(16) + cta_ent.zfill(24) + prod_ent + str(cod_ent).zfill(6)
                + str(total).zfill(16) + str(len(lineas)).zfill(8) + fecha
                + "0000000000999900000000000000000100000000000000000000000000000000000000000000000000000000")
    contenido = "\r\n".join([cabecera] + lineas) + "\r\n"
    return contenido.encode("ascii"), []


def mostrar_pago_nomina(periodo, rep):
    registros, avisos = cargar_pago_nomina(periodo, rep)
    m1, m2 = st.columns(2)
    m1.metric("Servidores", len(registros))
    m2.metric("Total a girar", fmt(sum(r["valor"] for r in registros)))
    if avisos:
        st.error("⛔ Error en " + str(len(avisos)) + " servidor(es): faltan datos bancarios. No se puede generar el archivo. Complételos en Datos Básicos y vuelva a liquidar.")
        with st.expander("Ver detalle de los errores"):
            _df_err = pd.DataFrame({"Servidor": [a.split(": falta ")[0] for a in avisos],
                                    "Error": ["Falta " + a.split(": falta ")[-1] for a in avisos]})
            st.dataframe(_df_err, use_container_width=True, hide_index=True)
            _bio = __import__("io").BytesIO()
            (_df_err).to_excel(_bio, index=False, sheet_name="Errores")
            st.download_button("📥 Exportar errores a Excel", data=_bio.getvalue(),
                               file_name="errores_pago_nomina.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               key="pago_nom_exp_errores")
    tabla = _pago_tabla(registros)
    st.dataframe(tabla.style.format({"VALOR DEL TRASLADO": "{:,.2f}"}), use_container_width=True, hide_index=True)
    _fp = _fecha_pago_pantalla(periodo, "rep_fecha_pago_nomina")
    _cb1, _cb2, _cb3 = st.columns([1.2, 1.2, 2])
    _cb1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_pagos(registros, "ARCHIVO DE PAGOS NÓMINA " + etiqueta_periodo(periodo).upper()),
        file_name="Archivo_Pago_Nomina_" + str(periodo["codigo_proceso"]) + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary", disabled=bool(avisos), key="rep_descargar_pago_nomina",
    )
    _cb2.download_button(
        "⬇️ Descargar PDF", data=_pdf_o_vacio(generar_excel_pagos(registros, "ARCHIVO DE PAGOS NÓMINA " + etiqueta_periodo(periodo).upper()), vertical=True),
        file_name="Archivo_Pago_Nomina_" + str(periodo["codigo_proceso"]) + ".pdf", mime="application/pdf",
        type="primary", disabled=bool(avisos), key="rep_descargar_pago_nomina_pdf",
    )
    _plano, _err_plano = generar_plano_pagos(registros, periodo, _fp)
    _cb3.download_button(
        "⬇️ Descargar archivo plano", data=_plano or b"",
        file_name="Plano_Pago_Nomina_" + str(periodo["codigo_proceso"]) + ".csv", mime="text/csv",
        type="primary", disabled=bool(avisos) or bool(_err_plano), key="rep_descargar_plano_nomina",
    )
    if _err_plano and not avisos:
        st.error("⛔ No se puede generar el archivo plano: " + "; ".join(_err_plano[:5]))


def mostrar_pago_terceros(periodo):
    registros, avisos, sin_tercero = cargar_pago_terceros(periodo)
    if not registros and not sin_tercero:
        st.info("No hay descuentos a terceros liquidados en este periodo.")
        return
    m1, m2 = st.columns(2)
    m1.metric("Terceros", len(registros))
    m2.metric("Total a girar", fmt(sum(r["valor"] for r in registros)))
    bloquea = bool(avisos) or bool(sin_tercero)
    if bloquea:
        filas_err = []
        for k, v in sorted(sin_tercero.items()):
            filas_err.append({"Tercero / concepto": k, "Error": "No se pudo asignar a un tercero creado en Parametrización > Terceros", "Valor": fmt(v)})
        for a in avisos:
            filas_err.append({"Tercero / concepto": a.split(": falta ")[0], "Error": "Falta " + a.split(": falta ")[-1], "Valor": ""})
        st.error("⛔ Error en " + str(len(filas_err)) + " registro(s). El archivo no se puede descargar hasta corregirlos.")
        with st.expander("Ver detalle de los errores"):
            st.dataframe(pd.DataFrame(filas_err), use_container_width=True, hide_index=True)
            _bio = __import__("io").BytesIO()
            (pd.DataFrame(filas_err)).to_excel(_bio, index=False, sheet_name="Errores")
            st.download_button("📥 Exportar errores a Excel", data=_bio.getvalue(),
                               file_name="errores_pago_terceros.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               key="pago_ter_exp_errores")
    tabla = _pago_tabla(registros)
    tabla["DETALLE (solo en pantalla)"] = [r["detalle"] for r in registros]
    st.dataframe(tabla.style.format({"VALOR DEL TRASLADO": "{:,.2f}"}), use_container_width=True, hide_index=True)
    _fp = _fecha_pago_pantalla(periodo, "rep_fecha_pago_terceros")
    _cb1, _cb2, _cb3 = st.columns([1.2, 1.2, 2])
    _cb1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_pagos(registros, "ARCHIVO DE PAGOS TERCEROS NÓMINA " + etiqueta_periodo(periodo).upper()),
        file_name="Archivo_Pago_Terceros_" + str(periodo["codigo_proceso"]) + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary", disabled=bloquea, key="rep_descargar_pago_terceros",
    )
    _cb2.download_button(
        "⬇️ Descargar PDF", data=_pdf_o_vacio(generar_excel_pagos(registros, "ARCHIVO DE PAGOS TERCEROS NÓMINA " + etiqueta_periodo(periodo).upper()), vertical=True),
        file_name="Archivo_Pago_Terceros_" + str(periodo["codigo_proceso"]) + ".pdf", mime="application/pdf",
        type="primary", disabled=bloquea, key="rep_descargar_pago_terceros_pdf",
    )
    _plano, _err_plano = generar_plano_pagos(registros, periodo, _fp)
    _cb3.download_button(
        "⬇️ Descargar archivo plano", data=_plano or b"",
        file_name="Plano_Pago_Terceros_" + str(periodo["codigo_proceso"]) + ".csv", mime="text/csv",
        type="primary", disabled=bloquea or bool(_err_plano), key="rep_descargar_plano_terceros",
    )
    if _err_plano and not bloquea:
        st.error("⛔ No se puede generar el archivo plano: " + "; ".join(_err_plano[:5]))


def mostrar_reporte_retencion(periodo):
    filas = cargar_detalle_retencion(periodo["id"])
    if not filas:
        st.warning("Este periodo no tiene el detalle de retención guardado. Vuelva a ejecutar la liquidación del periodo para generarlo.")
        return
    hay_pn = any(((f["d"].get("ingresos") or {}).get("PN", 0) or 0) > 0 for f in filas)
    cols = columnas_retencion(hay_pn)
    titulo = "RETENCIÓN EN LA FUENTE - " + etiqueta_periodo(periodo).upper()

    total_ing = sum(float(f["d"].get("ingresos_laborales", 0) or 0) for f in filas)
    total_ret = sum(float(f["d"].get("valor_retencion", 0) or 0) for f in filas)
    con_ret = sum(1 for f in filas if float(f["d"].get("valor_retencion", 0) or 0) > 0)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Servidores evaluados", len(filas))
    m2.metric("Con retención", con_ret)
    m3.metric("Total ingresos laborales", fmt(total_ing))
    m4.metric("Total retención", fmt(total_ret))

    datos = [{c["header"]: c["get"](f) for c in cols} for f in filas]
    # TOTALES PANTALLA
    _no_sumar = {"VALOR UVT", "INGRESO LABORAL GRAVADO EN UVT", "IMPUESTO", "RANGO UVT",
                 "TARIFA MARGINAL O PORCENTAJE DE RETENCION"}
    fila_tot = {}
    for _m, _c in enumerate(cols, start=1):
        if _m == 4:
            fila_tot[_c["header"]] = "TOTALES"
        elif _m > 7 and _c["header"] not in _no_sumar:
            _t = 0.0
            for _f in filas:
                try:
                    _t += float(_c["get"](_f) or 0)
                except Exception:
                    pass
            fila_tot[_c["header"]] = _t
        else:
            fila_tot[_c["header"]] = None
    datos.append(fila_tot)
    st.dataframe(_negrilla_ultima_fila(pd.DataFrame(datos).astype(object)), use_container_width=True, hide_index=True)

    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel_retencion(titulo, filas, hay_pn, cargar_entidad(), usuario_actual()),
        file_name="Reporte_Retencion_" + str(periodo["codigo_proceso"]) + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar_retencion",
    )


if st.session_state.get("rep_vista") != "generar":
    # BOTON ARRIBA
    if st.button("📊 Generar reportes", type="primary", key="rep_ir_generar"):
        st.session_state["rep_vista"] = "generar"
        st.rerun()
    st.divider()
    st.subheader("Información general")
    ultimo = None
    for _, r in periodos.iterrows():
        if r["id"] in ids_liquidados:
            ultimo = r
            break

    if ultimo is None:
        st.info("Aún no hay nóminas liquidadas.")
    else:
        rep_u = construir_reporte(ultimo, con_dias=False)
        df_u = a_dataframe(rep_u) if rep_u["filas"] else None
        st.markdown("**Última nómina liquidada:** " + etiqueta_periodo(ultimo))
        u1, u2, u3, u4 = st.columns(4)
        u1.metric("Servidores liquidados", len(df_u) if df_u is not None else 0)
        u2.metric("Total devengos", fmt(df_u["TOTAL DEVENGOS"].sum()) if df_u is not None else "0")
        u3.metric("Total deducciones", fmt(df_u["TOTAL DEDUCCIONES"].sum()) if df_u is not None else "0")
        u4.metric("Neto a girar", fmt(df_u["NETO A GIRAR"].sum()) if df_u is not None else "0")

        if df_u is not None:
            dashboard_general(rep_u, df_u)

    st.stop()

# ---------------- Generar reporte ----------------
if st.button("⬅️ Volver", key="rep_volver"):
    st.session_state["rep_vista"] = "inicio"
    st.rerun()
st.subheader("Generar reporte")
if periodos.empty:
    st.info("Aún no hay periodos creados en Mes a Liquidar.")
    st.stop()

_MESES_N = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
_pf = periodos.copy()
_pf["_fd"] = pd.to_datetime(_pf["fecha_final"], errors="coerce")
_pf = _pf[_pf["_fd"].notna()]
if _pf.empty:
    st.info("Los periodos no tienen fecha final válida.")
    st.stop()
_anios = sorted({int(a) for a in _pf["_fd"].dt.year}, reverse=True)
_ca, _cm = st.columns(2)
_anio = _ca.selectbox("Año", _anios, key="rep_anio")
_meses_disp = sorted({int(m) for m in _pf[_pf["_fd"].dt.year == _anio]["_fd"].dt.month})
_mes = _cm.selectbox("Mes", _meses_disp, index=len(_meses_disp) - 1, format_func=lambda m: _MESES_N[m - 1], key="rep_mes")

tipo_reporte = st.selectbox("Reporte", ["Nómina por periodo", "Novedades de nómina", "Comprobantes de nómina", "Retención en la fuente", "Seguridad social - Salud", "Seguridad social - Pensión y fondo de solidaridad", "Seguridad social - ARL", "Parafiscales (CCF, ICBF, SENA)", "Cesantías", "Provisiones", "Solicitud de RP (nómina)", "Solicitud de RP (seguridad social y cesantías)", "Archivo plano - Cesantías (FNA)", "Cuentas AFC, AVC y AVFP", "Libranzas por tercero", "Archivo de pagos - Nómina", "Archivo de pagos - Terceros", "Archivo plano - Seguridad social (PILA)", "Consolidación MIPLANILLA (ADRES vs. PILA)"], key="rep_tipo")

_pm = _pf[(_pf["_fd"].dt.year == _anio) & (_pf["_fd"].dt.month == _mes)]
etiquetas = {}
for _, r in _pm.iterrows():
    _etq = etiqueta_periodo(r)
    if _etq in etiquetas:
        _etq = _etq + " (" + str(r["codigo_proceso"]) + ")"
    etiquetas[_etq] = r

elegido = st.selectbox("Periodo", list(etiquetas.keys()), index=0 if len(etiquetas) == 1 else None, placeholder="Seleccione un periodo", key="rep_periodo")
if elegido is None:
    st.info("Seleccione un periodo para generar el reporte.")
    st.stop()
periodo = etiquetas[elegido]

if tipo_reporte == "Novedades de nómina":
    import novedades_nomina as _nn
    _nn.mostrar(periodo)
    st.stop()

if tipo_reporte == "Provisiones":
    mostrar_reporte_provisiones(periodo)
    st.stop()

_cn = _cl.conectar()
_n_liq = _cn.execute("SELECT COUNT(*) FROM nomina_liquidada WHERE periodo_id=?", (int(periodo["id"]),)).fetchone()[0]
_cn.close()
if _n_liq == 0:
    st.warning("Este periodo aún no está liquidado. Ejecute la liquidación en el módulo de Liquidación para poder generar el reporte de nómina.")
    st.stop()

if tipo_reporte == "Solicitud de RP (seguridad social y cesantías)":
    import solicitud_rp_ss as _rpss
    _rpss.mostrar(periodo)
    st.stop()

if tipo_reporte == "Solicitud de RP (nómina)":
    import solicitud_rp as _rp
    _rp.mostrar(periodo)
    st.stop()

if tipo_reporte == "Retención en la fuente":
    mostrar_reporte_retencion(periodo)
    st.stop()

if tipo_reporte in SS_TITULOS:
    mostrar_reporte_ss(periodo, tipo_reporte)
    st.stop()
if tipo_reporte == "Archivo plano - Cesantías (FNA)":
    import cesantias_fna as _cfna
    _cfna.mostrar_plano_cesantias(_cl, periodo)
    st.stop()
if tipo_reporte == "Cesantías":
    mostrar_reporte_cesantias(periodo)
    st.stop()
if tipo_reporte == "Cuentas AFC, AVC y AVFP":
    mostrar_reporte_afc(periodo)
    st.stop()
if tipo_reporte == "Libranzas por tercero":
    mostrar_reporte_libranzas(periodo)
    st.stop()
if tipo_reporte == "Consolidación MIPLANILLA (ADRES vs. PILA)":
    import miplanilla as _mp
    _mp.mostrar_miplanilla(_cl, periodo)
    st.stop()
if tipo_reporte == "Archivo plano - Seguridad social (PILA)":
    import pila as _pila
    _pila.mostrar_plano_pila(_cl, periodo)
    st.stop()
if tipo_reporte == "Archivo de pagos - Terceros":
    mostrar_pago_terceros(periodo)
    st.stop()

rep = construir_reporte(periodo)
if not rep["filas"]:
    st.info("Este periodo no tiene valores liquidados para mostrar.")
    st.stop()
if tipo_reporte == "Archivo de pagos - Nómina":
    mostrar_pago_nomina(periodo, rep)
    st.stop()

if tipo_reporte != "Comprobantes de nómina":
    df = a_dataframe(rep)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Servidores", len(df))
    c2.metric("Total devengos", fmt(df["TOTAL DEVENGOS"].sum()))
    c3.metric("Total deducciones", fmt(df["TOTAL DEDUCCIONES"].sum()))
    c4.metric("Neto a girar", fmt(df["NETO A GIRAR"].sum()))

    if rep["sin"]:
        st.warning("Estos códigos de la liquidación no se pudieron clasificar y NO están en el reporte: " + ", ".join(rep["sin"]))

    columnas_dinero = [c for c in df.columns if c not in FIJOS_KEYS or c == "ASIGNACION BASICA"]
    st.dataframe(df.style.format({c: "{:,.0f}" for c in columnas_dinero}), use_container_width=True, hide_index=True)

    nombre_archivo = "Reporte_Nomina_" + str(periodo["codigo_proceso"]) + ".xlsx"
    _pc1, _pc2, _pc3 = st.columns([1.2, 1.2, 3])
    _pc1.download_button(
        "⬇️ Descargar Excel",
        data=generar_excel(rep, "Nómina", cargar_entidad(), usuario_actual()),
        file_name=nombre_archivo,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="rep_descargar",
    )


# ---------------------------------------------------------------------------
# Comprobantes de nomina en PDF (uno por servidor) - formato horizontal
# ---------------------------------------------------------------------------
def _pdf_txt(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat", "null") else s


def _pdf_dinero(v):
    s = _pdf_txt(v)
    if s == "":
        return ""
    try:
        return "$ " + "{:,.0f}".format(float(s)).replace(",", ".")
    except Exception:
        return ""


def _pdf_fecha_larga(f, con_de=False):
    meses = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
    s = _pdf_txt(f)
    if s == "":
        return ""
    try:
        d = pd.to_datetime(s)
        if pd.isna(d):
            return ""
        return ("%02d " % d.day) + meses[d.month - 1] + (" DE " if con_de else " ") + str(d.year)
    except Exception:
        return s


def _pdf_pct(v):
    s = _pdf_txt(v)
    if s == "":
        return ""
    try:
        return "%g" % float(s) + "%"
    except Exception:
        return ""


def _pdf_datos_extra(cedulas, periodo):
    import json
    con = _cl.conectar()
    qs = ",".join("?" * len(cedulas)) if cedulas else "''"
    srv = pd.read_sql_query(
        "SELECT cedula, nombres, apellidos, fecha_ingreso, cargo, codigo_cargo, grado, asignacion_basica, dependencia, "
        "grupo_trabajo, eps, fondo_pension, banco, numero_cuenta, correo_institucional "
        "FROM servidores WHERE CAST(cedula AS TEXT) IN (" + qs + ")", con, params=list(cedulas))
    srv["cedula"] = srv["cedula"].astype(str)
    srv = srv.set_index("cedula")
    ent = pd.read_sql_query("SELECT nombre_entidad, logo FROM entidad_config LIMIT 1", con)
    vin = pd.read_sql_query(
        "SELECT id, cedula, tipo_movimiento, fecha_posesion, fecha_efectos_fiscales, ultimo_dia_laborado, fecha_fin_movimiento, "
        "cargo, codigo_cargo, grado, dependencia, grupo_trabajo, asignacion_basica FROM vinculaciones ORDER BY id", con)
    vin["cedula"] = vin["cedula"].astype(str)
    trib = pd.read_sql_query("SELECT id, cedula, porcentaje_retencion FROM tributaria_registros ORDER BY id", con)
    trib["cedula"] = trib["cedula"].astype(str)
    rd = pd.read_sql_query("SELECT cedula, procedimiento, detalle_json FROM retencion_detalle WHERE periodo_id=? ORDER BY id", con, params=(int(periodo["id"]),))
    rd["cedula"] = rd["cedula"].astype(str)
    pt = pd.read_sql_query(
        "SELECT cedula, concepto, porcentaje FROM novedades_periodicas WHERE UPPER(concepto) LIKE 'PRIMA T%' OR UPPER(concepto) LIKE 'PRIMA DE COORD%'", con)
    pt["cedula"] = pt["cedula"].astype(str)
    con.close()

    fi = str(pd.to_datetime(periodo["fecha_inicial"]).date())
    ff = str(pd.to_datetime(periodo["fecha_final"]).date())
    extra = {}
    for ced in cedulas:
        e = {"retiro": "", "enc": {}, "proc": "", "pct": "", "r25": "", "r40": "", "pct_pt": "", "pct_pc": ""}
        v = vin[vin["cedula"] == ced]
        ret = v[v["tipo_movimiento"].astype(str).str.upper().str.contains("RETIRO")]
        if not ret.empty:
            r = ret.iloc[-1]
            for k in ("ultimo_dia_laborado", "fecha_efectos_fiscales", "fecha_posesion"):
                if _pdf_txt(r[k]):
                    e["retiro"] = _pdf_txt(r[k])
                    break
        enc = v[v["tipo_movimiento"].astype(str).str.upper().str.contains("ENCARGO")]
        for _, r in enc.iloc[::-1].iterrows():
            ini = _pdf_txt(r["fecha_posesion"])
            fin = _pdf_txt(r["fecha_fin_movimiento"])
            if (ini == "" or ini[:10] <= ff) and (fin == "" or fin[:10] >= fi):
                e["enc"] = {k: r[k] for k in ("cargo", "codigo_cargo", "grado", "dependencia", "grupo_trabajo", "asignacion_basica")}
                break
        d = rd[rd["cedula"] == ced]
        if not d.empty:
            r = d.iloc[-1]
            e["proc"] = _pdf_txt(r["procedimiento"]).replace("Procedimiento", "").strip()
            try:
                j = json.loads(r["detalle_json"] or "{}")
            except Exception:
                j = {}
            e["r25"] = j.get("renta_25", "")
            e["r40"] = j.get("control_40", "")
        if e["proc"] == "2":
            t = trib[trib["cedula"] == ced]
            if not t.empty:
                e["pct"] = _pdf_pct(t.iloc[-1]["porcentaje_retencion"])
        p = pt[pt["cedula"] == ced]
        for _, r in p.iterrows():
            cn = _pdf_txt(r["concepto"]).upper()
            try:
                x = float(r["porcentaje"])
            except Exception:
                x = 0
            if x > 0 and cn.startswith("PRIMA T") and not e["pct_pt"]:
                e["pct_pt"] = "%g" % x + "%"
            if x > 0 and "COORD" in cn and not e["pct_pc"]:
                e["pct_pc"] = "%g" % x + "%"
        extra[ced] = e
    return srv, ent, extra


def _pdf_buscar_dias(res):
    if isinstance(res, dict):
        for k in ("dias_causados", "dias_calendario", "dias_trabajados", "dias_total", "dias"):
            v = res.get(k)
            if v not in (None, ""):
                return v
    return ""


def _pdf_cargar_dias_apoyo(periodo):
    """Dias fijos de conceptos (PV, BR) y dias de los anticipos de seguridad social del periodo."""
    con = _cl.conectar()
    fijos = {}
    try:
        cn = pd.read_sql_query("SELECT codigo, dias_fijos FROM conceptos_nomina", con)
        for _, r in cn.iterrows():
            fijos[str(r["codigo"]).upper()] = r["dias_fijos"]
    except Exception:
        pass
    ant = None
    try:
        ant = pd.read_sql_query("SELECT * FROM anticipos_vacaciones WHERE periodo_id_anticipo=?", con, params=(int(periodo["id"]),))
        ant["cedula"] = ant["cedula"].astype(str)
    except Exception:
        ant = None
    con.close()
    return fijos, ant


def _pdf_es_ss(texto):
    t = str(texto or "").upper()
    return any(p in t for p in ("SALUD", "PENSI", "SOLIDARIDAD")) and not any(x in t for x in ("PLAN", "POLIZA", "PÓLIZA", "EXEQUIAL"))


def _pdf_es_cuota(cod, clave):
    """True si la linea es una deduccion por novedad (libranza, aporte, AFC...), que se cuenta en cuotas."""
    c = str(cod or "").upper()
    if c.startswith("RETENCION") or c in ("SALUD_EMP", "PENSION_EMP", "FSP"):
        return False
    if clave[3]:
        return not _pdf_es_ss(clave[2])
    return c.startswith(("LIBRANZA", "COOP", "SINDICAL", "EMBARGO", "OTRANOV", "RENTAEXENTA", "ANTICIPO"))


def _pdf_dias_luto(ced, fi, ff, cache):
    """Dias de licencia por luto del servidor en el periodo."""
    k = (ced, "LPL")
    if k not in cache:
        try:
            cache[k] = int(_cl.calcular_licencia_luto(ced, fi, ff).get("dias_total", 0) or 0)
        except Exception:
            cache[k] = 0
    return cache[k]


def _pdf_novedades_incap(ced, fi, ff, cache):
    """Novedades de incapacidad / licencias de maternidad y paternidad del periodo."""
    k = (ced, "INCNOV")
    if k not in cache:
        try:
            cache[k] = _cl.calcular_incapacidad(ced, fi, ff).get("novedades", [])
        except Exception:
            cache[k] = []
    return cache[k]


def _pdf_dias_incap(ced, fi, ff, cache):
    try:
        return int(sum(int(n_.get("dias", 0) or 0) for n_ in _pdf_novedades_incap(ced, fi, ff, cache)))
    except Exception:
        return 0


def _pdf_sumar_luto(dias_base, ced, fi, ff, cache):
    """Dias trabajados + dias de luto (para salud, pension, FSP, retencion y prima tecnica salarial)."""
    luto = _pdf_dias_luto(ced, fi, ff, cache) + _pdf_dias_incap(ced, fi, ff, cache)
    if not luto:
        return dias_base
    try:
        return min(30.0, float(dias_base or 0) + luto)
    except Exception:
        return dias_base


def _pdf_dias_concepto(cod, texto, mes, tipo, ced, dias_base, fi, ff, apoyo, cache):
    c = str(cod or "").upper()
    fijos, ant = apoyo
    if mes:
        t = str(texto or "").upper()
        for palabra, clase in (("SALUD", "SALUD"), ("PENSI", "PENSION"), ("SOLIDARIDAD", "FSP")):
            if palabra in t and _pdf_es_ss(t):
                try:
                    a = ant[(ant["cedula"] == ced) & (ant["anio_mes_real"].astype(str) == str(mes)) & (ant["concepto"].astype(str).str.upper() == clase)]
                    if not a.empty:
                        return a.iloc[-1]["dias"]
                except Exception:
                    pass
                return ""
        return 1
    if c.startswith("LNR_"):
        k = (ced, "LNR")
        if k not in cache:
            try:
                cache[k] = sum(_cl.dias_solapados(n_["fecha_liquidacion_inicial"], n_["fecha_liquidacion_final"], fi, ff)
                               for n_ in _cl.calcular_licencia_no_remunerada(ced, fi, ff).get("novedades", []))
            except Exception:
                cache[k] = ""
        return cache[k]
    if c.startswith(("LM_", "LP_", "INC.ASUM")):
        try:
            return sum(int(n_.get("dias", 0) or 0) for n_ in _pdf_novedades_incap(ced, fi, ff, cache)
                       if (str(n_.get("codigo_concepto", "")) + "_" + str(n_.get("codigo_ausencia", ""))).upper() == c) or ""
        except Exception:
            return ""
    if c.startswith("PR_"):
        k = (ced, "PR")
        if k not in cache:
            try:
                cache[k] = _pdf_buscar_dias(_cl.calcular_permiso_remunerado(ced, fi, ff))
            except Exception:
                cache[k] = ""
        return cache[k]
    if c == "LPL":
        return _pdf_dias_luto(ced, fi, ff, cache) or ""
    if c in ("PTS", "SALUD_EMP", "PENSION_EMP", "FSP") or c.startswith("RETENCION"):
        return _pdf_sumar_luto(dias_base, ced, fi, ff, cache)
    if c == "AB" or c in ("PTN", "RPC", "PS", "PN"):
        return dias_base
    if c in ("BSP", "VAC", "BD"):
        k = (ced, c)
        if k not in cache:
            try:
                if c == "BSP":
                    cache[k] = _cl.calcular_bsp(ced, fi, ff).get("dias", 360)
                elif c == "BD":
                    cache[k] = _cl.calcular_bonificacion_direccion(ced, fi, ff).get("dias", "")
                else:
                    cache[k] = _pdf_buscar_dias(_cl.calcular_sueldo_vacaciones(ced, fi, ff))
            except Exception:
                cache[k] = ""
        return cache[k]
    if c in ("PV", "BR"):
        return fijos.get(c, "")
    if tipo == "DED":
        return 1
    return ""


def _pdf_retiro_del_periodo(retiro, fi, ff):
    """La fecha de retiro solo se muestra en el desprendible del mes que contiene esa fecha."""
    try:
        if retiro is None or pd.isna(retiro) or not str(retiro).strip():
            return ""
        d = pd.to_datetime(retiro).date()
    except Exception:
        return ""
    return retiro if fi <= d <= ff else ""


def generar_pdf_comprobantes(rep, periodo, cedulas_sel, usuario=""):
    from io import BytesIO
    from reportlab.lib.pagesizes import letter, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from datetime import datetime

    filas = [f for f in rep["filas"] if str(f["fijos"][5]) in cedulas_sel]
    srv, ent, extra = _pdf_datos_extra([str(f["fijos"][5]) for f in filas], periodo)
    nombre_ent = _pdf_txt(ent.iloc[0]["nombre_entidad"]).upper() if not ent.empty else ""
    logo = None
    try:
        if not ent.empty and ent.iloc[0]["logo"]:
            logo = ImageReader(BytesIO(ent.iloc[0]["logo"]))
    except Exception:
        logo = None

    AZUL = colors.HexColor("#D9E1F2")
    OSC = colors.HexColor("#1F3864")
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=landscape(letter))
    W, H = landscape(letter)
    M = 1.3 * cm
    ANCHO = W - 2 * M
    ahora = datetime.now().strftime("%d/%m/%Y %H:%M")
    fi_txt = _pdf_fecha_larga(periodo["fecha_inicial"])
    ff_txt = _pdf_fecha_larga(periodo["fecha_final"])
    TAM = 7

    def texto(x, y, s, size=TAM, bold=False, align="l", maxw=None):
        fuente = "Helvetica-Bold" if bold else "Helvetica"
        s = _pdf_txt(s)
        if maxw:
            while len(s) > 1 and c.stringWidth(s, fuente, size) > maxw:
                s = s[:-1]
        c.setFont(fuente, size)
        if align == "r":
            c.drawRightString(x, y, s)
        elif align == "c":
            c.drawCentredString(x, y, s)
        else:
            c.drawString(x, y, s)

    # columnas A..F como en el formato
    prop = [0.165, 0.17, 0.17, 0.185, 0.19, 0.12]
    cxs = [M]
    for p in prop:
        cxs.append(cxs[-1] + ANCHO * p)

    apoyo = _pdf_cargar_dias_apoyo(periodo)
    cache_dias = {}
    fi_d = pd.to_datetime(periodo["fecha_inicial"]).date()
    ff_d = pd.to_datetime(periodo["fecha_final"]).date()
    gran_d = gran_dd = 0.0
    for f in filas:
        ced = str(f["fijos"][5])
        s = srv.loc[ced] if ced in srv.index else None
        e = extra.get(ced, {})

        def g(k):
            try:
                return "" if s is None else _pdf_txt(s[k])
            except Exception:
                return ""

        y = H - M
        if logo is not None:
            try:
                c.drawImage(logo, M, y - 1.6 * cm, width=3.2 * cm, height=1.6 * cm, preserveAspectRatio=True, mask="auto")
            except Exception:
                pass
        _lineas, _act = [], ""
        for _p in nombre_ent.split():
            _try = (_act + " " + _p).strip()
            if c.stringWidth(_try, "Helvetica-Bold", 10) > ANCHO - 4 * cm and _act:
                _lineas.append(_act)
                _act = _p
            else:
                _act = _try
        _lineas.append(_act)
        for _i, _l in enumerate(_lineas[:2]):
            texto(W / 2, y - 0.6 * cm - _i * 0.5 * cm, _l, 10, True, "c")
        y -= 2.0 * cm
        c.setStrokeColor(colors.black)
        c.rect(M, y - 0.65 * cm, ANCHO, 0.65 * cm)
        texto(W / 2, y - 0.45 * cm, rep["titulo"], 10, True, "c")
        y -= 1.3 * cm
        texto(cxs[0] + 0.12 * cm, y, "PERIODO DE LIQUIDACIÓN DEL:", TAM, True)
        texto(cxs[2] + 0.12 * cm, y, fi_txt, TAM)
        texto(cxs[4] + 0.12 * cm, y, "AL:", TAM, True)
        texto(cxs[5] + 0.12 * cm, y, ff_txt, TAM)
        y -= 0.5 * cm

        nombre = (g("apellidos") + " " + g("nombres")).strip().upper()
        val_pt = val_pc = 0.0
        for clave, v in f["vals"].items():
            t = _pdf_txt(clave[2]).upper()
            if t.startswith("PRIMA T"):
                val_pt += v
            elif "COORDINACI" in t:
                val_pc += v
        enc = e.get("enc") or {}

        def ge(k):
            return _pdf_txt(enc.get(k, "")) if enc else ""

        def cod(k, v):
            return (k + ": " + v) if v else ""

        pt_et = "PRIMA TÉCNICA (" + (e.get("pct_pt", "") or "%") + ")"
        pc_et = ("PRIMA DE COORDINACIÓN (" + (e.get("pct_pc", "") or "%") + ")") if val_pc else ""
        lineas = [
            ["CÉDULA:", ced, "NOMBRE:", nombre, "FECHA INGRESO:", _pdf_fecha_larga(g("fecha_ingreso"), True)],
            ["", "", "", "", "FECHA DE RETIRO:", _pdf_fecha_larga(_pdf_retiro_del_periodo(e.get("retiro", ""), fi_d, ff_d), True)],
            ["CARGO:", g("cargo"), "CÓDIGO: " + g("codigo_cargo"), "GRADO: " + g("grado"), "ASIGNACIÓN BÁSICA:", _pdf_dinero(g("asignacion_basica"))],
            ["DEPENDENCIA:", g("dependencia"), "", "", pt_et, _pdf_dinero(val_pt) if val_pt else ""],
            ["GRUPO DE TRABAJO:", g("grupo_trabajo"), "", "", pc_et, _pdf_dinero(val_pc) if val_pc else ""],
            None,
            ["EPS:", g("eps"), "PENSIÓN:", g("fondo_pension"), "", ""],
            ["CUENTA BANCARIA:", g("numero_cuenta"), "BANCO:", g("banco"), "", ""],
            ["CORREO ELECTRÓNICO:", g("correo_institucional"), "", "", "", ""],
            None,
            ["CARGO ENCARGO:", ge("cargo"), "CÓDIGO ENCARGO: " + ge("codigo_cargo"), "GRADO ENCARGO: " + ge("grado"),
             "ASIGNACIÓN BÁSICA DE ENCARGO:", _pdf_dinero(ge("asignacion_basica"))],
            ["DEPENDENCIA ENCARGO:", ge("dependencia"), "", "", "PRIMA TÉCNICA ENCARGO (%):", ""],
            ["GRUPO DE TRABAJO ENCARGO:", ge("grupo_trabajo"), "", "", "", ""],
            None,
            ["PROCEDIMIENTO RETENCIÓN:", e.get("proc", ""), "", "", "ACUMULADOS RENTA EXENTA 25%:", _pdf_dinero(e.get("r25", ""))],
            ["PORCENTAJE DE RETENCIÓN:", e.get("pct", ""), "", "", "ACUMULADOS RENTA EXENTA 40%:", _pdf_dinero(e.get("r40", ""))],
        ]
        paso_d = 0.38 * cm
        alto = len(lineas) * paso_d + 0.2 * cm
        c.rect(M, y - alto + 0.1 * cm, ANCHO, alto)
        yy = y - 0.1 * cm
        for ln in lineas:
            if ln is not None:
                for i, sx in enumerate(ln):
                    if not _pdf_txt(sx):
                        continue
                    _j = i + 1
                    while _j < len(ln) and not _pdf_txt(ln[_j]):
                        _j += 1
                    ancho_cel = cxs[_j] - cxs[i] - 0.2 * cm
                    sx_t = _pdf_txt(sx)
                    if i in (2, 3) and sx_t.startswith(("CÓDIGO", "GRADO")) and ": " in sx_t:
                        _et, _vl = sx_t.split(": ", 1)
                        texto(cxs[i] + 0.12 * cm, yy - 0.3 * cm, _et + ":", TAM, True, "l", ancho_cel)
                        _w = c.stringWidth(_et + ": ", "Helvetica-Bold", TAM)
                        texto(cxs[i] + 0.12 * cm + _w, yy - 0.3 * cm, _vl, TAM, False, "l", ancho_cel - _w)
                    else:
                        _tam = TAM
                        if i == 0:
                            while _tam > 5.5 and c.stringWidth(sx_t, "Helvetica-Bold", _tam) > ancho_cel:
                                _tam -= 0.25
                        texto(cxs[i] + 0.12 * cm, yy - 0.3 * cm, sx_t, _tam, i in (0, 2, 4) or (i == 3 and sx_t.startswith("GRADO")), "l", ancho_cel)
            yy -= paso_d
        y = y - alto - 0.3 * cm

        # tabla de conceptos
        cx = [M, M + ANCHO * 0.08, M + ANCHO * 0.48, M + ANCHO * 0.64, M + ANCHO * 0.82, M + ANCHO]
        c.setFillColor(AZUL)
        c.rect(M, y - 0.8 * cm, ANCHO, 0.8 * cm, fill=1)
        c.setFillColor(colors.black)
        c.rect(M, y - 0.8 * cm, ANCHO, 0.8 * cm, fill=0)
        encab = ["ITEM", "NOMBRE DEL CONCEPTO", "CANTIDAD (DÍAS / CUOTAS)", "DEVENGOS", "DEDUCCIONES"]
        for i, t in enumerate(encab):
            texto((cx[i] + cx[i + 1]) / 2, y - 0.5 * cm, t, TAM, True, "c")
        y -= 0.8 * cm
        items = []
        _cero_dev, _cero_ded, _ix_cuota = set(), set(), set()
        for col in rep["dev_cols"]:
            v = f["vals"].get(col["clave"], 0.0)
            if v or col["clave"] in f["vals"]:
                _k = col["clave"]
                dias = _pdf_dias_concepto(f.get("cods", {}).get(_k, ""), _k[2], _k[3], "DEV", ced, f["fijos"][16], fi_d, ff_d, apoyo, cache_dias)
                items.append((col["header"], dias, v, 0.0))
                if not v:
                    _cero_dev.add(len(items) - 1)
        _pos_cuota = {}
        for col in rep["ded_cols"]:
            v = f["vals"].get(col["clave"], 0.0)
            if v or col["clave"] in f["vals"]:
                _k = col["clave"]
                _cod = f.get("cods", {}).get(_k, "")
                if _pdf_es_cuota(_cod, _k):
                    _n = f.get("cnt", {}).get(_k, 1) or 1
                    _kk = (_k[1], _k[2])
                    if _kk in _pos_cuota:
                        _j = _pos_cuota[_kk]
                        _h0, _d0, _dv0, _dd0 = items[_j]
                        items[_j] = (_h0, _d0 + _n, _dv0, _dd0 + v)
                    else:
                        _ix_cuota.add(len(items))
                        _pos_cuota[_kk] = len(items)
                        items.append((str(_k[2]), _n, 0.0, v))
                        if not v:
                            _cero_ded.add(len(items) - 1)
                else:
                    dias = _pdf_dias_concepto(_cod, _k[2], _k[3], "DED", ced, f["fijos"][16], fi_d, ff_d, apoyo, cache_dias)
                    items.append((col["header"] + ((" " + col["sub"].strip("-")) if col["sub"] else ""), dias, 0.0, v))
                    if not v:
                        _cero_ded.add(len(items) - 1)
        tot_d = sum(i[2] for i in items)
        tot_dd = sum(i[3] for i in items)
        gran_d += tot_d
        gran_dd += tot_dd
        paso = 0.42 * cm
        n = 0
        for _ix, (h, dias, dv, dd) in enumerate(items):
            if y - paso < M + 3.0 * cm:
                texto(W / 2, M + 1.5 * cm, "(continúa)", 7, False, "c")
                c.showPage()
                y = H - M
            n += 1
            texto((cx[0] + cx[1]) / 2, y - 0.3 * cm, str(n), TAM, False, "c")
            texto(cx[1] + 0.15 * cm, y - 0.3 * cm, h, TAM, False, "l", cx[2] - cx[1] - 0.3 * cm)
            if _pdf_txt(dias):
                try:
                    _dn = float(dias)
                    if _ix in _ix_cuota:
                        _tx = "%g Cuota" % _dn + ("s" if _dn != 1 else "")
                    else:
                        _tx = "%g D\u00eda" % _dn + ("s" if _dn != 1 else "")
                    texto((cx[2] + cx[3]) / 2, y - 0.3 * cm, _tx, TAM, False, "c")
                except Exception:
                    pass
            if dv or _ix in _cero_dev:
                texto(cx[4] - 0.2 * cm, y - 0.3 * cm, _pdf_dinero(dv) if dv else "$0", TAM, False, "r")
            if dd or _ix in _cero_ded:
                texto(cx[5] - 0.2 * cm, y - 0.3 * cm, _pdf_dinero(dd) if dd else "$0", TAM, False, "r")
            y -= paso
        c.line(M, y, M + ANCHO, y)
        c.setFillColor(AZUL)
        c.rect(M, y - 0.6 * cm, ANCHO, 0.6 * cm, fill=1)
        c.setFillColor(OSC)
        texto(cx[0] + 0.15 * cm, y - 0.42 * cm, "TOTAL", 8, True)
        texto(cx[4] - 0.2 * cm, y - 0.42 * cm, _pdf_dinero(tot_d), 8, True, "r")
        texto(cx[5] - 0.2 * cm, y - 0.42 * cm, _pdf_dinero(tot_dd), 8, True, "r")
        y -= 0.6 * cm
        c.setFillColor(AZUL)
        c.rect(M, y - 0.65 * cm, ANCHO, 0.65 * cm, fill=1)
        c.setFillColor(OSC)
        texto(cx[0] + 0.15 * cm, y - 0.45 * cm, "NETO A GIRAR", 9, True)
        texto(cx[4] - 0.2 * cm, y - 0.45 * cm, _pdf_dinero(tot_d - tot_dd), 9, True, "r")
        c.setFillColor(colors.black)
        texto(M, M + 0.5 * cm, "Fecha de generación: " + ahora, 7)
        texto(M, M + 0.1 * cm, "Generado por: " + _pdf_txt(usuario), 7)
        c.showPage()
    gran_n = len(filas)
    if gran_n:
        y = H - M
        if logo is not None:
            try:
                c.drawImage(logo, M, y - 1.6 * cm, width=3.2 * cm, height=1.6 * cm, preserveAspectRatio=True, mask="auto")
            except Exception:
                pass
        texto(W / 2, y - 0.6 * cm, nombre_ent, 10, True, "c", ANCHO - 4 * cm)
        y -= 2.0 * cm
        c.setStrokeColor(colors.black)
        c.rect(M, y - 0.65 * cm, ANCHO, 0.65 * cm)
        texto(W / 2, y - 0.45 * cm, "TOTALES - " + _pdf_txt(rep["titulo"]), 10, True, "c")
        y -= 1.5 * cm
        texto(M, y, "SERVIDORES INCLUIDOS:", 8, True)
        texto(M + 5 * cm, y, str(gran_n), 8)
        y -= 0.9 * cm
        for et, val, resaltar in (("TOTAL DEVENGOS", gran_d, False), ("TOTAL DEDUCCIONES", gran_dd, False), ("NETO A GIRAR", gran_d - gran_dd, True)):
            c.setFillColor(AZUL)
            c.rect(M, y - 0.7 * cm, ANCHO, 0.7 * cm, fill=1)
            c.setFillColor(OSC)
            texto(M + 0.3 * cm, y - 0.48 * cm, et, 9 if resaltar else 8, True)
            texto(M + ANCHO - 0.3 * cm, y - 0.48 * cm, _pdf_dinero(val), 9 if resaltar else 8, True, "r")
            c.setFillColor(colors.black)
            c.rect(M, y - 0.7 * cm, ANCHO, 0.7 * cm, fill=0)
            y -= 0.9 * cm
        texto(M, M + 0.5 * cm, "Fecha de generación: " + ahora, 7)
        texto(M, M + 0.1 * cm, "Generado por: " + _pdf_txt(usuario), 7)
        c.showPage()
    c.save()
    return buf.getvalue()


import zlib as _zlib


def _comp_limpio(v):
    try:
        if v is None or pd.isna(v):
            return ""
    except Exception:
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat", "null") else s


def _comp_bytes(rep, periodo, ceds):
    clave = (int(periodo["id"]), tuple(ceds), _zlib.crc32(repr(rep["filas"]).encode("utf-8", "ignore")))
    if st.session_state.get("_comp_clave") == clave and st.session_state.get("_comp_bytes"):
        return st.session_state["_comp_bytes"], None
    try:
        try:
            _usr = usuario_actual()
        except Exception:
            _usr = ""
        b = generar_pdf_comprobantes(rep, periodo, list(ceds), _usr)
    except ImportError:
        return b"", "Falta instalar reportlab. En CMD ejecute: pip install reportlab"
    except Exception as _e:
        return b"", "No se pudo generar el PDF: " + str(_e)
    st.session_state["_comp_clave"] = clave
    st.session_state["_comp_bytes"] = b
    return b, None


_comp_todas = [str(f["fijos"][5]) for f in rep["filas"]]
_comp_nombres = {str(f["fijos"][5]): str(f["fijos"][6]) for f in rep["filas"]}

if tipo_reporte == "Comprobantes de nómina":
    st.markdown("#### 📄 Comprobantes de nómina en PDF")
    _cn = _cl.conectar()
    _sr = pd.read_sql_query("SELECT cedula, dependencia, grupo_trabajo FROM servidores", _cn)
    _cn.close()
    _sr["cedula"] = _sr["cedula"].astype(str)
    _map_dep = {c: (_comp_limpio(d) or "(Sin dependencia)") for c, d in zip(_sr["cedula"], _sr["dependencia"])}
    _map_gru = {c: (_comp_limpio(g) or "(Sin grupo de trabajo)") for c, g in zip(_sr["cedula"], _sr["grupo_trabajo"])}
    _alc = st.radio("Generar comprobantes para", ["Todos los servidores", "Un servidor", "Por dependencia", "Por grupo de trabajo"],
                    horizontal=True, key="comp_alcance")
    _ceds = list(_comp_todas)
    _suf = ""
    if _alc == "Un servidor":
        _ops = {c + " - " + _comp_nombres[c]: c for c in _comp_todas}
        _sel = st.selectbox("Servidor", list(_ops.keys()), index=None, placeholder="Escoja un servidor", key="comp_servidor")
        _ceds = [_ops[_sel]] if _sel else []
        _suf = ("_" + _ops[_sel]) if _sel else ""
    elif _alc == "Por dependencia":
        _ops = sorted({_map_dep.get(c, "(Sin dependencia)") for c in _comp_todas})
        _sel = st.selectbox("Dependencia", _ops, index=None, placeholder="Escoja una dependencia", key="comp_dependencia")
        _ceds = [c for c in _comp_todas if _map_dep.get(c, "(Sin dependencia)") == _sel]
        _suf = "_" + re.sub(r"[^A-Za-z0-9]+", "_", _sel or "").strip("_")[:40]
    elif _alc == "Por grupo de trabajo":
        _ops = sorted({_map_gru.get(c, "(Sin grupo de trabajo)") for c in _comp_todas})
        _sel = st.selectbox("Grupo de trabajo", _ops, index=None, placeholder="Escoja un grupo", key="comp_grupo")
        _ceds = [c for c in _comp_todas if _map_gru.get(c, "(Sin grupo de trabajo)") == _sel]
        _suf = "_" + re.sub(r"[^A-Za-z0-9]+", "_", _sel or "").strip("_")[:40]
    st.caption("Servidores incluidos: " + str(len(_ceds)))
    _b, _err = _comp_bytes(rep, periodo, _ceds) if _ceds else (b"", None)
    st.download_button(
        "⬇️ Descargar PDF", data=_b,
        file_name="Comprobantes_nomina_" + str(periodo["codigo_proceso"]) + _suf + ".pdf",
        mime="application/pdf", type="primary", disabled=not _b, key="comp_descargar",
    )
    if _err:
        st.error(_err)
else:
    _b, _err = _comp_bytes(rep, periodo, _comp_todas)
    _pc2.download_button(
        "⬇️ Descargar PDF", data=_b,
        file_name="Comprobantes_nomina_" + str(periodo["codigo_proceso"]) + ".pdf",
        mime="application/pdf", type="primary", disabled=not _b, key="rep_descargar_pdf",
    )
    if _err:
        st.error(_err)
