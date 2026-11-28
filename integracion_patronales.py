# -*- coding: utf-8 -*-
# Integración ERP - reporte de PATRONALES (salud, pensión, ARL, caja, ICBF, SENA y cesantías).
import json
from datetime import date

import pandas as pd

import integracion_erp as ie

_SEED_CODIGOS_PAT = json.loads(r"""[
["N0001", "CESANTIAS FNA", "A-01-01-02-003", "51070201", "25110201", "Nómina Patrono", ""],
["N0138", "CESANTIAS FNA CXP", "A-01-01-02-003", "51070201", "25110201", "Nómina Patrono", ""],
["N0002", "CESANTIAS GIRADAS AL EMPLEADO", "A-01-01-02-003", "51070201", "25110201", "Nómina Patrono", ""],
["N0003", "ARL", "A-01-01-02-005", "51030501", "25111101", "Nómina Patrono", ""],
["N0004", "PENSION PATRONO PUBLICO", "A-01-01-02-001", "51030601", "25112201", "Nómina Patrono", ""],
["N0005", "PENSION PATRONO PRIVADO", "A-01-01-02-001", "51030701", "25112202", "Nómina Patrono", ""],
["N0006", "SALUD PATRONO PRIVADO", "A-01-01-02-002", "51030301", "25112301", "Nómina Patrono", ""],
["N0007", "SALUD PATRONO PUBLICO", "A-01-01-02-002", "51030302", "25112302", "Nómina Patrono", ""],
["N0008", "CAJAS DE COMPENSACION FAMILIAR", "A-01-01-02-004", "51030201", "25112401", "Nómina Patrono", ""],
["N0009", "ICBF", "A-01-01-02-006", "51040101", "24905001", "Nómina Patrono", ""],
["N0010", "SENA", "A-01-01-02-007", "51040201", "24905002", "Nómina Patrono", ""]
]""")

# (orden, codigo_sigen, nombre_erp, prefijo_factura, cod_i, tercero_i, ident_i, cod_e, tercero_e, ident_e, nit_fijo, nombre_fijo, id_pago)
_SEED_PATRONALES = [
    (1, "SALUD_PAT", "SALUD PATRONO", "NP", "N0007", "EPS", "ENTIDAD", "N0007", "EPS", "ENTIDAD", "", "", 33),
    (2, "PENSION_PAT", "PENSION PATRONO", "NP", "N0005", "AFP", "ENTIDAD", "N0005", "AFP", "ENTIDAD", "", "", 33),
    (3, "ARL", "RIESGOS PROFESIONALES", "NP", "N0003", "FIJO", "ENTIDAD", "N0003", "FIJO", "ENTIDAD", "860011153", "POSITIVA SEGUROS", 33),
    (4, "CCF", "CAJA DE COMPENSACION FAMILIAR ", "NP", "N0008", "FIJO", "ENTIDAD", "N0008", "FIJO", "ENTIDAD", "860007336", "COLSUBSIDIO", 33),
    (5, "ICBF", "ICBF", "NP", "N0009", "FIJO", "ENTIDAD", "N0009", "FIJO", "ENTIDAD", "899999239", "ICBF", 33),
    (6, "SENA", "SENA", "NP", "N0010", "FIJO", "ENTIDAD", "N0010", "FIJO", "ENTIDAD", "899999034", "SENA", 33),
    (7, "CESAN", "CESANTIAS CONSIGNADAS", "NPC", "N0001", "EMPLEADO", "EMPLEADO", "N0138", "FIJO", "EMPLEADO", "899999284", "FONDO NACIONAL DEL AHORRO", 33),
]

_SEED_PARAMETROS_PAT = [
    ("tipo_patronales", "PATRONALES", "PayrollType del archivo de patronales"),
    ("prefijo_proceso_patronales", "NOMPAT-", "ProcessId patronales = prefijo + MMAA (ej. NOMPAT-1026)"),
    ("prefijo_numdoc_patronales", "NP", "Numero_doc patronales = prefijo-cédula-MMAA-código"),
]

# ---- Patronales de la Nómina de Prestaciones Sociales (según el ejemplo del ERP) ----
PAT_PREST_PROCESO = "NOMPATPRES"   # ProcessId = NOMPATPRES + MMAA
# Description de cada concepto en prestaciones (VendName lleva el nombre de la entidad)
PAT_PREST_DESC = {"SALUD_PAT": "SALUD PATRONO", "PENSION_PAT": "PENSION PATRONO", "ARL": "RIESGOS PROFESIONALES",
                  "CCF": "APORTE CAJA DE COMPENSACION", "ICBF": "APORTE ICBF", "SENA": "APORTE SENA"}


