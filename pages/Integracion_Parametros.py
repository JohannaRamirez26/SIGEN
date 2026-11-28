import sqlite3

import pandas as pd
import streamlit as st

import integracion_erp as ie


def conectar():
    return sqlite3.connect("sigen.db")


ie.preparar_tablas()

st.title("🔗 Parámetros de Integración ERP")
st.caption("Tablas que alimentan el Reporte de Integración (contabilidad). Todo es editable.")

if "ie_ver" not in st.session_state:
    st.session_state["ie_ver"] = 0
if st.session_state.get("ie_toast"):
    st.toast(st.session_state.pop("ie_toast"), icon="✅")


def _leer(sql):
    con = conectar()
    df = pd.read_sql_query(sql, con)
    con.close()
    return df.astype(object).where(pd.notna(df), "")


def _guardar(tabla, columnas, df):
    con = conectar()
    con.execute("DELETE FROM " + tabla)
    for _, r in df.iterrows():
        vals = [r[c] for c in columnas]
        if all(str(v).strip() == "" for v in vals):
            continue
        con.execute("INSERT INTO " + tabla + " (" + ",".join(columnas) + ") VALUES (" + ",".join("?" * len(columnas)) + ")", vals)
    con.commit()
    con.close()


def _editor(clave, tabla, columnas, sql, config, ayuda, dinamico=True):
    st.caption(ayuda)
    df = _leer(sql)
    ed = st.data_editor(df, num_rows="dynamic" if dinamico else "fixed", width="stretch", hide_index=True,
                        column_config=config, key="ie_ed_" + clave + str(st.session_state["ie_ver"]))
    c1, c2, _ = st.columns([1, 1, 4])
    if c1.button("💾 Guardar", type="primary", key="ie_g_" + clave):
        _guardar(tabla, columnas, ed)
        st.session_state["ie_toast"] = "Cambios guardados correctamente"
        st.session_state["ie_ver"] += 1
        st.rerun()
    if c2.button("Cancelar", key="ie_c_" + clave):
        st.session_state["ie_ver"] += 1
        st.rerun()


tabs = st.tabs(["Generales", "Conceptos SIGEN → ERP", "Orden de descuento", "Códigos ERP", "Reglas de novedades", "Centros de costo", "Patronales", "Provisiones", "Terceros"])
tabs = list(tabs[:3]) + [None] + list(tabs[3:])

with tabs[0]:
    _editor("par", "integracion_parametros", ["clave", "valor", "descripcion"],
            "SELECT clave, valor, descripcion FROM integracion_parametros",
            {"clave": st.column_config.TextColumn("Parámetro"), "valor": st.column_config.TextColumn("Valor"),
             "descripcion": st.column_config.TextColumn("Descripción", width="large")},
            "Valores fijos del archivo (empresa, proceso de integración, línea de negocio, CDP por defecto, etc.).")

with tabs[1]:
    _editor("con", "integracion_conceptos",
            ["codigo_sigen", "nombre_erp", "tipo_transaccion", "cod_erp", "prefijo_factura", "sufijo_factura", "gemelo", "entra_neto", "id_pago", "orden", "tercero"],
            "SELECT codigo_sigen, nombre_erp, tipo_transaccion, cod_erp, prefijo_factura, sufijo_factura, gemelo, entra_neto, id_pago, orden, tercero FROM integracion_conceptos ORDER BY tipo_transaccion DESC, orden",
            {"codigo_sigen": st.column_config.TextColumn("Código SIGEN", help="Un * al final significa 'empieza por' (ej. LIBRANZA_*)"),
             "nombre_erp": st.column_config.TextColumn("Nombre en el archivo (VendName)"),
             "tipo_transaccion": st.column_config.SelectboxColumn("I/E", options=["I", "E"]),
             "cod_erp": st.column_config.TextColumn("Código ERP"),
             "prefijo_factura": st.column_config.TextColumn("Prefijo factura"),
             "sufijo_factura": st.column_config.TextColumn("Sufijo factura", help="Número que se agrega al final: N-cédula-MMAA-sufijo"),
             "gemelo": st.column_config.SelectboxColumn("Fila gemela E", options=["Sí", "No"], help="Sí: el ingreso genera una fila E igual (se reduce si faltan descuentos)"),
             "entra_neto": st.column_config.SelectboxColumn("Entra al neto", options=["Sí", "No"]),
             "id_pago": st.column_config.NumberColumn("IdPago", format="%d"),
             "orden": st.column_config.NumberColumn("Orden", format="%d"),
             "tercero": st.column_config.SelectboxColumn("Tercero", options=["EMPLEADO", "EPS", "AFP", "NOVEDAD"])},
            "Relaciona cada concepto liquidado en SIGEN con su código de integración, factura, IdPago y comportamiento en el neto.")

