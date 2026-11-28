import streamlit as st
import sqlite3
import pandas as pd
from datetime import date
from io import BytesIO

def conectar():
    return sqlite3.connect("sigen.db")

def texto_seguro(valor):
    if valor is None or isinstance(valor, float):
        return ""
    return str(valor)

def descargar_excel(df, nombre):
    buffer = BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    st.download_button("📥 Exportar", data=buffer, file_name=f"{nombre}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

def contar_movimientos(cargo, codigo, grado):
    conexion = conectar()
    cursor = conexion.cursor()
    cursor.execute("SELECT COUNT(*) FROM vinculaciones WHERE cargo=? AND codigo_cargo=? AND grado=?", (cargo, codigo, grado))
    total = cursor.fetchone()[0]
    conexion.close()
    return total

def seleccionar_cargo_codigo_grado(prefijo, fuente_df):
    c1, c2, c3 = st.columns(3)
    with c1:
        opciones_cargo = [""] + sorted(fuente_df["cargo"].dropna().unique().tolist())
        if st.session_state.get(f"{prefijo}_cargo", "") not in opciones_cargo:
            st.session_state[f"{prefijo}_cargo"] = ""
        cargo_sel = st.selectbox("Cargo", opciones_cargo, key=f"{prefijo}_cargo")
    with c2:
        opciones_codigo = [""] + sorted(fuente_df[fuente_df["cargo"] == cargo_sel]["codigo"].dropna().unique().tolist()) if cargo_sel else [""]
        if st.session_state.get(f"{prefijo}_codigo", "") not in opciones_codigo:
            st.session_state[f"{prefijo}_codigo"] = ""
        codigo_sel = st.selectbox("Código", opciones_codigo, key=f"{prefijo}_codigo")
    with c3:
        opciones_grado = [""] + sorted(fuente_df[(fuente_df["cargo"] == cargo_sel) & (fuente_df["codigo"] == codigo_sel)]["grado"].dropna().unique().tolist()) if (cargo_sel and codigo_sel) else [""]
        if st.session_state.get(f"{prefijo}_grado", "") not in opciones_grado:
            st.session_state[f"{prefijo}_grado"] = ""
        grado_sel = st.selectbox("Grado", opciones_grado, key=f"{prefijo}_grado")
    return cargo_sel, codigo_sel, grado_sel

tipos_acto = ["", "Resolución", "Decreto", "Oficio", "Acta", "Acuerdo", "Otro"]
niveles = ["", "Directivo", "Asesor", "Profesional", "Técnico", "Asistencial"]
tipos_vinculacion = ["", "Nombramiento en carrera administrativa", "Nombramiento ordinario", "Nombramiento provisional", "Nombramiento en periodo de prueba"]

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:26px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
</style>
""", unsafe_allow_html=True)

st.title("🏢 Planta de Personal")
st.caption("Administración de cargos y estructura organizacional.")

conexion = conectar()
todos_df = pd.read_sql_query("SELECT * FROM planta_personal", conexion)
deps_df = pd.read_sql_query("SELECT nombre, codigo FROM dependencias", conexion)
salarios_df = pd.read_sql_query("SELECT cargo, codigo, grado, salario FROM salarios", conexion)
conexion.close()
opciones_dep = sorted(deps_df["nombre"].unique().tolist())
mapa_dep_codigo_planta = dict(zip(deps_df["nombre"], deps_df["codigo"]))
rango_nivel = {"Directivo": 1, "Asesor": 2, "Profesional": 3, "Técnico": 4, "Asistencial": 5}

def ordenar_jerarquico(df_orden):
    df_orden = df_orden.copy()
    df_orden["_rango_nivel"] = df_orden["Nivel"].map(rango_nivel).fillna(9)
    df_orden["_codigo_num"] = pd.to_numeric(df_orden["Código"], errors="coerce").fillna(0)
    df_orden["_grado_num"] = pd.to_numeric(df_orden["Grado"], errors="coerce").fillna(0)
    df_orden = df_orden.sort_values(by=["_rango_nivel", "_codigo_num", "_grado_num"], ascending=[True, False, False])
    return df_orden.drop(columns=["_rango_nivel", "_codigo_num", "_grado_num"])

total = int(todos_df["cantidad_cargos"].fillna(1).astype(int).sum()) if not todos_df.empty else 0
dependencias_usadas = todos_df["dependencia"].nunique() if not todos_df.empty and "dependencia" in todos_df.columns else 0
con_salario = 0
if not todos_df.empty and not salarios_df.empty:
    coincidencias = todos_df.merge(salarios_df, on=["cargo", "codigo", "grado"], how="inner")
    con_salario = int(coincidencias["cantidad_cargos"].fillna(1).astype(int).sum())
sin_salario = total - con_salario

cols_resumen = st.columns(4)
for c, (titulo, valor, sub) in zip(cols_resumen, [
    ("Total Cargos", total, "Cargos registrados"),
    ("Dependencias con Cargos", dependencias_usadas, "Unidades organizacionales"),
    ("Con Salario Asignado", con_salario, "Cargos con salario"),
    ("Sin Salario Asignado", sin_salario, "Pendientes en 'Salarios'"),
]):
    with c:
        st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)

st.markdown("---")

if "vista_planta" not in st.session_state:
    st.session_state.vista_planta = "lista"
if "p_id_actual" not in st.session_state:
    st.session_state.p_id_actual = None

def limpiar_campos_planta():
    for clave in ["p_cargo", "p_codigo", "p_grado", "p_nivel", "p_dependencia", "p_tipo_vinc", "p_cantidad_cargos",
                  "p_tipo_acto", "p_numero_acto", "p_fecha_acto", "p_estado", "p_observaciones"]:
        if clave in st.session_state:
            del st.session_state[clave]

if st.session_state.get("reset_planta_pendiente"):
    limpiar_campos_planta()
    del st.session_state["reset_planta_pendiente"]

if st.session_state.get("mensaje_exito_planta"):
    st.success(st.session_state.pop("mensaje_exito_planta"))

# ============================================================
# VISTA: LISTA
# ============================================================
if st.session_state.vista_planta == "lista":
    tab_catalogo, tab_estructura, tab_traslado, tab_provistos = st.tabs(["📋 Catálogo de Cargos", "🏛️ Estructura por Dependencia", "🔄 Trasladar Cargo", "📊 Provistos y Vacantes"])

    with tab_catalogo:
        st.markdown("#### 🔍 Filtros de Búsqueda")
        fcol1, fcol2, fcol3, fcol4 = st.columns([3, 1, 1, 1])
        with fcol1:
            texto_buscar = st.text_input("Buscar", label_visibility="collapsed", placeholder="Buscar por código o nombre del cargo...")
        with fcol2:
            filtro_dep = st.selectbox("Dependencia", ["Todas las dependencias"] + opciones_dep, label_visibility="collapsed")
        with fcol3:
            filtro_nivel = st.selectbox("Nivel", ["Todos los niveles"] + niveles, label_visibility="collapsed")
        with fcol4:
            if st.button("➕ Nuevo Cargo", use_container_width=True):
                st.session_state.p_id_actual = None
                st.session_state["reset_planta_pendiente"] = True
                st.session_state.vista_planta = "form"
                st.rerun()

        df = todos_df.copy()
        if texto_buscar:
            mask = (df["cargo"].fillna("").str.contains(texto_buscar, case=False) |
                    df["codigo"].fillna("").astype(str).str.contains(texto_buscar, case=False))
            df = df[mask]
        if filtro_dep != "Todas las dependencias":
            df = df[df["dependencia"] == filtro_dep]
        if filtro_nivel != "Todos los niveles":
            df = df[df["nivel"] == filtro_nivel]

        total_plazas_filtro = int(df["cantidad_cargos"].fillna(1).astype(int).sum()) if not df.empty else 0
        st.markdown(f"#### 📋 Cargos ({total_plazas_filtro} empleos)")
        if df.empty:
            st.info("No se encontraron cargos con esos criterios.")
        else:
            df_mostrar = df.copy()
            df_mostrar["cantidad_cargos"] = df_mostrar["cantidad_cargos"].apply(lambda v: str(int(v)) if pd.notna(v) else "1")
            mostrar = df_mostrar[["dependencia", "cargo", "codigo", "grado", "cantidad_cargos", "nivel", "estado"]].astype(str).rename(columns={
                "dependencia": "Dependencia", "cargo": "Cargo", "codigo": "Código", "grado": "Grado",
                "cantidad_cargos": "N° Cargos", "nivel": "Nivel", "estado": "Estado"})
            descargar_excel(mostrar, "planta_personal")
            st.dataframe(mostrar, use_container_width=True, hide_index=True)

            st.markdown("##### Gestionar un Cargo")
            cargo_g, codigo_g, grado_g = seleccionar_cargo_codigo_grado("pg", todos_df)

            if cargo_g and codigo_g and grado_g:
                deps_con_ese_cargo = sorted(todos_df[
                    (todos_df["cargo"] == cargo_g) & (todos_df["codigo"] == codigo_g) & (todos_df["grado"] == grado_g)
                ]["dependencia"].dropna().unique().tolist())
            else:
                deps_con_ese_cargo = []

            dependencia_g = st.selectbox("Dependencia", [""] + deps_con_ese_cargo, key="pg_dependencia")

            if cargo_g and codigo_g and grado_g:
                if dependencia_g:
                    fila = todos_df[
                        (todos_df["cargo"] == cargo_g) & (todos_df["codigo"] == codigo_g) &
                        (todos_df["grado"] == grado_g) & (todos_df["dependencia"] == dependencia_g)
                    ].iloc[0]

                    movimientos = contar_movimientos(cargo_g, codigo_g, grado_g)

                    col_ac1, col_ac2, col_ac3 = st.columns(3)
                    with col_ac1:
                        if st.button("👁️ Ver", use_container_width=True):
                            st.session_state.p_id_ver = int(fila["id"])
                            st.session_state.vista_planta = "ver"
                            st.rerun()
                    with col_ac2:
                        if movimientos > 0:
                            st.button("✏️ Editar", use_container_width=True, disabled=True, help="Este cargo tiene movimientos registrados, no se puede editar.")
                        elif st.button("✏️ Editar", use_container_width=True):
                            st.session_state.p_id_actual = int(fila["id"])
                            st.session_state["p_cargo"] = texto_seguro(fila["cargo"])
                            st.session_state["p_codigo"] = texto_seguro(fila["codigo"])
                            st.session_state["p_grado"] = texto_seguro(fila["grado"])
                            st.session_state["p_nivel"] = fila["nivel"] if fila["nivel"] in niveles else ""
                            st.session_state["p_dependencia"] = fila["dependencia"] if fila["dependencia"] in opciones_dep else (opciones_dep[0] if opciones_dep else "")
                            st.session_state["p_tipo_vinc"] = fila["tipo_vinculacion"] if "tipo_vinculacion" in fila and fila["tipo_vinculacion"] in tipos_vinculacion else ""
                            st.session_state["p_cantidad_cargos"] = int(fila["cantidad_cargos"]) if pd.notna(fila.get("cantidad_cargos")) else 1
                            st.session_state["p_tipo_acto"] = fila["tipo_acto_administrativo"] if fila["tipo_acto_administrativo"] in tipos_acto else ""
                            st.session_state["p_numero_acto"] = texto_seguro(fila["numero_acto_administrativo"])
                            st.session_state["p_estado"] = fila["estado"] if fila["estado"] in ["Activo", "Inactivo"] else "Activo"
                            st.session_state["p_observaciones"] = texto_seguro(fila["observaciones"])
                            st.session_state.vista_planta = "form"
                            st.rerun()
                    with col_ac3:
                        if movimientos > 0:
                            st.button("🗑️ Eliminar", use_container_width=True, disabled=True, help="Este cargo tiene movimientos registrados, no se puede eliminar.")
                        elif st.button("🗑️ Eliminar", use_container_width=True):
                            conexion = conectar()
                            cursor = conexion.cursor()
                            cursor.execute("DELETE FROM planta_personal WHERE id=?", (int(fila["id"]),))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_planta"] = f"🗑️ Cargo {texto_seguro(fila['cargo'])} eliminado."
                            st.rerun()

                    if movimientos > 0:
                        st.caption(f"ℹ️ Este cargo tiene {movimientos} movimiento(s) registrado(s) en 'Movimiento del Personal'.")

    with tab_estructura:
        st.markdown("#### 🏛️ Cargos agrupados por Dependencia")
        if todos_df.empty:
            st.info("Aún no hay cargos registrados.")
        else:
            for dep in sorted(todos_df["dependencia"].dropna().unique()):
                cargos_dep = todos_df[todos_df["dependencia"] == dep]
                total_plazas_dep = int(cargos_dep["cantidad_cargos"].fillna(1).astype(int).sum())
                with st.expander(f"🏛️ {dep} ({total_plazas_dep} cargos)"):
                    tabla_dep = cargos_dep.copy()
                    tabla_dep["cantidad_cargos"] = tabla_dep["cantidad_cargos"].apply(lambda v: str(int(v)) if pd.notna(v) else "1")
                    st.dataframe(tabla_dep[["codigo", "cargo", "nivel", "grado", "cantidad_cargos", "estado"]].astype(str).rename(columns={
                        "codigo": "Código", "cargo": "Cargo", "nivel": "Nivel", "grado": "Grado",
                        "cantidad_cargos": "N° Cargos", "estado": "Estado"
                    }), use_container_width=True, hide_index=True)
            sin_dep = todos_df[todos_df["dependencia"].isna() | (todos_df["dependencia"] == "")]
            if not sin_dep.empty:
                with st.expander(f"⚠️ Sin Dependencia asignada ({len(sin_dep)} cargos)"):
                    st.dataframe(sin_dep[["codigo", "cargo", "nivel", "grado"]], use_container_width=True, hide_index=True)

    with tab_traslado:
        st.markdown("#### 🔄 Trasladar Cargo entre Dependencias")
        st.caption("Mueve un cargo de una dependencia a otra, dejando registro del acto administrativo que lo respalda.")

        if todos_df.empty:
            st.info("Aún no hay cargos registrados.")
        else:
            cargo_t, codigo_t, grado_t = seleccionar_cargo_codigo_grado("pt", todos_df)

            if cargo_t and codigo_t and grado_t:
                deps_con_ese_cargo_t = sorted(todos_df[
                    (todos_df["cargo"] == cargo_t) & (todos_df["codigo"] == codigo_t) & (todos_df["grado"] == grado_t)
                ]["dependencia"].dropna().unique().tolist())
            else:
                deps_con_ese_cargo_t = []

            dependencia_origen = st.selectbox("Dependencia Actual", [""] + deps_con_ese_cargo_t, key="pt_dependencia_actual")

            if cargo_t and codigo_t and grado_t:
                
                if dependencia_origen:
                    fila_t = todos_df[
                        (todos_df["cargo"] == cargo_t) & (todos_df["codigo"] == codigo_t) &
                        (todos_df["grado"] == grado_t) & (todos_df["dependencia"] == dependencia_origen)
                    ].iloc[0]

                    opciones_destino = [d for d in opciones_dep if d != dependencia_origen]
                    dependencia_destino = st.selectbox("Dependencia Destino", [""] + opciones_destino, key="pt_destino")

                    col1, col2 = st.columns(2)
                    with col1:
                        fecha_traslado = st.date_input("Fecha Efectiva del Traslado", value=None, key="pt_fecha")
                    with col2:
                        tipo_acto_t = st.selectbox("Tipo de Acto Administrativo", tipos_acto, key="pt_tipo_acto")

                    col3, col4 = st.columns(2)
                    with col3:
                        numero_acto_t = st.text_input("Número del Acto Administrativo", key="pt_numero_acto")
                    with col4:
                        fecha_acto_t = st.date_input("Fecha del Acto Administrativo", value=None, key="pt_fecha_acto")

                    archivo_trasl = st.file_uploader("Adjuntar Documento del Acto", type=["pdf", "jpg", "jpeg", "png"], key="pt_archivo")

                    if st.button("✖️ Cancelar", key="cancelar_traslado_pt"):
                        for _k in [k for k in list(st.session_state.keys()) if str(k).startswith("pt_")]:
                            del st.session_state[_k]
                        st.rerun()
                    if st.button("💾 Registrar Traslado", type="primary"):
                        if not dependencia_destino or not fecha_traslado:
                            st.warning("⚠️ Debes indicar la Dependencia Destino y la Fecha Efectiva del Traslado.")
                        else:
                            conexion = conectar()
                            cursor = conexion.cursor()
                            cursor.execute("""
                                UPDATE planta_personal SET dependencia=? WHERE id=?
                            """, (dependencia_destino, int(fila_t["id"])))
                            cursor.execute("""
                                INSERT INTO planta_traslados (cargo, codigo, grado, dependencia_origen, dependencia_destino,
                                fecha_traslado, tipo_acto, numero_acto, fecha_acto, fecha_registro)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                            """, (fila_t["cargo"], fila_t["codigo"], fila_t["grado"], dependencia_origen, dependencia_destino,
                                  str(fecha_traslado), tipo_acto_t, numero_acto_t, str(fecha_acto_t) if fecha_acto_t else ""))
                            traslado_id = cursor.lastrowid
                            if archivo_trasl is not None:
                                cursor.execute("""
                                    INSERT INTO planta_traslados_documentos (traslado_id, nombre_archivo, contenido)
                                    VALUES (?, ?, ?)
                                """, (traslado_id, archivo_trasl.name, archivo_trasl.read()))
                            conexion.commit()
                            conexion.close()
                            st.success(f"✅ Cargo trasladado de '{dependencia_origen}' a '{dependencia_destino}' con éxito.")
                            st.rerun()

            st.markdown("---")
            st.markdown("##### 📋 Histórico de Traslados")
            conexion = conectar()
            traslados_df = pd.read_sql_query("SELECT * FROM planta_traslados ORDER BY id DESC", conexion)
            conexion.close()
            if traslados_df.empty:
                st.info("Aún no se han registrado traslados de cargos.")
            else:
                st.dataframe(traslados_df[["cargo", "codigo", "grado", "dependencia_origen", "dependencia_destino", "fecha_traslado", "tipo_acto", "numero_acto"]].astype(str).rename(columns={
                    "cargo": "Cargo", "codigo": "Código", "grado": "Grado", "dependencia_origen": "Origen",
                    "dependencia_destino": "Destino", "fecha_traslado": "Fecha Traslado", "tipo_acto": "Tipo Acto", "numero_acto": "N° Acto"
                }), use_container_width=True, hide_index=True)
            
    with tab_provistos:
        st.markdown("#### 📊 Provistos y Vacantes")
        def _ocupantes_a_fecha(corte):
            # Quién ocupa cada cargo en la fecha de corte, según los ingresos y retiros registrados.
            import unicodedata as _ud
            def _nrm(x):
                return "".join(c for c in _ud.normalize("NFD", str(x or "")) if _ud.category(c) != "Mn").strip().lower()
            con_pv = conectar()
            mov = pd.read_sql_query("SELECT id, cedula, tipo_movimiento, fecha_posesion, cargo, codigo_cargo, grado, dependencia FROM vinculaciones", con_pv)
            srv = pd.read_sql_query("SELECT cedula, estado, cargo, codigo_cargo, grado, dependencia FROM servidores", con_pv)
            oficiales = {_nrm(d): d for (d,) in con_pv.execute("SELECT DISTINCT dependencia FROM planta_personal")}
            con_pv.close()
            corte_s = corte.strftime("%Y-%m-%d")
            mov["cedula"] = mov["cedula"].astype(str)
            srv["cedula"] = srv["cedula"].astype(str)
            mov["f"] = mov["fecha_posesion"].astype(str).str[:10]
            tipo_l = mov["tipo_movimiento"].astype(str).str.lower()
            mov["t"] = tipo_l
            temporales = ("encargo", "comisi", "licencia", "vacacion", "suspens")
            filas_o = []
            for ced, g in mov.groupby("cedula"):
                g = g[(g["f"] != "") & (((g["t"] != "retiro") & (g["f"] <= corte_s)) | ((g["t"] == "retiro") & (g["f"] < corte_s)))].sort_values(["f", "id"])
                eventos = g[g["t"].isin(["ingreso", "retiro"])]
                if eventos.empty or eventos.iloc[-1]["t"] != "ingreso":
                    continue
                con_cargo = g[(g["cargo"].astype(str).str.strip() != "") & (g["t"] != "retiro")
                              & ~g["t"].apply(lambda x: any(t in x for t in temporales))]
                if con_cargo.empty:
                    continue
                u = con_cargo.iloc[-1]
                filas_o.append({"cargo": u["cargo"], "codigo_cargo": u["codigo_cargo"], "grado": u["grado"], "dependencia": u["dependencia"]})
            sin_mov = srv[(srv["estado"] == "Activo") & ~srv["cedula"].isin(set(mov["cedula"]))]
            for _, u in sin_mov.iterrows():
                filas_o.append({"cargo": u["cargo"], "codigo_cargo": u["codigo_cargo"], "grado": u["grado"], "dependencia": u["dependencia"]})
            res_o = pd.DataFrame(filas_o, columns=["cargo", "codigo_cargo", "grado", "dependencia"])
            res_o["dependencia"] = res_o["dependencia"].apply(lambda d: oficiales.get(_nrm(d), d))
            return res_o

        import datetime as _dtp
        _fecha_corte = st.date_input("Fecha de corte", value=_dtp.date.today(), format="YYYY/MM/DD", key="pv_fecha_corte")
        st.caption("Estado de la planta al " + _fecha_corte.strftime("%Y/%m/%d") + ". Un cargo queda provisto desde la fecha de posesión del ingreso y vuelve a estar vacante desde el día siguiente a la fecha del retiro.")

        servidores_activos_df = _ocupantes_a_fecha(_fecha_corte)

        def distribuir_provistos(planta_df, servidores_filtrados):
            ocupados_por_combo = servidores_filtrados.groupby(["cargo", "codigo_cargo", "grado", "dependencia"]).size().to_dict()
            restante = dict(ocupados_por_combo)
            resultados = []
            for _, r in planta_df.iterrows():
                combo = (r["cargo"], r["codigo"], r["grado"], r["dependencia"])
                total_r = int(r["cantidad_cargos"]) if pd.notna(r.get("cantidad_cargos")) else 1
                disponible = restante.get(combo, 0)
                provistos_r = min(disponible, total_r)
                restante[combo] = disponible - provistos_r
                resultados.append(provistos_r)
            return resultados

        provistos_lista_top = distribuir_provistos(todos_df, servidores_activos_df)
        total_general_top = int(todos_df["cantidad_cargos"].fillna(1).astype(int).sum())
        provistos_general_top = int(sum(provistos_lista_top))
        vacantes_general_top = total_general_top - provistos_general_top

        st.markdown("#### 📋 Total General")
        cols_pv_top = st.columns(3)
        for c, (titulo, valor) in zip(cols_pv_top, [
            ("Total Empleos", total_general_top),
            ("Provistos", provistos_general_top),
            ("Vacantes", vacantes_general_top),
        ]):
            with c:
                st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3></div>", unsafe_allow_html=True)
        st.markdown("---")

        filtro_dep_pv = st.selectbox("Ver planta de:", ["Toda la Entidad"] + opciones_dep, key="pv_filtro_dep")

        def construir_tabla(base_df, servidores_filtrados, agrupar):
            base_df = base_df.copy()
            base_df["cantidad_cargos"] = base_df["cantidad_cargos"].apply(lambda v: int(v) if pd.notna(v) else 1)
            if agrupar:
                conteo_agrupado = servidores_filtrados.groupby(["cargo", "codigo_cargo", "grado"]).size().to_dict()
                base_df = base_df.groupby(["cargo", "codigo", "grado"], as_index=False).agg(
                    cantidad_cargos=("cantidad_cargos", "sum"), nivel=("nivel", "first"))
                provistos_lista = []
                for _, r in base_df.iterrows():
                    total_r = int(r["cantidad_cargos"])
                    provistos_lista.append(min(conteo_agrupado.get((r["cargo"], r["codigo"], r["grado"]), 0), total_r))
            else:
                provistos_lista = distribuir_provistos(base_df, servidores_filtrados)

            filas = []
            for (_, r), provistos_r in zip(base_df.iterrows(), provistos_lista):
                total_r = int(r["cantidad_cargos"])
                filas.append({
                    "No. Cargos": total_r, "Denominación del Empleo": r["cargo"], "Código": r["codigo"],
                    "Grado": r["grado"], "Nivel": r["nivel"], "Provistos": provistos_r, "Vacantes": total_r - provistos_r
                })
            tabla = pd.DataFrame(filas)
            return ordenar_jerarquico(tabla) if not tabla.empty else tabla

        def mostrar_bloque(titulo, tabla):
            st.markdown(f"##### {titulo}")
            if tabla.empty:
                st.info("Sin cargos en este bloque.")
                return 0, 0, 0
            tabla_mostrar = tabla.drop(columns=["Nivel"]).astype(str)
            st.dataframe(tabla_mostrar, use_container_width=True, hide_index=True)
            total_b = int(tabla["No. Cargos"].sum())
            prov_b = int(tabla["Provistos"].sum())
            vac_b = int(tabla["Vacantes"].sum())
            st.markdown(f"**Subtotal: {total_b} cargos — {prov_b} provistos — {vac_b} vacantes**")
            st.markdown("---")
            return total_b, prov_b, vac_b

        if filtro_dep_pv == "Toda la Entidad":
            codigo_direccion_general = None
            for nombre_dep, cod_dep in mapa_dep_codigo_planta.items():
                if str(cod_dep) == "001":
                    codigo_direccion_general = nombre_dep
                    break

            base_despacho = todos_df[todos_df["dependencia"] == codigo_direccion_general] if codigo_direccion_general else todos_df.iloc[0:0]
            base_global = todos_df[todos_df["dependencia"] != codigo_direccion_general] if codigo_direccion_general else todos_df

            serv_despacho = servidores_activos_df[servidores_activos_df["dependencia"] == codigo_direccion_general] if codigo_direccion_general else servidores_activos_df.iloc[0:0]
            serv_global = servidores_activos_df[servidores_activos_df["dependencia"] != codigo_direccion_general] if codigo_direccion_general else servidores_activos_df

            tabla_despacho = construir_tabla(base_despacho, serv_despacho, agrupar=False)
            tabla_global = construir_tabla(base_global, serv_global, agrupar=True)

            t1, p1, v1 = mostrar_bloque("🏛️ Planta Despacho Director General", tabla_despacho)
            t2, p2, v2 = mostrar_bloque("🏢 Planta Global", tabla_global)

            total_general, provistos_general, vacantes_general = t1 + t2, p1 + p2, v1 + v2

            if not (tabla_despacho.empty and tabla_global.empty):
                descargar_excel(pd.concat([tabla_despacho, tabla_global], ignore_index=True).drop(columns=["Nivel"]).astype(str), "provistos_vacantes_entidad")
        else:
            base_pv = todos_df[todos_df["dependencia"] == filtro_dep_pv]
            serv_dep = servidores_activos_df[servidores_activos_df["dependencia"] == filtro_dep_pv]
            tabla_dep = construir_tabla(base_pv, serv_dep, agrupar=False)

            total_general, provistos_general, vacantes_general = mostrar_bloque(f"🏢 {filtro_dep_pv}", tabla_dep)
            if not tabla_dep.empty:
                descargar_excel(tabla_dep.drop(columns=["Nivel"]).astype(str), f"provistos_vacantes_{filtro_dep_pv.replace(' ', '_')}")

         # ============================================================
# VISTA: VER (SOLO LECTURA)
# ============================================================
elif st.session_state.vista_planta == "ver":
    fila_ver = todos_df[todos_df["id"] == st.session_state.get("p_id_ver")]
    if fila_ver.empty:
        st.warning("⚠️ No se encontró el cargo.")
        st.session_state.vista_planta = "lista"
        st.rerun()
    else:
        fila_ver = fila_ver.iloc[0]
        st.markdown(f"#### 👁️ {texto_seguro(fila_ver['cargo'])}")

        col_v1, col_v2 = st.columns(2)
        with col_v1:
            if st.button("⬅️ Volver al Listado", use_container_width=True):
                st.session_state.vista_planta = "lista"
                st.rerun()
        with col_v2:
            movimientos_ver = contar_movimientos(fila_ver["cargo"], fila_ver["codigo"], fila_ver["grado"])
            if movimientos_ver > 0:
                st.button("✏️ Editar este Cargo", use_container_width=True, disabled=True, help="Este cargo tiene movimientos registrados, no se puede editar.")
            elif st.button("✏️ Editar este Cargo", type="primary", use_container_width=True):
                fila = fila_ver
                st.session_state.p_id_actual = int(fila["id"])
                st.session_state["p_cargo"] = texto_seguro(fila["cargo"])
                st.session_state["p_codigo"] = texto_seguro(fila["codigo"])
                st.session_state["p_grado"] = texto_seguro(fila["grado"])
                st.session_state["p_nivel"] = fila["nivel"] if fila["nivel"] in niveles else ""
                st.session_state["p_dependencia"] = fila["dependencia"] if fila["dependencia"] in opciones_dep else (opciones_dep[0] if opciones_dep else "")
                st.session_state["p_tipo_vinc"] = fila["tipo_vinculacion"] if "tipo_vinculacion" in fila and fila["tipo_vinculacion"] in tipos_vinculacion else ""
                st.session_state["p_cantidad_cargos"] = int(fila["cantidad_cargos"]) if pd.notna(fila.get("cantidad_cargos")) else 1
                st.session_state["p_tipo_acto"] = fila["tipo_acto_administrativo"] if fila["tipo_acto_administrativo"] in tipos_acto else ""
                st.session_state["p_numero_acto"] = texto_seguro(fila["numero_acto_administrativo"])
                st.session_state["p_estado"] = fila["estado"] if fila["estado"] in ["Activo", "Inactivo"] else "Activo"
                st.session_state["p_observaciones"] = texto_seguro(fila["observaciones"])
                st.session_state.vista_planta = "form"
                st.rerun()

        st.markdown("---")
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"**Código**  \n{texto_seguro(fila_ver['codigo'])}")
        c2.markdown(f"**Grado**  \n{texto_seguro(fila_ver['grado'])}")
        c3.markdown(f"**Número de Cargos**  \n{texto_seguro(fila_ver.get('cantidad_cargos')) or '1'}")

        c4, c5, c6 = st.columns(3)
        c4.markdown(f"**Dependencia**  \n{texto_seguro(fila_ver['dependencia'])}")
        c5.markdown(f"**Nivel**  \n{texto_seguro(fila_ver['nivel'])}")
        c6.markdown(f"**Tipo de Empleo**  \n{texto_seguro(fila_ver.get('tipo_vinculacion'))}")

        st.markdown("---")
        c7, c8, c9 = st.columns(3)
        c7.markdown(f"**Tipo de Acto**  \n{texto_seguro(fila_ver.get('tipo_acto_administrativo'))}")
        c8.markdown(f"**Número del Acto**  \n{texto_seguro(fila_ver.get('numero_acto_administrativo'))}")
        c9.markdown(f"**Fecha del Acto**  \n{texto_seguro(fila_ver.get('fecha_acto_administrativo'))}")

        c10, c11 = st.columns(2)
        c10.markdown(f"**Estado**  \n{texto_seguro(fila_ver.get('estado'))}")

        st.markdown(f"**Observaciones**  \n{texto_seguro(fila_ver.get('observaciones')) or '—'}")

# ============================================================
# VISTA: FORMULARIO
# ============================================================
else:
    modo_edicion = st.session_state.p_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Cargo' if modo_edicion else '➕ Nuevo Cargo'}")

    st.markdown("##### 📋 Información General")
    col1, col2, col3 = st.columns(3)
    with col1:
        cargo = st.text_input("Denominación del Cargo", key="p_cargo")
    with col2:
        codigo = st.text_input("Código del Cargo", key="p_codigo")
    with col3:
        grado = st.text_input("Grado", key="p_grado")

    col4, col5, col6, col_cant = st.columns(4)
    with col4:
        opciones_dep_form = [""] + opciones_dep
        if opciones_dep:
            if st.session_state.get("p_dependencia", "") not in opciones_dep_form:
                st.session_state["p_dependencia"] = ""
            dependencia = st.selectbox("Dependencia", opciones_dep_form, key="p_dependencia")
        else:
            st.warning("⚠️ No hay dependencias creadas. Ve primero a 'Dependencias'.")
            dependencia = ""
    with col5:
        nivel = st.selectbox("Nivel", niveles, key="p_nivel")
    with col6:
        tipo_vinc = st.selectbox("Tipo de Empleo", tipos_vinculacion, key="p_tipo_vinc")
    with col_cant:
        if "p_cantidad_cargos" not in st.session_state:
            st.session_state["p_cantidad_cargos"] = 1
        cantidad_cargos = st.number_input("Número de Cargos", min_value=1, step=1, key="p_cantidad_cargos")

    st.markdown("##### 📜 Acto Administrativo y Estado")
    col7, col8, col9, col10 = st.columns(4)
    with col7:
        tipo_acto = st.selectbox("Tipo de Acto", tipos_acto, key="p_tipo_acto")
    with col8:
        numero_acto = st.text_input("Número del Acto", key="p_numero_acto")
    with col9:
        fecha_acto = st.date_input("Fecha del Acto", value=None, key="p_fecha_acto")
    with col10:
        estado = st.radio("Estado", ["Activo", "Inactivo"], key="p_estado")

    observaciones = st.text_area("Observaciones", key="p_observaciones")

    st.markdown("---")
    st.markdown("##### ✅ Lista de Verificación")
    campos_check_planta = [("Código", codigo), ("Denominación del Cargo", cargo), ("Dependencia", dependencia), ("Grado", grado), ("Número de Cargos", cantidad_cargos)]
    col_ch1, col_ch2, col_ch3, col_ch4, col_ch5 = st.columns(5)
    for c, (nombre_c, valor_c) in zip([col_ch1, col_ch2, col_ch3, col_ch4, col_ch5], campos_check_planta):
        c.markdown(f"{'✅' if valor_c else '◻️'} {nombre_c}")

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_planta = "lista"
            st.session_state["reset_planta_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM planta_personal WHERE id=?", (st.session_state.p_id_actual,))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_planta"] = "🗑️ Cargo eliminado."
            st.session_state.vista_planta = "lista"
            st.session_state["reset_planta_pendiente"] = True
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Cargo", type="primary", use_container_width=True):
            if cargo and codigo:
                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    cursor.execute("""
                        UPDATE planta_personal SET cargo=?, codigo=?, grado=?, nivel=?, dependencia=?, tipo_vinculacion=?,
                        cantidad_cargos=?, tipo_acto_administrativo=?, numero_acto_administrativo=?, fecha_acto_administrativo=?, estado=?, observaciones=?
                        WHERE id=?
                    """, (cargo, codigo, grado, nivel, dependencia, tipo_vinc, cantidad_cargos, tipo_acto, numero_acto,
                          str(fecha_acto), estado, observaciones, st.session_state.p_id_actual))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_planta"] = f"✅ Cargo '{cargo}' actualizado con éxito."
                else:
                    cursor.execute("""
                        INSERT INTO planta_personal (cargo, codigo, grado, nivel, dependencia, tipo_vinculacion,
                        cantidad_cargos, tipo_acto_administrativo, numero_acto_administrativo, fecha_acto_administrativo, estado,
                        observaciones, fecha_creacion)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                    """, (cargo, codigo, grado, nivel, dependencia, tipo_vinc, cantidad_cargos, tipo_acto, numero_acto,
                          str(fecha_acto), estado, observaciones))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_planta"] = f"✅ Cargo '{cargo}' creado con éxito."
                st.session_state.vista_planta = "lista"
                st.session_state["reset_planta_pendiente"] = True
                st.rerun()
            else:
                faltantes_p = []
                if not codigo: faltantes_p.append("Código")
                if not cargo: faltantes_p.append("Denominación del Cargo")
                st.warning("⚠️ Faltan estos datos por diligenciar: " + ", ".join(faltantes_p))