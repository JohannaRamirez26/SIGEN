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

tipos_acto = ["", "Resolución", "Decreto", "Oficio", "Acta", "Acuerdo", "Otro"]

st.title("👥 Grupos de Trabajo")
st.caption("Administra los grupos internos de cada dependencia y los traslados de empleados entre grupos.")

conexion = conectar()
deps_df = pd.read_sql_query("SELECT nombre, codigo FROM dependencias", conexion)
grupos_df = pd.read_sql_query("SELECT * FROM grupos_trabajo", conexion)
servidores_df = pd.read_sql_query("SELECT cedula, nombres, apellidos, dependencia, grupo_trabajo FROM servidores", conexion)
conexion.close()

mapa_dep_codigo = dict(zip(deps_df["nombre"], deps_df["codigo"]))
opciones_dep = sorted(deps_df["nombre"].unique().tolist())

total_grupos = len(grupos_df)
grupos_con_cargos = servidores_df["grupo_trabajo"].replace("", pd.NA).dropna().nunique()
grupos_sin_cargos = total_grupos - grupos_con_cargos if total_grupos >= grupos_con_cargos else 0

cols_resumen_g = st.columns(3)
for c, (titulo, valor, sub) in zip(cols_resumen_g, [
    ("Total Grupos de Trabajo", total_grupos, "Registrados en el sistema"),
    ("Con Empleados Asignados", grupos_con_cargos, "Tienen al menos 1 empleado"),
    ("Sin Empleados Asignados", grupos_sin_cargos, "Pendientes de asignar"),
]):
    with c:
        st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)

st.markdown("---")
if "vista_grupo" not in st.session_state:
    st.session_state.vista_grupo = "lista"
if "g_id_actual" not in st.session_state:
    st.session_state.g_id_actual = None

def limpiar_campos_grupo():
    for clave in ["g_dependencia", "g_nombre"]:
        if clave in st.session_state:
            del st.session_state[clave]

if st.session_state.get("reset_grupo_pendiente"):
    limpiar_campos_grupo()
    del st.session_state["reset_grupo_pendiente"]

if st.session_state.get("mensaje_exito_grupo"):
    st.success(st.session_state.pop("mensaje_exito_grupo"))

tab_catalogo, tab_traslado = st.tabs(["📋 Catálogo de Grupos", "🔄 Trasladar Empleado entre Grupos"])