with tabs[2]:
    _editor("ord", "integracion_orden", ["prioridad", "concepto", "codigos_sigen"],
            "SELECT prioridad, concepto, codigos_sigen FROM integracion_orden ORDER BY prioridad",
            {"prioridad": st.column_config.NumberColumn("Prioridad", format="%d"),
             "concepto": st.column_config.TextColumn("Concepto", width="large"),
             "codigos_sigen": st.column_config.TextColumn("Códigos SIGEN (separados por coma)")},
            "Orden en que se toman los descuentos cuando el salario no alcanza: el faltante se resta de las filas E gemelas siguiendo esta prioridad.")

with tabs[4]:
    _up = st.file_uploader("Cargar o actualizar desde el Excel «CONCEPTOS DE NOMINA ERP»", type=["xlsx"], key="ie_up" + str(st.session_state["ie_ver"]))
    if _up is not None and st.button("Importar archivo", type="primary", key="ie_imp"):
        try:
            _n = ie.importar_codigos_excel(_up)
            st.session_state["ie_toast"] = "Se importaron " + str(_n) + " códigos ERP"
            st.session_state["ie_ver"] += 1
            st.rerun()
        except Exception as _e:
            st.error("No se pudo importar: " + str(_e))
    _editor("cod", "integracion_codigos", ["cod_erp", "nombre", "rubro", "debito", "credito", "tipo", "id_secuencia"],
            "SELECT cod_erp, nombre, rubro, debito, credito, tipo, id_secuencia FROM integracion_codigos ORDER BY cod_erp",
            {"cod_erp": st.column_config.TextColumn("Código ERP"), "nombre": st.column_config.TextColumn("Nombre", width="large"),
             "rubro": st.column_config.TextColumn("Rubro"), "debito": st.column_config.TextColumn("Cuenta débito"),
             "credito": st.column_config.TextColumn("Cuenta crédito (CXP)"), "tipo": st.column_config.TextColumn("Tipo"),
             "id_secuencia": st.column_config.TextColumn("IdSecuencia")},
            "Catálogo de conceptos de nómina del ERP con su rubro presupuestal y cuentas contables.")

with tabs[5]:
    _editor("reg", "integracion_reglas_novedad", ["palabra", "cod_erp", "prefijo_factura"],
            "SELECT palabra, cod_erp, prefijo_factura FROM integracion_reglas_novedad ORDER BY id",
            {"palabra": st.column_config.TextColumn("Si el concepto/entidad contiene"),
             "cod_erp": st.column_config.TextColumn("Código ERP"), "prefijo_factura": st.column_config.TextColumn("Prefijo factura")},
            "Reglas para clasificar novedades (otros descuentos, cooperativas, sindicatos) en un código ERP distinto al de su tipo.")

