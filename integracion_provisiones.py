# -*- coding: utf-8 -*-
# Integración ERP - reporte de PROVISIONES mensuales (bonificación por servicios prestados, prima de servicios,
# vacaciones, prima de vacaciones, bonificación de recreación, prima de navidad y bonificación de dirección).
import calendar
import math
import unicodedata
from datetime import date
from fractions import Fraction as F

import pandas as pd

import integracion_erp as ie

PROV_COLUMNAS = ["IDPROCESO", "FACTURA", "NUMERODOCUMENTO", "TERCERO", "BENEFICIARIOPAGO", "CAMPOGRUPO", "CONCEPTOPAGO",
                 "FECHADOCUMENTO", "FECHATRANSACCION", "TIPOPROCESO", "VALOR", "CODIGOBANCO", "CUENTABANCARIA",
                 "TIPOADMINISTRADORA", "TIPOVIGENCIA", "IDSECUENCIA", "DATAAREAID", "LINEANEGOCIO", "DESCRIPCION",
                 "CUENTABANCODESTINO"]

# (orden, clave, descripcion, id_secuencia)   El orden es el de las columnas de tu hoja de cálculo.
_SEED_PROVISIONES = [
    (1, "BSP", "PROVISION BONIFICACION SERVICOS PRESTADOS", 19),
    (2, "PS", "PROVISION PRIMA DE SERVICIOS", 22),
    (3, "VAC", "PROVISION VACACIONES", 16),
    (4, "PV", "PROVISION PRIMA DE VACACIONES", 17),
    (5, "REC", "PROVISION BONIFICACION RECREACION", 20),
    (6, "PN", "PROVISION PRIMA NAVIDAD", 18),
    (7, "DIR", "PROVISION BONIFICACION DE DIRECCION", 21),
]

_SEED_PARAMETROS_PROV = [
    ("prefijo_proceso_provisiones", "NOMPROV", "ProcessId provisiones = prefijo + MMAA (ej. NOMPROV0926)"),
    ("prefijo_factura_provisiones", "PROV-", "FACTURA provisiones = prefijo + cédula + -MMAA"),
    ("prov_data_area", "UGG", "DATAAREAID del archivo de provisiones"),
    ("prov_pct_bsp", "38", "% de la bonificación por servicios prestados sobre (salario + prima técnica)"),
    ("prov_dias_vacaciones", "22", "Días de vacaciones usados en la base de la provisión de vacaciones"),
    ("prov_dias_prima_vac", "15", "Días de prima de vacaciones"),
    ("prov_dias_recreacion", "3", "Días de bonificación de recreación"),
    ("prov_factor_direccion", "4", "Veces (salario + prima técnica) de la bonificación de dirección"),
    ("prov_cargo_direccion", "DIRECTOR GENERAL", "Cargo que genera la bonificación de dirección"),
]


def preparar_tablas(con=None):
    propia = con is None
    if propia:
        con = ie.conectar()
    ie.preparar_tablas(con)
    con.execute("CREATE TABLE IF NOT EXISTS integracion_provisiones (id INTEGER PRIMARY KEY AUTOINCREMENT, orden INTEGER, clave TEXT, descripcion TEXT, id_secuencia INTEGER)")
    if con.execute("SELECT COUNT(*) FROM integracion_provisiones").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_provisiones (orden, clave, descripcion, id_secuencia) VALUES (?,?,?,?)", _SEED_PROVISIONES)
    con.executemany("INSERT OR IGNORE INTO integracion_parametros VALUES (?,?,?)", _SEED_PARAMETROS_PROV)
    con.commit()
    if propia:
        con.close()


# ---------------- cálculo (fórmulas de la hoja de provisiones) ----------------
def _rnd(x):
    # ROUND(x;0) de Excel: la mitad se aproxima hacia arriba
    x = F(x)
    s = 1 if x >= 0 else -1
    return s * math.floor(abs(x) + F(1, 2))


