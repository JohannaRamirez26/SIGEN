import streamlit as st
import sqlite3
import pandas as pd
from datetime import date
from io import BytesIO
import streamlit.components.v1 as components
import base64
import requests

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

def calcular_siguiente_codigo():
    conexion = conectar()
    codigos_df = pd.read_sql_query("SELECT codigo FROM dependencias", conexion)
    conexion.close()
    numericos = [int(c) for c in codigos_df["codigo"].dropna() if str(c).strip().isdigit() and len(str(c).strip()) == 3]
    siguiente = max(numericos) + 1 if numericos else 1
    return str(siguiente).zfill(3)

def construir_organigrama(deps_df, grupos_df):
    deps_df = deps_df.copy()
    deps_df["codigo"] = deps_df["codigo"].astype(str)
    codigos = deps_df["codigo"].tolist()
    raiz = None
    for _, row in deps_df.iterrows():
        if row["codigo"] == "001":
            raiz = row
            break
    if raiz is None and not deps_df.empty:
        raiz = deps_df.iloc[0]

    def encontrar_padre(codigo_actual):
        candidatos = [c for c in codigos if c != codigo_actual and codigo_actual.startswith(c)]
        if candidatos:
            return max(candidatos, key=len)
        return raiz["codigo"] if raiz is not None else None

    lineas = ["graph TD", "    classDef depNode font-weight:bold;"]
    id_map = {}
    for _, row in deps_df.iterrows():
        nodo_id = f"D{row['codigo']}"
        id_map[row["codigo"]] = nodo_id
        nombre_escapado = str(row["nombre"]).replace('"', "'")
        lineas.append(f'    {nodo_id}["{nombre_escapado}"]:::depNode')

    cantidad_edges_dependencias = 0
    for _, row in deps_df.iterrows():
        codigo_actual = row["codigo"]
        if raiz is not None and codigo_actual == raiz["codigo"]:
            continue
        padre_codigo = encontrar_padre(codigo_actual)
        if padre_codigo and padre_codigo in id_map:
            lineas.append(f"    {id_map[padre_codigo]} --> {id_map[codigo_actual]}")
            cantidad_edges_dependencias += 1

    if grupos_df is not None and not grupos_df.empty:
        contador_grupo = 0
        for _, row in deps_df.iterrows():
            codigo_actual = str(row["codigo"])
            grupos_de_esta_dep = grupos_df[grupos_df["dependencia_nombre"] == row["nombre"]]
            nodo_anterior = id_map[codigo_actual]
            for _, g in grupos_de_esta_dep.iterrows():
                contador_grupo += 1
                nodo_grupo_id = f"G{contador_grupo}"
                nombre_grupo_escapado = str(g["nombre"]).replace('"', "'")
                lineas.append(f'    {nodo_grupo_id}("{nombre_grupo_escapado}")')
                lineas.append(f"    {nodo_anterior} -.-> {nodo_grupo_id}")
                nodo_anterior = nodo_grupo_id

    if cantidad_edges_dependencias > 0:
        indices_verdes = ",".join(str(i) for i in range(cantidad_edges_dependencias))
        lineas.append(f"    linkStyle {indices_verdes} stroke:#0BA5A4,stroke-width:2px;")

    return "\n".join(lineas)
