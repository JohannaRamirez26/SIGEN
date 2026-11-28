# -*- coding: utf-8 -*-
# Integración ERP (contabilidad) - reporte de nómina. Tablas parametrizables + generación.
import json
import re
import unicodedata
from datetime import date

import pandas as pd

import core_liquidacion as _cl

MESES_ABREV = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
COLUMNAS_ERP = ["TransDate", "PayrollType", "ProcessId", "Invoice", "VendAccount", "Identification", "DimCenter",
                "VendName", "Amount", "Description", "TransactionType", "IntegrationConcept", "dataAreaId",
                "IntegrationProcess", "BusinessLine", "IdPago", "CdpId", "Numero_doc"]

SKIP_CODIGOS = {"SALUD_PAT", "PENSION_PAT", "ARL", "CCF", "ICBF", "SENA", "PR_SEGSOCIAL", "CESAN", "AJUSCESAN"}

# ---- Nómina de Prestaciones Sociales (según el ejemplo del ERP) ----
PREST_PROCESO = "NOMPRES"          # ProcessId = NOMPRES + MMAA
PREST_TIPO_NOMINA = "PRESTACIONES"  # PayrollType
PREST_PREFIJO_DOC = "N"  # Numero_doc = N-cédula-mmaa (como el ejemplo del ERP)
# sufijo de la factura de cada concepto en prestaciones
PREST_SUFIJO = {"AJCESAN": "11", "BR": "12", "BSP": "13", "VACRET": "14", "PS": "15", "PN": "16", "PV": "17"}
# código ERP de las deducciones en prestaciones (se descuentan de la indemnización de vacaciones)
PREST_COD_DED = {"FSP": "N0082", "PENSION_EMP": "N0085", "SALUD_EMP": "N0090", "RETENCION": "N0136"}


def _ord_c(c, es_prest):
    if es_prest and c["codigo_sigen"] in PREST_SUFIJO:
        return int(PREST_SUFIJO[c["codigo_sigen"]])
    return c["orden"]
RE_ANT_SS = re.compile(r"^ANTICIPO_(SALUD|PENSION|FSP)_VAC_(\d{4})-(\d{2})$")
RE_ANT_OTRO = re.compile(r"^ANTICIPO_(.+)_(\d{4})-(\d{2})$")

_SEED_CODIGOS = json.loads(r"""[
["N0018", "ASIGNACIÓN BÁSICA", "A-01-01-01-001-001", "51010101", "25110101", "Nómina", ""],
["N0119", "ASIGNACIÓN BÁSICA", "A-01-01-01-001-001", "51010101", "25110101", "Nómina", ""],
["N0120", "VACACIONES", "A-01-01-03-001-001", "25110401", "25110401", "Nómina", ""],
["N0122", "INDEMNIZACIÓN POR VACACIONES UGG", "A-01-01-03-001-002", "25110401", "25110401", "Nómina", ""],
["N0123", "PRIMA TÉCNICA SALARIAL", "A-01-01-01-001-003", "51011001", "25111001", "Nómina", ""],
["N0124", "BONIFICACIÓN POR SERVICIOS PRESTADOS", "A-01-01-01-001-006", "25110901", "25110901", "Nómina", ""],
["N0125", "LICENCIA REMUNERADA UGG", "A-01-01-01-001-001", "51010101", "25110801", "Nómina", ""],
["N0121", "PRIMA DE VACACIONES", "A-01-01-01-001-010", "25110501", "25110501", "Nómina", ""],
["N0126", "PRIMA DE NAVIDAD POR PAGAR", "A-01-01-01-001-009", "25110701", "25110701", "Nómina", ""],
["N0127", "PRIMA DE SERVICIOS", "A-01-01-01-001-007", "25110601", "25110601", "Nómina", ""],
["N0128", "BONIFICACIÓN ESPECIAL DE RECREACIÓN", "A-01-01-03-001-003", "25110902", "25110902", "Nómina", ""],
["N0129", "BONIFICACIÓN DE DIRECCIÓN", "A-01-01-03-002", "25110903", "25110903", "Nómina", ""],
["N0130", "PRIMA DE COORDINACIÓN", "A-01-01-03-003", "51079001", "25111002", "Nómina", ""],
["N0131", "INCAPACIDADES UGG", "A-01-01-01-001-001", "51020101", "25112501", "Nómina", ""],
["N0132", "LICENCIAS DE MATERNIDAD O PATERNIDAD", "A-01-01-01-001-001", "51010101", "25110101", "Nómina", ""],
["N0133", "INCAPACIDADES A CARGO DE LA EPS O ARL", "A-01-01-01-001-001", "51010101", "25110101", "Nómina", ""],
["N0134", "PRIMA TÉCNICA NO SALARIAL", "A-01-01-03-004", "51011001", "25111001", "Nómina", ""],
["N0036", "FONDOS MUTUOS UGG / SALARIOS", "A-01-01-01-001-001", "51010101", "24241001", "Nómina", ""],
["N0037", "EMBARGOS JUDICIALES UGG / SALARIOS", "A-01-01-01-001-001", "51010101", "24241101", "Nómina", ""],
["N0039", "OTROS DESCUENTOS DE NÓMINA UGG / SALARIOS", "A-01-01-01-001-001", "51010101", "24249001", "Nómina", ""],
["N0040", "FONDOS DE EMPLEADOS UGG / SALARIOS", "A-01-01-01-001-001", "51010101", "24240601", "Nómina", ""],
["N0041", "LIBRANZAS UGG / SALARIOS", "A-01-01-01-001-001", "51010101", "24240701", "Nómina", ""],
["N0042", "APORTE A CUENTAS AFC / SALARIOS", "A-01-01-01-001-001", "51010101", "24241301", "Nómina", ""],
["N0043", "COOPERATIVAS / SALARIOS", "A-01-01-01-001-001", "51010101", "24240501", "Nómina", ""],
["N0044", "FONDO DE SOLIDARIDAD / SALARIOS", "A-01-01-01-001-001", "51010101", "24240101", "Nómina", ""],
["N0045", "SINDICATOS / SALARIOS", "A-01-01-01-001-001", "51010101", "24240401", "Nómina", ""],
["N0046", "DESCUENTO POR APORTES VOLUNTARIOS A PENSION / SALARIOS", "A-01-01-01-001-001", "51010101", "24240102", "Nómina", ""],
["N0047", "PENSIÓN / SALARIOS", "A-01-01-01-001-001", "51010101", "24240101", "Nómina", ""],
["N0049", "DESCUENTO POR PLAN COLECTIVO ASISTENCIA MEDICA / SALARIOS", "A-01-01-01-001-001", "51010101", "24249002", "Nómina", ""],
["N0050", "SALUD (UPC ADICIONAL) / SALARIOS", "A-01-01-01-001-001", "51010101", "24240203", "Nómina", ""],
["N0052", "SALUD / SALARIOS", "A-01-01-01-001-001", "51010101", "24240201", "Nómina", ""],
["N0110", "RETENCIÓN EN LA FUENTE / SALARIOS", "A-01-01-01-001-001", "51010101", "24361501", "Nómina", ""],
["N0115", "RETENCIÓN EN LA FUENTE / PRIMA DE NAVIDAD POR PAGAR", "A-01-01-01-001-009", "25110701", "24361501", "Nómina", ""]
]""")