def calcular_provision(salario, prima_tecnica, cargo, dias, pct_bsp=38, d_vac=22, d_pv=15, d_rec=3, f_dir=4, cargo_dir="DIRECTOR GENERAL"):
    H, I = F(salario), F(prima_tecnica)
    J = _rnd((H + I) * F(pct_bsp) / 100)                       # bonificación por servicios prestados
    K = _rnd((H + I + F(J, 12)) / 2)                           # prima de servicios
    base = _rnd(H + I + F(J, 12) + F(K, 12))
    L = _rnd(F(base, 30) * d_vac)                              # vacaciones
    M = _rnd(F(base, 30) * d_pv)                               # prima de vacaciones
    N = _rnd(H / 30 * d_rec)                                   # bonificación de recreación
    O = _rnd(H + I + F(J, 12) + F(K, 12) + F(M, 12))           # prima de navidad
    P = (H + I) * f_dir if str(cargo or "").strip().upper() == str(cargo_dir).strip().upper() else 0
    Q = F(dias)

    def mensual(b):
        return _rnd(F(b, 12) / 30 * Q)
    return {"BSP": mensual(J), "PS": mensual(K), "VAC": mensual(L), "PV": mensual(M), "REC": mensual(N), "PN": mensual(O),
            "DIR": 0 if dias < 30 else mensual(P),
            "_f": {"BSP": J, "PS": K, "VAC": L, "PV": M, "REC": N, "PN": O, "DIR": int(P)}}


# ---------------- días del mes (siempre 30, salvo ingreso, retiro o licencia no remunerada) ----------------
def _fecha(x):
    try:
        d = pd.to_datetime(str(x).strip(), errors="coerce")
        return None if pd.isna(d) else d.date()
    except Exception:
        return None


def _sin_tildes(t):
    return unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode("ascii").lower().strip()


def dias_provision(anio, mes, ingreso=None, retiro=None, licencias=()):
    ultimo = calendar.monthrange(anio, mes)[1]
    ini, fin = date(anio, mes, 1), date(anio, mes, ultimo)

    def rango(d1, d2):
        # días comerciales (1..30) cubiertos por los días calendario d1..d2; el último día del mes cubre hasta el 30
        out = set()
        for d in range(max(d1, 1), min(d2, ultimo) + 1):
            if d == ultimo:
                out.update(range(d, 31))
            elif d <= 30:
                out.add(d)
        return out
    activos = set(range(1, 31))
    if ingreso:
        if ingreso > fin:
            return 0
        if ingreso > ini:
            activos -= rango(1, ingreso.day - 1)
    if retiro:
        if retiro < ini:
            return 0
        if retiro < fin:
            activos -= rango(retiro.day + 1, ultimo)
    for a, b in licencias:
        if a and b and a <= fin and b >= ini:
            activos -= rango(max(a, ini).day, min(b, fin).day)
    return len(activos)


