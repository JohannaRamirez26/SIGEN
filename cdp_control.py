# -*- coding: utf-8 -*-
# Control de CDP: ejecutado por rubro (nóminas CERRADAS) y reintegros de incapacidades pagados por la EPS.
import io
import re
import sqlite3
from datetime import date

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
         "Noviembre", "Diciembre"]
TRIMESTRES = ["PRIMER TRIMESTRE", "SEGUNDO TRIMESTRE", "TERCER TRIMESTRE", "CUARTO TRIMESTRE"]

# Las prestaciones liquidadas en enero se pagan con el presupuesto del año anterior.
_VIG = ("(CASE WHEN UPPER(m.tipo_proceso) LIKE '%PRESTACI%' AND substr(m.fecha_inicial,6,2)='01' "
        "THEN CAST(substr(m.fecha_inicial,1,4) AS INTEGER)-1 ELSE CAST(substr(m.fecha_inicial,1,4) AS INTEGER) END)")

GRUPOS = [("A-01-01-01", "FACTORES SALARIALES COMUNES", "A-1-1-1-0-0"),
          ("A-01-01-03", "REMUNERACIONES NO CONSTITUTIVAS DE FACTOR SALARIAL", "A-1-1-3-0-0"),
          ("A-01-01-02", "CONTRIBUCIONES INHERENTES A LA NOMINA", "A-1-1-2-0-0")]

TITULO_SERV = "SERVICIOS PERSONALES ASOCIADOS A NÓMINA"
TITULO_CONT = "CONTRIBUCIONES INHERENTES A LA NÓMINA"


def _ar(base):
    return [base + " (ACTIVOS)", base + " (RETIRADOS)"]


# Filas independientes de cada rubro, como en el control de CDP.
HOJAS = {
    "A-01-01-01-001-001": ["SUELDOS", "INCAPACIDADES (EPS / ARL)", "LICENCIA DE MATERNIDAD/PATERNIDAD"],
    "A-01-01-01-001-003": ["PRIMA TECNICA SALARIAL"],
    "A-01-01-01-001-006": _ar("BONIFICACION POR SERVICIOS PRESTADOS"),
    "A-01-01-01-001-007": _ar("PRIMA DE SERVICIOS"),
    "A-01-01-01-001-009": _ar("PRIMA DE NAVIDAD"),
    "A-01-01-01-001-010": _ar("PRIMA DE VACACIONES"),
    "A-01-01-03-001-001": ["SUELDO DE VACACIONES"],
    "A-01-01-03-001-002": ["INDEMNIZACION DE VACACIONES"],
    "A-01-01-03-001-003": _ar("BONIFICACION ESPECIAL DE RECREACION"),
    "A-01-01-03-002": _ar("BONIFICACION DE DIRECCION"),
    "A-01-01-03-003": ["PRIMA DE COORDINACION"],
    "A-01-01-03-004": ["PRIMA TECNICA NO SALARIAL"],
    "A-01-01-02-001": ["PENSION PRIVADA", "PENSION PUBLICO"],
    "A-01-01-02-002": ["SALUD PRIVADA", "SALUD PUBLICO"],
    "A-01-01-02-003": _ar("CESANTIAS FNA"),
    "A-01-01-02-004": ["CAJAS DE COMPENSACION FAMILIAR COLSUBSIDIO"],
    "A-01-01-02-005": ["RIESGOS LABORALES POSITIVA"],
    "A-01-01-02-006": ["ICBF"],
    "A-01-01-02-007": ["SENA"],
}
# Pensión pública: servidores afiliados a estos fondos. Salud pública: servidores afiliados a estas EPS.
FONDOS_PUBLICOS = ("COLPENSIONES",)
EPS_PUBLICAS = ("ADRES",)


def _q(sql, params=()):
    con = sqlite3.connect("sigen.db")
    try:
        return con.execute(sql, params).fetchall()
    except Exception:
        return []
    finally:
        con.close()


def _qd(sql, params=()):
    con = sqlite3.connect("sigen.db")
    try:
        cur = con.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        con.close()


def preparar_tablas():
    con = sqlite3.connect("sigen.db")
    try:
        con.execute("CREATE TABLE IF NOT EXISTS cdp_reintegros (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha_pago TEXT, "
                    "fecha_registro TEXT, valor REAL, rubro TEXT, entidad TEXT, observacion TEXT, creado TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS cdp_movimientos (id INTEGER PRIMARY KEY AUTOINCREMENT, rubro TEXT, tipo TEXT, "
                    "valor REAL, fecha TEXT, observacion TEXT, creado TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS cdp_fechas (rubro TEXT PRIMARY KEY, fecha TEXT)")
        if "radicado" not in {r[1] for r in con.execute("PRAGMA table_info(cdp_movimientos)")}:
            con.execute("ALTER TABLE cdp_movimientos ADD COLUMN radicado TEXT")
        existentes = {r[1] for r in con.execute("PRAGMA table_info(cdp_reintegros)")}
        for col, tipo in (("cedula", "TEXT"), ("servidor", "TEXT"), ("inc_inicio", "TEXT"), ("inc_fin", "TEXT"),
                          ("dias_inc", "INTEGER"), ("dias_eps", "INTEGER"), ("inc_ref", "TEXT"),
                          ("pago_completo", "INTEGER")):
            if col not in existentes:
                con.execute("ALTER TABLE cdp_reintegros ADD COLUMN %s %s" % (col, tipo))
        con.commit()
    finally:
        con.close()