# (codigo_sigen, nombre_erp, tipo, cod_erp, prefijo, sufijo, gemelo, entra_neto, id_pago, orden, tercero)
_SEED_CONCEPTOS = [
    ("AB", "SALARIO", "I", "N0018", "N", "", "No", "Sí", 33, 1, "EMPLEADO"),
    ("BD", "BONIFICACIÓN DE DIRECCIÓN", "I", "N0129", "N", "10", "Sí", "No", 33, 2, "EMPLEADO"),
    ("BR", "BONIFICACIÓN DE RECREACIÓN", "I", "N0128", "N", "1", "Sí", "No", 33, 3, "EMPLEADO"),
    ("BSP", "BONIFICACIÓN SERV PREST.", "I", "N0124", "N", "2", "Sí", "No", 33, 4, "EMPLEADO"),
    ("INC.ASUM.ENT", "INC. ENFERMEDAD COMUN ASUMIDA", "I", "N0131", "N", "3", "Sí", "No", 33, 5, "EMPLEADO"),
    ("INC.ASUM.EPS", "INC. POR ENFERMEDAD COMUN", "I", "N0133", "N", "", "No", "Sí", 33, 6, "EMPLEADO"),
    ("INC.ASUM.ARL", "INC. ENFERMEDAD PROFESIONAL", "I", "N0133", "N", "", "No", "Sí", 33, 7, "EMPLEADO"),
    ("LPL", "LICENCIA POR LUTO", "I", "N0018", "N", "", "No", "Sí", 33, 8, "EMPLEADO"),
    ("LM", "LICENCIA POR MATERNIDAD", "I", "N0132", "N", "", "No", "Sí", 33, 9, "EMPLEADO"),
    ("LP", "LICENCIA POR PATERNIDAD", "I", "N0132", "N", "", "No", "Sí", 33, 10, "EMPLEADO"),
    ("PR_NOMINA", "PERMISO REMUNERADO", "I", "N0125", "N", "4", "Sí", "No", 33, 11, "EMPLEADO"),
    ("RPC", "RECONOCIMIENTO POR COORDINACIÓN", "I", "N0130", "N", "5", "Sí", "No", 33, 12, "EMPLEADO"),
    ("PV", "PRIMA DE VACACIONES", "I", "N0121", "N", "6", "Sí", "No", 33, 13, "EMPLEADO"),
    ("PTN", "PRIMA TECNICA (N.C.S.)", "I", "N0134", "N", "7", "Sí", "No", 33, 14, "EMPLEADO"),
    ("PTS", "PRIMA TECNICA (BASE SAL.)", "I", "N0123", "N", "8", "Sí", "No", 33, 15, "EMPLEADO"),
    ("VAC", "SUELDO DE VACACIONES", "I", "N0120", "N", "9", "Sí", "No", 33, 20, "EMPLEADO"),
    ("VACRET", "INDEMNIZACIÓN POR VACACIONES", "I", "N0122", "N", "11", "Sí", "No", 33, 21, "EMPLEADO"),
    ("PS", "PRIMA DE SERVICIOS", "I", "N0127", "N", "12", "Sí", "No", 33, 22, "EMPLEADO"),
    ("PN", "PRIMA DE NAVIDAD", "I", "N0126", "N", "13", "Sí", "No", 33, 23, "EMPLEADO"),
    ("FSP", "FONDO DE SOLIDARIDAD", "E", "N0044", "NSS", "", "No", "No", 33, 10, "AFP"),
    ("PENSION_EMP", "PENSION EMPLEADO", "E", "N0047", "NSS", "", "No", "No", 33, 20, "AFP"),
    ("RETENCION", "RETENCIÓN EN LA FUENTE", "E", "N0110", "N", "", "No", "No", 33, 30, "EMPLEADO"),
    ("RETENCION_PN", "RETENCIÓN EN LA FUENTE PRIMA DE NAVIDAD", "E", "N0115", "N", "", "No", "No", 33, 31, "EMPLEADO"),
    ("SALUD_EMP", "SALUD EMPLEADO", "E", "N0052", "NSS", "", "No", "No", 33, 40, "EPS"),
    ("EMBARGO_*", "EMBARGO JUDICIAL", "E", "N0037", "EMBAR", "", "No", "No", 33, 50, "NOVEDAD"),
    ("RENTAEXENTA_AFC*", "AFC", "E", "N0042", "NAFC", "", "No", "No", 36, 60, "EMPLEADO"),
    ("RENTAEXENTA_AVC*", "AVC", "E", "N0042", "NAFC", "", "No", "No", 36, 65, "EMPLEADO"),
    ("RENTAEXENTA_AVFP*", "APORTE VOLUNTARIO PENSIÓN", "E", "N0046", "NAPVO", "", "No", "No", 97, 70, "EMPLEADO"),
    ("LIBRANZA_*", "LIBRANZA", "E", "N0041", "NLIB", "", "No", "No", 33, 80, "NOVEDAD"),
    ("COOP_*", "COOPERATIVA", "E", "N0043", "NCOOP", "", "No", "No", 33, 85, "NOVEDAD"),
    ("SINDICAL_*", "SINDICATO", "E", "N0045", "NSIN", "", "No", "No", 33, 88, "NOVEDAD"),
    ("OTRANOV_*", "OTROS DESCUENTOS", "E", "N0039", "NOTROS", "", "No", "No", 33, 90, "NOVEDAD"),
]

