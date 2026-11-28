# -*- coding: utf-8 -*-
# Simulador del software financiero (Oracle) de la Entidad.
# Tiene su propia base de datos (financiera_sim.db): SIGEN solo le entrega el lote y lee la respuesta.
import io
import json
import re
import sqlite3
from datetime import datetime

import pandas as pd

DB = "financiera_sim.db"
ESTADOS_ABIERTOS = ("En revisión", "Con errores", "Observado")

ESTRUCTURAS = {
    "NOMINA": ["TransDate", "PayrollType", "ProcessId", "Invoice", "VendAccount", "Identification", "DimCenter", "VendName",
               "Amount", "Description", "TransactionType", "IntegrationConcept", "dataAreaId", "IntegrationProcess",
               "BusinessLine", "IdPago", "CdpId", "Numero_doc"],
    "PROVISIONES": ["IDPROCESO", "FACTURA", "NUMERODOCUMENTO", "TERCERO", "BENEFICIARIOPAGO", "CAMPOGRUPO", "CONCEPTOPAGO",
                    "FECHADOCUMENTO", "FECHATRANSACCION", "TIPOPROCESO", "VALOR", "CODIGOBANCO", "CUENTABANCARIA",
                    "TIPOADMINISTRADORA", "TIPOVIGENCIA", "IDSECUENCIA", "DATAAREAID", "LINEANEGOCIO", "DESCRIPCION",
                    "CUENTABANCODESTINO"],
    "TERCEROS": ["IdProceso", "TipoProceso", "LineaNegocio", "UnidadNegocio", "NumeroIdentificacion", "PrimerNombreRazonSocial",
                 "SegundoNombre", "PrimerApellido", "SegundoApellido", "TipoIdentificacion", "GrupoClienteProveedor",
                 "DimensionCentro", "Direccion", "Departamento", "Municipio", "Pais", "Correo", "CodigoCIIU", "Reciproco",
                 "GrupoImpuesto", "NumeroCuentaBancaria", "TipoCuenta", "CodigoBanco", "NombreCuenta", "ConceptoPago",
                 "FormaPago", "NombreBanco", "NumeroRuta"],
}
# columnas clave por tipo: proceso, valor, identificación del tercero, obligatorias
CLAVES = {
    "NOMINA": {"proceso": "ProcessId", "valor": "Amount", "ident": "Identification", "concepto": "IntegrationConcept",
               "cdp": "CdpId", "obligatorias": ["ProcessId", "Invoice", "VendAccount", "Amount", "IntegrationConcept"]},
    "PROVISIONES": {"proceso": "IDPROCESO", "valor": "VALOR", "ident": "TERCERO", "concepto": None, "cdp": None,
                    "obligatorias": ["IDPROCESO", "FACTURA", "TERCERO", "VALOR"]},
    "TERCEROS": {"proceso": "IdProceso", "valor": None, "ident": "NumeroIdentificacion", "concepto": None, "cdp": None,
                 "obligatorias": ["IdProceso", "NumeroIdentificacion", "TipoIdentificacion"]},
}


def _tipo(t):
    t = str(t or "NOMINA").upper()
    if "PROV" in t:
        return "PROVISIONES"
    if "TERC" in t:
        return "TERCEROS"
    return "NOMINA"          # nómina y patronales comparten la estructura ERP


def _con():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS fin_lotes (id INTEGER PRIMARY KEY AUTOINCREMENT, process_id TEXT, tipo TEXT, reporte TEXT, "
                "periodo TEXT, fecha_envio TEXT, usuario_envia TEXT, filas INTEGER, valor_total REAL, estado TEXT, observacion TEXT, "
                "revisor TEXT, fecha_estado TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_filas (lote_id INTEGER, n INTEGER, datos TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_validaciones (lote_id INTEGER, regla TEXT, nivel TEXT, detalle TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_terceros (identificacion TEXT PRIMARY KEY, nombre TEXT, origen TEXT, fecha TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_catalogo (cod_erp TEXT PRIMARY KEY, nombre TEXT, rubro TEXT, debito TEXT, credito TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_rubros (rubro TEXT PRIMARY KEY, nombre TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_cuentas (cuenta TEXT PRIMARY KEY, nombre TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_centros (centro TEXT PRIMARY KEY)")
    con.execute("CREATE TABLE IF NOT EXISTS fin_periodos (periodo TEXT PRIMARY KEY, estado TEXT)")
    if "valor" not in [r[1] for r in con.execute("PRAGMA table_info(fin_rubros)")]:
        con.execute("ALTER TABLE fin_rubros ADD COLUMN valor REAL")
    if "numero_aprobacion" not in [r[1] for r in con.execute("PRAGMA table_info(fin_lotes)")]:
        con.execute("ALTER TABLE fin_lotes ADD COLUMN numero_aprobacion TEXT")
    _cols_l = [r[1] for r in con.execute("PRAGMA table_info(fin_lotes)")]
    for _c in ("valor_ingresos", "valor_egresos"):
        if _c not in _cols_l:
            con.execute("ALTER TABLE fin_lotes ADD COLUMN %s REAL" % _c)
    return con


def _ahora():
    return datetime.now().strftime("%Y/%m/%d %H:%M")


def _digitos(x):
    d = re.sub(r"\D", "", str(x or ""))
    return d.lstrip("0")


def _num(s):
    return pd.to_numeric(s, errors="coerce").fillna(0.0)


def usuario_actual():
    try:
        import streamlit as st
        u = st.session_state.get("usuario_autenticado")
        if isinstance(u, dict):
            return str(u.get("nombre") or u.get("correo") or "")
    except Exception:
        pass
    return ""


# ---------- base de la Financiera (equivale a lo que ya existe en el Oracle) ----------
def sembrar_terceros():
    # Terceros que ya existen en el Oracle: los de SIGEN y los servidores ya reportados en envíos anteriores.
    n = 0
    try:
        s = sqlite3.connect("sigen.db")
        filas = [(r[0], r[1]) for r in s.execute("SELECT nit, nombre FROM terceros")]
        try:
            filas += [(r[0], "") for r in s.execute("SELECT DISTINCT cedula FROM integracion_terc_envios")]
        except Exception:
            pass
        s.close()
    except Exception:
        filas = []
    con = _con()
    for ident, nombre in filas:
        d = _digitos(ident)
        if d:
            cur = con.execute("INSERT OR IGNORE INTO fin_terceros VALUES (?,?,?,?)", (d, str(nombre or ""), "Base inicial", _ahora()))
            n += cur.rowcount
    con.commit()
    con.close()
    return n


def copiar_catalogo():
    # Catálogo contable/presupuestal del Oracle: concepto de integración -> rubro, cuenta débito y cuenta crédito.
    try:
        s = sqlite3.connect("sigen.db")
        filas = s.execute("SELECT cod_erp, nombre, rubro, debito, credito FROM integracion_codigos").fetchall()
        s.close()
    except Exception:
        filas = []
    rubros, mov, centros = [], {}, set()
    try:
        s = sqlite3.connect("sigen.db")
        rubros = s.execute("SELECT rubro, descripcion, COALESCE(valor_cdp, 0) FROM integracion_rubros").fetchall()
        try:
            for rb, tp, vl in s.execute("SELECT rubro, tipo, valor FROM cdp_movimientos"):
                mov[str(rb)] = mov.get(str(rb), 0.0) + (float(vl or 0) if tp == "Adición" else -float(vl or 0))
        except Exception:
            pass
        for tabla in ("dependencias", "grupos_trabajo"):
            try:
                for (c,) in s.execute("SELECT DISTINCT centro_costo_erp FROM " + tabla):
                    if c is not None and str(c).strip():
                        centros.add(str(c).strip())
            except Exception:
                pass
        s.close()
    except Exception:
        pass
    con = _con()
    con.execute("DELETE FROM fin_catalogo")
    con.execute("DELETE FROM fin_centros")
    con.executemany("INSERT OR REPLACE INTO fin_catalogo VALUES (?,?,?,?,?)", [tuple("" if v is None else str(v) for v in r) for r in filas])
    con.executemany("INSERT OR REPLACE INTO fin_rubros (rubro, nombre, valor) VALUES (?,?,?)",
                    [(str(r[0]), str(r[1] or ""), float(r[2] or 0) + mov.get(str(r[0]), 0.0)) for r in rubros])
    con.executemany("INSERT OR REPLACE INTO fin_centros VALUES (?)", [(c,) for c in sorted(centros)])
    con.commit()
    con.close()
    return len(filas)


