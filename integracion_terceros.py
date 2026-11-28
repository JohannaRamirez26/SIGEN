# -*- coding: utf-8 -*-
# Integración ERP - reporte de TERCEROS y EMPLEADOS (creación y modificación).
import hashlib
import io
import re
import unicodedata

import pandas as pd

import integracion_erp as ie

COLUMNAS = ["IdProceso", "TipoProceso", "LineaNegocio", "UnidadNegocio", "NumeroIdentificacion", "PrimerNombreRazonSocial",
            "SegundoNombre", "PrimerApellido", "SegundoApellido", "TipoIdentificacion", "GrupoClienteProveedor",
            "DimensionCentro", "Direccion", "Departamento", "Municipio", "Pais", "Correo", "CodigoCIIU", "Reciproco",
            "GrupoImpuesto", "NumeroCuentaBancaria", "TipoCuenta", "CodigoBanco", "NombreCuenta", "ConceptoPago",
            "FormaPago", "NombreBanco", "NumeroRuta"]

_SEED_PARAM = [
    ("terc_tipo_proceso", "114", "TERCEROS: TipoProceso"),
    ("terc_linea_negocio", "18", "TERCEROS: LineaNegocio"),
    ("terc_unidad_negocio", "UGG", "TERCEROS: UnidadNegocio"),
    ("terc_pais", "COL", "TERCEROS: Pais"),
    ("terc_fondo_codigo", "100", "TERCEROS: CodigoBanco para aportes voluntarios/AFC en fondos que no son bancos"),
    ("terc_fondo_nombre", "AHORRO VOLUNTARIO", "TERCEROS: NombreBanco para aportes voluntarios/AFC en fondos que no son bancos"),
    ("terc_fondo_ruta", "100", "TERCEROS: NumeroRuta para aportes voluntarios/AFC en fondos que no son bancos (confirmar con el ERP)"),
    ("terc_forma_pago", "ACH_DAVIVIENDA", "TERCEROS: FormaPago"),
    ("terc_grupo_empleado", "D008", "TERCEROS: GrupoClienteProveedor de los servidores (D008 Personas Naturales; la guía menciona D001)"),
    ("terc_grupo_tercero", "D009", "TERCEROS: GrupoClienteProveedor de los demás terceros"),
    ("terc_dimension_defecto", "3", "TERCEROS: DimensionCentro si la dependencia no tiene código"),
    ("terc_tipo_id_defecto", "8", "TERCEROS: TipoIdentificacion si el servidor no tiene tipo de documento (8 = Cédula de Ciudadanía)"),
    ("terc_tipo_cuenta_afc", "1", "TERCEROS: TipoCuenta de las cuentas AFC/AVC (1 ahorros, 0 corriente)"),
    ("terc_concepto_nomina", "33", "TERCEROS: ConceptoPago cuenta de nómina"),
    ("terc_concepto_afc", "36", "TERCEROS: ConceptoPago cuenta AFC"),
    ("terc_concepto_otros", "97", "TERCEROS: ConceptoPago aportes voluntarios y otros pagos"),
    ("terc_prefijo_nuevo", "NUEVO", "TERCEROS: IdProceso cuando todos son nuevos (PREFIJO_DDMMAAAA_n)"),
    ("terc_prefijo_modif", "MODIFICACION", "TERCEROS: IdProceso cuando todos son modificaciones"),
    ("terc_prefijo_mixto", "TERCEROS", "TERCEROS: IdProceso cuando hay nuevos y modificaciones"),
]

# palabra que se busca en el tipo de documento -> TipoIdentificacion del ERP
_SEED_DOC = [
    ("TARJETA DE EXTRANJERIA", "11"), ("EXTRANJERIA", "3"), ("CE", "3"), ("CIUDADANIA", "8"), ("CC", "8"),
    ("TARJETA DE IDENTIDAD", "5"), ("TI", "5"), ("PASAPORTE", "9"), ("REGISTRO CIVIL", "10"), ("RC", "10"),
    ("NIT", "1"), ("NUIP", "7"), ("PERMISO", "15"), ("PEP", "15"), ("PPT", "15"), ("SALVOCONDUCTO", "16"),
    ("DIPLOMATICO", "14"), ("DOCUMENTO EXTRANJERO", "12"),
]