_SEED_ORDEN = [
    (1, "ASIGNACIÓN BÁSICA", "AB"), (2, "VACACIONES", "VAC"), (3, "INDEMNIZACIÓN POR VACACIONES UGG", "VACRET"),
    (4, "PRIMA TÉCNICA SALARIAL", "PTS"), (5, "PRIMA TÉCNICA NO SALARIAL", "PTN"),
    (6, "BONIFICACIÓN POR SERVICIOS PRESTADOS", "BSP"), (7, "PRIMA DE VACACIONES", "PV"),
    (8, "PRIMA DE SERVICIOS", "PS"), (9, "PRIMA DE NAVIDAD POR PAGAR", "PN"),
    (10, "BONIFICACIÓN ESPECIAL DE RECREACIÓN", "BR"), (11, "BONIFICACIÓN DE DIRECCIÓN", "BD"),
    (12, "PRIMA DE COORDINACIÓN", "RPC"), (13, "LICENCIA REMUNERADA UGG", "PR_NOMINA"),
    (14, "INCAPACIDADES UGG", "INC.ASUM.ENT"), (15, "LICENCIAS DE MATERNIDAD O PATERNIDAD", "LM,LP"),
    (16, "INCAPACIDADES A CARGO DE LA EPS O ARL", "INC.ASUM.EPS,INC.ASUM.ARL"),
    (17, "CESANTIAS FNA", ""), (18, "CESANTIAS EMPLEADO", ""),
]

_SEED_PARAMETROS = [
    ("tipo_nomina", "NÓMINA", "Valor de PayrollType"),
    ("prefijo_proceso", "NOM", "ProcessId = prefijo + MMAA del periodo (ej. NOM1026)"),
    ("data_area_id", "ugg", "Empresa (dataAreaId)"),
    ("proceso_integracion", "45", "IntegrationProcess"),
    ("linea_negocio", "3", "BusinessLine"),
    ("cdp_defecto", "96", "CDP si el rubro no tiene CDP en la tabla de rubros"),
    ("prefijo_numero_doc", "NO", "Numero_doc = prefijo-cédula-MMAA"),
    ("limite_caracteres", "27", "Máximo de caracteres de Invoice y Numero_doc"),
    ("concepto_neto", "N0119", "Código ERP de la fila NETO A PAGAR"),
    ("nombre_neto", "NETO A PAGAR", "Nombre (VendName) de la fila de neto"),
    ("id_pago_neto", "33", "IdPago de la fila de neto"),
]

_SEED_REGLAS_NOV = [
    ("PLAN COLECTIVO", "N0049", "NPSAL"), ("SEGURO SALUD", "N0049", "NPSAL"), ("ODONTOL", "N0049", "NPSAL"),
    ("FONDO MUTUO", "N0036", "NFM"), ("FONDO DE EMPLEADOS", "N0040", "NFE"),
]


def conectar():
    return _cl.conectar()


def _t(x):
    return "" if x is None or (isinstance(x, float) and x != x) else str(x)