def _preparar():
    con = _con()
    nt = con.execute("SELECT COUNT(*) FROM fin_terceros").fetchone()[0]
    nc = con.execute("SELECT COUNT(*) FROM fin_catalogo").fetchone()[0]
    nce = con.execute("SELECT COUNT(*) FROM fin_centros").fetchone()[0]
    nv = con.execute("SELECT COUNT(*) FROM fin_rubros WHERE valor IS NOT NULL").fetchone()[0]
    con.close()
    if nt == 0:
        sembrar_terceros()
    if nc == 0 or nce == 0 or nv == 0:
        copiar_catalogo()


# ---------- nombres de cuentas ----------
GRUPOS_CGC = {"1384": "Otras cuentas por cobrar", "2424": "Descuentos de nómina", "2436": "Retención en la fuente e impuesto de timbre",
              "2490": "Otras cuentas por pagar", "2511": "Beneficios a los empleados a corto plazo", "5101": "Sueldos y salarios",
              "5102": "Contribuciones imputadas", "5103": "Contribuciones efectivas", "5104": "Aportes sobre la nómina",
              "5107": "Prestaciones sociales"}


def nombres_provisionales():
    # Nombre provisional = grupo del catálogo de cuentas (4 dígitos) + concepto más usado con esa cuenta.
    from collections import Counter
    con = _con()
    cnt = {}
    for nom, deb, cre in con.execute("SELECT nombre, debito, credito FROM fin_catalogo"):
        n = re.sub(r"\s*/\s*SALARIOS\s*$", "", str(nom or ""), flags=re.I)
        n = re.sub(r"\bUGG\b", "", n).strip()
        for c in (deb, cre):
            if c and str(c).strip():
                cnt.setdefault(str(c).strip(), Counter())[n] += 1
    con.close()
    out = {}
    for c, k in cnt.items():
        conc = k.most_common(1)[0][0]
        conc = conc if len(conc) <= 4 else conc.capitalize()
        g = GRUPOS_CGC.get(c[:4], "")
        out[c] = (g + " - " + conc) if g and conc else (g or conc)
    return out


def importar_plan(archivo):
    # Plan de cuentas en Excel: una columna con el código y otra con el nombre.
    d = pd.read_excel(archivo, dtype=str)
    cc = [c for c in d.columns if re.search(r"cuenta|c[oó]digo|cod", str(c), re.I)]
    cn = [c for c in d.columns if re.search(r"nombre|descrip", str(c), re.I)]
    ccod = cc[0] if cc else d.columns[0]
    cnom = cn[0] if cn else d.columns[1]
    con = _con()
    n = 0
    for cod, nom in zip(d[ccod], d[cnom]):
        cod = _digitos(cod)
        if cod and isinstance(nom, str) and nom.strip():
            con.execute("INSERT OR REPLACE INTO fin_cuentas VALUES (?,?)", (cod, nom.strip()))
            n += 1
    con.commit()
    con.close()
    return n


# ---------- recepción y validación ----------
def _base_proceso(p):
    return re.sub(r"\.\d+$", "", str(p or "").strip())


def _catalogo(con):
    return {x[0]: x for x in con.execute("SELECT cod_erp, nombre, rubro, debito, credito FROM fin_catalogo")}


def _asiento(d, cat):
    # Movimientos contables del lote: valor positivo -> débito a la cuenta débito y crédito a la cuenta crédito; negativo se invierte.
    v = _num(d["Amount"])
    conc = d["IntegrationConcept"].map(lambda c: str(c).strip())
    deb = conc.map(lambda c: cat.get(c, ("", "", "", "", ""))[3])
    cre = conc.map(lambda c: cat.get(c, ("", "", "", "", ""))[4])
    pos = v >= 0
    movs = pd.concat([
        pd.DataFrame({"Cuenta": deb.where(pos, cre), "Débito": v.abs(), "Crédito": 0.0}),
        pd.DataFrame({"Cuenta": cre.where(pos, deb), "Débito": 0.0, "Crédito": v.abs()}),
    ], ignore_index=True)
    return movs[movs["Cuenta"].astype(str).str.strip() != ""]


def _comprometido(con, excluir=0):
    # Valor ya comprometido por rubro en lotes de nómina aprobados en Financiera.
    cat = _catalogo(con)
    tot = {}
    for lid, in con.execute("SELECT id FROM fin_lotes WHERE tipo='NOMINA' AND estado='Aprobado' AND id<>?", (excluir,)).fetchall():
        for (datos,) in con.execute("SELECT datos FROM fin_filas WHERE lote_id=?", (lid,)):
            d = json.loads(datos)
            rub = cat.get(str(d.get("IntegrationConcept") or "").strip(), ("", "", "", "", ""))[2]
            if rub:
                try:
                    tot[rub] = tot.get(rub, 0.0) + float(d.get("Amount") or 0)
                except Exception:
                    pass
    return tot


def _por_rubro(con, d, cat):
    x = d.copy()
    x["_v"] = _num(x["Amount"])
    x["_r"] = x["IntegrationConcept"].map(lambda c: cat.get(str(c).strip(), ("", "", "", "", ""))[2])
    x = x[x["_r"].astype(str).str.strip() != ""]
    return x.groupby("_r")["_v"].sum().to_dict()