def lista_rubros():
    return [(str(r).strip(), str(d or "")) for r, d in _q("SELECT rubro, descripcion FROM integracion_rubros ORDER BY rubro")]


def rubro_salarios():
    rubros = lista_rubros()
    for r, d in rubros:
        if r == "A-01-01-01-001-001":
            return r
    for r, d in rubros:
        if "SUELDO" in d.upper() and "VACAC" not in d.upper():
            return r
    return rubros[0][0] if rubros else ""


# ---------- servidores e incapacidades (formulario de reintegros) ----------
def servidores():
    return [{"cedula": str(c).strip(), "nombre": " ".join(str(n or "").split()), "eps": str(e or "").strip()}
            for c, n, e in _q("SELECT cedula, TRIM(COALESCE(nombres,'') || ' ' || COALESCE(apellidos,'')), COALESCE(eps,'') "
                              "FROM servidores ORDER BY nombres, apellidos")]


def lista_eps():
    return sorted({str(e).strip() for (e,) in _q("SELECT DISTINCT eps FROM servidores WHERE eps IS NOT NULL AND TRIM(eps)<>''")})


def incapacidades(cedula):
    return _qd("SELECT id, fecha_inicial, fecha_final, dias_calendario, codigo_ausencia FROM ausencias_laborales "
               "WHERE cedula=? AND ausencia_tipo='Incapacidad' ORDER BY fecha_inicial DESC", (str(cedula),))


def _s(x):
    if x is None or (isinstance(x, float) and x != x):
        return ""
    s = str(x).strip()
    return "" if s.lower() in ("none", "nan") else s


def a_numero(texto):
    # "$ 1.234.567" -> 1234567.0
    s = re.sub(r"[^\d]", "", str(texto or ""))
    return float(s) if s else 0.0


def a_pesos(v):
    try:
        v = float(v)
    except Exception:
        return ""
    return "$ " + "{:,.0f}".format(v).replace(",", ".") if abs(v) > 0.5 else ""


def movimientos(vig):
    preparar_tablas()
    return _qd("SELECT id, rubro, tipo, valor, fecha, observacion, radicado FROM cdp_movimientos WHERE substr(fecha,1,4)=? "
               "ORDER BY fecha, id", (str(int(vig)),))


def _totales(r, hasta=None):
    # Valor total del CDP = inicial + adiciones - liberaciones (hasta la fecha indicada, si se da).
    r["adic"] = sum(v for f, t, v in r["movs"] if t == "Adición" and (hasta is None or f <= hasta))
    r["lib"] = sum(v for f, t, v in r["movs"] if t == "Liberación" and (hasta is None or f <= hasta))
    r["valor"] = r["inicial"] + r["adic"] - r["lib"]


def pagos_incapacidad(cedula):
    # {referencia de la incapacidad: (número de pagos, total pagado, 1 si ya está pagada completa)}
    preparar_tablas()
    return {str(r or ""): (int(n), float(t or 0), int(comp or 0)) for r, n, t, comp in _q(
        "SELECT inc_ref, COUNT(*), SUM(valor), MAX(COALESCE(pago_completo,0)) FROM cdp_reintegros WHERE cedula=? "
        "AND inc_ref IS NOT NULL GROUP BY inc_ref", (str(cedula),))}


def reintegros(vig):
    preparar_tablas()
    return _qd("SELECT id, fecha_pago, fecha_registro, valor, rubro, entidad, observacion, cedula, servidor, inc_inicio, "
               "inc_fin, dias_inc, dias_eps, inc_ref, pago_completo FROM cdp_reintegros WHERE substr(fecha_registro,1,4)=? "
               "ORDER BY fecha_registro, id", (str(int(vig)),))


# ---------- mapa de conceptos / retirados ----------
def _mapa_conceptos():
    # código de concepto SIGEN -> rubro (ingresos de la nómina y aportes patronales)
    cod_rubro = {str(c).strip(): str(r).strip() for c, r in _q("SELECT cod_erp, rubro FROM integracion_codigos")
                 if r not in (None, "")}
    mapa = {}
    for cs, ce in _q("SELECT codigo_sigen, MIN(cod_erp) FROM integracion_conceptos WHERE tipo_transaccion='I' GROUP BY codigo_sigen"):
        mapa[str(cs).strip()] = cod_rubro.get(str(ce).strip(), "")
    for cs, ci in _q("SELECT codigo_sigen, cod_i FROM integracion_patronales"):
        mapa[str(cs).strip()] = cod_rubro.get(str(ci).strip(), "")
    return mapa


