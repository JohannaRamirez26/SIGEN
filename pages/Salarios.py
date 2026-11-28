import streamlit as st
import sqlite3
import pandas as pd
from datetime import date
from io import BytesIO

def conectar():
    return sqlite3.connect("sigen.db")

def texto_seguro(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    return str(valor) if valor is not None else ""

def formatear_valor(v):
    try:
        return f"{v:,.0f}".replace(",", ".")
    except Exception:
        return str(v)

def campo_valor_miles(label, key):
    crudo = st.session_state.get(key, "")
    if isinstance(crudo, str) and crudo.strip():
        try:
            numero = float(crudo.replace("$", "").replace(".", "").strip())
        except ValueError:
            numero = 0.0
    elif isinstance(crudo, (int, float)):
        numero = float(crudo)
    else:
        numero = 0.0
    formateado = f"$ {formatear_valor(numero)}" if numero else ""
    if st.session_state.get(key) != formateado:
        st.session_state[key] = formateado
    entrada = st.text_input(label, key=key)
    try:
        return float(entrada.replace("$", "").replace(".", "").strip()) if entrada else 0.0
    except ValueError:
        return 0.0

def descargar_excel(df, nombre):
    buffer = BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    st.download_button("📥 Exportar", data=buffer, file_name=f"{nombre}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

tipos_acto = ["Resolución", "Decreto", "Oficio", "Acta", "Acuerdo", "Otro"]

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:26px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
</style>
""", unsafe_allow_html=True)

st.title("💰 Salarios")
st.caption("Administra la asignación salarial de cada cargo.")

conexion = conectar()
todos_df = pd.read_sql_query("SELECT * FROM salarios", conexion)
cargos_df_raw = pd.read_sql_query("SELECT cargo, codigo, grado FROM planta_personal", conexion)
conexion.close()
cargos_df = cargos_df_raw.drop_duplicates(subset=["cargo", "codigo", "grado"]).reset_index(drop=True)

if cargos_df.empty:
    st.warning("⚠️ No hay cargos registrados en Planta de Personal. Ve primero a esa pantalla.")
    st.stop()

cargos_df["etiqueta"] = cargos_df["cargo"] + " - " + cargos_df["codigo"] + " - Grado " + cargos_df["grado"]

total = len(todos_df)
promedio = todos_df["salario"].mean() if not todos_df.empty else 0
total_masa_salarial = todos_df["salario"].sum() if not todos_df.empty else 0
cargos_sin_salario = len(cargos_df) - total if len(cargos_df) >= total else 0

cols_resumen = st.columns(4)
for c, (titulo, valor, sub) in zip(cols_resumen, [
    ("Cargos con Salario", total, "Registros de salario"),
    ("Salario Promedio", f"COP {promedio:,.0f}", "Promedio general"),
    ("Masa Salarial Total", f"COP {total_masa_salarial:,.0f}", "Suma de todos los salarios"),
    ("Cargos sin Salario", cargos_sin_salario, "Pendientes por asignar"),
]):
    with c:
        st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)

st.markdown("---")

if "vista_salario" not in st.session_state:
    st.session_state.vista_salario = "lista"
if "s_id_actual" not in st.session_state:
    st.session_state.s_id_actual = None

def limpiar_campos_salario():
    for clave in ["s_cargo_sel", "s_codigo_sel", "s_grado_sel", "s_salario", "s_porcentaje", "s_tipo_acto", "s_numero_acto", "s_fecha_acto", "s_observaciones"]:  
        if clave in st.session_state:
            del st.session_state[clave]

if st.session_state.get("reset_salario_pendiente"):
    limpiar_campos_salario()
    del st.session_state["reset_salario_pendiente"]

if st.session_state.get("mensaje_exito_salario"):
    st.success(st.session_state.pop("mensaje_exito_salario"))

if st.session_state.vista_salario == "lista":

    with st.expander("📈 Aplicar Incremento General a Todos los Salarios"):
        col_inc1, col_inc2 = st.columns([1, 1])
        with col_inc1:
            porcentaje_general = st.number_input("Porcentaje de incremento a aplicar (%)", min_value=0.0, step=0.1, key="incremento_general")
        with col_inc2:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("Aplicar a todos los registros", use_container_width=True):
                if porcentaje_general > 0 and not todos_df.empty:
                    conexion = conectar()
                    cursor = conexion.cursor()
                    for _, fila_s in todos_df.iterrows():
                        nuevo_salario = round(fila_s["salario"] * (1 + porcentaje_general / 100))
                        cursor.execute("UPDATE salarios SET salario=?, porcentaje_incremento=? WHERE id=?",
                                       (nuevo_salario, porcentaje_general, fila_s["id"]))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_salario"] = f"✅ Incremento del {porcentaje_general}% aplicado a {len(todos_df)} registros."
                    st.rerun()
                else:
                    st.warning("⚠️ Ingresa un porcentaje mayor a 0.")

    st.markdown("#### 🔍 Filtros de Búsqueda")
    fcol1, fcol2, fcol3, fcol4 = st.columns([2, 1.3, 1, 1])
    with fcol1:
        opciones_cargo_b = [""] + sorted(todos_df["cargo"].dropna().unique().tolist())
        cargo_buscar = st.selectbox("Cargo", opciones_cargo_b, key="buscar_s_cargo")
    with fcol2:
        opciones_codigo_b = [""] + sorted(todos_df[todos_df["cargo"] == cargo_buscar]["codigo"].dropna().unique().tolist()) if cargo_buscar else [""]
        codigo_buscar = st.selectbox("Código", opciones_codigo_b, key="buscar_s_codigo")
    with fcol3:
        opciones_grado_b = [""] + sorted(todos_df[(todos_df["cargo"] == cargo_buscar) & (todos_df["codigo"] == codigo_buscar)]["grado"].dropna().unique().tolist()) if (cargo_buscar and codigo_buscar) else [""]
        grado_buscar = st.selectbox("Grado", opciones_grado_b, key="buscar_s_grado")
    with fcol4:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        if st.button("➕ Nuevo Salario", use_container_width=True):
            st.session_state.s_id_actual = None
            st.session_state["reset_salario_pendiente"] = True
            st.session_state.vista_salario = "form"
            st.rerun()

    df = todos_df.copy()
    if cargo_buscar:
        df = df[df["cargo"] == cargo_buscar]
    if codigo_buscar:
        df = df[df["codigo"] == codigo_buscar]
    if grado_buscar:
        df = df[df["grado"] == grado_buscar]

    st.markdown(f"#### 📋 Salarios Registrados ({len(df)} encontrados)")
    if df.empty:
        st.info("No se encontraron salarios con esos criterios.")
    else:
        mostrar = df[["cargo", "codigo", "grado", "salario", "porcentaje_incremento"]].rename(columns={
            "cargo": "Cargo", "codigo": "Código", "grado": "Grado",
            "salario": "Salario", "porcentaje_incremento": "% Incremento"})
        descargar_excel(mostrar, "salarios")

        encabezado = st.columns([2, 1, 0.8, 1.5, 1.2, 1])
        for c, titulo_col in zip(encabezado, ["Cargo", "Código", "Grado", "Salario", "% Incremento", "Acciones"]):
            c.markdown(f"**{titulo_col}**")
        st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)

        for _, fila in df.iterrows():
            fc = st.columns([2, 1, 0.8, 1.5, 1.2, 1])
            fc[0].write(texto_seguro(fila["cargo"]))
            fc[1].write(texto_seguro(fila["codigo"]))
            fc[2].write(texto_seguro(fila["grado"]))
            fc[3].write(f"COP {fila['salario']:,.0f}")
            fc[4].write(f"{fila['porcentaje_incremento'] or 0}%")
            with fc[5]:
                ac1, ac2 = st.columns(2)
                with ac1:
                    if st.button("👁️", key=f"ver_salario_{fila['id']}", help="Ver / Editar"):
                        st.session_state.s_id_actual = int(fila["id"])
                        st.session_state["s_cargo_sel"] = texto_seguro(fila["cargo"])
                        st.session_state["s_codigo_sel"] = texto_seguro(fila["codigo"])
                        st.session_state["s_grado_sel"] = texto_seguro(fila["grado"])
                        st.session_state["s_salario"] = float(fila["salario"] or 0)
                        st.session_state["s_porcentaje"] = float(fila["porcentaje_incremento"] or 0)
                        st.session_state["s_tipo_acto"] = fila["tipo_acto_administrativo"] if fila["tipo_acto_administrativo"] in tipos_acto else tipos_acto[0]
                        st.session_state["s_numero_acto"] = texto_seguro(fila["numero_acto_administrativo"])
                        st.session_state["s_observaciones"] = texto_seguro(fila["observaciones"])
                        st.session_state.vista_salario = "form"
                        st.rerun()
                with ac2:
                    if st.button("🗑️", key=f"del_salario_{fila['id']}", help="Eliminar"):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM salarios WHERE id=?", (int(fila["id"]),))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_salario"] = f"🗑️ Salario de {texto_seguro(fila['cargo'])} eliminado."
                        st.rerun()

else:
    modo_edicion = st.session_state.s_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Salario' if modo_edicion else '➕ Nuevo Salario'}")

    if "pending_salario_recalculado" in st.session_state:
        st.session_state["s_salario"] = st.session_state.pop("pending_salario_recalculado")

    col_b1, col_b2, col_b3 = st.columns(3)
    with col_b1:
        opciones_cargo_form = [""] + sorted(cargos_df["cargo"].dropna().unique().tolist())
        if st.session_state.get("s_cargo_sel", "") not in opciones_cargo_form:
            st.session_state["s_cargo_sel"] = ""
        cargo_sel_form = st.selectbox("Cargo", opciones_cargo_form, key="s_cargo_sel")
    with col_b2:
        opciones_codigo_form = [""] + sorted(cargos_df[cargos_df["cargo"] == cargo_sel_form]["codigo"].dropna().unique().tolist()) if cargo_sel_form else [""]
        if st.session_state.get("s_codigo_sel", "") not in opciones_codigo_form:
            st.session_state["s_codigo_sel"] = ""
        codigo_sel_form = st.selectbox("Código", opciones_codigo_form, key="s_codigo_sel")
    with col_b3:
        opciones_grado_form = [""] + sorted(cargos_df[(cargos_df["cargo"] == cargo_sel_form) & (cargos_df["codigo"] == codigo_sel_form)]["grado"].dropna().unique().tolist()) if (cargo_sel_form and codigo_sel_form) else [""]
        if st.session_state.get("s_grado_sel", "") not in opciones_grado_form:
            st.session_state["s_grado_sel"] = ""
        grado_sel_form = st.selectbox("Grado", opciones_grado_form, key="s_grado_sel")

    if cargo_sel_form and codigo_sel_form and grado_sel_form:
        fila_cargo = cargos_df[
            (cargos_df["cargo"] == cargo_sel_form) & (cargos_df["codigo"] == codigo_sel_form) & (cargos_df["grado"] == grado_sel_form)
        ].iloc[0]
    else:
        fila_cargo = None

    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        salario = campo_valor_miles("Salario", "s_salario")
    with col2:
        porcentaje_incremento = st.number_input("Porcentaje de Incremento (%)", min_value=0.0, step=0.1, key="s_porcentaje")
    with col3:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        if st.button("📈 Aplicar % a este cargo", use_container_width=True):
            if porcentaje_incremento > 0:
                st.session_state["confirmar_incremento_individual"] = True
                st.rerun()
            else:
                st.warning("⚠️ Ingresa un porcentaje mayor a 0 antes de aplicar.")

    if st.session_state.get("confirmar_incremento_individual"):
        nuevo_valor_preview = round(salario * (1 + porcentaje_incremento / 100))
        st.warning(
            f"¿Confirmas aplicar un incremento del {porcentaje_incremento}%? "
            f"El salario pasará de COP {salario:,.0f} a COP {nuevo_valor_preview:,.0f}."
        )
        col_conf1, col_conf2 = st.columns(2)
        with col_conf1:
            if st.button("✅ Sí, aplicar y guardar", use_container_width=True):
                if modo_edicion:
                    conexion = conectar()
                    cursor = conexion.cursor()
                    cursor.execute("UPDATE salarios SET salario=?, porcentaje_incremento=? WHERE id=?",
                                   (nuevo_valor_preview, porcentaje_incremento, st.session_state.s_id_actual))
                    conexion.commit()
                    conexion.close()
                    st.success(f"✅ Salario actualizado a COP {nuevo_valor_preview:,.0f}.")
                st.session_state["pending_salario_recalculado"] = nuevo_valor_preview
                del st.session_state["confirmar_incremento_individual"]
                st.rerun()
        with col_conf2:
            if st.button("✖️ Cancelar", use_container_width=True):
                del st.session_state["confirmar_incremento_individual"]
                st.rerun()

    col4, col5, col6 = st.columns(3)
    with col4:
        tipo_acto = st.selectbox("Tipo de Acto Administrativo", tipos_acto, key="s_tipo_acto")
    with col5:
        numero_acto = st.text_input("Número del Acto Administrativo", key="s_numero_acto")
    with col6:
        fecha_acto = st.date_input("Fecha del Acto Administrativo", key="s_fecha_acto")

    observaciones = st.text_area("Información Adicional", key="s_observaciones")

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_salario = "lista"
            st.session_state["reset_salario_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM salarios WHERE id=?", (st.session_state.s_id_actual,))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_salario"] = "🗑️ Salario eliminado."
            st.session_state.vista_salario = "lista"
            st.session_state["reset_salario_pendiente"] = True
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Salario", type="primary", use_container_width=True):
            if fila_cargo is None:
                st.warning("⚠️ Debes seleccionar Cargo, Código y Grado.")
            else:
                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    cursor.execute("""
                        UPDATE salarios SET cargo=?, codigo=?, grado=?, salario=?, porcentaje_incremento=?,
                        tipo_acto_administrativo=?, numero_acto_administrativo=?, fecha_acto_administrativo=?, observaciones=?
                        WHERE id=?
                    """, (fila_cargo["cargo"], fila_cargo["codigo"], fila_cargo["grado"], salario, porcentaje_incremento,
                          tipo_acto, numero_acto, str(fecha_acto), observaciones, st.session_state.s_id_actual))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_salario"] = f"✅ Salario de '{fila_cargo['cargo']}' actualizado con éxito."
                else:
                    cursor.execute("""
                        INSERT INTO salarios (cargo, codigo, grado, salario, porcentaje_incremento,
                        tipo_acto_administrativo, numero_acto_administrativo, fecha_acto_administrativo, observaciones)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (fila_cargo["cargo"], fila_cargo["codigo"], fila_cargo["grado"], salario, porcentaje_incremento,
                          tipo_acto, numero_acto, str(fecha_acto), observaciones))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_salario"] = f"✅ Salario para '{fila_cargo['cargo']}' guardado con éxito."
                st.session_state.vista_salario = "lista"
                st.session_state["reset_salario_pendiente"] = True
                st.rerun()