def _validar(con, lote_id, tipo, df, filas_decl, valor_decl, proceso):
    k = CLAVES[tipo]
    res = []

    def r(regla, nivel, detalle):
        res.append((lote_id, regla, nivel, detalle))

    # 1. estructura
    faltan = [c for c in ESTRUCTURAS[tipo] if c not in df.columns]
    if faltan:
        r("Estructura del archivo", "ERROR", "Faltan columnas: " + ", ".join(faltan))
    else:
        r("Estructura del archivo", "OK", "Las %d columnas esperadas están presentes." % len(ESTRUCTURAS[tipo]))
    # 2. duplicado
    base = _base_proceso(proceso)
    otros = [x for x in con.execute("SELECT id, process_id, estado FROM fin_lotes WHERE tipo=? AND id<>?", (tipo, lote_id))
             if _base_proceso(x[1]) == base and x[2] != "Devuelto"]
    if otros:
        r("Proceso no repetido", "ERROR", "El ProcessId base %s ya fue recibido (lote %s, estado %s)." % (base, otros[0][0], otros[0][2]))
    else:
        r("Proceso no repetido", "OK", "El ProcessId no se ha recibido antes (o el anterior fue devuelto).")
    # 3. cuadre contra lo declarado por SIGEN
    valor_rec = float(_num(df[k["valor"]]).sum()) if k["valor"] and k["valor"] in df.columns else 0.0
    if len(df) != filas_decl or abs(valor_rec - valor_decl) > 0.5:
        r("Cuadre del lote", "ERROR", "SIGEN declaró %d filas / %s y se recibieron %d filas / %s." % (
            filas_decl, "{:,.0f}".format(valor_decl), len(df), "{:,.0f}".format(valor_rec)))
    else:
        r("Cuadre del lote", "OK", "%d filas y valor %s coinciden con lo declarado por SIGEN." % (len(df), "{:,.0f}".format(valor_rec)))
    # 4. campos obligatorios
    vacios = []
    for c in k["obligatorias"]:
        if c in df.columns:
            n = int(df[c].isna().sum() + (df[c].astype(str).str.strip() == "").sum())
            if n:
                vacios.append("%s (%d)" % (c, n))
    if vacios:
        r("Campos obligatorios", "ERROR", "Con vacíos: " + ", ".join(vacios))
    else:
        r("Campos obligatorios", "OK", "Todos los campos obligatorios están diligenciados.")
    # 5. terceros
    if k["ident"] in df.columns:
        ids = {_digitos(x) for x in df[k["ident"]] if _digitos(x)}
        if tipo == "TERCEROS":
            ya = {x[0] for x in con.execute("SELECT identificacion FROM fin_terceros")}
            nuevos = [i for i in ids if i not in ya]
            r("Terceros", "OK", "%d terceros nuevos y %d que ya existían (se actualizan al aprobar)." % (len(nuevos), len(ids) - len(nuevos)))
        else:
            ya = {x[0] for x in con.execute("SELECT identificacion FROM fin_terceros")}
            falta = sorted(i for i in ids if i not in ya)
            if falta:
                r("Terceros creados", "ALERTA", "%d terceros no existen en Financiera: %s. Envíe primero el lote de terceros." % (
                    len(falta), ", ".join(falta[:8]) + (" ..." if len(falta) > 8 else "")))
            else:
                r("Terceros creados", "OK", "Los %d terceros del lote existen en Financiera." % len(ids))
    # 6. presupuesto / contabilidad
    if k["concepto"] and k["concepto"] in df.columns:
        cat = {x[0]: x for x in con.execute("SELECT cod_erp, nombre, rubro, debito, credito FROM fin_catalogo")}
        conceptos = {str(x).strip() for x in df[k["concepto"]].dropna()}
        sin = sorted(c for c in conceptos if c not in cat)
        sin_cta = sorted(c for c in conceptos if c in cat and (not cat[c][3] or not cat[c][4]))
        if sin:
            r("Conceptos en el catálogo", "ALERTA", "Sin cuenta ni rubro en el catálogo de Financiera: " + ", ".join(sin[:8]))
        elif sin_cta:
            r("Conceptos en el catálogo", "ALERTA", "Sin cuenta débito o crédito: " + ", ".join(sin_cta[:8]))
        else:
            r("Conceptos en el catálogo", "OK", "Los %d conceptos tienen rubro y cuentas débito/crédito." % len(conceptos))
        if k["cdp"] in df.columns:
            sin_cdp = int(df[k["cdp"]].isna().sum() + (df[k["cdp"]].astype(str).str.strip().isin(["", "None", "nan"])).sum())
            r("CDP en el gasto", "ALERTA" if sin_cdp else "OK",
              ("%d filas sin CDP (verifique si son descuentos, que no llevan CDP)." % sin_cdp) if sin_cdp else "Todas las filas traen CDP.")
    # 6b. centros de costo
    if tipo == "NOMINA" and "DimCenter" in df.columns:
        centros = {x[0] for x in con.execute("SELECT centro FROM fin_centros")}
        usados = {str(c).strip() for c in df["DimCenter"].dropna() if str(c).strip()}
        sin_c = int((df["DimCenter"].isna() | (df["DimCenter"].astype(str).str.strip() == "")).sum())
        fuera = sorted(c for c in usados if c not in centros)
        if not centros:
            r("Centros de costo", "ALERTA", "Financiera no tiene la estructura de centros de costo cargada (use «Recargar catálogo contable»).")
        elif fuera:
            r("Centros de costo", "ALERTA", "Centros que no existen en la estructura de Financiera: " + ", ".join(fuera[:8]))
        else:
            r("Centros de costo", "OK", "La imputación de los %d centros usados corresponde a la estructura definida%s." % (
                len(usados), (" (%d filas sin centro, normal en descuentos)" % sin_c) if sin_c else ""))
    # 6c. periodo contable habilitado
    colf = {"NOMINA": "TransDate", "PROVISIONES": "FECHATRANSACCION"}.get(tipo)
    if colf and colf in df.columns:
        fechas = pd.to_datetime(df[colf], errors="coerce").dropna()
        if len(fechas):
            per = "%04d-%02d" % (fechas.iloc[0].year, fechas.iloc[0].month)
            est = con.execute("SELECT estado FROM fin_periodos WHERE periodo=?", (per,)).fetchone()
            if est and est[0] == "Cerrado":
                r("Periodo contable", "ERROR", "El periodo contable %s está cerrado en Financiera." % per)
            else:
                r("Periodo contable", "OK", "El periodo contable %s está habilitado." % per)
        else:
            r("Periodo contable", "ALERTA", "No se pudo leer la fecha de transacción (%s)." % colf)
    # 6d. equilibrio débito / crédito y disponibilidad presupuestal (nómina)
    if tipo == "NOMINA" and all(c in df.columns for c in ("Amount", "IntegrationConcept")):
        cat = _catalogo(con)
        mv = _asiento(df, cat)
        dif = float(mv["Débito"].sum() - mv["Crédito"].sum())
        if abs(dif) > 0.5:
            r("Equilibrio débito / crédito", "ERROR", "El comprobante no cuadra: débito %s, crédito %s (diferencia %s)." % (
                "{:,.0f}".format(mv["Débito"].sum()), "{:,.0f}".format(mv["Crédito"].sum()), "{:,.0f}".format(dif)))
        else:
            r("Equilibrio débito / crédito", "OK", "Comprobante preliminar cuadrado: %s en débito y en crédito." % "{:,.0f}".format(mv["Débito"].sum()))
        valores = {x[0]: x[1] for x in con.execute("SELECT rubro, valor FROM fin_rubros")}
        previo = _comprometido(con, lote_id)
        pasa, sin_v = [], []
        for rub, x in _por_rubro(con, df, cat).items():
            tot = float(valores.get(rub) or 0)
            if tot <= 0:
                sin_v.append(rub)
            elif previo.get(rub, 0.0) + x > tot + 0.5:
                pasa.append("%s (lote %s, disponible %s)" % (rub, "{:,.0f}".format(x), "{:,.0f}".format(tot - previo.get(rub, 0.0))))
        if pasa:
            r("Disponibilidad presupuestal", "ALERTA", "Observación: el lote supera el valor del CDP en: " + "; ".join(pasa[:5]))
        elif sin_v:
            r("Disponibilidad presupuestal", "ALERTA", "Observación: rubros sin valor de CDP cargado: " + ", ".join(sin_v[:6]))
        else:
            r("Disponibilidad presupuestal", "OK", "Hay disponibilidad en el CDP de todos los rubros del lote.")
    # 7. cuentas bancarias (terceros)
    if tipo == "TERCEROS" and "NumeroCuentaBancaria" in df.columns:
        mal = []
        for _, f in df.iterrows():
            cta = _digitos(f.get("NumeroCuentaBancaria"))
            if cta and (len(cta) < 5 or len(cta) > 20 or not str(f.get("CodigoBanco") or "").strip()):
                mal.append(str(f.get("NumeroIdentificacion")))
        r("Cuentas bancarias", "ALERTA" if mal else "OK",
          ("Cuenta con formato dudoso o sin banco: " + ", ".join(mal[:8])) if mal else "Las cuentas bancarias tienen formato y banco.")
    con.executemany("INSERT INTO fin_validaciones VALUES (?,?,?,?)", res)
    return any(x[2] == "ERROR" for x in res)


def valor_de(df, tipo):
    c = CLAVES[_tipo(tipo)]["valor"]
    return float(_num(df[c]).sum()) if c and c in df.columns else 0.0


def valor_ie(df, tipo):
    # Devuelve (valor ingresos, valor egresos). Nómina y patronales: TransactionType I = ingreso, E = egreso.
    t = _tipo(tipo)
    if t == "TERCEROS":
        return 0.0, 0.0
    if t == "PROVISIONES":
        return valor_de(df, t), 0.0
    if "Amount" not in df.columns or "TransactionType" not in df.columns:
        return valor_de(df, t), 0.0
    a = _num(df["Amount"])
    tt = df["TransactionType"].astype(str).str.upper().str.strip()
    return float(a[tt == "I"].sum()), float(a[tt == "E"].sum())