def _eventos():
    ev = {}
    for ced, tipo, f in _q("SELECT cedula, tipo_movimiento, fecha_posesion FROM vinculaciones ORDER BY fecha_posesion"):
        ev.setdefault(str(ced).strip(), []).append((str(f or "")[:10], str(tipo or "")))
    return ev


def _retirado(ev, ced, corte):
    # Está retirado si su último movimiento hasta el corte del periodo es un Retiro.
    ultimo = None
    for f, tipo in ev.get(ced, []):
        if f and f <= corte:
            ultimo = tipo
    return ultimo == "Retiro"


def _hoja(rubro, nombre, retirado, fondo, eps):
    hs = HOJAS.get(rubro)
    if not hs:
        return None
    if len(hs) == 1:
        return hs[0]
    if hs[0].endswith("(ACTIVOS)"):
        return hs[1] if retirado else hs[0]
    n = (nombre or "").upper()
    if rubro == "A-01-01-01-001-001":
        # SUELDOS incluye permisos remunerados, incapacidades asumidas por la entidad y licencias por luto.
        if "INCAPAC" in n and ("EPS" in n or "ARL" in n):
            return hs[1]
        if "MATERN" in n or "PATERN" in n:
            return hs[2]
        return hs[0]
    if rubro == "A-01-01-02-001":
        return hs[1] if any(x in (fondo or "").upper() for x in FONDOS_PUBLICOS) else hs[0]
    if rubro == "A-01-01-02-002":
        return hs[1] if any(x in (eps or "").upper() for x in EPS_PUBLICAS) else hs[0]
    return hs[0]


def anios_vigencia(hoy_anio):
    anios = {hoy_anio}
    for (a,) in _q("SELECT DISTINCT " + _VIG + " FROM mes_liquidar m WHERE m.fecha_inicial IS NOT NULL "
                   "AND EXISTS (SELECT 1 FROM nomina_liquidada n WHERE n.periodo_id=m.id)"):
        try:
            if a is not None and int(a) <= hoy_anio:
                anios.add(int(a))
        except Exception:
            pass
    return sorted(anios, reverse=True)