def preparar_tablas(con=None):
    propia = con is None
    if propia:
        con = ie.conectar()
    ie.preparar_tablas(con)
    con.execute("CREATE TABLE IF NOT EXISTS integracion_patronales (id INTEGER PRIMARY KEY AUTOINCREMENT, orden INTEGER, codigo_sigen TEXT, nombre_erp TEXT, prefijo_factura TEXT, cod_i TEXT, tercero_i TEXT, ident_i TEXT, cod_e TEXT, tercero_e TEXT, ident_e TEXT, nit_fijo TEXT, nombre_fijo TEXT, id_pago INTEGER)")
    if con.execute("SELECT COUNT(*) FROM integracion_patronales").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_patronales (orden, codigo_sigen, nombre_erp, prefijo_factura, cod_i, tercero_i, ident_i, cod_e, tercero_e, ident_e, nit_fijo, nombre_fijo, id_pago) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", _SEED_PATRONALES)
    con.executemany("INSERT OR IGNORE INTO integracion_parametros VALUES (?,?,?)", _SEED_PARAMETROS_PAT)
    con.executemany("INSERT OR IGNORE INTO integracion_codigos VALUES (?,?,?,?,?,?,?)", [(r[0], r[1], r[2], r[3], r[4], r[5], r[6]) for r in _SEED_CODIGOS_PAT])
    for r in _SEED_CODIGOS_PAT:
        if r[2]:
            con.execute("INSERT OR IGNORE INTO integracion_rubros VALUES (?,?,?,?)", (r[2], r[1], con.execute("SELECT valor FROM integracion_parametros WHERE clave='cdp_defecto'").fetchone()[0], 0))
    con.commit()
    if propia:
        con.close()