def enviar_lote(df, reporte, process_id, periodo="", usuario=None):
    # SIGEN entrega el lote (misma estructura del reporte de integración). Devuelve (id del lote, estado).
    _preparar()
    tipo = _tipo(reporte)
    filas_decl, valor_decl = len(df), valor_de(df, tipo)
    payload = df.to_json(orient="records", force_ascii=False, default_handler=str, date_format="iso")
    recibido = pd.DataFrame(json.loads(payload))
    con = _con()
    cur = con.execute("INSERT INTO fin_lotes (process_id, tipo, reporte, periodo, fecha_envio, usuario_envia, filas, valor_total, estado, valor_ingresos, valor_egresos) "
                      "VALUES (?,?,?,?,?,?,?,?, 'Recibido', ?, ?)",
                      (str(process_id), tipo, str(reporte), str(periodo), _ahora(), usuario if usuario is not None else usuario_actual(),
                       filas_decl, valor_decl, *valor_ie(df, tipo)))
    lote = cur.lastrowid
    con.executemany("INSERT INTO fin_filas VALUES (?,?,?)",
                    [(lote, i, json.dumps(rec, ensure_ascii=False)) for i, rec in enumerate(json.loads(payload), 1)])
    hay_error = _validar(con, lote, tipo, recibido, filas_decl, valor_decl, process_id)
    estado = "Con errores" if hay_error else "En revisión"
    con.execute("UPDATE fin_lotes SET estado=?, fecha_estado=? WHERE id=?", (estado, _ahora(), lote))
    con.commit()
    con.close()
    return lote, estado


# ---------- consultas ----------
def _rellenar_ie(con):
    for lid, tipo in con.execute("SELECT id, tipo FROM fin_lotes WHERE valor_ingresos IS NULL OR valor_egresos IS NULL").fetchall():
        filas = [json.loads(x[0]) for x in con.execute("SELECT datos FROM fin_filas WHERE lote_id=?", (lid,))]
        vi, ve = valor_ie(pd.DataFrame(filas), tipo) if filas else (0.0, 0.0)
        con.execute("UPDATE fin_lotes SET valor_ingresos=?, valor_egresos=? WHERE id=?", (vi, ve, lid))
    con.commit()


def lotes():
    con = _con()
    _rellenar_ie(con)
    df = pd.read_sql_query("SELECT id, process_id, tipo, reporte, periodo, fecha_envio, usuario_envia, filas, valor_total, estado, "
                           "observacion, revisor, fecha_estado, numero_aprobacion, valor_ingresos, valor_egresos FROM fin_lotes ORDER BY id DESC", con)
    con.close()
    return df


def filas_lote(lote_id):
    con = _con()
    datos = [json.loads(x[0]) for x in con.execute("SELECT datos FROM fin_filas WHERE lote_id=? ORDER BY n", (lote_id,))]
    con.close()
    d = pd.DataFrame(datos)
    for c in d.columns:
        if "date" in str(c).lower() or "fecha" in str(c).lower():
            s = d[c]
            num = pd.to_numeric(s, errors="coerce")
            ms = num.where(num > 1e11)  # lotes antiguos: la fecha quedó como milisegundos
            f = pd.to_datetime(ms, unit="ms", errors="coerce")
            f2 = pd.to_datetime(s.where(ms.isna()), errors="coerce")
            f = f.fillna(f2)
            if f.notna().any():
                d[c] = f.dt.normalize()
    return d


def validaciones(lote_id):
    con = _con()
    df = pd.read_sql_query("SELECT regla, nivel, detalle FROM fin_validaciones WHERE lote_id=? ORDER BY rowid", con, params=(lote_id,))
    con.close()
    return df


def decidir(lote_id, aprobar, observacion, revisor, estado=None):
    con = _con()
    estado = estado or ("Aprobado" if aprobar else "Devuelto")
    con.execute("UPDATE fin_lotes SET estado=?, observacion=?, revisor=?, fecha_estado=? WHERE id=?",
                (estado, observacion or "", revisor or "", _ahora(), lote_id))
    if aprobar and not con.execute("SELECT numero_aprobacion FROM fin_lotes WHERE id=?", (lote_id,)).fetchone()[0]:
        # número de registro en Financiera: FIN-año-consecutivo (uno por lote aprobado)
        pref = "FIN-%s-" % datetime.now().strftime("%Y")
        ult = [int(x[0].split("-")[-1]) for x in con.execute("SELECT numero_aprobacion FROM fin_lotes WHERE numero_aprobacion LIKE ?", (pref + "%",))]
        con.execute("UPDATE fin_lotes SET numero_aprobacion=? WHERE id=?", (pref + "%04d" % ((max(ult) if ult else 0) + 1), lote_id))
    tipo = con.execute("SELECT tipo FROM fin_lotes WHERE id=?", (lote_id,)).fetchone()[0]
    if aprobar and tipo == "TERCEROS":
        for (datos,) in con.execute("SELECT datos FROM fin_filas WHERE lote_id=?", (lote_id,)).fetchall():
            d = json.loads(datos)
            ident = _digitos(d.get("NumeroIdentificacion"))
            nombre = " ".join(str(d.get(c) or "").strip() for c in ("PrimerNombreRazonSocial", "SegundoNombre", "PrimerApellido", "SegundoApellido")).strip()
            if ident:
                con.execute("INSERT OR REPLACE INTO fin_terceros VALUES (?,?,?,?)", (ident, nombre, "Lote %s" % lote_id, _ahora()))
    con.commit()
    con.close()


# ---------- informe de inconsistencias (lo que Financiera le devuelve a Talento Humano) ----------
def inconsistencias(lote_id):
    con = _con()
    tipo = con.execute("SELECT tipo FROM fin_lotes WHERE id=?", (lote_id,)).fetchone()[0]
    cat = _catalogo(con)
    terc = {x[0] for x in con.execute("SELECT identificacion FROM fin_terceros")}
    centros = {x[0] for x in con.execute("SELECT centro FROM fin_centros")}
    valores = {x[0]: x[1] for x in con.execute("SELECT rubro, valor FROM fin_rubros")}
    previo = _comprometido(con, lote_id)
    vals = pd.read_sql_query("SELECT regla AS Validación, nivel AS Nivel, detalle AS Detalle FROM fin_validaciones WHERE lote_id=? AND nivel<>'OK' ORDER BY rowid",
                             con, params=(lote_id,))
    con.close()
    df = filas_lote(lote_id)
    filas = []

    def add(regla, i, concepto, ident, valor, afecta, detalle):
        filas.append({"Validación": regla, "Fila": i, "Concepto": concepto, "Identificación": ident, "Valor": valor, "Cuenta / rubro afectado": afecta, "Detalle": detalle})

    if tipo == "NOMINA" and len(df):
        por_rub = {}
        for i, f in enumerate(df.to_dict("records"), 1):
            conc = str(f.get("IntegrationConcept") or "").strip()
            ident = str(f.get("Identification") or "")
            try:
                val = float(f.get("Amount") or 0)
            except Exception:
                val = 0.0
            c = cat.get(conc)
            if c is None:
                add("Conceptos en el catálogo", i, conc, ident, val, "", "El concepto no existe en el catálogo de Financiera.")
            else:
                if not c[3] or not c[4]:
                    add("Equilibrio débito / crédito", i, conc, ident, val, c[3] or c[4] or "", "El concepto no tiene cuenta %s." % ("débito" if not c[3] else "crédito"))
                if c[2]:
                    por_rub[c[2]] = por_rub.get(c[2], 0.0) + val
                    if str(f.get("CdpId") or "").strip() in ("", "None", "nan"):
                        add("CDP en el gasto", i, conc, ident, val, c[2], "La fila de gasto no trae CDP.")
            if _digitos(ident) and _digitos(ident) not in terc:
                add("Terceros creados", i, conc, ident, val, "", "El tercero no existe en Financiera.")
            dc = str(f.get("DimCenter") or "").strip()
            if centros and dc and dc not in centros:
                add("Centros de costo", i, conc, ident, val, dc, "El centro de costo no existe en la estructura de Financiera.")
        for rub, x in por_rub.items():
            tot = float(valores.get(rub) or 0)
            if tot > 0 and previo.get(rub, 0.0) + x > tot + 0.5:
                add("Disponibilidad presupuestal", "", "", "", x, rub, "Supera el CDP: disponible %s." % "{:,.0f}".format(tot - previo.get(rub, 0.0)))
    elif tipo == "PROVISIONES" and len(df):
        for i, f in enumerate(df.to_dict("records"), 1):
            ident = str(f.get("TERCERO") or "")
            if _digitos(ident) and _digitos(ident) not in terc:
                add("Terceros creados", i, str(f.get("CONCEPTOPAGO") or ""), ident, f.get("VALOR"), "", "El tercero no existe en Financiera.")
    elif tipo == "TERCEROS" and len(df):
        for i, f in enumerate(df.to_dict("records"), 1):
            cta = _digitos(f.get("NumeroCuentaBancaria"))
            if cta and (len(cta) < 5 or len(cta) > 20 or not str(f.get("CodigoBanco") or "").strip()):
                add("Cuentas bancarias", i, "", str(f.get("NumeroIdentificacion") or ""), "", cta, "Cuenta con formato dudoso o sin banco.")
    out = pd.DataFrame(filas, columns=["Validación", "Fila", "Concepto", "Identificación", "Valor", "Cuenta / rubro afectado", "Detalle"])
    resumen = vals.rename(columns={"Validación": "Validación"})
    return resumen, out