with tabs[6]:
    st.caption("Centro de costo (DimCenter) de cada dependencia. Si queda vacío, la columna sale vacía en el reporte.")
    df = _leer("SELECT id, codigo, nombre, COALESCE(centro_costo_erp,'') AS centro_costo_erp FROM dependencias ORDER BY codigo")
    ed = st.data_editor(df, hide_index=True, width="stretch", disabled=["id", "codigo", "nombre"],
                        column_config={"id": None, "codigo": st.column_config.TextColumn("Código"), "nombre": st.column_config.TextColumn("Dependencia", width="large"),
                                       "centro_costo_erp": st.column_config.TextColumn("Centro de costo ERP")},
                        key="ie_ed_cc" + str(st.session_state["ie_ver"]))
    st.caption("Centro de costo de cada grupo de trabajo. Si el servidor tiene grupo se usa el de su grupo; si no, el de su dependencia.")
    try:
        _cg = conectar()
        if "centro_costo_erp" not in [r[1] for r in _cg.execute("PRAGMA table_info(grupos_trabajo)")]:
            _cg.execute("ALTER TABLE grupos_trabajo ADD COLUMN centro_costo_erp TEXT")
            _cg.commit()
        _cg.close()
    except Exception:
        pass
    dfg = _leer("SELECT id, dependencia_nombre, codigo, nombre, COALESCE(centro_costo_erp,'') AS centro_costo_erp FROM grupos_trabajo ORDER BY dependencia_nombre, nombre")
    edg = st.data_editor(dfg, hide_index=True, width="stretch", disabled=["id", "dependencia_nombre", "codigo", "nombre"],
                         column_config={"id": None, "dependencia_nombre": st.column_config.TextColumn("Dependencia", width="large"),
                                        "codigo": st.column_config.TextColumn("Código"),
                                        "nombre": st.column_config.TextColumn("Grupo de trabajo", width="large"),
                                        "centro_costo_erp": st.column_config.TextColumn("Centro de costo ERP")},
                         key="ie_ed_ccg" + str(st.session_state["ie_ver"]))
    c1, c2, _ = st.columns([1, 1, 4])
    if c1.button("💾 Guardar", type="primary", key="ie_g_cc"):
        con = conectar()
        for _, r in edg.iterrows():
            con.execute("UPDATE grupos_trabajo SET centro_costo_erp=? WHERE id=?", (str(r["centro_costo_erp"]).strip(), int(r["id"])))
        for _, r in ed.iterrows():
            con.execute("UPDATE dependencias SET centro_costo_erp=? WHERE id=?", (str(r["centro_costo_erp"]).strip(), int(r["id"])))
        con.commit()
        con.close()
        st.session_state["ie_toast"] = "Centros de costo guardados correctamente"
        st.session_state["ie_ver"] += 1
        st.rerun()
    if c2.button("Cancelar", key="ie_c_cc"):
        st.session_state["ie_ver"] += 1
        st.rerun()

with tabs[7]:
    import integracion_patronales as ip
    ip.preparar_tablas()
    _editor("pat", "integracion_patronales",
            ["orden", "codigo_sigen", "nombre_erp", "prefijo_factura", "cod_i", "tercero_i", "ident_i", "cod_e", "tercero_e", "ident_e", "nit_fijo", "nombre_fijo", "id_pago"],
            "SELECT orden, codigo_sigen, nombre_erp, prefijo_factura, cod_i, tercero_i, ident_i, cod_e, tercero_e, ident_e, nit_fijo, nombre_fijo, id_pago FROM integracion_patronales ORDER BY orden",
            {"orden": st.column_config.NumberColumn("Orden", format="%d"),
             "codigo_sigen": st.column_config.TextColumn("Código SIGEN"),
             "nombre_erp": st.column_config.TextColumn("Nombre en el archivo (VendName)"),
             "prefijo_factura": st.column_config.TextColumn("Prefijo factura"),
             "cod_i": st.column_config.TextColumn("Código ERP (I)"),
             "tercero_i": st.column_config.SelectboxColumn("Tercero (I)", options=["EPS", "AFP", "FIJO", "EMPLEADO"]),
             "ident_i": st.column_config.SelectboxColumn("Identification (I)", options=["ENTIDAD", "EMPLEADO"]),
             "cod_e": st.column_config.TextColumn("Código ERP (E)"),
             "tercero_e": st.column_config.SelectboxColumn("Tercero (E)", options=["EPS", "AFP", "FIJO", "EMPLEADO"]),
             "ident_e": st.column_config.SelectboxColumn("Identification (E)", options=["ENTIDAD", "EMPLEADO"]),
             "nit_fijo": st.column_config.TextColumn("NIT fijo (ARL, caja, ICBF, SENA, FNA)"),
             "nombre_fijo": st.column_config.TextColumn("Nombre del tercero fijo"),
             "id_pago": st.column_config.NumberColumn("IdPago", format="%d")},
            "Cada concepto patronal genera filas I y E. El tercero puede ser la EPS o el fondo del servidor, una entidad fija (NIT fijo) o el propio servidor.")