def preparar_tablas(con=None):
    propia = con is None
    if propia:
        con = conectar()
    con.execute("CREATE TABLE IF NOT EXISTS integracion_parametros (clave TEXT PRIMARY KEY, valor TEXT, descripcion TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_codigos (cod_erp TEXT PRIMARY KEY, nombre TEXT, rubro TEXT, debito TEXT, credito TEXT, tipo TEXT, id_secuencia TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_conceptos (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo_sigen TEXT, nombre_erp TEXT, tipo_transaccion TEXT, cod_erp TEXT, prefijo_factura TEXT, sufijo_factura TEXT, gemelo TEXT, entra_neto TEXT, id_pago INTEGER, orden INTEGER, tercero TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_orden (prioridad INTEGER, concepto TEXT, codigos_sigen TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_rubros (rubro TEXT PRIMARY KEY, descripcion TEXT, cdp TEXT, valor_cdp REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_reglas_novedad (id INTEGER PRIMARY KEY AUTOINCREMENT, palabra TEXT, cod_erp TEXT, prefijo_factura TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_envios (id INTEGER PRIMARY KEY AUTOINCREMENT, process_id TEXT, tipo_reporte TEXT, periodo TEXT, fecha_envio TEXT)")
    if "centro_costo_erp" not in [r[1] for r in con.execute("PRAGMA table_info(dependencias)")]:
        con.execute("ALTER TABLE dependencias ADD COLUMN centro_costo_erp TEXT")
    if con.execute("SELECT COUNT(*) FROM integracion_parametros").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_parametros VALUES (?,?,?)", _SEED_PARAMETROS)
    if con.execute("SELECT COUNT(*) FROM integracion_codigos").fetchone()[0] == 0:
        con.executemany("INSERT OR IGNORE INTO integracion_codigos VALUES (?,?,?,?,?,?,?)",
                        [(r[0], r[1], r[2], r[3], r[4], r[5], r[6]) for r in _SEED_CODIGOS])
    if con.execute("SELECT COUNT(*) FROM integracion_conceptos").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_conceptos (codigo_sigen, nombre_erp, tipo_transaccion, cod_erp, prefijo_factura, sufijo_factura, gemelo, entra_neto, id_pago, orden, tercero) VALUES (?,?,?,?,?,?,?,?,?,?,?)", _SEED_CONCEPTOS)
    if con.execute("SELECT COUNT(*) FROM integracion_orden").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_orden VALUES (?,?,?)", _SEED_ORDEN)
    if con.execute("SELECT COUNT(*) FROM integracion_reglas_novedad").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_reglas_novedad (palabra, cod_erp, prefijo_factura) VALUES (?,?,?)", _SEED_REGLAS_NOV)
    if con.execute("SELECT COUNT(*) FROM integracion_rubros").fetchone()[0] == 0:
        vistos = {}
        for r in _SEED_CODIGOS:
            if r[2] and r[2] not in vistos:
                vistos[r[2]] = r[1]
        con.executemany("INSERT INTO integracion_rubros VALUES (?,?,?,?)",
                        [(k, v, "96", 0) for k, v in sorted(vistos.items())])
    con.commit()
    if propia:
        con.close()


# ---------------- utilidades de terceros (copiadas de Reportes) ----------------
def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").upper()
    s = "".join(ch if ch.isalnum() else " " for ch in s)
    return " ".join(p for p in s.split() if p not in ("BANCO", "S", "A", "SAS"))


def _buscar_tercero(nombre, terceros):
    nn = _norm(nombre)
    if not nn:
        return None
    exactos = [t for t in terceros if _norm(t["nombre"]) == nn]
    if len(exactos) == 1:
        return exactos[0]
    parecidos = [t for t in terceros if _norm(t["nombre"]) and (nn in _norm(t["nombre"]) or _norm(t["nombre"]) in nn)]
    if len(parecidos) == 1:
        return parecidos[0]
    return None


def _solo_digitos(x):
    return "".join(ch for ch in str(x or "") if ch.isdigit())


def _nit_limpio(x):
    s = str(x or "").strip()
    if "-" in s:
        s = s.split("-")[0]
    return _solo_digitos(s)


def _buscar_por_nit_o_nombre(valor, terceros):
    v = str(valor or "").strip()
    if v.isdigit():
        for t in terceros:
            if v == _solo_digitos(t.get("nit")) or (t.get("nit_pago") and v == _solo_digitos(t.get("nit_pago"))):
                return t
        return None
    return _buscar_tercero(v, terceros)


def _parse_novedad(cod):
    c = str(cod)
    if c.startswith("ANTICIPO_"):
        c = c[len("ANTICIPO_"):]
    for pref in ("LIBRANZA_", "COOP_", "SINDICAL_", "OTRANOV_", "EMBARGO_"):
        if c.startswith(pref):
            resto = c[len(pref):]
            return pref[:-1], resto
    return None, None


def _titulo_nov(concepto, entidad):
    t = str(concepto or "").upper()
    ent = str(entidad or "").strip().upper()
    if ent and ent not in t:
        t += " " + ent
    return t


def _orden_nombre(txt):
    # orden alfabético como Excel en español: la Ñ cuenta como N y no se distinguen tildes
    return unicodedata.normalize("NFD", str(txt or "")).encode("ascii", "ignore").decode("ascii").upper()


def _num(x, defecto=0):
    try:
        return int(float(x))
    except Exception:
        return defecto


def _entero(v):
    return int(round(float(v or 0)))


def _cuenta(x):
    d = _solo_digitos(x)
    return int(d) if d and len(d) <= 15 and str(x).strip().isdigit() else (str(x).strip() if str(x).strip() else "")