# palabra que se busca en el nombre del banco -> (CodigoBanco, NombreBanco, NumeroRuta) de la tabla Grupo de bancos
_SEED_BANCOS = [
    ("BANCO DE BOGOTA", "1", "BANCO DE BOGOTA", "1"), ("BOGOTA", "1", "BANCO DE BOGOTA", "1"),
    ("POPULAR", "2", "BANCO POPULAR", "2"), ("ITAU", "6", "ITAÚ CORPBANCA/HELM BANK", "6"),
    ("CORPBANCA", "6", "ITAÚ CORPBANCA/HELM BANK", "6"), ("BANCOLOMBIA", "7", "BANCOLOMBIA", "7"),
    ("CITIBANK", "9", "CITIBANK", "9"), ("HSBC", "10", "HSBC", "10"),
    ("GNB", "12", "BANCO GNB SUDAMERIS", "12"), ("SUDAMERIS", "12", "BANCO GNB SUDAMERIS", "12"),
    ("BBVA", "13", "Banco Bilbao Vizcaya BBVA Colombia S.A.", "13"), ("BILBAO", "13", "Banco Bilbao Vizcaya BBVA Colombia S.A.", "13"),
    ("NEQUI", "1507", "NEQUI", "507"), ("DAVIPLATA", "1551", "DAVIPLATA", "551"),
    ("COLPATRIA", "19", "BANCO SCOTIABANK COLPATRIA", "19"), ("SCOTIABANK", "19", "BANCO SCOTIABANK COLPATRIA", "19"),
    ("OCCIDENTE", "23", "BANCO DE OCCIDENTE", "23"), ("MUNDO MUJER", "101", "BANCO MUNDO MUJER", "47"),
    ("FINANCIERA DE ANTIOQUIA", "283", "COOPERATIVA FINANCIERA DE ANTIOQUIA", "283"),
    ("COTRAFA", "289", "COOPERATIVA FINANCIERA COTRAFA", "289"), ("TEQUENDAMA", "29", "BANCO TEQUENDAMA", "29"),
    ("CONFIAR", "292", "CONFIAR", "292"), ("JURISCOOP", "296", "FINANCIERA JURISCOOP", "121"),
    ("BANCOLDEX", "31", "BANCOLDEX", "31"), ("CAJA SOCIAL", "32", "BANCO CAJA SOCIAL BCSC SA", "32"),
    ("BCSC", "32", "BANCO CAJA SOCIAL BCSC SA", "32"), ("AGRARIO", "40", "BANCO AGRARIO", "40"),
    ("DAVIVIENDA", "51", "BANCO DAVIVIENDA S.A.", "51"), ("AV VILLAS", "52", "BANCO AV VILLAS", "52"),
    ("BANCO W", "53", "BANCO W", "1053"), ("BANCAMIA", "59", "BANCAMIA", "59"), ("PICHINCHA", "60", "BANCO PICHINCHA", "60"),
    ("BANCOOMEVA", "61", "BANCOOMEVA", "61"), ("COOMEVA", "99", "COOMEVA", "61"), ("FALABELLA", "62", "BANCO FALABELLA", "62"),
    ("FINANDINA", "63", "BANCO FINANDINA", "63"), ("MULTIBANK", "64", "BANCO MULTIBANK", "64"),
    ("SANTANDER", "65", "santander", "65"), ("MIBANCO", "67", "MIBANCO", "67"), ("SERFINANZA", "69", "BANCO SERFINANZA", "69"),
    ("LULO", "70", "LULO BANK S.A.", "70"), ("COOPCENTRAL", "76", "COOPCENTRAL", "66"),
    ("NU BANK", "1809", "NU BANK", "809"), ("NUBANK", "1809", "NU BANK", "809"), ("RAPPI", "811", "RAPPIPAY", "811"),
    ("GLOBAL66", "814", "GLOBAL66", "814"), ("PROCREDIT", "39", "BANCO PROCREDIT", "58"),
    ("COLMENA", "57", "BANCO COLMENA", "32"), ("UNION COLOMBIANO", "1303", "BANCO UNION COLOMBIANO", "1303"),
    ("COLTEFINANCIERA", "370", "COLTEFINANCIERA", "370"),
]