tipos_acto = ["", "Resolución", "Decreto", "Acuerdo", "Acta", "Ordenanza", "Otro"]

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:26px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
div[data-baseweb="input"] input:disabled {
    color: #31333F !important;
    -webkit-text-fill-color: #31333F !important;
    opacity: 1 !important;
    background-color: #F0F2F6 !important;
}
</style>
""", unsafe_allow_html=True)

st.title("🏛️ Dependencias")
st.caption("Administra las dependencias o unidades organizacionales de la entidad.")

conexion = conectar()
todos_df = pd.read_sql_query("SELECT * FROM dependencias", conexion)
cargos_df_dep = pd.read_sql_query("SELECT dependencia FROM planta_personal", conexion)
conexion.close()

total = len(todos_df)
con_cargos = cargos_df_dep["dependencia"].nunique() if not cargos_df_dep.empty else 0
sin_cargos = total - con_cargos if total >= con_cargos else 0

cols_resumen = st.columns(3)
for c, (titulo, valor, sub) in zip(cols_resumen, [
    ("Total Dependencias", total, "Registradas en el sistema"),
    ("Con Cargos Asignados", con_cargos, "Tienen cargos en Planta"),
    ("Sin Cargos Asignados", sin_cargos, "Pendientes de asignar"),
]):
    with c:
        st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)

st.markdown("---")

if "vista_dependencia" not in st.session_state:
    st.session_state.vista_dependencia = "lista"
if "dep_id_actual" not in st.session_state:
    st.session_state.dep_id_actual = None

def limpiar_campos_dependencia():
    for clave in ["dep_nombre", "dep_codigo", "dep_observaciones", "dep_tipo_acto", "dep_numero_acto", "dep_fecha_acto"]:
        if clave in st.session_state:
            del st.session_state[clave]
    if "dep_id_secuencial_actual" in st.session_state:
        del st.session_state["dep_id_secuencial_actual"]

if st.session_state.get("reset_dependencia_pendiente"):
    limpiar_campos_dependencia()
    del st.session_state["reset_dependencia_pendiente"]

if st.session_state.get("mensaje_exito_dependencia"):
    st.success(st.session_state.pop("mensaje_exito_dependencia"))

if st.session_state.vista_dependencia == "lista":
    tab_lista, tab_organigrama = st.tabs(["📋 Dependencias", "🗺️ Organigrama"])

    with tab_lista:
        st.markdown("#### 🔍 Filtros de Búsqueda")
        fcol1, fcol2 = st.columns([4, 1])
        with fcol1:
            texto_buscar = st.text_input("Buscar", label_visibility="collapsed", placeholder="Buscar por nombre o código...")
        with fcol2:
            if st.button("➕ Nueva Dependencia", use_container_width=True):
                st.session_state.dep_id_actual = None
                st.session_state["reset_dependencia_pendiente"] = True
                st.session_state.vista_dependencia = "form"
                st.rerun()

        df = todos_df.copy()
        if texto_buscar:
            mask = (df["nombre"].fillna("").str.contains(texto_buscar, case=False) |
                    df["codigo"].fillna("").astype(str).str.contains(texto_buscar, case=False))
            df = df[mask]

        st.markdown(f"#### 📋 Dependencias ({len(df)} encontradas)")
        if df.empty:
            st.info("No se encontraron dependencias con esos criterios.")
        else:
            mostrar = df[["id_secuencial", "nombre", "codigo"]].astype(str).rename(columns={
                "id_secuencial": "ID", "nombre": "Nombre", "codigo": "Código"})
            descargar_excel(mostrar, "dependencias")

            for _, fila in df.iterrows():
                with st.container(border=True):
                    fc = st.columns([0.6, 3, 1.2, 0.6, 0.6])
                    fc[0].markdown(f"**ID**  \n{texto_seguro(fila['id_secuencial'])}")
                    fc[1].markdown(f"**Nombre**  \n{texto_seguro(fila['nombre'])}")
                    fc[2].markdown(f"**Código**  \n{texto_seguro(fila['codigo'])}")
                    with fc[3]:
                        st.write("")
                        if st.button("👁️", key=f"ver_dep_{fila['id']}", help="Ver / Editar"):
                            st.session_state.dep_id_actual = int(fila["id"])
                            st.session_state["dep_nombre"] = texto_seguro(fila["nombre"])
                            st.session_state["dep_codigo"] = texto_seguro(fila["codigo"])
                            st.session_state["dep_id_secuencial_actual"] = texto_seguro(fila["id_secuencial"])
                            st.session_state.vista_dependencia = "form"
                            st.rerun()
                    with fc[4]:
                        st.write("")
                        if st.button("🗑️", key=f"del_dep_{fila['id']}", help="Eliminar"):
                            conexion = conectar()
                            cursor = conexion.cursor()
                            cursor.execute("DELETE FROM dependencias WHERE id=?", (int(fila["id"]),))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_dependencia"] = f"🗑️ Dependencia {texto_seguro(fila['nombre'])} eliminada."
                            st.rerun()

        st.markdown("---")
        st.markdown("#### 📜 Histórico de Actos Administrativos")
        st.caption("Todos los actos administrativos registrados para la creación de dependencias, en orden de registro.")
        conexion = conectar()
        actos_df = pd.read_sql_query("SELECT * FROM dependencias_actos ORDER BY id ASC", conexion)
        conexion.close()
        if actos_df.empty:
            st.info("Aún no hay actos administrativos registrados.")
        else:
            mostrar_actos = actos_df[["dependencia_nombre", "codigo", "tipo_acto", "numero_acto", "fecha_acto", "observaciones"]].astype(str).rename(columns={
                "dependencia_nombre": "Dependencia", "codigo": "Código", "tipo_acto": "Tipo de Acto",
                "numero_acto": "Número", "fecha_acto": "Fecha", "observaciones": "Observaciones"})
            descargar_excel(mostrar_actos, "actos_administrativos_dependencias")
            st.dataframe(mostrar_actos, use_container_width=True, hide_index=True)

    with tab_organigrama:
        st.markdown("#### 🗺️ Organigrama de la Entidad")

        conexion = conectar()
        grupos_para_organigrama_df = pd.read_sql_query("SELECT dependencia_nombre, nombre FROM grupos_trabajo", conexion)
        conexion.close()

        mostrar_grupos_organigrama = st.checkbox("Mostrar Grupos de Trabajo", value=True)

        if todos_df.empty:
            st.info("Aún no hay dependencias registradas.")
        else:
            mermaid_code = construir_organigrama(todos_df, grupos_para_organigrama_df if mostrar_grupos_organigrama else None)
            base64_code = base64.urlsafe_b64encode(mermaid_code.encode("utf8")).decode("ascii")
            url_imagen = f"https://mermaid.ink/img/{base64_code}?type=png&width=2000&bgColor=FFFFFF"

            try:
                respuesta_img = requests.get(url_imagen, timeout=15)
                if respuesta_img.status_code == 200:
                    st.image(respuesta_img.content, use_container_width=True)
                    st.download_button("📥 Descargar Organigrama (PNG)", data=respuesta_img.content,
                        file_name="organigrama_entidad.png", mime="image/png")
                else:
                    st.warning("⚠️ No se pudo generar la imagen del organigrama en este momento. Intenta de nuevo en unos segundos.")
            except Exception:
                st.warning("⚠️ No fue posible conectar con el servicio que dibuja el organigrama. Verifica tu conexión a internet e intenta de nuevo.")

else:
    modo_edicion = st.session_state.dep_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Dependencia' if modo_edicion else '➕ Nueva Dependencia'}")

    if modo_edicion:
        st.text_input("ID Secuencial", value=st.session_state.get("dep_id_secuencial_actual", ""), disabled=True)
        codigo_mostrar = st.session_state.get("dep_codigo", "")
    else:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute("SELECT COUNT(*) FROM dependencias")
        siguiente_numero = cursor.fetchone()[0] + 1
        conexion.close()
        st.info(f"ℹ️ A esta dependencia se le asignará automáticamente el ID: **{str(siguiente_numero).zfill(2)}**")
        codigo_mostrar = calcular_siguiente_codigo()

    col1, col2 = st.columns(2)
    with col1:
        nombre = st.text_input("Nombre de la Dependencia", key="dep_nombre")
    with col2:
        st.text_input("Código (automático)", value=str(codigo_mostrar), disabled=True)
        codigo = codigo_mostrar

    if not modo_edicion:
        st.markdown("---")
        st.markdown("##### 📜 Acto Administrativo de Creación")
        col3, col4, col5 = st.columns(3)
        with col3:
            tipo_acto = st.selectbox("Tipo de Acto", tipos_acto, key="dep_tipo_acto")
        with col4:
            numero_acto = st.text_input("Número del Acto Administrativo", key="dep_numero_acto")
        with col5:
            fecha_acto = st.date_input("Fecha del Acto Administrativo", value=None, key="dep_fecha_acto")
        observaciones = st.text_area("Observaciones", key="dep_observaciones")
    else:
        tipo_acto = numero_acto = ""
        fecha_acto = None
        observaciones = ""
        st.caption("ℹ️ El Acto Administrativo se registra solo al crear una dependencia nueva.")

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_dependencia = "lista"
            st.session_state["reset_dependencia_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM dependencias WHERE id=?", (st.session_state.dep_id_actual,))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_dependencia"] = "🗑️ Dependencia eliminada."
            st.session_state.vista_dependencia = "lista"
            st.session_state["reset_dependencia_pendiente"] = True
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Dependencia", type="primary", use_container_width=True):
            if not nombre:
                st.warning("⚠️ Falta este dato por diligenciar: Nombre.")
            elif not modo_edicion and not tipo_acto:
                st.warning("⚠️ Debes indicar el Acto Administrativo de creación.")
            else:
                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    cursor.execute("UPDATE dependencias SET nombre=? WHERE id=?", (nombre, st.session_state.dep_id_actual))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_dependencia"] = f"✅ Dependencia '{nombre}' actualizada con éxito."
                else:
                    cursor.execute("SELECT COUNT(*) FROM dependencias")
                    siguiente_numero = cursor.fetchone()[0] + 1
                    id_secuencial = str(siguiente_numero).zfill(2)
                    cursor.execute("""
                        INSERT INTO dependencias (nombre, codigo, id_secuencial)
                        VALUES (?, ?, ?)
                    """, (nombre, codigo, id_secuencial))
                    nueva_dep_id = cursor.lastrowid
                    cursor.execute("""
                        INSERT INTO dependencias_actos (dependencia_id, dependencia_nombre, codigo,
                        tipo_acto, numero_acto, fecha_acto, observaciones, fecha_registro)
                        VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
                    """, (nueva_dep_id, nombre, codigo, tipo_acto, numero_acto, str(fecha_acto) if fecha_acto else "", observaciones))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_dependencia"] = f"✅ Dependencia '{nombre}' creada con éxito (Código {codigo})."
                st.session_state.vista_dependencia = "lista"
                st.session_state["reset_dependencia_pendiente"] = True
                st.rerun()