# ============================================================
# PESTAÑA 1: CATÁLOGO
# ============================================================
with tab_catalogo:
    if st.session_state.vista_grupo == "lista":
        fcol1, fcol2 = st.columns([4, 1])
        with fcol1:
            filtro_dep_g = st.selectbox("Filtrar por Dependencia", ["Todas las dependencias"] + opciones_dep)
        with fcol2:
            if st.button("➕ Nuevo Grupo", use_container_width=True):
                st.session_state.g_id_actual = None
                st.session_state["reset_grupo_pendiente"] = True
                st.session_state.vista_grupo = "form"
                st.rerun()

        df = grupos_df.copy()
        if filtro_dep_g != "Todas las dependencias":
            df = df[df["dependencia_nombre"] == filtro_dep_g]

        st.markdown(f"#### 📋 Grupos ({len(df)} encontrados)")
        if df.empty:
            st.info("No hay grupos registrados con ese filtro.")
        else:
            mostrar = df[["dependencia_nombre", "codigo", "nombre"]].astype(str).rename(columns={
                "dependencia_nombre": "Dependencia", "codigo": "Código", "nombre": "Grupo de Trabajo"})
            descargar_excel(mostrar, "grupos_trabajo")
            st.dataframe(mostrar, use_container_width=True, hide_index=True)

            st.markdown("##### Gestionar un Grupo")
            col_dep_g, col_grupo_g, col_cod_g = st.columns(3)
            with col_dep_g:
                dep_filtro_gestion = st.selectbox("Dependencia", [""] + opciones_dep, key="pg_gestion_dep")
            grupos_de_dep_gestion = df[df["dependencia_nombre"] == dep_filtro_gestion] if dep_filtro_gestion else df.iloc[0:0]
            with col_grupo_g:
                nombre_sel_gestion = st.selectbox("Grupo", [""] + sorted(grupos_de_dep_gestion["nombre"].tolist()), key="pg_gestion_nombre")
            fila = None
            if dep_filtro_gestion and nombre_sel_gestion:
                fila = grupos_de_dep_gestion[grupos_de_dep_gestion["nombre"] == nombre_sel_gestion].iloc[0]
            with col_cod_g:
                st.text_input("Código", value=texto_seguro(fila["codigo"]) if fila is not None else "", disabled=True)

            if fila is not None:
                col_g1, col_g2 = st.columns(2)
                with col_g1:
                    if st.button("👁️ Ver / Editar", use_container_width=True):
                        st.session_state.g_id_actual = int(fila["id"])
                        st.session_state["g_dependencia"] = fila["dependencia_nombre"] if fila["dependencia_nombre"] in opciones_dep else ""
                        st.session_state["g_nombre"] = texto_seguro(fila["nombre"])
                        st.session_state.vista_grupo = "form"
                        st.rerun()
                with col_g2:
                    if st.button("🗑️ Eliminar", use_container_width=True):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM grupos_trabajo WHERE id=?", (int(fila["id"]),))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_grupo"] = f"🗑️ Grupo '{fila['nombre']}' eliminado."
                        st.rerun()

    else:
        modo_edicion_g = st.session_state.g_id_actual is not None
        st.markdown(f"#### {'✏️ Editar Grupo' if modo_edicion_g else '➕ Nuevo Grupo de Trabajo'}")

        dependencia_sel_g = st.selectbox("Dependencia", [""] + opciones_dep, key="g_dependencia")
        nombre_grupo_g = st.text_input("Nombre del Grupo de Trabajo", key="g_nombre")

        codigo_dep_g = mapa_dep_codigo.get(dependencia_sel_g, "")
        if not modo_edicion_g and dependencia_sel_g:
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("SELECT COUNT(*) FROM grupos_trabajo WHERE dependencia_codigo=? AND codigo IS NOT NULL AND codigo != ''", (codigo_dep_g,))
            siguiente_num_g = cursor.fetchone()[0] + 1
            conexion.close()
            codigo_generado_g = f"{codigo_dep_g}-{siguiente_num_g:02d}"
            st.text_input("Código (automático)", value=codigo_generado_g, disabled=True)
        else:
            codigo_generado_g = ""
            st.text_input("Código", value="(no se modifica al editar)", disabled=True)

        st.markdown("---")
        col_c1, col_c2, col_c3 = st.columns(3)
        with col_c1:
            if st.button("✖️ Cancelar", use_container_width=True):
                st.session_state.vista_grupo = "lista"
                st.session_state["reset_grupo_pendiente"] = True
                st.rerun()
        with col_c2:
            if modo_edicion_g and st.button("🗑️ Eliminar", use_container_width=True):
                conexion = conectar()
                cursor = conexion.cursor()
                cursor.execute("DELETE FROM grupos_trabajo WHERE id=?", (st.session_state.g_id_actual,))
                conexion.commit()
                conexion.close()
                st.session_state["mensaje_exito_grupo"] = "🗑️ Grupo eliminado."
                st.session_state.vista_grupo = "lista"
                st.session_state["reset_grupo_pendiente"] = True
                st.rerun()
        with col_c3:
            if st.button("💾 Guardar Grupo", type="primary", use_container_width=True):
                if not dependencia_sel_g or not nombre_grupo_g:
                    st.warning("⚠️ Debes indicar la Dependencia y el Nombre del Grupo.")
                else:
                    conexion = conectar()
                    cursor = conexion.cursor()
                    if modo_edicion_g:
                        cursor.execute("""
                            UPDATE grupos_trabajo SET dependencia_nombre=?, dependencia_codigo=?, nombre=? WHERE id=?
                        """, (dependencia_sel_g, codigo_dep_g, nombre_grupo_g, st.session_state.g_id_actual))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_grupo"] = f"✅ Grupo '{nombre_grupo_g}' actualizado con éxito."
                    else:
                        cursor.execute("""
                            INSERT INTO grupos_trabajo (dependencia_codigo, dependencia_nombre, codigo, nombre)
                            VALUES (?, ?, ?, ?)
                        """, (codigo_dep_g, dependencia_sel_g, codigo_generado_g, nombre_grupo_g))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_grupo"] = f"✅ Grupo '{nombre_grupo_g}' creado con éxito (Código {codigo_generado_g})."
                    st.session_state.vista_grupo = "lista"
                    st.session_state["reset_grupo_pendiente"] = True
                    st.rerun()