# ---------- reportes de Financiera ----------
def reportes(lote_id):
    # Devuelve dict nombre -> DataFrame: Presupuestal, Contable, Financiero, Terceros, Detalle.
    con = _con()
    tipo = con.execute("SELECT tipo FROM fin_lotes WHERE id=?", (lote_id,)).fetchone()[0]
    cat = {x[0]: x for x in con.execute("SELECT cod_erp, nombre, rubro, debito, credito FROM fin_catalogo")}
    nom_rubro = {x[0]: x[1] for x in con.execute("SELECT rubro, nombre FROM fin_rubros")}
    nom_cuenta = {x[0]: x[1] for x in con.execute("SELECT cuenta, nombre FROM fin_cuentas")}
    con.close()
    df = filas_lote(lote_id)
    out = {}
    if tipo == "NOMINA" and len(df):
        d = df.copy()
        d["_v"] = _num(d["Amount"])
        d["Rubro"] = d["IntegrationConcept"].map(lambda c: cat.get(str(c).strip(), ("", "", "Sin rubro", "", ""))[2] or "Sin rubro")
        d["Cuenta débito"] = d["IntegrationConcept"].map(lambda c: cat.get(str(c).strip(), ("", "", "", "", ""))[3])
        d["Cuenta crédito"] = d["IntegrationConcept"].map(lambda c: cat.get(str(c).strip(), ("", "", "", "", ""))[4])
        pres = d[d["Rubro"] != "Sin rubro"].groupby(["Rubro", "CdpId"], dropna=False)["_v"].sum().reset_index()
        pres.columns = ["Rubro", "CDP", "Valor comprometido"]
        pres.insert(1, "Nombre del rubro", pres["Rubro"].map(lambda r: nom_rubro.get(str(r), "") or "Sin nombre"))
        out["Presupuestal"] = pres
        # valor positivo: débito a la cuenta débito y crédito a la cuenta crédito; valor negativo: se invierte
        pos = d["_v"] >= 0
        # Cuenta como en el Excel de Financiera: UGG.000.<cuenta>.<rubro>.0.0 (gasto/débito) y UGG.000.<cuenta>.A-000.0.0 (por pagar/crédito)
        _ua = str(d["dataAreaId"].dropna().iloc[0]).upper() if "dataAreaId" in d.columns and d["dataAreaId"].notna().any() else "UGG"
        _rb = d["Rubro"].where(d["Rubro"] != "Sin rubro", "A-000")
        _cd = pd.Series([("%s.000.%s.%s.0.0" % (_ua, a, b)) if str(a).strip() else "" for a, b in zip(d["Cuenta débito"], _rb)], index=d.index)
        _cc = pd.Series([("%s.000.%s.A-000.0.0" % (_ua, a)) if str(a).strip() else "" for a in d["Cuenta crédito"]], index=d.index)
        movs = pd.concat([
            pd.DataFrame({"Cuenta": _cd.where(pos, _cc), "Débito": d["_v"].abs(), "Crédito": 0.0}),
            pd.DataFrame({"Cuenta": _cc.where(pos, _cd), "Débito": 0.0, "Crédito": d["_v"].abs()}),
        ], ignore_index=True)
        movs = movs[movs["Cuenta"].astype(str).str.strip() != ""]
        cont = movs.groupby("Cuenta")[["Débito", "Crédito"]].sum().reset_index()
        tot = pd.DataFrame([{"Cuenta": "TOTAL", "Débito": cont["Débito"].sum(), "Crédito": cont["Crédito"].sum()}])
        out["Contable"] = pd.concat([cont, tot], ignore_index=True)
        fin = d.groupby(["Identification", "VendName"], dropna=False)["_v"].sum().reset_index()
        fin.columns = ["Identificación", "Tercero", "Cuenta por pagar"]
        out["Financiero"] = fin
    elif tipo == "PROVISIONES" and len(df):
        d = df.copy()
        d["_v"] = _num(d["VALOR"])
        g = d.groupby(["CONCEPTOPAGO", "DESCRIPCION"], dropna=False)["_v"].sum().reset_index()
        g.columns = ["Concepto", "Descripción", "Valor provisionado"]
        out["Provisión por concepto"] = g
        f = d.groupby(["TERCERO", "BENEFICIARIOPAGO"], dropna=False)["_v"].sum().reset_index()
        f.columns = ["Tercero", "Beneficiario", "Valor"]
        out["Financiero"] = f
    elif tipo == "TERCEROS" and len(df):
        cols = [c for c in ("NumeroIdentificacion", "PrimerNombreRazonSocial", "PrimerApellido", "TipoIdentificacion", "NombreBanco",
                            "TipoCuenta", "NumeroCuentaBancaria", "Correo") if c in df.columns]
        out["Terceros"] = df[cols]
    out["Detalle del lote"] = df
    return out


_DINERO = ("Valor comprometido", "Débito", "Crédito", "Cuenta por pagar", "Valor provisionado", "Valor", "Amount", "VALOR")


def excel_bytes(dic, titulo="Financiera (simulado)"):
    # Excel con cada reporte como tabla con estilo, valores con separador de miles y sin filas inmovilizadas.
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo
    wb = Workbook()
    wb.remove(wb.active)
    azul = PatternFill("solid", fgColor="1B3F8F")
    gris = PatternFill("solid", fgColor="E6EDF7")
    borde = Side(style="thin", color="BFC9D9")
    for k, (nombre, d) in enumerate(dic.items()):
        ws = wb.create_sheet(nombre[:31])
        ws.cell(1, 1, titulo + " · " + nombre).font = Font(bold=True, size=13)
        cols = [str(c) for c in d.columns]
        for j, c in enumerate(cols, 1):
            cell = ws.cell(3, j, c)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = azul
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for i, fila in enumerate(d.itertuples(index=False), 4):
            total = any(str(v) == "TOTAL" for v in fila)
            for j, v in enumerate(fila, 1):
                if not isinstance(v, (list, dict)) and pd.isna(v):
                    v = None
                cell = ws.cell(i, j, v)
                cell.border = Border(bottom=borde)
                if cols[j - 1] in _DINERO and isinstance(v, (int, float)):
                    cell.number_format = "#,##0"
                if hasattr(v, "year") and hasattr(v, "month"):
                    if hasattr(v, "to_pydatetime"):
                        cell.value = v.to_pydatetime()
                    cell.number_format = "yyyy-mm-dd"
                if total:
                    cell.font = Font(bold=True)
                    cell.fill = gris
        ult = 3 + max(len(d), 1)
        if len(d):
            tb = Table(displayName="T%d_%s" % (k + 1, re.sub(r"\W", "", nombre)[:20]), ref="A3:%s%d" % (get_column_letter(len(cols)), ult))
            tb.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(tb)
        for j, c in enumerate(cols, 1):
            ancho = max([len(c)] + [len("{:,.0f}".format(v)) if isinstance(v, (int, float)) else len(str(v)) for v in d[d.columns[j - 1]].head(300)])
            ws.column_dimensions[get_column_letter(j)].width = min(max(ancho + 3, 12), 60)
        ws.row_dimensions[3].height = 30
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def excel_original(lote_id):
    # El reporte tal como llegó, con el mismo formato que genera SIGEN (si el generador de SIGEN está disponible).
    con = _con()
    tipo, process = con.execute("SELECT tipo, process_id FROM fin_lotes WHERE id=?", (lote_id,)).fetchone()
    con.close()
    df = filas_lote(lote_id)
    try:
        if tipo == "PROVISIONES":
            import integracion_provisiones as m
        elif tipo == "TERCEROS":
            import integracion_terceros as m
        else:
            import integracion_erp as m
        datos = m.df_a_excel_bytes(df)
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(datos))
            for ws in wb.worksheets:
                for fila in ws.iter_rows():
                    for cel in fila:
                        if hasattr(cel.value, "year") and hasattr(cel.value, "month"):
                            cel.number_format = "yyyy-mm-dd"
            b = io.BytesIO()
            wb.save(b)
            datos = b.getvalue()
        except Exception:
            pass
        return datos
    except Exception:
        return excel_bytes({"Reporte recibido": df}, "Lote %s · %s" % (lote_id, process))