# Terceros que ya fueron creados en el ERP (no se reportan). Se pueden editar en Parámetros ERP > Terceros.
_SEED_CREADOS = [
    "BANCO BANCOLOMBIA S.A.", "BANCO DAVIVIENDA S.A.", "BANCO DE OCCIDENTE", "BANCO PICHINCHA S.A.",
    "CAPITAL & SOLUCIONES", "FIDEICOMISO MASTER TRUST CAPITAL & SOLUCIONES", "LIBRANZA COMPENSAR", "COOPMINPROSOC",
    "COSALUD", "FAVI", "PLAN COLECTIVO EMERMEDICA", "PROEXEQUIAL SAS", "ASONESS",
]


def _t(x):
    return "" if x is None or (isinstance(x, float) and x != x) else str(x).strip()


def _norm(x):
    s = unicodedata.normalize("NFD", _t(x).upper())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9 ]+", " ", s).strip()


def _limpio(x):
    return re.sub(r"\s+", " ", _t(x).replace(";", ",").replace("\n", " ").replace("\r", " ")).strip()


def _digitos(x):
    return re.sub(r"\D", "", _t(x))


def _direccion_limpia(x):
    """Dirección sin caracteres especiales: solo letras (sin tildes), números y espacios, en mayúsculas."""
    s = unicodedata.normalize("NFD", _t(x).upper())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", s).split())


def preparar_tablas(con=None):
    propia = con is None
    if propia:
        con = ie.conectar()
    ie.preparar_tablas(con)
    for k, v, d in _SEED_PARAM:
        con.execute("INSERT OR IGNORE INTO integracion_parametros (clave, valor, descripcion) VALUES (?,?,?)", (k, v, d))
    con.execute("CREATE TABLE IF NOT EXISTS integracion_terc_doc (id INTEGER PRIMARY KEY AUTOINCREMENT, palabra TEXT, tipo_identificacion TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_terc_bancos (id INTEGER PRIMARY KEY AUTOINCREMENT, palabra TEXT, codigo_banco TEXT, nombre_banco TEXT, numero_ruta TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS integracion_terc_creados (nombre TEXT)")
    if con.execute("SELECT COUNT(*) FROM integracion_terc_creados").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_terc_creados (nombre) VALUES (?)", [(n,) for n in _SEED_CREADOS])
    con.execute("CREATE TABLE IF NOT EXISTS integracion_terc_envios (id INTEGER PRIMARY KEY AUTOINCREMENT, id_proceso TEXT, fecha TEXT, cedula TEXT, clave TEXT, huella TEXT)")
    if con.execute("SELECT COUNT(*) FROM integracion_terc_doc").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_terc_doc (palabra, tipo_identificacion) VALUES (?,?)", _SEED_DOC)
    if con.execute("SELECT COUNT(*) FROM integracion_terc_bancos").fetchone()[0] == 0:
        con.executemany("INSERT INTO integracion_terc_bancos (palabra, codigo_banco, nombre_banco, numero_ruta) VALUES (?,?,?,?)", _SEED_BANCOS)
    con.commit()
    if propia:
        con.close()


def _buscar(texto, reglas):
    """Gana la palabra más larga contenida en el texto (palabras de 3 letras o menos: palabra completa)."""
    n = " " + _norm(texto) + " "
    mejor = None
    for r in reglas:
        p = r[0]
        if not p:
            continue
        ok = (" " + p + " ") in n if len(p) <= 3 else p in n
        if ok and (mejor is None or len(p) > len(mejor[0])):
            mejor = r
    return mejor


def _codigo_mun(x):
    d = _digitos(x)
    if not d:
        return ""
    return str(int(d[-3:])) if len(d) >= 4 else str(int(d))