def calcular_servidores(periodo_id):
    # Calcula las provisiones de todos los servidores del mes del periodo.
    # Devuelve (filas, ctx). Cada fila trae datos del servidor, factores, días y provisiones.
    con = ie.conectar()
    preparar_tablas(con)
    par = {r[0]: r[1] for r in con.execute("SELECT clave, valor FROM integracion_parametros")}
    per = con.execute("SELECT id, fecha_final FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    ff = pd.to_datetime(per[1]).date()
    anio, mes = ff.year, ff.month
    ini_mes = date(anio, mes, 1)
    fin_mes = date(anio, mes, calendar.monthrange(anio, mes)[1])
    srv = pd.read_sql_query("SELECT cedula, nombres, apellidos, cargo, codigo_cargo, grado, asignacion_basica, fecha_ingreso FROM servidores", con)
    nov = con.execute("SELECT cedula, concepto, fecha_inicial, fecha_final, valor FROM novedades_periodicas").fetchall()
    try:
        vinc = con.execute("SELECT cedula, tipo_movimiento, ultimo_dia_laborado, fecha_efectos_fiscales, fecha_posesion FROM vinculaciones").fetchall()
    except Exception:
        vinc = []
    try:
        aus = con.execute("SELECT cedula, ausencia_tipo, ausencia_subtipo, fecha_inicial, fecha_final FROM ausencias_laborales").fetchall()
    except Exception:
        aus = []
    con.close()

    # prima técnica salarial vigente en el mes (valor completo)
    pts = {}
    for ced, conc, fi, fn, val in nov:
        if _sin_tildes(conc) != "prima tecnica salarial":
            continue
        a, b = _fecha(fi), _fecha(fn)
        if a and a > fin_mes:
            continue
        if b and b < ini_mes:
            continue
        try:
            v = float(val)
        except Exception:
            v = 0
        pts[str(ced)] = pts.get(str(ced), 0) + v
    retiros = {}
    for ced, tipo, ult, efe, pos in vinc:
        if _sin_tildes(tipo).startswith("retiro"):
            d = _fecha(ult) or _fecha(efe) or _fecha(pos)
            if d and (str(ced) not in retiros or d > retiros[str(ced)]):
                retiros[str(ced)] = d
    licencias = {}
    for ced, tipo, sub, fi, fn in aus:
        if "no remunerada" in _sin_tildes(tipo) or "no remunerada" in _sin_tildes(sub):
            licencias.setdefault(str(ced), []).append((_fecha(fi), _fecha(fn)))

    srv["cedula"] = srv["cedula"].astype(str)
    cargo_dir = par.get("prov_cargo_direccion", "DIRECTOR GENERAL")
    filas = []
    for _, r in srv.iterrows():
        ced = r["cedula"]
        try:
            salario = _rnd(float(r["asignacion_basica"]))
        except Exception:
            salario = 0
        if salario == 0:
            continue
        ingreso = _fecha(r["fecha_ingreso"])
        retiro = retiros.get(ced)
        lic = licencias.get(ced, ())
        dias = dias_provision(anio, mes, ingreso, retiro, lic)
        # con 0 días solo se muestra a quien salió o tuvo licencia en el mes (no a quien aún no ingresa ni a quien ya salió)
        toca_mes = bool((retiro and ini_mes <= retiro <= fin_mes) or any(a and b and a <= fin_mes and b >= ini_mes for a, b in lic))
        if dias == 0 and not toca_mes:
            continue
        valores = calcular_provision(
            salario, _rnd(pts.get(ced, 0)), r["cargo"], dias,
            ie._num(par.get("prov_pct_bsp"), 38), ie._num(par.get("prov_dias_vacaciones"), 22),
            ie._num(par.get("prov_dias_prima_vac"), 15), ie._num(par.get("prov_dias_recreacion"), 3),
            ie._num(par.get("prov_factor_direccion"), 4), cargo_dir)
        filas.append({"cedula": ced, "nombre": (ie._t(r["apellidos"]) + " " + ie._t(r["nombres"])).strip().upper(),
                      "cargo": ie._t(r["cargo"]), "codigo": ie._t(r["codigo_cargo"]), "grado": ie._t(r["grado"]),
                      "salario": salario, "pts": _rnd(pts.get(ced, 0)), "dias": dias,
                      "factores": valores.pop("_f"), "prov": valores})
    filas.sort(key=lambda f: (ie._orden_nombre(f["nombre"]), f["cedula"]))
    for n, f in enumerate(filas, start=1):
        f["item"] = n
    return filas, {"par": par, "anio": anio, "mes": mes}


def generar_reporte_provisiones(periodo_id, fecha_trans=None):
    # Devuelve (DataFrame, avisos, resumen)
    calculados, ctx = calcular_servidores(periodo_id)
    par, anio, mes = ctx["par"], ctx["anio"], ctx["mes"]
    con = ie.conectar()
    conceptos = con.execute("SELECT clave, descripcion, id_secuencia FROM integracion_provisiones ORDER BY orden, id").fetchall()
    _est_cierre = con.execute("SELECT estado FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    enviados = [str(r[0]) for r in con.execute("SELECT process_id FROM integracion_envios")]
    con.close()
    mmaa = "{:02d}{:02d}".format(mes, anio % 100)
    base = par.get("prefijo_proceso_provisiones", "NOMPROV") + mmaa
    proceso = base
    k = 0
    while proceso in enviados:
        k += 1
        proceso = base + "." + str(k)
    _n_env = sum(1 for _e in enviados if _e == base or _e.startswith(base + "."))
    if _est_cierre and str(_est_cierre[0] or "").strip().lower() == "cerrado" and _n_env > 0:
        proceso = base if _n_env == 1 else base + "." + str(_n_env - 1)
    limite = ie._num(par.get("limite_caracteres"), 27)
    pref_fac = par.get("prefijo_factura_provisiones", "PROV-")
    fecha = str(fecha_trans or date.today())[:10]
    avisos = []
    activos = []
    for f in calculados:
        if f["dias"] == 0:
            avisos.append("Sin provisión (0 días en el mes): " + f["nombre"] + " (" + f["cedula"] + ")")
            continue
        if f["dias"] < 30:
            avisos.append("Días ajustados a " + str(f["dias"]) + ": " + f["nombre"] + " (" + f["cedula"] + ")")
        activos.append(f)
    filas = []
    total = 0
    usados = set()
    for clave, desc, idsec in conceptos:
        for f in activos:
            v = f["prov"].get(clave, 0)
            if v == 0:
                continue
            ced = f["cedula"]
            filas.append({"IDPROCESO": proceso, "FACTURA": pref_fac + ced + "-" + mmaa, "NUMERODOCUMENTO": ced + mmaa,
                          "TERCERO": ie._cuenta(ced), "BENEFICIARIOPAGO": "", "CAMPOGRUPO": "", "CONCEPTOPAGO": "",
                          "FECHADOCUMENTO": fecha, "FECHATRANSACCION": fecha, "TIPOPROCESO": ie._num(par.get("proceso_integracion"), 45),
                          "VALOR": int(v), "CODIGOBANCO": "", "CUENTABANCARIA": "", "TIPOADMINISTRADORA": "", "TIPOVIGENCIA": "",
                          "IDSECUENCIA": ie._num(idsec, 0), "DATAAREAID": str(par.get("prov_data_area", "UGG")).upper(),
                          "LINEANEGOCIO": ie._num(par.get("linea_negocio"), 3), "DESCRIPCION": desc, "CUENTABANCODESTINO": ""})
            total += int(v)
            usados.add(clave)
    excede = 0
    for f in filas:
        for campo in ("FACTURA", "NUMERODOCUMENTO"):
            if len(str(f[campo])) > limite:
                excede += 1
                avisos.append(campo + " supera " + str(limite) + " caracteres: " + str(f[campo]))
    df = pd.DataFrame(filas, columns=PROV_COLUMNAS)
    resumen = {"servidores": len(activos), "devengos": total, "egresos": 0, "proceso": proceso, "excede": excede,
               "tipo": "PROVISIONES", "conceptos": len(usados)}
    return df, list(dict.fromkeys(avisos)), resumen


def df_a_excel_bytes(df):
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "ERP PROVISIONES"
    ws.append(PROV_COLUMNAS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in df.itertuples(index=False):
        ws.append(list(r))
    for i in range(2, ws.max_row + 1):
        ws.cell(i, 8).number_format = "yyyy/mm/dd"
        ws.cell(i, 9).number_format = "yyyy/mm/dd"
        ws.cell(i, 11).number_format = "#,##0"
    for i, w in enumerate([14, 24, 18, 14, 12, 12, 12, 14, 14, 12, 14, 12, 14, 12, 12, 12, 12, 12, 42, 14], start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = "A2"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