def generar_reporte_patronales(periodo_id, fecha_trans=None):
    # Devuelve (DataFrame, avisos, resumen)
    con = ie.conectar()
    preparar_tablas(con)
    par = {r[0]: r[1] for r in con.execute("SELECT clave, valor FROM integracion_parametros")}
    cat = {r[0]: r for r in con.execute("SELECT cod_erp, nombre, rubro FROM integracion_codigos")}
    rubros = {r[0]: r for r in con.execute("SELECT rubro, descripcion, cdp FROM integracion_rubros")}
    conceptos = [dict(zip(["orden", "codigo", "nombre", "prefijo", "cod_i", "ter_i", "ident_i", "cod_e", "ter_e", "ident_e", "nit", "nom", "id_pago"], r))
                 for r in con.execute("SELECT orden, codigo_sigen, nombre_erp, prefijo_factura, cod_i, tercero_i, ident_i, cod_e, tercero_e, ident_e, nit_fijo, nombre_fijo, id_pago FROM integracion_patronales ORDER BY orden")]
    per = con.execute("SELECT id, fecha_final, tipo_proceso FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    ff = pd.to_datetime(per[1]).date()
    es_prest = str(per[2] or "") == "Nómina de Prestaciones Sociales"
    liq = pd.read_sql_query("SELECT cedula, codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", con, params=(int(periodo_id),))
    srv = pd.read_sql_query("SELECT cedula, nombres, apellidos, dependencia, eps, fondo_pension FROM servidores", con)
    dep = {str(r[0]).strip().upper(): str(r[1] or "") for r in con.execute("SELECT nombre, centro_costo_erp FROM dependencias")}
    ent_nit = {}
    try:
        for r in con.execute("SELECT tipo, nit, nombre FROM catalogos_prestadores"):
            ent_nit[(str(r[0]).upper(), str(r[2] or "").strip().lower())] = str(r[1] or "")
    except Exception:
        pass
    _est_cierre = con.execute("SELECT estado FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    enviados = [str(r[0]) for r in con.execute("SELECT process_id FROM integracion_envios")]
    con.close()

    mmaa = "{:02d}{:02d}".format(ff.month, ff.year % 100)
    base = (PAT_PREST_PROCESO if es_prest else par.get("prefijo_proceso_patronales", "NOMPAT-")) + mmaa
    proceso = base
    k = 0
    while proceso in enviados:
        k += 1
        proceso = base + "." + str(k)
    _n_env = sum(1 for _e in enviados if _e == base or _e.startswith(base + "."))
    if _est_cierre and str(_est_cierre[0] or "").strip().lower() == "cerrado" and _n_env > 0:
        proceso = base if _n_env == 1 else base + "." + str(_n_env - 1)
    limite = ie._num(par.get("limite_caracteres"), 27)
    cdp_def = ie._num(par.get("cdp_defecto"), 96)
    pref_doc = par.get("prefijo_numdoc_patronales", "NP")
    srv["cedula"] = srv["cedula"].astype(str)
    por_ced = {r["cedula"]: r for _, r in srv.iterrows()}
    fecha = str(fecha_trans or date.today())[:10]
    avisos = []

    _cache_rt = {}

    def _retiro_de(ced_):
        # fecha de retiro del servidor (el mes que se está ajustando)
        if ced_ not in _cache_rt:
            try:
                import liquidacion_final as _lf
                _cache_rt[ced_] = _lf.retiro_de(ced_)
            except Exception:
                _cache_rt[ced_] = None
        return _cache_rt[ced_]

    def cdp_de(cod):
        rub = cat.get(cod, [None, None, ""])[2]
        r = rubros.get(rub)
        return ie._num(r[2], cdp_def) if r and str(r[2] or "").strip() else cdp_def

    def nombre_de(ced):
        s = por_ced.get(ced)
        return (ie._t(s["apellidos"]) + " " + ie._t(s["nombres"])).strip().upper() if s is not None else ced

    valores = {}
    for ced, cod, val in zip(liq["cedula"].astype(str).tolist(), liq["codigo_concepto"].astype(str).tolist(), liq["valor"].tolist()):
        v = ie._entero(val)
        if v != 0:
            valores.setdefault(cod, {})
            valores[cod][ced] = valores[cod].get(ced, 0) + v

    def tercero(c, lado, ced, s):
        # devuelve (nit, nombre) del tercero
        tipo = c["ter_" + lado]
        if tipo == "EPS":
            ent = ie._t(s["eps"]).strip() if s is not None else ""
            nit = ie._nit_limpio(ent_nit.get(("EPS", ent.lower()), ""))
            if not nit:
                avisos.append("Sin NIT de EPS para " + nombre_de(ced) + " (" + ced + "): " + (ent or "sin EPS"))
            return nit, ent
        if tipo == "AFP":
            ent = ie._t(s["fondo_pension"]).strip() if s is not None else ""
            nit = ie._nit_limpio(ent_nit.get(("AFP", ent.lower()), ""))
            if not nit:
                avisos.append("Sin NIT de fondo de pensión para " + nombre_de(ced) + " (" + ced + "): " + (ent or "sin fondo"))
            return nit, ent
        if tipo == "FIJO":
            return ie._nit_limpio(c["nit"]), ie._t(c["nom"])
        return ced, nombre_de(ced)

    filas = []
    total_i = total_e = 0
    servidores = set()
    for c in conceptos:
        vals = valores.get(c["codigo"], {})
        for lado, tt in (("i", "I"), ("e", "E")):
            cod_erp = c["cod_" + lado]
            for ced in sorted(vals.keys(), key=lambda x: (ie._orden_nombre(nombre_de(x)), x)):
                v = vals[ced]
                if v == 0:
                    continue
                s = por_ced.get(ced)
                if s is None and tt == "I":
                    avisos.append("Servidor no encontrado en la planta: " + ced)
                nit, nom = tercero(c, lado, ced, s)
                ident = ced if c["ident_" + lado] == "EMPLEADO" else nit
                _ce, _vn, _ds, _pf, _cd = cod_erp, c["nombre"], nom, c["prefijo"], c["cod_i"]
                if es_prest:
                    if c["codigo"] == "PENSION_PAT" and "COLPENSIONES" in str(nom).upper():
                        _ce = "N0004"   # pensión patrono público
                    _cd = _ce
                    _vn, _ds = nom, PAT_PREST_DESC.get(c["codigo"], c["nombre"])
                    _rt = _retiro_de(ced)
                    if _rt:
                        _pf = _pf + "(" + ie.MESES_ABREV[_rt.month - 1] + ")"
                inv = _pf + "-" + ced + "-" + mmaa + "-" + _cd
                ndoc = pref_doc + "-" + ced + "-" + mmaa + "-" + _cd
                filas.append({"TransDate": fecha, "PayrollType": par.get("tipo_patronales", "PATRONALES"), "ProcessId": proceso,
                              "Invoice": inv, "VendAccount": ie._cuenta(nit), "Identification": ie._cuenta(ident),
                              "DimCenter": dep.get(str(s["dependencia"] or "").strip().upper(), "") if s is not None else "",
                              "VendName": _vn, "Amount": v, "Description": _ds, "TransactionType": tt,
                              "IntegrationConcept": _ce, "dataAreaId": par.get("data_area_id", "ugg"),
                              "IntegrationProcess": par.get("proceso_integracion", "45"), "BusinessLine": par.get("linea_negocio", "3"),
                              "IdPago": ie._num(c["id_pago"], 33), "CdpId": cdp_de(_ce), "Numero_doc": ndoc})
                if tt == "I":
                    total_i += v
                    servidores.add(ced)
                else:
                    total_e += v
    excede = 0
    for f in filas:
        for campo in ("Invoice", "Numero_doc"):
            if len(str(f[campo])) > limite:
                avisos.append(campo + " supera " + str(limite) + " caracteres: " + str(f[campo]))
                excede += 1
    for cod in valores:
        if cod not in [c["codigo"] for c in conceptos] and cod in ("SALUD_PAT", "PENSION_PAT", "ARL", "CCF", "ICBF", "SENA", "CESAN"):
            avisos.append("Concepto patronal sin configurar: " + cod)
    df = pd.DataFrame(filas, columns=ie.COLUMNAS_ERP)
    resumen = {"servidores": len(servidores), "devengos": total_i, "egresos": total_e, "proceso": proceso, "excede": excede, "tipo": "PATRONALES"}
    if total_i != total_e:
        avisos.append("Descuadre entre ingresos y egresos: " + "{:,.0f}".format(total_i - total_e))
    return df, list(dict.fromkeys(avisos)), resumen