def _codigo_dep(x):
    d = _digitos(x)
    return str(int(d[:2])) if d else ""


def _tipo_cuenta(x, defecto=""):
    n = _norm(x)
    if "AHORR" in n:
        return "1"
    if "CORRIENT" in n or n in ("CTE", "CC"):
        return "0"
    return defecto


def _huella_banco(banco, cuenta, tipo):
    return hashlib.md5("|".join([_norm(banco), _digitos(cuenta) or _t(cuenta), _norm(tipo)]).encode("utf-8")).hexdigest()


def generar_reporte_terceros(periodo_id, fecha, incluir_terceros=True):
    con = ie.conectar()
    preparar_tablas(con)
    par = {r[0]: r[1] for r in con.execute("SELECT clave, valor FROM integracion_parametros")}
    docs = [(_norm(r[0]), r[1]) for r in con.execute("SELECT palabra, tipo_identificacion FROM integracion_terc_doc")]
    bancos = [(_norm(r[0]), _t(r[1]), _t(r[2]), _t(r[3])) for r in con.execute("SELECT palabra, codigo_banco, nombre_banco, numero_ruta FROM integracion_terc_bancos")]
    liq = {str(r[0]) for r in con.execute("SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (int(periodo_id),))}
    srv = pd.read_sql_query("SELECT * FROM servidores", con).astype(object)
    srv = srv.where(srv.notna(), "")
    try:
        dep = {_norm(r[0]): _t(r[1]) for r in con.execute("SELECT nombre, codigo FROM dependencias")}
    except Exception:
        dep = {}
    try:
        rex = [tuple(_t(v) for v in r) for r in con.execute("SELECT cedula, tipo_renta_exenta, entidad, numero_cuenta, fecha_inicio FROM tributaria_rentas_exentas")]
    except Exception:
        rex = []
    ter = pd.DataFrame()
    if incluir_terceros:
        try:
            ter = pd.read_sql_query("SELECT * FROM terceros", con).astype(object)
            ter = ter.where(ter.notna(), "")
        except Exception:
            ter = pd.DataFrame()
    creados = [_norm(r[0]) for r in con.execute("SELECT nombre FROM integracion_terc_creados") if len(_norm(r[0])) >= 4]
    pr = con.execute("SELECT fecha_inicial, fecha_final FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    _tpr = con.execute("SELECT tipo_proceso FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
    es_prima_t = bool(_tpr) and ("PRIMA" in str(_tpr[0] or "").upper() or "PRESTACI" in str(_tpr[0] or "").upper())
    cods = {}
    for _c, _k in con.execute("SELECT cedula, codigo_concepto FROM nomina_liquidada WHERE periodo_id=?", (int(periodo_id),)):
        cods.setdefault(str(_c), set()).add(str(_k).upper())
    ym = _t(pr[1])[:7] if pr and _t(pr[1]) else fecha.strftime("%Y-%m")
    previo = {}
    for r in con.execute("SELECT cedula, clave, huella FROM integracion_terc_envios ORDER BY id"):
        previo[(str(r[0]), r[1])] = r[2]
    f_iso = fecha.strftime("%Y-%m-%d")
    seq = con.execute("SELECT COUNT(DISTINCT id_proceso) FROM integracion_terc_envios WHERE fecha=? AND id_proceso NOT LIKE 'LINEA_BASE%'", (f_iso,)).fetchone()[0]
    con.close()

    avisos = []
    snap = []
    base = {"TipoProceso": par.get("terc_tipo_proceso", "114"), "LineaNegocio": par.get("terc_linea_negocio", "18"),
            "UnidadNegocio": par.get("terc_unidad_negocio", "UGG"), "Pais": par.get("terc_pais", "COL"),
            "FormaPago": par.get("terc_forma_pago", "ACH_DAVIVIENDA")}
    filas = []

    def banco_de(nombre, quien, fondo=False):
        r = _buscar(nombre, bancos)
        if not r and fondo:
            return par.get("terc_fondo_codigo", "100"), par.get("terc_fondo_nombre", "AHORRO VOLUNTARIO"), par.get("terc_fondo_ruta", "100")
        if not r:
            avisos.append(quien + ": el banco/entidad «" + _t(nombre) + "» no está en la homologación de bancos (pestaña Terceros de Parámetros ERP).")
            return "", "", ""
        return r[1], r[2], r[3]

    for _, s in srv.iterrows():
        ced = _t(s.get("cedula"))
        if not ced:
            continue
        nuevo = _t(s.get("fecha_ingreso"))[:7] == ym
        if liq and ced not in liq and not nuevo:
            continue
        nom = _limpio(s.get("primer_nombre")).upper()
        ape = _limpio(s.get("primer_apellido")).upper()
        sn = _limpio(s.get("segundo_nombre")).upper()
        sa = _limpio(s.get("segundo_apellido")).upper()
        if not nom:
            p = _limpio(s.get("nombres")).upper().split(" ", 1)
            nom, sn = p[0], (p[1] if len(p) > 1 else "")
        if not ape:
            p = _limpio(s.get("apellidos")).upper().split(" ", 1)
            ape, sa = p[0], (p[1] if len(p) > 1 else "")
        quien = ced + " " + nom + " " + ape
        td = _t(s.get("tipo_documento"))
        r = _buscar(td, docs) if td else None
        tipo_id = r[1] if r else par.get("terc_tipo_id_defecto", "8")
        if td and not r:
            avisos.append(quien + ": tipo de documento «" + td + "» sin homologar; se usó " + tipo_id + ".")
        cod_dep = dep.get(_norm(s.get("dependencia")), "")
        if not cod_dep:
            cod_dep = par.get("terc_dimension_defecto", "3")
            avisos.append(quien + ": la dependencia «" + _t(s.get("dependencia")) + "» no tiene código; se usó DimensionCentro " + cod_dep + ".")
        direccion = _direccion_limpia(s.get("direccion"))
        dpto, mun = _codigo_dep(s.get("codigo_departamento")), _codigo_mun(s.get("codigo_municipio"))
        correo = _limpio(s.get("correo_personal")).lower()
        _falt = [n for n, v in (("dirección", direccion), ("departamento", dpto), ("municipio", mun)) if not v]
        if _falt:
            avisos.append(quien + ": falta " + ", ".join(_falt) + " de vivienda (se reporta igual; complételo en Empleados).")
        comun = dict(base, NumeroIdentificacion=_digitos(ced) or ced, PrimerNombreRazonSocial=nom, SegundoNombre=sn,
                     PrimerApellido=ape, SegundoApellido=sa, TipoIdentificacion=tipo_id,
                     GrupoClienteProveedor=par.get("terc_grupo_empleado", "D008"), DimensionCentro=cod_dep,
                     Direccion=direccion, Departamento=dpto, Municipio=mun, Correo=correo, CodigoCIIU="", Reciproco="",
                     GrupoImpuesto="", NombreCuenta="")
        cuenta = _limpio(s.get("numero_cuenta"))
        hb = _huella_banco(s.get("banco"), cuenta, s.get("tipo_cuenta"))
        prev = previo.get((ced, "NOMINA"))
        cambio = bool(cuenta) and prev is not None and prev != hb
        if cuenta:
            snap.append((ced, "NOMINA", hb))
        if cuenta and (nuevo or cambio):
            cb, nb, rt = banco_de(s.get("banco"), quien)
            tc = _tipo_cuenta(s.get("tipo_cuenta"))
            if tc == "":
                tc = "1"
                avisos.append(quien + ": tipo de cuenta de nómina no reconocido; se usó 1 (ahorros).")
            filas.append(dict(comun, NumeroCuentaBancaria=cuenta, TipoCuenta=tc, CodigoBanco=cb, NombreBanco=nb, NumeroRuta=rt,
                              ConceptoPago=par.get("terc_concepto_nomina", "33"), _motivo="Vinculado en el mes" if nuevo else "Cambio de certificación bancaria",
                              _mod=(not nuevo)))
        elif nuevo:
            avisos.append(quien + ": se vinculó en el mes pero no tiene cuenta bancaria de nómina.")
        for rc, tipo, ent, cta, fi in rex:
            if rc != ced or not cta:
                continue
            if not nuevo and _t(fi)[:7] != ym:
                continue
            if es_prima_t and not any(c_.startswith("RENTAEXENTA_" + str(tipo).upper() + "_") and c_.split("_", 2)[-1] in (str(cta).upper(), str(ent).upper()) for c_ in cods.get(ced, ())):
                continue
            tn = _norm(tipo)
            conc = par.get("terc_concepto_afc", "36") if "AFC" in tn else par.get("terc_concepto_otros", "97")
            cb, nb, rt = banco_de(ent, quien + " (" + tipo + ")", True)
            filas.append(dict(comun, NumeroCuentaBancaria=_limpio(cta), TipoCuenta=par.get("terc_tipo_cuenta_afc", "1"),
                              CodigoBanco=cb, NombreBanco=nb, NumeroRuta=rt, ConceptoPago=conc,
                              _motivo=("Vinculado en el mes" if nuevo else ("AFC nueva" if conc == par.get("terc_concepto_afc", "36") else "Aporte voluntario nuevo")),
                              _mod=False))

    if not ter.empty:
        for _, t in ter.iterrows():
            nit = _digitos(t.get("nit"))
            cta = _limpio(t.get("numero_cuenta"))
            if not nit or not cta or _t(t.get("fecha_registro"))[:7] != ym or (nit, "TERCERO") in previo:
                continue
            snap.append((nit, "TERCERO", "1"))
            nn = _norm(t.get("nombre"))
            if any(c == nn or c in nn or nn in c for c in creados if len(nn) >= 4):
                continue
            quien = "Tercero " + nit + " " + _t(t.get("nombre"))
            cb, nb, rt = banco_de(t.get("banco"), quien)
            if _t(t.get("codigo_banco")) and not cb:
                cb = _t(t.get("codigo_banco"))
            filas.append(dict(base, NumeroIdentificacion=nit, PrimerNombreRazonSocial=_limpio(t.get("nombre")).upper(),
                              SegundoNombre="", PrimerApellido="", SegundoApellido="", TipoIdentificacion="1",
                              GrupoClienteProveedor=par.get("terc_grupo_tercero", "D009"),
                              DimensionCentro=par.get("terc_dimension_defecto", "3"), Direccion="", Departamento="",
                              Municipio="", Correo="", CodigoCIIU="", Reciproco="", GrupoImpuesto="",
                              NumeroCuentaBancaria=cta, TipoCuenta=_tipo_cuenta(t.get("tipo_cuenta"), "1"), CodigoBanco=cb,
                              NombreCuenta="", ConceptoPago=par.get("terc_concepto_otros", "97"), NombreBanco=nb,
                              NumeroRuta=rt, _motivo="Tercero nuevo", _mod=False))

    nuevos = sum(1 for f in filas if not f["_mod"])
    mods = sum(1 for f in filas if f["_mod"])
    if nuevos and mods:
        pref = par.get("terc_prefijo_mixto", "TERCEROS")
    elif mods:
        pref = par.get("terc_prefijo_modif", "MODIFICACION")
    else:
        pref = par.get("terc_prefijo_nuevo", "NUEVO")
    proceso = pref + "_" + fecha.strftime("%d%m%Y") + "_" + str(seq)
    for f in filas:
        f["IdProceso"] = proceso
    if filas:
        df = pd.DataFrame(filas)
        df.insert(0, "Motivo", df["_motivo"])
        df = df[["Motivo"] + COLUMNAS].fillna("")
    else:
        df = pd.DataFrame(columns=["Motivo"] + COLUMNAS)
    res = {"proceso": proceso, "fecha": f_iso, "nuevos": nuevos, "modificados": mods, "mes": ym, "_snap": snap}
    return df, avisos, res


def df_a_excel_bytes(df):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    d = df[[c for c in COLUMNAS]] if len(df) else pd.DataFrame(columns=COLUMNAS)
    wb = Workbook()
    ws = wb.active
    ws.title = "TERCEROS"
    ws.append(COLUMNAS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for fila in d.itertuples(index=False):
        ws.append([("" if v is None else str(v)) for v in fila])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.number_format = "@"
    for col in ws.columns:
        ancho = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(ancho + 2, 10), 45)
    ws.freeze_panes = "A2"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def registrar_envio(res):
    con = ie.conectar()
    preparar_tablas(con)
    con.executemany("INSERT INTO integracion_terc_envios (id_proceso, fecha, cedula, clave, huella) VALUES (?,?,?,?,?)",
                    [(res["proceso"], res["fecha"], c, k, h) for c, k, h in res["_snap"]])
    con.commit()
    con.close()


def mostrar(periodo_id, etiqueta, fecha):
    import streamlit as st
    if periodo_id is None:
        st.info("Seleccione un periodo para generar el reporte.")
        return
    st.caption("Incluye: servidores vinculados en el mes, cambios de certificación bancaria, AFC nuevas y aportes voluntarios nuevos del mes.")
    incluir = True
    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("📄 Generar", type="primary", key="rt_gen"):
        st.session_state.pop("rt_ok", None)
        st.session_state["rt_res"] = generar_reporte_terceros(periodo_id, fecha, incluir)
    if b2.button("Cancelar", key="rt_can"):
        st.session_state.pop("rt_res", None)
        st.rerun()
    if st.session_state.get("rt_ok"):
        st.success(st.session_state["rt_ok"])
    if "rt_res" not in st.session_state:
        return
    df, avisos, res = st.session_state["rt_res"]
    st.toast("Reporte generado correctamente", icon="✅")
    if df.empty:
        st.warning("En este mes no hay vinculaciones, cambios de cuenta, AFC ni aportes voluntarios nuevos para enviar.")
    else:
        m1, m2 = st.columns(2)
        m1.metric("Terceros nuevos (vinculación, AFC, aportes)", res["nuevos"])
        m2.metric("Cambios de certificación bancaria", res["modificados"])
        if avisos:
            with st.expander("⚠️ Avisos (" + str(len(avisos)) + ")", expanded=False):
                for a in avisos:
                    st.write("• " + a)
        st.dataframe(df, width="stretch", hide_index=True)
        st.download_button("📥 Descargar Excel", data=df_a_excel_bytes(df),
                           file_name="Reporte_Integracion_terceros_" + res["proceso"] + ".xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary", key="rt_dl")
    st.caption("Al integrar se guardan las cuentas bancarias actuales; el mes siguiente solo se reportan las que cambien.")
    _cerr = False
    try:
        import core_liquidacion as _cl
        _c = _cl.conectar()
        _fe = _c.execute("SELECT COALESCE(estado,'') FROM mes_liquidar WHERE id=?", (int(periodo_id),)).fetchone()
        _c.close()
        _cerr = bool(_fe) and str(_fe[0]) == "Cerrado"
    except Exception:
        _cerr = False
    if _cerr:
        st.error("⛔ No se puede integrar todavía: Proceso ya cerrado. El periodo %s está Cerrado y no admite nuevas integraciones." % etiqueta)
    if st.button("🚀 Integrar", type="primary", key="rt_env", disabled=_cerr):
        registrar_envio(res)
        st.session_state.pop("rt_res", None)
        if df.empty:
            st.session_state["rt_ok"] = "ProcessId %s registrado. No había terceros nuevos ni cambios, por eso no se envió lote a Financiera." % res["proceso"]
        else:
            try:
                import financiera_sim as _fs
                _l, _e = _fs.enviar_lote(df, "Integración terceros", res["proceso"], etiqueta)
                st.session_state["rt_ok"] = "✅ Enviado a Financiera (simulado): ProcessId %s · lote %d · estado: %s." % (res["proceso"], _l, _e)
            except Exception as _x:
                st.session_state["rt_ok"] = "ProcessId %s registrado, pero no se pudo entregar a Financiera (simulado): %s" % (res["proceso"], _x)
        st.rerun()