def _fin_mes(anio, mes):
    ult = [31, 29 if anio % 4 == 0 and (anio % 100 != 0 or anio % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mes - 1]
    return "%04d-%02d-%02d" % (anio, mes, ult)


def construir(vig):
    # Devuelve {"columnas": [...], "rubros": [...]} con el valor de cada rubro (y de sus filas) en cada columna.
    vig = int(vig)
    preparar_tablas()
    mapa = _mapa_conceptos()
    nombres = {str(c).strip(): str(n or "") for c, n in _q("SELECT codigo, nombre FROM conceptos_nomina")}
    devengos = {str(c).strip() for (c,) in _q("SELECT codigo FROM conceptos_nomina WHERE tipo='Devengo'")}
    ev = _eventos()
    afil = {str(c).strip(): (str(e or ""), str(f or "")) for c, e, f in _q("SELECT cedula, eps, fondo_pension FROM servidores")}
    rubros = {}

    def rub(k, desc="", cdp="", valor=0.0):
        if k not in rubros:
            rubros[k] = {"rubro": k, "desc": desc, "cdp": cdp, "valor": valor, "inicial": valor, "adic": 0.0, "lib": 0.0,
                         "fecha": "", "movs": [], "v": {},
                         "hojas": {h: {} for h in HOJAS.get(k, [])}}
        return rubros[k]

    def sumar(r, hoja, clave, val):
        r["v"][clave] = r["v"].get(clave, 0.0) + val
        if hoja and hoja in r["hojas"]:
            r["hojas"][hoja][clave] = r["hojas"][hoja].get(clave, 0.0) + val

    for r, d, c, v in _q("SELECT rubro, COALESCE(descripcion,''), COALESCE(cdp,''), COALESCE(valor_cdp,0) FROM integracion_rubros"):
        rub(str(r).strip(), str(d), str(c), float(v or 0))
    for rb, fch in _q("SELECT rubro, fecha FROM cdp_fechas"):
        if str(rb).strip() in rubros:
            rubros[str(rb).strip()]["fecha"] = str(fch or "")
    for m in movimientos(vig):
        rb = str(m["rubro"]).strip()
        if rb in rubros:
            rubros[rb]["movs"].append((str(m["fecha"] or "")[:10], m["tipo"], float(m["valor"] or 0)))
    for r in rubros.values():
        _totales(r)

    periodos = _q("SELECT m.id, m.nombre_proceso, m.fecha_final, m.fecha_inicial FROM mes_liquidar m "
                  "WHERE m.estado='Cerrado' AND " + _VIG + "=? ORDER BY m.fecha_final, m.id", (vig,))
    cols = []
    usados = set()
    cxp_pids = set()
    corte = {}
    tipos = {pid: str(tp or "").upper() for pid, tp in _q("SELECT id, tipo_proceso FROM mes_liquidar")}
    for pid, nom, ff, fi in periodos:
        f = str(ff or fi or "")
        corte[pid] = f[:10]
        try:
            mes = int(f[5:7])
            if int(f[:4]) != vig:
                cxp_pids.add(pid)
                continue
        except Exception:
            mes = 12
        titulo = str(nom or "").strip() or ("Periodo %s" % pid)
        if titulo.upper() in usados:
            titulo += " (%s)" % pid
        usados.add(titulo.upper())
        cols.append({"clave": "p%s" % pid, "titulo": titulo.upper(), "mes": mes, "tipo": "nomina", "pid": pid,
                     "fecha": f[:10] if len(f) >= 10 else _fin_mes(vig, mes)})

    if cxp_pids:
        # Lo liquidado el año siguiente con presupuesto de esta vigencia (prestaciones de enero) va en Cuentas por pagar.
        cols.append({"clave": "cxp", "titulo": "CUENTAS POR PAGAR", "mes": 12, "tipo": "cxp", "fecha": _fin_mes(vig, 12)})

    for pid, cod, ced, val in _q("SELECT n.periodo_id, n.codigo_concepto, n.cedula, SUM(n.valor) FROM nomina_liquidada n "
                                 "JOIN mes_liquidar m ON m.id=n.periodo_id WHERE m.estado='Cerrado' AND " + _VIG + "=? "
                                 "GROUP BY n.periodo_id, n.codigo_concepto, n.cedula", (vig,)):
        cod = str(cod).strip()
        if cod in mapa:
            k = mapa[cod]
        elif cod in devengos:
            k = ""
        else:
            continue
        r = rub(k or "Sin rubro", "Concepto sin rubro en Códigos ERP" if not k else "No está en Rubros y CDP")
        ced = str(ced).strip()
        eps, fondo = afil.get(ced, ("", ""))
        # RETIRADOS: servidor retirado cuyo pago sale en un proceso de prestaciones sociales
        retirado = "PRESTACI" in tipos.get(pid, "") and _retirado(ev, ced, corte.get(pid, ""))
        hoja = _hoja(r["rubro"], nombres.get(cod, ""), retirado, fondo, eps)
        clave = "cxp" if pid in cxp_pids else "p%s" % pid
        sumar(r, hoja, clave, float(val or 0))

    salarios = rubro_salarios()
    meses_reint = {}
    for x in reintegros(vig):
        fr = str(x["fecha_registro"] or "")
        try:
            mes = int(fr[5:7])
        except Exception:
            continue
        meses_reint[mes] = max(meses_reint.get(mes, ""), fr[:10])
        r = rub(str(x["rubro"] or salarios).strip() or salarios or "Sin rubro", "No está en Rubros y CDP")
        hs = HOJAS.get(r["rubro"])
        hoja = None
        if hs:
            hoja = next((h for h in hs if h.startswith("INCAPACIDADES")), hs[0])
        sumar(r, hoja, "r%d" % mes, -float(x["valor"] or 0))   # el reintegro aumenta el saldo del rubro

    columnas = []
    trim_con_datos = {(c["mes"] - 1) // 3 for c in cols} | {(m - 1) // 3 for m in meses_reint}
    for m in range(1, 13):
        columnas += [c for c in cols if c["mes"] == m]
        if not any(c["mes"] == m for c in cols) and m not in meses_reint and (m - 1) // 3 in trim_con_datos:
            columnas.append({"clave": "m%d" % m, "titulo": "%s - SIN LIQUIDACIÓN" % MESES[m - 1].upper(), "mes": m,
                             "tipo": "vacio", "fecha": _fin_mes(vig, m)})
        if m in meses_reint:
            columnas.append({"clave": "r%d" % m, "titulo": "REGISTRO REINTEGROS INCAPACIDADES EN %s" % MESES[m - 1].upper(),
                             "mes": m, "tipo": "reintegro", "fecha": meses_reint[m]})
    lista = []
    for k, r in sorted(rubros.items(), key=lambda x: (x[0] == "Sin rubro", x[0])):
        r["ejec"] = sum(r["v"].values())
        r["acum"] = r["ejec"]
        if r["valor"] > 0 or abs(r["ejec"]) > 0.5:
            lista.append(r)
    return {"columnas": columnas, "rubros": lista, "rango": None}


def aplicar_rango(datos, desde, hasta):
    # Reporte por fechas: solo las columnas cuya fecha cae entre desde y hasta.
    # El saldo por ejecutar se calcula con lo ejecutado acumulado desde enero hasta la fecha final.
    d1, d2 = str(desde), str(hasta)
    todas = datos["columnas"]
    en = [c for c in todas if d1 <= c["fecha"] <= d2]
    hasta_ok = {c["clave"] for c in todas if c["fecha"] <= d2}
    rubros = []
    for r in datos["rubros"]:
        n = dict(r)
        _totales(n, d2)
        n["acum"] = sum(v for k, v in r["v"].items() if k in hasta_ok)
        rubros.append(n)
    return {"columnas": en, "rubros": rubros, "rango": (d1, d2)}


def resumen_rubros(vig):
    return [{"rubro": r["rubro"], "desc": r["desc"], "cdp": r["cdp"], "valor": r["valor"], "ejec": r["ejec"]}
            for r in construir(vig)["rubros"]]


def filas_reporte(datos):
    # Filas del reporte: títulos, grupos, rubros con sus filas independientes, totales por bloque y total general.
    claves = [c["clave"] for c in datos["columnas"]]

    def ejec_de(v):
        return sum(v.get(k, 0.0) for k in claves)

    def agg(rs):
        v = {k: sum(r["v"].get(k, 0.0) for r in rs) for k in claves}
        valor = sum(r["valor"] for r in rs)
        acum = sum(r.get("acum", r["ejec"]) for r in rs)
        return {"valor": valor, "inicial": sum(r["inicial"] for r in rs), "adic": sum(r["adic"] for r in rs),
                "lib": sum(r["lib"] for r in rs), "v": v, "ejec": sum(v.values()), "acum": acum, "saldo": valor - acum}

    def fila(tipo, rubro, desc, cdp, d):
        f = {"tipo": tipo, "rubro": rubro, "desc": desc, "cdp": cdp, "fecha": ""}
        f.update(d)
        return f

    def vacia():
        return {"valor": None, "inicial": None, "adic": None, "lib": None, "v": {}, "ejec": None, "acum": None, "saldo": None}

    filas = []
    grupos_rs = {}
    usados = set()
    for pref, nombre, cod in GRUPOS:
        rs = [r for r in datos["rubros"] if r["rubro"].startswith(pref)]
        usados.update(id(r) for r in rs)
        grupos_rs[pref] = rs
    otros = [r for r in datos["rubros"] if id(r) not in usados]

    def rubro_filas(r):
        d = agg([r])
        d["fecha"] = r["fecha"]
        filas.append(fila("rubro", r["rubro"], r["desc"], r["cdp"], d))
        for h, vh in r["hojas"].items():
            filas.append(fila("hoja", "", h, "", {"valor": None, "inicial": None, "adic": None, "lib": None, "v": dict(vh), "ejec": ejec_de(vh), "acum": None, "saldo": None}))

    def grupo(g):
        pref, nombre, cod = g
        filas.append(fila("grupo", cod, nombre, "", agg(grupos_rs[pref])))
        for r in grupos_rs[pref]:
            rubro_filas(r)

    filas.append(fila("titulo", "", TITULO_SERV, "", vacia()))
    grupo(GRUPOS[0])
    grupo(GRUPOS[1])
    filas.append(fila("subtotal", "", "TOTAL " + TITULO_SERV, "", agg(grupos_rs[GRUPOS[0][0]] + grupos_rs[GRUPOS[1][0]])))
    filas.append(fila("titulo", "", TITULO_CONT, "", vacia()))
    grupo(GRUPOS[2])
    filas.append(fila("subtotal", "", "TOTAL " + TITULO_CONT, "", agg(grupos_rs[GRUPOS[2][0]])))
    if otros:
        filas.append(fila("titulo", "", "OTROS RUBROS", "", vacia()))
        for r in otros:
            rubro_filas(r)
        filas.append(fila("subtotal", "", "TOTAL OTROS RUBROS", "", agg(otros)))
    filas.append(fila("total", "", "TOTAL", "", agg(datos["rubros"])))
    return filas


def a_fecha(txt):
    # "30/10/2026" o "2026-10-30" -> "2026-10-30"; "" si está vacío; None si no es una fecha válida
    s = str(txt or "").strip()
    if not s or s.lower() in ("none", "nan"):
        return ""
    import datetime as _dt
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return _dt.datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).strftime("%Y-%m-%d")
        except Exception:
            pass
    return None


def _fmt_fecha(s):
    s = str(s)
    return "%s/%s/%s" % (s[8:10], s[5:7], s[:4])


QCOL = ["1B3F8F", "2E7D32", "B26A00", "6A1B9A"]
QTINT = ["E8EEFA", "E8F5E9", "FFF3E0", "F3E5F5"]


def excel_bytes(datos, vig):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L

    filas = filas_reporte(datos)
    cols = datos["columnas"]
    rango = datos.get("rango")
    nC = len(cols)
    wb = Workbook()
    ws = wb.active
    ws.title = "EJEC. PPTA %s" % vig
    azul = PatternFill("solid", fgColor="1B3F8F")
    gris = PatternFill("solid", fgColor="E6EDF7")
    borde = Side(style="thin", color="BFC9D9")
    fmt = '#,##0;[Red]-#,##0'
    blanco = Font(bold=True, color="FFFFFF")
    # columnas: A rubro, B concepto, C CDP, D fecha, E inicial, F adiciones, G liberaciones, H valor total, luego una por periodo
    cI, cA, cL, cV, p0 = 5, 6, 7, 8, 9
    cE = p0 + nC
    cAc = cE + 1 if rango else None
    cS = (cAc or cE) + 1
    enc = ["RUBRO", "CONCEPTO", "CDP ADRES", "FECHA CDP", "VALOR INICIAL CDP", "ADICIONES", "LIBERACIONES", "VALOR TOTAL DE CDP"] + \
          [c["titulo"] for c in cols] + ["TOTAL VALOR EJECUTADO"]
    if rango:
        enc.append("EJECUTADO ACUMULADO AL %s" % _fmt_fecha(rango[1]))
    enc.append("VALOR POR EJECUTAR O LIBERAR")
    titulo = "CONTROL DE CDP - EJECUCION PRESUPUESTAL VIGENCIA %s" % vig
    if rango:
        titulo += " - REPORTE DEL %s AL %s" % (_fmt_fecha(rango[0]), _fmt_fecha(rango[1]))
    ws.cell(1, 1, titulo).font = Font(bold=True, size=13)
    # cada trimestre con su color: encabezado combinado, columnas con tinte y línea gruesa al iniciar el trimestre
    colq = {p0 + i: (c["mes"] - 1) // 3 for i, c in enumerate(cols)}
    rango_q = {}
    for j, q in colq.items():
        a_, b_ = rango_q.get(q, (j, j))
        rango_q[q] = (a_, j)
    for q, (a_, b_) in rango_q.items():
        fq = PatternFill("solid", fgColor=QCOL[q])
        for j in range(a_, b_ + 1):
            ws.cell(2, j).fill = fq
        ws.cell(2, a_, TRIMESTRES[q] + " %s" % vig)
        if b_ > a_:
            ws.merge_cells(start_row=2, start_column=a_, end_row=2, end_column=b_)
        ws.cell(2, a_).font = blanco
        ws.cell(2, a_).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 32
    for j, t in enumerate(enc, 1):
        cell = ws.cell(3, j, t)
        cell.font = blanco
        cell.fill = PatternFill("solid", fgColor=QCOL[colq[j]]) if j in colq else azul
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[3].height = 62

    # qué filas se suman en cada fila (para dejar fórmulas)
    hijos = {}
    bloque_g, bloque_r, subtotales = [], [], []
    cur_g = cur_r = None
    for i, f in enumerate(filas):
        t = f["tipo"]
        if t == "titulo":
            bloque_g, bloque_r, cur_g = [], [], None
        elif t == "grupo":
            cur_g = i
            hijos[i] = []
            bloque_g.append(i)
        elif t == "rubro":
            cur_r = i
            hijos[i] = []
            if cur_g is not None:
                hijos[cur_g].append(i)
            else:
                bloque_r.append(i)
        elif t == "hoja":
            hijos[cur_r].append(i)
        elif t == "subtotal":
            hijos[i] = list(bloque_g) if bloque_g else list(bloque_r)
            subtotales.append(i)
            cur_g = None
        elif t == "total":
            hijos[i] = list(subtotales)

    def ref(j, i):
        return "%s%d" % (L(j), 4 + i)

    def suma(j, kids):
        return "=" + "+".join(ref(j, k) for k in kids)

    for i, f in enumerate(filas):
        n = 4 + i
        t = f["tipo"]
        ws.cell(n, 1, f["rubro"])
        ws.cell(n, 2, f["desc"])
        ws.cell(n, 3, f["cdp"])
        ws.cell(n, 4, _fmt_fecha(f["fecha"]) if f["fecha"] else "")
        kids = hijos.get(i)
        if t != "titulo":
            if t == "hoja":
                for jj, c in enumerate(cols):
                    ws.cell(n, p0 + jj, f["v"].get(c["clave"], 0))
            else:
                agg = t in ("grupo", "subtotal", "total")
                for j, k in ((cI, "inicial"), (cA, "adic"), (cL, "lib")):
                    ws.cell(n, j, suma(j, kids) if agg and kids else f[k])
                ws.cell(n, cV, "=%s+%s-%s" % (ref(cI, i), ref(cA, i), ref(cL, i)))
                for jj, c in enumerate(cols):
                    j = p0 + jj
                    ws.cell(n, j, suma(j, kids) if kids else f["v"].get(c["clave"], 0))
            ws.cell(n, cE, "=SUM(%s:%s)" % (ref(p0, i), ref(p0 + nC - 1, i)) if nC else 0)
            if t != "hoja":
                if rango:
                    ws.cell(n, cAc, suma(cAc, kids) if t in ("grupo", "subtotal", "total") and kids else f["acum"])
                ws.cell(n, cS, "=%s-%s" % (ref(cV, i), ref(cAc or cE, i)))
        for j in range(1, len(enc) + 1):
            cell = ws.cell(n, j)
            if j >= 5:
                cell.number_format = fmt
            if t == "titulo":
                cell.font = blanco
                cell.fill = azul
            elif t in ("grupo", "subtotal", "total"):
                cell.font = Font(bold=True)
                cell.fill = gris
            elif t == "hoja":
                cell.font = Font(italic=True, color="555555")
                if j == 2:
                    cell.alignment = Alignment(indent=2)
            else:
                cell.font = Font(bold=True)
            if j in colq and t in ("rubro", "hoja"):
                cell.fill = PatternFill("solid", fgColor=QTINT[colq[j]])
            ini_q = j in colq and (j - 1 not in colq or colq[j - 1] != colq[j])
            cell.border = Border(bottom=borde, left=Side(style="medium", color=QCOL[colq[j]]) if ini_q else Side())
    # Tabla con líneas: todas las celdas con borde, meses con línea negra gruesa, trimestres con línea más gruesa y marco exterior
    nC_tot = len(enc)
    ult = 3 + len(filas)
    gris_l = Side(style="thin", color="7F7F7F")
    for j in range(1, nC_tot + 1):
        if j not in colq:
            ws.cell(2, j, enc[j - 1])
            ws.merge_cells(start_row=2, start_column=j, end_row=3, end_column=j)
            ws.cell(2, j).font = blanco
            ws.cell(2, j).fill = azul
            ws.cell(2, j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r_ in range(2, ult + 1):
        for j in range(1, nC_tot + 1):
            ini_q = j in colq and (j - 1 not in colq or colq[j - 1] != colq[j])
            if j in colq:
                izq = Side(style="thick" if ini_q else "medium", color="000000")
                der = Side(style="medium", color="000000")
            else:
                izq = der = gris_l
            if j == 1:
                izq = Side(style="medium", color="000000")
            if j == nC_tot:
                der = Side(style="medium", color="000000")
            arr = Side(style="medium", color="000000") if r_ in (2, 3) or r_ == 2 else gris_l
            aba = Side(style="medium", color="000000") if r_ in (3, ult) else gris_l
            if r_ == 2:
                aba = Side(style="medium", color="000000") if j not in colq else gris_l
            ws.cell(r_, j).border = Border(left=izq, right=der, top=arr, bottom=aba)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 58
    ws.column_dimensions["C"].width = 11
    ws.column_dimensions["D"].width = 13
    for j in range(5, len(enc) + 1):
        ws.column_dimensions[L(j)].width = 19

    # Resumen trimestral por rubro (fórmulas sobre la hoja principal)
    w2 = wb.create_sheet("RESUMEN TRIMESTRAL")
    enc2 = ["RUBRO", "CONCEPTO"] + [t + " %s" % vig for t in TRIMESTRES] + ["TOTAL EJECUTADO %s" % vig]
    for j, t in enumerate(enc2, 1):
        cell = w2.cell(1, j, t)
        cell.font = blanco
        cell.fill = PatternFill("solid", fgColor=QCOL[j - 3]) if 3 <= j <= 6 else azul
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    hoja1 = "'%s'" % ws.title
    qcols = [[], [], [], []]
    for jj, c in enumerate(cols):
        qcols[(c["mes"] - 1) // 3].append(p0 + jj)
    for i, f in enumerate(filas):
        n = 2 + i
        t = f["tipo"]
        w2.cell(n, 1, f["rubro"])
        w2.cell(n, 2, f["desc"])
        if t != "titulo":
            for q in range(4):
                if qcols[q]:
                    w2.cell(n, 3 + q, "=SUM(%s!%s:%s)" % (hoja1, ref(qcols[q][0], i), ref(qcols[q][-1], i)))
                else:
                    w2.cell(n, 3 + q, 0)
            w2.cell(n, 7, "=SUM(C%d:F%d)" % (n, n))
        for j in range(1, 8):
            cell = w2.cell(n, j)
            if j >= 3:
                cell.number_format = fmt
            if t == "titulo":
                cell.font = blanco
                cell.fill = azul
            elif t in ("grupo", "subtotal", "total"):
                cell.font = Font(bold=True)
                cell.fill = gris
            elif t == "hoja":
                cell.font = Font(italic=True, color="555555")
            else:
                cell.font = Font(bold=True)
    w2.column_dimensions["A"].width = 22
    w2.column_dimensions["B"].width = 58
    for j in range(3, 8):
        w2.column_dimensions[L(j)].width = 22
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def editor_rubros():
    # Pestaña «Rubros y CDP» de Parámetros de Nómina. Guarda en integracion_rubros (el reporte de Integración ERP lee de ahí).
    import pandas as pd
    import streamlit as st

    try:
        import integracion_erp as ie
        ie.preparar_tablas()
    except Exception:
        pass
    preparar_tablas()
    if "rub_ver" not in st.session_state:
        st.session_state["rub_ver"] = 0
    if st.session_state.get("rub_msg"):
        st.success(st.session_state.pop("rub_msg"))
    st.caption("Rubros presupuestales con su CDP y su valor. Los usan el Control de CDP y el Reporte de Integración ERP. "
               "Escriba los valores como números; al guardar quedan con puntos de miles.")
    FCOL = "Fecha del CDP (dd/mm/aaaa)"
    filas = _q("SELECT r.rubro, r.descripcion, r.cdp, r.valor_cdp, COALESCE(f.fecha,'') FROM integracion_rubros r "
               "LEFT JOIN cdp_fechas f ON f.rubro = r.rubro ORDER BY r.rubro")
    adi, lib = {}, {}
    for rb, tp, vl in _q("SELECT rubro, tipo, valor FROM cdp_movimientos"):
        dic = adi if tp == "Adición" else lib
        dic[rb] = dic.get(rb, 0) + float(vl or 0)
    df = pd.DataFrame([{"Rubro": r, "Descripción": d or "", "Número de CDP": "" if c is None else str(c), FCOL: _fmt_fecha(f) if f else "",
                        "Valor del CDP (presupuesto)": a_pesos(v), "Adiciones": a_pesos(adi.get(r, 0)),
                        "Liberaciones": a_pesos(lib.get(r, 0)),
                        "Valor total del CDP": a_pesos(float(v or 0) + adi.get(r, 0) - lib.get(r, 0))} for r, d, c, v, f in filas],
                      columns=["Rubro", "Descripción", "Número de CDP", FCOL, "Valor del CDP (presupuesto)", "Adiciones",
                               "Liberaciones", "Valor total del CDP"])
    ed = st.data_editor(df, num_rows="dynamic", width="stretch", hide_index=True, key="rubf_ed_%d" % st.session_state["rub_ver"],
                        column_config={"Rubro": st.column_config.TextColumn("Rubro"),
                                       "Descripción": st.column_config.TextColumn("Descripción", width="large"),
                                       "Número de CDP": st.column_config.TextColumn("Número de CDP"),
                                       FCOL: st.column_config.TextColumn(FCOL),
                                       "Valor del CDP (presupuesto)": st.column_config.TextColumn("Valor del CDP (presupuesto)"),
                                       "Adiciones": st.column_config.TextColumn("Adiciones", disabled=True),
                                       "Liberaciones": st.column_config.TextColumn("Liberaciones", disabled=True),
                                       "Valor total del CDP": st.column_config.TextColumn("Valor total del CDP", disabled=True)})
    st.caption("Adiciones, liberaciones y valor total vienen de Control de CDP → Adiciones y liberaciones (no se editan aquí). "
               "Valor total = valor del CDP + adiciones − liberaciones.")
    c1, c2, _ = st.columns([1, 1, 4])
    if c1.button("💾 Guardar", type="primary", key="rub_guardar"):
        malas = [_s(r["Rubro"]) for _i, r in ed.iterrows() if _s(r["Rubro"]) and a_fecha(_s(r[FCOL])) is None]
        if malas:
            st.error("La fecha del CDP no es válida en: %s. Escríbala como dd/mm/aaaa, por ejemplo 11/01/2026." % ", ".join(malas))
        else:
            con = sqlite3.connect("sigen.db")
            try:
                con.execute("DELETE FROM integracion_rubros")
                con.execute("DELETE FROM cdp_fechas")
                for _i, r in ed.iterrows():
                    rubro = _s(r["Rubro"])
                    if not rubro:
                        continue
                    con.execute("INSERT INTO integracion_rubros (rubro, descripcion, cdp, valor_cdp) VALUES (?,?,?,?)",
                                (rubro, _s(r["Descripción"]), _s(r["Número de CDP"]), a_numero(_s(r["Valor del CDP (presupuesto)"]))))
                    fch = a_fecha(_s(r[FCOL]))
                    if fch:
                        con.execute("INSERT OR REPLACE INTO cdp_fechas (rubro, fecha) VALUES (?,?)", (rubro, fch))
                con.commit()
            finally:
                con.close()
            st.session_state["rub_msg"] = "Cambios guardados correctamente."
            st.session_state["rub_ver"] += 1
            st.rerun()
    if c2.button("Cancelar", key="rub_cancelar"):
        st.session_state["rub_ver"] += 1
        st.rerun()