# ============================================================
# PESTAÑA 2: TRASLADAR EMPLEADO ENTRE GRUPOS
# ============================================================
with tab_traslado:
    st.markdown("#### 🔄 Trasladar Empleado entre Grupos")
    st.caption("El empleado solo puede moverse entre grupos de su misma dependencia.")

    if servidores_df.empty:
        st.info("No hay empleados registrados.")
    else:
        servidores_df["etiqueta_emp"] = servidores_df["cedula"] + " - " + servidores_df["nombres"].fillna("") + " " + servidores_df["apellidos"].fillna("")
        seleccion_emp_g = st.selectbox("Selecciona el Empleado", [""] + servidores_df["etiqueta_emp"].tolist(), key="gt_empleado")

        if seleccion_emp_g:
            fila_emp_g = servidores_df[servidores_df["etiqueta_emp"] == seleccion_emp_g].iloc[0]
            cedula_emp_g = fila_emp_g["cedula"]
            dependencia_emp = texto_seguro(fila_emp_g["dependencia"])
            grupo_actual_emp = texto_seguro(fila_emp_g["grupo_trabajo"]) or "No Aplica"

            col1, col2 = st.columns(2)
            with col1:
                st.text_input("Dependencia del Empleado", value=dependencia_emp, disabled=True)
            with col2:
                st.text_input("Grupo Actual", value=grupo_actual_emp, disabled=True)

            grupos_de_su_dep = sorted(grupos_df[grupos_df["dependencia_nombre"] == dependencia_emp]["nombre"].tolist())
            todas_las_opciones = ["No Aplica"] + grupos_de_su_dep
            opciones_grupo_destino = [g for g in todas_las_opciones if g != grupo_actual_emp]

            if not opciones_grupo_destino:
                st.warning("⚠️ No hay otro grupo distinto al actual para esta dependencia.")
            else:
                grupo_destino = st.selectbox("Grupo Destino", [""] + opciones_grupo_destino, key="gt_destino")

                col3, col4 = st.columns(2)
                with col3:
                    fecha_traslado_g = st.date_input("Fecha Efectiva del Traslado", value=None, key="gt_fecha")
                with col4:
                    tipo_acto_g = st.selectbox("Tipo de Acto Administrativo", tipos_acto, key="gt_tipo_acto")

                col5, col6 = st.columns(2)
                with col5:
                    numero_acto_g = st.text_input("Número del Acto Administrativo", key="gt_numero_acto")
                with col6:
                    fecha_acto_g = st.date_input("Fecha del Acto Administrativo", value=None, key="gt_fecha_acto")

                archivo_g = st.file_uploader("Adjuntar Documento del Acto", type=["pdf", "jpg", "jpeg", "png"], key="gt_archivo")

                if st.button("✖️ Cancelar", key="cancelar_traslado_gt"):
                    for _k in [k for k in list(st.session_state.keys()) if str(k).startswith("gt_")]:
                        del st.session_state[_k]
                    st.rerun()
                if st.button("💾 Registrar Traslado", type="primary"):
                    if not grupo_destino or not fecha_traslado_g:
                        st.warning("⚠️ Debes indicar el Grupo Destino y la Fecha Efectiva del Traslado.")
                    else:
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("UPDATE servidores SET grupo_trabajo=? WHERE cedula=?", (grupo_destino, cedula_emp_g))
                        cursor.execute("""
                            INSERT INTO grupos_traslados (cedula, dependencia, grupo_origen, grupo_destino,
                            fecha_traslado, tipo_acto, numero_acto, fecha_acto, fecha_registro)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                        """, (cedula_emp_g, dependencia_emp, grupo_actual_emp, grupo_destino,
                              str(fecha_traslado_g), tipo_acto_g, numero_acto_g, str(fecha_acto_g) if fecha_acto_g else ""))
                        traslado_id_g = cursor.lastrowid
                        if archivo_g is not None:
                            cursor.execute("""
                                INSERT INTO grupos_traslados_documentos (traslado_id, nombre_archivo, contenido)
                                VALUES (?, ?, ?)
                            """, (traslado_id_g, archivo_g.name, archivo_g.read()))
                        conexion.commit()
                        conexion.close()
                        st.success(f"✅ Empleado trasladado de '{grupo_actual_emp}' a '{grupo_destino}' con éxito.")
                        st.rerun()

    st.markdown("---")
    st.markdown("##### 📋 Histórico de Traslados entre Grupos")
    conexion = conectar()
    traslados_g_df = pd.read_sql_query("SELECT * FROM grupos_traslados ORDER BY id DESC", conexion)
    conexion.close()
    if traslados_g_df.empty:
        st.info("Aún no se han registrado traslados entre grupos.")
    else:
        st.dataframe(traslados_g_df[["cedula", "dependencia", "grupo_origen", "grupo_destino", "fecha_traslado", "tipo_acto", "numero_acto"]].astype(str).rename(columns={
            "cedula": "Cédula", "dependencia": "Dependencia", "grupo_origen": "Grupo Origen",
            "grupo_destino": "Grupo Destino", "fecha_traslado": "Fecha", "tipo_acto": "Tipo Acto", "numero_acto": "N° Acto"
        }), use_container_width=True, hide_index=True)