with tabs[8]:
    import integracion_provisiones as ipr
    ipr.preparar_tablas()
    _editor("prv", "integracion_provisiones",
            ["orden", "clave", "descripcion", "id_secuencia"],
            "SELECT orden, clave, descripcion, id_secuencia FROM integracion_provisiones ORDER BY orden",
            {"orden": st.column_config.NumberColumn("Orden en el archivo", format="%d"),
             "clave": st.column_config.SelectboxColumn("Provisión", options=["BSP", "PS", "VAC", "PV", "REC", "PN", "DIR"]),
             "descripcion": st.column_config.TextColumn("DESCRIPCION"),
             "id_secuencia": st.column_config.NumberColumn("IDSECUENCIA", format="%d")},
            "BSP bonificación servicios prestados, PS prima de servicios, VAC vacaciones, PV prima de vacaciones, REC recreación, PN prima de navidad, DIR bonificación de dirección. Los porcentajes y días de las fórmulas están en la pestaña Generales (claves que empiezan por prov_).")

with tabs[9]:
    import integracion_terceros as itc
    itc.preparar_tablas()
    st.markdown("**Tipo de documento → TipoIdentificacion**")
    _editor("tdoc", "integracion_terc_doc", ["palabra", "tipo_identificacion"],
            "SELECT palabra, tipo_identificacion FROM integracion_terc_doc ORDER BY id",
            {"palabra": st.column_config.TextColumn("Palabra que contiene el tipo de documento"),
             "tipo_identificacion": st.column_config.TextColumn("TipoIdentificacion (ERP)")},
            "Se busca la palabra en el tipo de documento del servidor (la más larga gana). 1 NIT, 3 Cédula de extranjería, 5 Tarjeta de identidad, 8 Cédula de ciudadanía, 9 Pasaporte, 15 Permiso especial.")
    st.markdown("**Bancos → CodigoBanco, NombreBanco y NumeroRuta**")
    _editor("tban", "integracion_terc_bancos", ["palabra", "codigo_banco", "nombre_banco", "numero_ruta"],
            "SELECT palabra, codigo_banco, nombre_banco, numero_ruta FROM integracion_terc_bancos ORDER BY id",
            {"palabra": st.column_config.TextColumn("Palabra que contiene el banco"),
             "codigo_banco": st.column_config.TextColumn("CodigoBanco (Grupo de banco)"),
             "nombre_banco": st.column_config.TextColumn("NombreBanco"),
             "numero_ruta": st.column_config.TextColumn("NumeroRuta")},
            "Tabla Grupo de bancos del ERP. Se busca la palabra en el nombre del banco o entidad del servidor y de la cuenta AFC. Los demás valores fijos (114, 18, UGG, COL, ACH_DAVIVIENDA, D008, 33/36/97) están en la pestaña Generales, claves que empiezan por terc_.")
    st.markdown("**Terceros ya creados en el ERP (no se reportan)**")
    _editor("tcre", "integracion_terc_creados", ["nombre"],
            "SELECT nombre FROM integracion_terc_creados ORDER BY nombre",
            {"nombre": st.column_config.TextColumn("Nombre del tercero")},
            "Los terceros de SIGEN cuyo nombre coincida con alguno de esta lista no salen en el reporte de terceros. Agregue aquí los que ya creó en el ERP.")