# ---------------- generación ----------------
def generar_reporte_nomina(periodo_id, fecha_trans=None):
    # Devuelve (DataFrame, avisos, resumen)
    con = conectar()
    preparar_tablas(con)
    par = {r[0]: r[1] for r in con.execute("SELECT clave, valor FROM integracion_parametros")}
    cat = {r[0]: r for r in con.execute("SELECT cod_erp, nombre, rubro, debito, credito, tipo, id_secuencia FROM integracion_codigos")}
    conceptos = [dict(zip(["id", "codigo_sigen", "nombre_erp", "tipo", "cod_erp", "prefijo", "sufijo", "gemelo", "neto", "id_pago", "orden", "tercero"], r))
                 for r in con.execute("SELECT id, codigo_sigen, nombre_erp, tipo_transaccion, cod_erp, prefijo_factura, sufijo_factura, gemelo, entra_neto, id_pago, orden, tercero FROM integracion_conceptos")]
    orden_desc = [(r[0], [x.strip() for x in str(r[1] or "").split(",") if x.strip()])
                  for r in con.execute("SELECT prioridad, codigos_sigen FROM integracion_orden ORDER BY prioridad")]
    rubros = {r[0]: r for r in con.execute("SELECT rubro, descripcion, cdp, valor_cdp FROM integracion_rubros")}
    reglas = [(str(r[0]).upper(), r[1], r[2]) for r in con.execute("SELECT palabra, cod_erp, prefijo_factura FROM integracion_reglas_novedad") if str(r[0] or "").strip()]
    per = con.execute("SELECT id, fecha_final, nombre_proceso, tipo_proceso, estado FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    ff = pd.to_datetime(per[1]).date()
    es_prest = str(per[3] or "") == "Nómina de Prestaciones Sociales"
    _tp = str(per[3] or "").upper()
    es_ps = "PRIMA" in _tp and "SERVICIOS" in _tp
    es_pn = "PRIMA" in _tp and "NAVIDAD" in _tp
    _cache_ret = {}

    def _ym_retiro(ced_):
        # mes de retiro del servidor (mes que se está ajustando en salud, pensión y solidaridad)
        if ced_ not in _cache_ret:
            try:
                import liquidacion_final as _lf
                rt = _lf.retiro_de(ced_)
                _cache_ret[ced_] = "%04d-%02d" % (rt.year, rt.month) if rt else None
            except Exception:
                _cache_ret[ced_] = None
        return _cache_ret[ced_]
    liq = pd.read_sql_query("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", con, params=(int(periodo_id),))
    srv = pd.read_sql_query("SELECT cedula, nombres, apellidos, dependencia, grupo_trabajo, eps, fondo_pension FROM servidores", con)
    import unicodedata as _ud

    def _nk(t):
        t = _ud.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode()
        return " ".join(t.upper().split())

    dep = {_nk(r[0]): str(r[1] or "") for r in con.execute("SELECT nombre, centro_costo_erp FROM dependencias")}
    try:
        grp = {(_nk(r[0]), _nk(r[1])): str(r[2] or "")
               for r in con.execute("SELECT dependencia_nombre, nombre, centro_costo_erp FROM grupos_trabajo")}
    except Exception:
        grp = {}
    ent_nit = {}
    try:
        for r in con.execute("SELECT tipo, nit, nombre FROM catalogos_prestadores"):
            ent_nit[(str(r[0]).upper(), str(r[2] or "").strip().lower())] = str(r[1] or "")
    except Exception:
        pass
    nov = {}
    try:
        for r in con.execute("SELECT codigo_novedad, concepto, entidad, banco_libranza, fuero_sindical, demandante, documento_demandante FROM novedades_periodicas"):
            nov[str(r[0])] = {"concepto": _t(r[1]), "entidad": _t(r[2]), "banco": _t(r[3]), "fuero": _t(r[4]), "demandante": _t(r[5]), "doc": _t(r[6])}
    except Exception:
        pass
    ter_concepto = {}
    try:
        for r in con.execute("SELECT nombre, tercero FROM conceptos_novedades"):
            ter_concepto[str(r[0]).strip().lower()] = str(r[1] or "").strip()
    except Exception:
        pass
    rex = {}
    try:
        for r in con.execute("SELECT cedula, tipo_renta_exenta, entidad, numero_cuenta FROM tributaria_rentas_exentas"):
            ced, tipo, ent, cta = str(r[0]), str(r[1] or ""), str(r[2] or ""), str(r[3] or "")
            rex[(ced, tipo, cta)] = ent
            rex[(ced, tipo, ent)] = ent
    except Exception:
        pass
    try:
        terceros = [dict(r) for _, r in pd.read_sql_query("SELECT * FROM terceros", con).astype(object).where(lambda d: d.notna(), "").iterrows()]
    except Exception:
        terceros = []
    enviados = [str(r[0]) for r in con.execute("SELECT process_id FROM integracion_envios")]
    con.close()

    mmaa = "{:02d}{:02d}".format(ff.month, ff.year % 100)
    proceso_base = (PREST_PROCESO if es_prest else ("NPRIMSER" if es_ps else ("NPRIMNAV" if es_pn else par.get("prefijo_proceso", "NOM")))) + mmaa
    # el ProcessId no se puede repetir: si ya se envió, se agrega .1, .2, ...
    proceso = proceso_base
    k = 0
    while proceso in enviados:
        k += 1
        proceso = proceso_base + "." + str(k)
    if str(per[4] or "").strip().lower() == "cerrado" and k > 0:
        proceso = proceso_base if k == 1 else proceso_base + "." + str(k - 1)
    limite = _num(par.get("limite_caracteres"), 27)
    cdp_def = par.get("cdp_defecto", "96")
    avisos = []
    srv["cedula"] = srv["cedula"].astype(str)
    por_ced = {r["cedula"]: r for _, r in srv.iterrows()}

    exactos = {c["codigo_sigen"]: c for c in conceptos if not str(c["codigo_sigen"]).endswith("*")}
    prefijos = sorted([c for c in conceptos if str(c["codigo_sigen"]).endswith("*")], key=lambda c: -len(c["codigo_sigen"]))
    por_cod_erp_pref = {}

    def buscar_concepto(cod):
        if cod in exactos:
            return exactos[cod]
        base = cod.split("_")[0]
        if base in exactos:
            return exactos[base]
        for c in prefijos:
            if cod.startswith(c["codigo_sigen"][:-1]):
                return c
        return None

    def cdp_de(cod_erp):
        rub = cat.get(cod_erp, [None, None, ""])[2]
        r = rubros.get(rub)
        return _num(r[2], _num(cdp_def, 96)) if r and str(r[2] or "").strip() else _num(cdp_def, 96)

    def centro(s):
        if s is None:
            return ""
        _d = _nk(s["dependencia"])
        _g = _nk(s["grupo_trabajo"]) if "grupo_trabajo" in s.keys() else ""
        return grp.get((_d, _g)) or dep.get(_d, "")

    # 1) acumular por empleado
    emp = {}
    meses_ant = {}
    sin_mapeo = {}
    for ced, cod, val in zip(liq["cedula"].astype(str).tolist(), liq["codigo_concepto"].astype(str).tolist(), liq["valor"].tolist()):
        v = _entero(val)
        if v == 0 or cod in SKIP_CODIGOS or cod.startswith("LNR_"):
            continue
        ym = None
        m = RE_ANT_SS.match(cod)
        cod_base = cod
        if m:
            cod_base = {"SALUD": "SALUD_EMP", "PENSION": "PENSION_EMP", "FSP": "FSP"}[m.group(1)]
            ym = m.group(2) + "-" + m.group(3)
        else:
            m2 = RE_ANT_OTRO.match(cod)
            if m2:
                cod_base = m2.group(1)
        if es_prest and ym is None and cod in ("SALUD_EMP", "PENSION_EMP", "FSP"):
            ym = _ym_retiro(ced)
        c = buscar_concepto(cod_base)
        if c is None:
            sin_mapeo[cod] = sin_mapeo.get(cod, 0) + v
            continue
        d = emp.setdefault(ced, {"dev": {}, "ded": {}})
        s = por_ced.get(ced)
        if c["tipo"] == "I":
            d["dev"][c["id"]] = d["dev"].get(c["id"], 0) + v
            continue
        # deducción: resolver tercero y nombre
        cod_erp, prefijo = c["cod_erp"], c["prefijo"]
        if es_prest and c["codigo_sigen"] in PREST_COD_DED:
            cod_erp = PREST_COD_DED[c["codigo_sigen"]]
        vend_nombre, nit, desc = c["nombre_erp"], "", ""
        nombre_emp = (_t(s["apellidos"]) + " " + _t(s["nombres"])).strip().upper() if s is not None else ced
        if c["tercero"] == "EPS":
            ent = _t(s["eps"]).strip() if s is not None else ""
            nit, desc = _nit_limpio(ent_nit.get(("EPS", ent.lower()), "")), ent
            if not nit:
                avisos.append("Sin NIT de EPS para " + nombre_emp + " (" + ced + "): " + (ent or "sin EPS"))
        elif c["tercero"] == "AFP":
            ent = _t(s["fondo_pension"]).strip() if s is not None else ""
            nit, desc = _nit_limpio(ent_nit.get(("AFP", ent.lower()), "")), ent
            if not nit:
                avisos.append("Sin NIT de fondo de pensión para " + nombre_emp + " (" + ced + "): " + (ent or "sin fondo"))
        elif c["tercero"] == "NOVEDAD":
            tipo_n, cod_n = _parse_novedad(cod_base)
            n = nov.get(str(cod_n)) if tipo_n else None
            if n is not None:
                concepto, entidad, banco, fuero = n["concepto"], n["entidad"], n["banco"], n["fuero"]
                if not entidad.strip() and fuero and fuero != "Otro":
                    entidad = fuero
                t_conc = ter_concepto.get(concepto.strip().lower(), "")
                if tipo_n == "LIBRANZA":
                    nombre_ter = banco or entidad or t_conc
                    vend_nombre = "LIBRANZA " + (banco or entidad or str(cod_n)).strip().upper()
                elif tipo_n == "SINDICAL":
                    nombre_ter = fuero if fuero and fuero != "Otro" else (entidad or t_conc)
                    vend_nombre = _titulo_nov(concepto, nombre_ter)
                else:
                    nombre_ter = entidad or t_conc
                    vend_nombre = _titulo_nov(concepto, entidad)
                if tipo_n in ("OTRANOV", "COOP", "SINDICAL"):
                    texto = (concepto + " " + entidad).upper()
                    for pal, ce, pf in reglas:
                        if pal in texto:
                            cod_erp, prefijo = ce, pf
                            break
                t = _buscar_por_nit_o_nombre(nombre_ter, terceros) if tipo_n != "EMBARGO" else None
                es_retvol = tipo_n == "OTRANOV" and "RETENCI" in concepto.upper() and "VOLUNTARIA" in concepto.upper()
                if es_retvol:
                    cod_erp, prefijo = "N0110", "N"
                    vend_nombre = "RETENCIÓN EN LA FUENTE\n(VOLUNTARIA)"
                    nit, desc = ced, nombre_emp
                elif tipo_n == "EMBARGO":
                    vend_nombre = "EMBARGO JUDICIAL"
                    nit, desc = _nit_limpio(n.get("doc")), n.get("demandante", "")
                    if not nit:
                        avisos.append("Embargo " + str(cod_n) + " de " + nombre_emp + " sin documento del demandante: complételo en la novedad")
                elif t is not None:
                    nit, desc = _nit_limpio(t.get("nit")), _t(t.get("nombre"))
                else:
                    avisos.append("Sin tercero para " + vend_nombre + " (" + (nombre_ter or "sin entidad") + ") de " + nombre_emp + ": revise Parametrización > Terceros")
                    desc = nombre_ter
            else:
                avisos.append("Novedad no encontrada o sin tercero (" + cod + ") de " + nombre_emp + " (" + ced + ")")
                vend_nombre = c["nombre_erp"] + " " + cod
        else:
            nit, desc = ced, nombre_emp
            if c["codigo_sigen"].startswith("RENTAEXENTA"):
                partes = cod_base.split("_", 2)
                tipo_r = partes[1] if len(partes) > 1 else ""
                ref = partes[2] if len(partes) > 2 else ""
                ent = rex.get((ced, tipo_r, ref), "").strip().upper() or ref.upper()
                vend_nombre = ("APORTE VOLUNTARIO PENSIÓN " if tipo_r == "AVFP" else tipo_r + " ") + ent
        if c["tercero"] == "NOVEDAD" and not nit:
            nit_final = ""
        else:
            nit_final = nit
        if ym:
            meses_ant.setdefault(c["id"], set()).add(ym)
        clave = (c["id"], nit_final, vend_nombre, cod_erp, prefijo, ym)
        d["ded"].setdefault(clave, {"valor": 0, "desc": desc or nombre_emp, "c": c})
        d["ded"][clave]["valor"] += v
    for cod, v in sin_mapeo.items():
        avisos.append("Código sin mapeo en Integración (no se reporta): " + cod + " por " + "{:,.0f}".format(v))

    ord_ant = {cid: {ym: i + 1 for i, ym in enumerate(sorted(yms))} for cid, yms in meses_ant.items()}
    por_id = {c["id"]: c for c in conceptos}
    fecha = pd.to_datetime(fecha_trans or date.today()).strftime("%Y-%m-%d")

    def base_fila(ced, nombre, s, inv, vend, ident_vend, vname, monto, desc, tt, cod_erp, id_pago, numdoc):
        return {"TransDate": fecha, "PayrollType": PREST_TIPO_NOMINA if es_prest else par.get("tipo_nomina", "NÓMINA"), "ProcessId": proceso, "Invoice": inv,
                "VendAccount": _cuenta(vend), "Identification": _cuenta(ced), "DimCenter": centro(s), "VendName": vname,
                "Amount": monto, "Description": desc, "TransactionType": tt, "IntegrationConcept": cod_erp,
                "dataAreaId": par.get("data_area_id", "ugg"), "IntegrationProcess": par.get("proceso_integracion", "45"),
                "BusinessLine": par.get("linea_negocio", "3"), "IdPago": _num(id_pago, 33), "CdpId": cdp_de(cod_erp), "Numero_doc": numdoc}

    def nombre_de(ced):
        s = por_ced.get(ced)
        return (_t(s["apellidos"]) + " " + _t(s["nombres"])).strip().upper() if s is not None else ced

    filas_i, filas_e, resumen = [], [], {"servidores": 0, "devengos": 0, "egresos": 0}
    no_incluidos = []
    for ced in sorted(emp.keys(), key=lambda x: (_orden_nombre(nombre_de(x)), x)):
        d = emp[ced]
        if not any(v != 0 for v in d["dev"].values()):
            no_incluidos.append(nombre_de(ced) + " (" + ced + ")")
            continue
        s = por_ced.get(ced)
        if s is None:
            avisos.append("Servidor no encontrado en la planta: " + ced)
        nombre = nombre_de(ced)
        resumen["servidores"] += 1
        nd = (PREST_PREFIJO_DOC if es_prest else ("NOPN" if es_pn else par.get("prefijo_numero_doc", "NO"))) + "-" + ced + "-" + mmaa
        # ingresos
        e_gemelas = []
        neto_base = 0
        for cid in sorted(d["dev"].keys(), key=lambda i: (_ord_c(por_id[i], es_prest), por_id[i]["nombre_erp"])):
            c, v = por_id[cid], d["dev"][cid]
            if v == 0:
                continue
            _sf = PREST_SUFIJO.get(c["codigo_sigen"], c["sufijo"]) if es_prest else c["sufijo"]
            suf = "-" + str(_sf) if str(_sf or "").strip() else ""
            inv = c["prefijo"] + "-" + ced + "-" + mmaa + suf
            ndoc = nd + suf
            fila = base_fila(ced, nombre, s, inv, ced, ced, c["nombre_erp"], v, nombre, "I", c["cod_erp"], c["id_pago"], ndoc)
            fila["_o"] = (_ord_c(c, es_prest), c["nombre_erp"])
            filas_i.append(fila)
            resumen["devengos"] += v
            if c["neto"] == "Sí":
                neto_base += v
            if c["gemelo"] == "Sí" and not (es_ps or es_pn):
                g = dict(fila)
                g["TransactionType"] = "E"
                g["_o"] = (100 + _ord_c(c, es_prest), c["nombre_erp"])
                e_gemelas.append({"fila": g, "cid": c["id"], "codigo": c["codigo_sigen"]})
        # deducciones
        total_ded = 0
        deds = []
        for clave in sorted(d["ded"].keys(), key=lambda k: (por_id[k[0]]["orden"], k[2], k[5] or "")):
            cid, nit, vname, cod_erp, prefijo, ym = clave
            info = d["ded"][clave]
            c = info["c"]
            vname_f = vname
            if ym:
                n = ord_ant[cid][ym]
                vname_f = vname if es_prest else vname + " ANTICIPADO " + str(n)
                inv = prefijo + "(" + MESES_ABREV[int(ym[5:7]) - 1] + ")-" + ced + "-" + mmaa
            else:
                inv = prefijo + "-" + ced + "-" + mmaa
                if es_prest and c["codigo_sigen"] == "RETENCION":
                    inv += "-" + PREST_SUFIJO["VACRET"]
            total_ded += info["valor"]
            fd = base_fila(ced, nombre, s, inv, nit if nit != "" else "", ced, vname_f, info["valor"], info["desc"], "E", cod_erp, c["id_pago"], nd)
            fd["_o"] = (c["orden"], vname_f)
            deds.append(fd)
        if es_ps or es_pn:
            neto_base = sum(d["dev"].values())
        neto = neto_base - total_ded
        if neto < 0:
            deficit = -neto
            neto = 0
            for _p, cods in orden_desc:
                for g in e_gemelas:
                    if deficit <= 0:
                        break
                    if g["codigo"] in cods:
                        q = min(g["fila"]["Amount"], deficit)
                        g["fila"]["Amount"] -= q
                        deficit -= q
                        if es_prest and q > 0 and g["codigo"] != "VACRET":
                            avisos.append("Las deducciones de " + nombre + " (" + ced + ") superan la indemnización de vacaciones y se "
                                          "descontaron también de " + str(g["codigo"]) + ": revise esa deducción")
            if deficit > 0:
                avisos.append("Las deducciones superan los devengos de " + nombre + " (" + ced + ") en " + "{:,.0f}".format(deficit) + ": revisar")
        filas_e.extend(deds)
        for g in e_gemelas:
            if g["fila"]["Amount"] != 0:
                filas_e.append(g["fila"])
        _nn, _cn = par.get("nombre_neto", "NETO A PAGAR"), par.get("concepto_neto", "N0119")
        if es_ps:
            _nn, _cn = "NETO A GIRAR PRIMA SERVICIOS", "N0127"
        if es_pn:
            _nn, _cn = "NETO A PAGAR PRIMA NAVIDAD", "N0126"
        fn = base_fila(ced, nombre, s, "N-" + ced + "-" + mmaa, ced, ced, _nn, neto, nombre, "E", _cn, par.get("id_pago_neto", 33), nd)
        fn["_o"] = (999, "")
        if not es_prest:
            filas_e.append(fn)
        resumen["egresos"] += sum(f["Amount"] for f in filas_e if f["Identification"] == _cuenta(ced))

    # orden por concepto (todos los salarios, luego el siguiente concepto...); dentro de cada concepto, alfabético por servidor
    filas_i.sort(key=lambda f: f["_o"])
    filas_e.sort(key=lambda f: f["_o"])
    todas = filas_i + filas_e
    excede = 0
    for f in todas:
        for campo in ("Invoice", "Numero_doc"):
            if len(str(f[campo])) > limite:
                avisos.append(campo + " supera " + str(limite) + " caracteres: " + str(f[campo]))
                excede += 1
    df = pd.DataFrame(todas, columns=COLUMNAS_ERP)
    if no_incluidos:
        resumen["sin_pago"] = no_incluidos
    # validar I = E por servidor
    if not df.empty:
        t = df.assign(_v=df.apply(lambda r: r["Amount"] if r["TransactionType"] == "I" else -r["Amount"], axis=1)).groupby("Identification")["_v"].sum()
        for k, v in t.items():
            if v != 0:
                avisos.append("Descuadre entre ingresos y egresos de " + str(k) + ": " + "{:,.0f}".format(v))
    resumen["proceso"] = proceso
    resumen["excede"] = excede
    return df, avisos, resumen


def registrar_envio(process_id, periodo="", tipo="NOMINA"):
    from datetime import datetime
    con = conectar()
    preparar_tablas(con)
    con.execute("INSERT INTO integracion_envios (process_id, tipo_reporte, periodo, fecha_envio) VALUES (?,?,?,?)",
                (str(process_id), tipo, str(periodo), datetime.now().strftime("%Y/%m/%d %H:%M")))
    con.commit()
    con.close()


def historial_envios():
    con = conectar()
    preparar_tablas(con)
    df = pd.read_sql_query("SELECT process_id AS ProcessId, tipo_reporte AS Reporte, periodo AS Periodo, fecha_envio AS Enviado FROM integracion_envios ORDER BY id DESC", con)
    con.close()
    return df


def importar_codigos_excel(archivo):
    # Lee el Excel de conceptos de nómina ERP (columnas: Nombre, COD ESTRUCTURA ERP, COD ESTRUCTURA INTEGRA, Rubro, DEBITO, CXP CREDITO, Tipo)
    df = pd.read_excel(archivo, header=None)
    fila = None
    for i in range(min(10, len(df))):
        if any(str(x).strip().upper() == "COD ESTRUCTURA ERP" for x in df.iloc[i].tolist()):
            fila = i
            break
    if fila is None:
        raise ValueError("No se encontró la columna COD ESTRUCTURA ERP")
    enc = [str(x).strip().upper() for x in df.iloc[fila].tolist()]
    datos = df.iloc[fila + 1:]

    def col(nombre):
        return enc.index(nombre) if nombre in enc else None
    ix = {k: col(k) for k in ["NOMBRE", "COD ESTRUCTURA ERP", "COD ESTRUCTURA INTEGRA", "RUBRO", "DEBITO", "CXP CREDITO", "TIPO"]}
    con = conectar()
    preparar_tablas(con)
    n = 0
    for _, r in datos.iterrows():
        def g(k):
            return "" if ix[k] is None or pd.isna(r.iloc[ix[k]]) else str(r.iloc[ix[k]]).strip()
        cod = g("COD ESTRUCTURA ERP")
        if not cod:
            continue
        con.execute("INSERT OR REPLACE INTO integracion_codigos VALUES (?,?,?,?,?,?,?)",
                    (cod, g("NOMBRE"), g("RUBRO"), g("DEBITO"), g("CXP CREDITO"), g("TIPO"), g("COD ESTRUCTURA INTEGRA")))
        if g("RUBRO"):
            con.execute("INSERT OR IGNORE INTO integracion_rubros VALUES (?,?,?,?)", (g("RUBRO"), g("NOMBRE"), con.execute("SELECT valor FROM integracion_parametros WHERE clave='cdp_defecto'").fetchone()[0], 0))
        n += 1
    con.commit()
    con.close()
    return n


def df_a_excel_bytes(df):
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "ERP NOMINA"
    ws.append(COLUMNAS_ERP)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in df.itertuples(index=False):
        ws.append(list(r))
    for i in range(2, ws.max_row + 1):
        ws.cell(i, 1).number_format = "yyyy/mm/dd"
        ws.cell(i, 9).number_format = "#,##0"
    for i, w in enumerate([12, 11, 11, 28, 14, 14, 10, 40, 14, 38, 8, 12, 8, 10, 10, 8, 8, 28], start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = "A2"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