def _pesos(v):
    try:
        return "$ " + "{:,.0f}".format(float(v)).replace(",", ".")
    except Exception:
        return str(v)


# ---------- consulta en SIGEN de los lotes aprobados ----------
def consultar_aprobados():
    import streamlit as st
    st.title("✅ Lotes aprobados en Financiera")
    st.caption("Consulta de los procesos que Financiera ya aprobó y contabilizó: quién los aprobó, cuándo y con qué comprobante.")
    df = lotes()
    df = df[df["estado"] == "Aprobado"].copy()
    if df.empty:
        st.info("Todavía no hay lotes aprobados por Financiera.")
        return
    df["_f"] = pd.to_datetime(df["fecha_estado"], format="%Y/%m/%d %H:%M", errors="coerce")
    c1, c2, c3 = st.columns(3)
    tipo = c1.selectbox("Reporte", ["Todos"] + sorted(df["reporte"].dropna().astype(str).unique().tolist()), key="la_tipo")
    per = c2.selectbox("Periodo", ["Todos"] + sorted(df["periodo"].dropna().astype(str).unique().tolist(), reverse=True), key="la_per")
    txt = c3.text_input("Buscar por ProcessId o N.º de comprobante", key="la_txt")
    f1, f2 = st.columns(2)
    fmin = df["_f"].min().date() if df["_f"].notna().any() else datetime.now().date()
    fmax = df["_f"].max().date() if df["_f"].notna().any() else datetime.now().date()
    desde = f1.date_input("Aprobados desde", value=fmin, key="la_desde")
    hasta = f2.date_input("Aprobados hasta", value=fmax, key="la_hasta")
    if tipo != "Todos":
        df = df[df["reporte"].astype(str) == tipo]
    if per != "Todos":
        df = df[df["periodo"].astype(str) == per]
    if txt.strip():
        q = txt.strip().lower()
        df = df[df["process_id"].astype(str).str.lower().str.contains(q, regex=False) | df["numero_aprobacion"].astype(str).str.lower().str.contains(q, regex=False)]
    ok = df["_f"].isna() | ((df["_f"].dt.date >= desde) & (df["_f"].dt.date <= hasta))
    df = df[ok]
    if df.empty:
        st.warning("No hay lotes aprobados con esos filtros.")
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Lotes aprobados", len(df))
    m2.metric("Valor ingresos", _pesos(df["valor_ingresos"].sum()))
    m3.metric("Valor egresos", _pesos(df["valor_egresos"].sum()))
    ver = pd.DataFrame({
        "N.º comprobante": df["numero_aprobacion"].fillna(""),
        "ProcessId": df["process_id"],
        "Reporte": df["reporte"],
        "Periodo": df["periodo"],
        "Valor ingresos": [_pesos(x) for x in df["valor_ingresos"]], "Valor egresos": [_pesos(x) for x in df["valor_egresos"]],
        "Filas": df["filas"],
        "Enviado por": df["usuario_envia"].fillna(""),
        "Fecha de envío": df["fecha_envio"].astype(str).str.replace("/", "-"),
        "Aprobado por": df["revisor"].fillna(""),
        "Fecha de aprobación": df["fecha_estado"].astype(str).str.replace("/", "-"),
    })
    st.dataframe(ver, width="stretch", hide_index=True)
    exp = ver.copy()
    exp["Valor ingresos"] = df["valor_ingresos"].values
    exp["Valor egresos"] = df["valor_egresos"].values
    st.download_button("📥 Descargar la consulta (Excel)", data=excel_bytes({"Lotes aprobados": exp}, "Lotes aprobados en Financiera"),
                       file_name="Lotes_aprobados_Financiera.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="la_dl")
    opc = {"%s · %s" % (r["numero_aprobacion"], r["process_id"]): int(r["id"]) for _, r in df.iterrows()}
    sel = st.selectbox("Ver el detalle de un lote aprobado", list(opc.keys()), index=None, placeholder="Escoja un lote", key="la_sel")
    if sel is None:
        return
    r = df[df["id"] == opc[sel]].iloc[0]
    st.markdown("**Comprobante:** %s  ·  **ProcessId:** %s  ·  **Reporte:** %s  ·  **Periodo:** %s" % (r["numero_aprobacion"], r["process_id"], r["reporte"], r["periodo"]))
    st.markdown("**Aprobado por:** %s  ·  **Fecha de aprobación:** %s" % (r["revisor"] or "-", str(r["fecha_estado"]).replace("/", "-")))
    _ci, _ce = st.columns(2)
    _ci.metric("Valor ingresos", _pesos(r["valor_ingresos"]))
    _ce.metric("Valor egresos", _pesos(r["valor_egresos"]))
    st.markdown("**Enviado por:** %s  ·  **Fecha de envío:** %s  ·  **Filas:** %d" % (
        r["usuario_envia"] or "-", str(r["fecha_envio"]).replace("/", "-"), int(r["filas"])))
    if str(r["observacion"] or "").strip():
        st.markdown("**Observación de Financiera:** %s" % r["observacion"])


# ---------- pantallas ----------
def mostrar_estado_envios():
    # Lado SIGEN: respuesta de Financiera a lo enviado.
    import streamlit as st
    df = lotes()
    if df.empty:
        st.caption("Aún no se ha enviado nada a Financiera.")
        return
    icono = {"En revisión": "🟡", "Con errores": "🔴", "Aprobado": "🟢", "Devuelto": "🟠", "Observado": "🟣", "Recibido": "⚪"}
    v = pd.DataFrame({"Estado": [icono.get(e, "") + " " + str(e) for e in df["estado"]], "N.º Financiera": df["numero_aprobacion"].fillna(""),
                      "ProcessId": df["process_id"],
                      "Reporte": df["reporte"], "Periodo": df["periodo"], "Enviado": df["fecha_envio"],
                      "Valor ingresos": [_pesos(x) for x in df["valor_ingresos"]], "Valor egresos": [_pesos(x) for x in df["valor_egresos"]], "Respuesta de Financiera": df["observacion"].fillna("")})
    st.dataframe(v, width="stretch", hide_index=True)
    # Solo avisa si el lote devuelto NO se ha vuelto a enviar (mismo reporte y periodo con un lote posterior).
    _pend_dev = []
    for _, _r in df[df["estado"] == "Devuelto"].iterrows():
        _reenv = df[(df["reporte"] == _r["reporte"]) & (df["periodo"] == _r["periodo"]) & (df["id"] > _r["id"])]
        if _reenv.empty:
            _pend_dev.append(_r["id"])
    dev = df[df["id"].isin(_pend_dev)]
    if len(dev):
        st.warning("Financiera devolvió %d lote(s). Corrija la novedad o el dato de origen en SIGEN y vuelva a generar e integrar el reporte." % len(dev))
    obs_ = df[df["estado"] == "Observado"]
    if len(obs_):
        st.info("Financiera hizo observaciones a %d lote(s). Revise la respuesta; el lote sigue en revisión de Financiera." % len(obs_))
    con_inc = df[df["estado"].isin(["Devuelto", "Observado", "Con errores"])]
    if len(con_inc):
        opc = {"Lote %d · %s · %s" % (r["id"], r["process_id"], r["estado"]): int(r["id"]) for _, r in con_inc.iterrows()}
        sel = st.selectbox("Informe de inconsistencias del lote", list(opc.keys()), index=None, placeholder="Escoja una opción", key="sig_inc_sel")
        if sel is not None:
            lid = opc[sel]
            res_, det_ = inconsistencias(lid)
            st.download_button("📥 Descargar informe de inconsistencias (Excel)",
                               data=excel_bytes({"Resumen": res_.rename(columns={"Validación": "Validación"}), "Detalle": det_}, "Inconsistencias · lote %d" % lid),
                               file_name="Inconsistencias_lote_%d.xlsx" % lid,
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="sig_inc_dl_%d" % lid)


def mostrar():
    import streamlit as st
    _preparar()
    st.title("🏦 Financiera (simulado)")
    st.caption("Simula el software financiero de la Entidad (Oracle). Recibe los lotes que SIGEN envía desde Reportes Integración, "
               "los valida y permite al Grupo de Financiera revisarlos y aprobarlos o devolverlos.")
    if st.session_state.get("fin_msg"):
        st.success(st.session_state.pop("fin_msg"))
    t1, t2, t3, t4 = st.tabs(["📥 Lotes recibidos", "🔎 Revisión y aprobación", "📊 Reportes", "⚙️ Simulador"])
    df = lotes()
    with t1:
        c = st.columns(4)
        c[0].metric("Lotes recibidos", len(df))
        c[1].metric("En revisión", int((df["estado"] == "En revisión").sum()) if len(df) else 0)
        c[2].metric("Aprobados", int((df["estado"] == "Aprobado").sum()) if len(df) else 0)
        c[3].metric("Devueltos / con errores", int(df["estado"].isin(["Devuelto", "Con errores"]).sum()) if len(df) else 0)
        if df.empty:
            st.info("Todavía no se ha recibido ningún lote. Genere un reporte en Reportes Integración y márquelo como enviado.")
        else:
            v = df[["id", "estado", "numero_aprobacion", "process_id", "reporte", "periodo", "fecha_envio", "usuario_envia", "filas", "valor_ingresos", "valor_egresos", "revisor", "observacion"]].copy()
            v["valor_ingresos"] = [_pesos(x) for x in v["valor_ingresos"]]
            v["valor_egresos"] = [_pesos(x) for x in v["valor_egresos"]]
            v["numero_aprobacion"] = v["numero_aprobacion"].fillna("")
            v.columns = ["Lote", "Estado", "N.º Financiera", "ProcessId", "Reporte", "Periodo", "Enviado", "Enviado por", "Filas", "Valor ingresos", "Valor egresos", "Revisor", "Observación"]
            st.dataframe(v, width="stretch", hide_index=True)
    with t2:
        pend = df[df["estado"].isin(ESTADOS_ABIERTOS)] if len(df) else df
        if pend.empty:
            st.info("No hay lotes pendientes de revisión.")
        else:
            opc = {"Lote %d · %s · %s · %s" % (r["id"], r["reporte"], r["process_id"], r["estado"]): int(r["id"]) for _, r in pend.iterrows()}
            sel = st.selectbox("Lote a revisar", list(opc.keys()), index=None, placeholder="Escoja una opción", key="fin_sel")
            if sel is not None:
                lid = opc[sel]
                fila = df[df["id"] == lid].iloc[0]
                dfl = filas_lote(lid)
                colid = CLAVES[fila["tipo"]]["ident"]
                nserv = len({_digitos(x) for x in dfl[colid] if _digitos(x)}) if colid in dfl.columns else 0
                st.markdown("**Origen:** SIGEN  ·  **Reporte:** %s  ·  **Periodo:** %s  ·  **Servidores / terceros:** %d  ·  **Filas:** %d" % (
                    fila["reporte"], fila["periodo"], nserv, int(fila["filas"])))
                _ci, _ce = st.columns(2)
                _ci.metric("Valor ingresos", _pesos(fila["valor_ingresos"]))
                _ce.metric("Valor egresos", _pesos(fila["valor_egresos"]))
                st.markdown("**Enviado por:** %s  ·  **Estado del proceso:** %s" % (
                    str(fila["usuario_envia"] or "-"),
                    {"En revisión": "Pendiente de revisión financiera", "Con errores": "Con errores: debe corregirse en SIGEN",
                     "Observado": "Observado, pendiente de respuesta"}.get(str(fila["estado"]), str(fila["estado"]))))
                st.markdown("**Resultado de las validaciones**")
                va = validaciones(lid)
                hay_error = False
                for _, x in va.iterrows():
                    ic = {"OK": "✅", "ALERTA": "⚠️", "ERROR": "❌"}.get(x["nivel"], "")
                    st.write("%s **%s** — %s" % (ic, x["regla"], x["detalle"]))
                    hay_error = hay_error or x["nivel"] == "ERROR"
                if fila["tipo"] == "NOMINA":
                    with st.expander("Comprobante contable preliminar (sin contabilizar)", expanded=True):
                        cp = reportes(lid).get("Contable")
                        if cp is not None:
                            vv = cp.copy()
                            for col in ("Débito", "Crédito"):
                                vv[col] = [_pesos(x) for x in vv[col]]
                            st.dataframe(vv, width="stretch", hide_index=True)
                with st.expander("Ver las filas del lote"):
                    dv = dfl.copy()
                    for c_ in dv.columns:
                        if str(dv[c_].dtype).startswith("datetime"):
                            dv[c_] = dv[c_].dt.strftime("%Y-%m-%d")
                    st.dataframe(dv, width="stretch", hide_index=True)
                d1, d2 = st.columns(2)
                d1.download_button("📥 Descargar el reporte tal como llegó (Excel)", data=excel_original(lid),
                                   file_name="Reporte_recibido_lote_%d.xlsx" % lid,
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="fin_orig_%d" % lid)
                res_i, det_i = inconsistencias(lid)
                d2.download_button("📥 Informe de inconsistencias (Excel)", data=excel_bytes({"Resumen": res_i, "Detalle": det_i}, "Inconsistencias · lote %d" % lid),
                                   file_name="Inconsistencias_lote_%d.xlsx" % lid,
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="fin_inc_%d" % lid)
                obs = st.text_area("Observación del revisor (obligatoria para observar o devolver)", key="fin_obs_%d" % lid, height=100)
                b1, b3, b2, _ = st.columns([1, 1, 1, 2])
                if b1.button("✅ Aprobar", type="primary", disabled=hay_error, key="fin_apr_%d" % lid):
                    decidir(lid, True, obs, usuario_actual())
                    st.session_state["fin_msg"] = "Lote %d aprobado y contabilizado. Comprobante: %s." % (lid, lotes().set_index("id").loc[lid, "numero_aprobacion"])
                    st.rerun()
                if b3.button("📝 Observar", key="fin_obv_%d" % lid):
                    if not obs.strip():
                        st.error("Escriba la observación para observar el lote.")
                    else:
                        decidir(lid, False, obs, usuario_actual(), estado="Observado")
                        st.session_state["fin_msg"] = "Lote %d observado: nómina verá la observación y el lote sigue en revisión." % lid
                        st.rerun()
                if b2.button("↩️ Devolver", key="fin_dev_%d" % lid):
                    if not obs.strip():
                        st.error("Escriba la observación para devolver el lote.")
                    else:
                        decidir(lid, False, obs, usuario_actual())
                        st.session_state["fin_msg"] = "Lote %d devuelto a nómina." % lid
                        st.rerun()
                if hay_error:
                    st.caption("Un lote con errores no se puede aprobar: devuélvalo para que Talento Humano lo corrija en SIGEN.")
                st.caption("Aprobar contabiliza el comprobante y genera su número. Observar deja el lote abierto con su comentario. Devolver lo regresa a Talento Humano para corrección en SIGEN.")
    with t3:
        if df.empty:
            st.info("Sin lotes para reportar.")
        else:
            opc = {"Lote %d · %s · %s · %s" % (r["id"], r["reporte"], r["process_id"], r["estado"]): int(r["id"]) for _, r in df.iterrows()}
            sel = st.selectbox("Lote", list(opc.keys()), index=None, placeholder="Escoja una opción", key="fin_rep_sel")
            if sel is not None:
                lid = opc[sel]
                rep = reportes(lid)
                est = df[df["id"] == lid].iloc[0]["estado"]
                num = df[df["id"] == lid].iloc[0]["numero_aprobacion"]
                if est != "Aprobado":
                    st.caption("Este lote está en estado «%s»: los reportes son preliminares hasta que se apruebe." % est)
                else:
                    st.success("Aprobado y contabilizado · N.º de comprobante en Financiera: %s" % num)
                for nombre, d in rep.items():
                    st.markdown("**%s**" % nombre)
                    v = d.copy()
                    for col in v.columns:
                        if col in ("Valor comprometido", "Débito", "Crédito", "Cuenta por pagar", "Valor provisionado", "Valor"):
                            v[col] = [_pesos(x) for x in v[col]]
                    st.dataframe(v, width="stretch", hide_index=True)
                if "Contable" in rep:
                    ult = rep["Contable"].iloc[-1]
                    if abs(ult["Débito"] - ult["Crédito"]) < 0.5:
                        st.success("Asiento cuadrado: débito = crédito.")
                    else:
                        st.error("Asiento descuadrado por %s." % _pesos(ult["Débito"] - ult["Crédito"]))
                rt = "Lote %d · %s%s" % (lid, df[df["id"] == lid].iloc[0]["process_id"], (" · " + str(num)) if est == "Aprobado" else "")
                c1, c2 = st.columns(2)
                c1.download_button("📥 Descargar reportes de Financiera (Excel)", data=excel_bytes(rep, rt), file_name="Financiera_lote_%d.xlsx" % lid,
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="fin_dl_%d" % lid)
                c2.download_button("📥 Descargar el reporte tal como llegó (Excel)", data=excel_original(lid), file_name="Reporte_recibido_lote_%d.xlsx" % lid,
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="fin_dlo_%d" % lid)
    with t4:
        con = _con()
        nt = con.execute("SELECT COUNT(*) FROM fin_terceros").fetchone()[0]
        nc = con.execute("SELECT COUNT(*) FROM fin_catalogo").fetchone()[0]
        con.close()
        st.write("Terceros existentes en Financiera: **%d** · Conceptos en el catálogo contable: **%d**" % (nt, nc))
        st.caption("La base inicial se toma de SIGEN (terceros y servidores ya reportados) y representa lo que ya existe en el Oracle.")
        a, b, _ = st.columns([1, 1, 2])
        if a.button("Recargar terceros desde SIGEN", key="fin_rt"):
            st.session_state["fin_msg"] = "%d terceros nuevos agregados." % sembrar_terceros()
            st.rerun()
        if b.button("Recargar catálogo contable", key="fin_rc"):
            st.session_state["fin_msg"] = "Catálogo recargado: %d conceptos." % copiar_catalogo()
            st.rerun()
        st.divider()
        st.markdown("**Nombres de las cuentas contables y de los rubros**")
        st.caption("Escriba el nombre de cada cuenta para que salga en el reporte contable. Los nombres de los rubros se toman de Parámetros Integración ERP.")
        n1, n2 = st.columns(2)
        if n1.button("✨ Autocompletar nombres (provisional)", key="fin_auto"):
            con = _con()
            prev = {x[0]: x[1] for x in con.execute("SELECT cuenta, nombre FROM fin_cuentas")}
            k = 0
            for c, nm in nombres_provisionales().items():
                if not str(prev.get(c) or "").strip():
                    con.execute("INSERT OR REPLACE INTO fin_cuentas VALUES (?,?)", (c, nm))
                    k += 1
            con.commit()
            con.close()
            st.session_state["fin_msg"] = "%d nombres provisionales cargados (solo las cuentas que estaban vacías). Revíselos con contabilidad." % k
            st.rerun()
        arch = n2.file_uploader("O cargue el plan de cuentas oficial (Excel con código y nombre)", type=["xlsx"], key="fin_plan")
        if arch is not None and n2.button("Importar plan de cuentas", key="fin_ip"):
            try:
                st.session_state["fin_msg"] = "Plan de cuentas importado: %d cuentas." % importar_plan(arch)
            except Exception as e_:
                st.session_state["fin_msg"] = "No se pudo importar el plan de cuentas: %s" % e_
            st.rerun()
        con = _con()
        usadas = {}
        for cod, nom, rub, deb, cre in con.execute("SELECT cod_erp, nombre, rubro, debito, credito FROM fin_catalogo"):
            for c in (deb, cre):
                if c and str(c).strip():
                    usadas.setdefault(str(c).strip(), []).append(str(nom or cod))
        nombres = {x[0]: x[1] for x in con.execute("SELECT cuenta, nombre FROM fin_cuentas")}
        con.close()
        if usadas:
            ed = st.data_editor(pd.DataFrame([{"Cuenta": c, "Nombre de la cuenta": nombres.get(c, ""), "Usada en": ", ".join(sorted(set(v))[:4])}
                                              for c, v in sorted(usadas.items())]),
                                hide_index=True, width="stretch", disabled=["Cuenta", "Usada en"], key="fin_ed_cuentas")
            if st.button("💾 Guardar nombres de cuentas", key="fin_gc"):
                con = _con()
                for _, f in ed.iterrows():
                    con.execute("INSERT OR REPLACE INTO fin_cuentas VALUES (?,?)", (str(f["Cuenta"]), str(f["Nombre de la cuenta"] or "").strip()))
                con.commit()
                con.close()
                st.session_state["fin_msg"] = "Nombres de cuentas guardados."
                st.rerun()
        else:
            st.info("El catálogo contable está vacío. Use «Recargar catálogo contable».")
        st.divider()
        st.markdown("**Periodos contables**")
        st.caption("Un lote cuya fecha de transacción caiga en un periodo cerrado se rechaza con error. Marque «Cerrado» para probarlo.")
        anio = datetime.now().year
        con = _con()
        est_p = {x[0]: x[1] for x in con.execute("SELECT periodo, estado FROM fin_periodos")}
        con.close()
        meses_n = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
        base = pd.DataFrame([{"Periodo": "%04d-%02d" % (anio, m), "Mes": meses_n[m - 1], "Cerrado": est_p.get("%04d-%02d" % (anio, m)) == "Cerrado"} for m in range(1, 13)])
        edp = st.data_editor(base, hide_index=True, width="stretch", disabled=["Periodo", "Mes"], key="fin_ed_periodos")
        if st.button("💾 Guardar periodos", key="fin_gp"):
            con = _con()
            for _, f in edp.iterrows():
                con.execute("INSERT OR REPLACE INTO fin_periodos VALUES (?,?)", (f["Periodo"], "Cerrado" if f["Cerrado"] else "Abierto"))
            con.commit()
            con.close()
            st.session_state["fin_msg"] = "Periodos contables guardados."
            st.rerun()
        st.divider()
        ok = st.checkbox("Entiendo que esto borra todos los lotes recibidos y los terceros de Financiera (solo para reiniciar la demostración)", key="fin_ok")
        if st.button("🗑️ Reiniciar simulador", disabled=not ok, key="fin_reset"):
            con = _con()
            for t in ("fin_lotes", "fin_filas", "fin_validaciones", "fin_terceros", "fin_catalogo", "fin_rubros", "fin_centros", "fin_periodos"):
                con.execute("DELETE FROM " + t)
            con.commit()
            con.close()
            st.session_state["fin_msg"] = "Simulador reiniciado."
            st.rerun()
