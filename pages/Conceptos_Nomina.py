import streamlit as st
import sqlite3
import pandas as pd

def conectar():
    return sqlite3.connect("sigen.db")

def texto_seguro(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    return str(valor)

st.title("🧮 Conceptos de Nómina")
st.caption("Catálogo editable de los conceptos que se calculan en la liquidación (devengos y deducciones), con sus fórmulas.")

moldes_formula = [
    "Días Trabajados (Asignación Básica)",
    "Porcentaje Escalonado por Tope SMMLV (ej: Bonificación por Servicios Prestados)",
    "Porcentaje sobre Base",
    "Valor Fijo",
    "Salario + Adicionales (Divisor y Días)",
    "Fórmula Especial (a definir en el motor de liquidación)",
]

if "vista_concepto" not in st.session_state:
    st.session_state.vista_concepto = "lista"
if "cn_id_actual" not in st.session_state:
    st.session_state.cn_id_actual = None

def limpiar_campos_concepto():
    for clave in ["cn_codigo", "cn_nombre", "cn_tipo", "cn_naturaleza", "cn_formula_tipo",
                  "cn_porcentaje", "cn_valor_fijo", "cn_base_calculo", "cn_tope_maximo",
                  "cn_porcentaje_alto", "cn_porcentaje_bajo", "cn_tope_smmlv", "cn_conceptos_base",
                  "cn_aplica_a", "cn_orden_calculo", "cn_estado", "cn_observaciones"]:
        if clave in st.session_state:
            del st.session_state[clave]

if st.session_state.get("reset_concepto_pendiente"):
    limpiar_campos_concepto()
    del st.session_state["reset_concepto_pendiente"]

if st.session_state.get("mensaje_exito_concepto"):
    st.success(st.session_state.pop("mensaje_exito_concepto"))

conexion = conectar()
conceptos_df = pd.read_sql_query("SELECT * FROM conceptos_nomina ORDER BY orden_calculo ASC, id ASC", conexion)
conexion.close()

if st.session_state.vista_concepto == "lista":
    if st.button("➕ Nuevo Concepto"):
        st.session_state.cn_id_actual = None
        st.session_state["reset_concepto_pendiente"] = True
        st.session_state.vista_concepto = "form"
        st.rerun()

    st.markdown(f"#### 📋 Conceptos Registrados ({len(conceptos_df)})")
    if conceptos_df.empty:
        st.info("Aún no hay conceptos registrados.")
    else:
        for _, fila in conceptos_df.iterrows():
            with st.container(border=True):
                col1, col2, col3, col4, col5 = st.columns([0.8, 2, 1.2, 1.2, 1])
                col1.markdown(f"**{texto_seguro(fila['codigo'])}**")
                col2.write(texto_seguro(fila["nombre"]))
                col3.write(texto_seguro(fila["tipo"]))
                col4.write(texto_seguro(fila["formula_tipo"]))
                with col5:
                    ac1, ac2 = st.columns(2)
                    with ac1:
                        if st.button("👁️", key=f"ver_cn_{fila['id']}", help="Ver / Editar"):
                            st.session_state.cn_id_actual = int(fila["id"])
                            for campo in ["codigo", "nombre", "tipo", "naturaleza", "formula_tipo", "base_calculo",
                                          "conceptos_base", "aplica_a", "estado", "observaciones"]:
                                st.session_state[f"cn_{campo}"] = texto_seguro(fila.get(campo))
                            for campo in ["porcentaje", "valor_fijo", "tope_maximo", "porcentaje_alto", "porcentaje_bajo", "tope_smmlv", "divisor_base", "dias_base", "dias_fijos"]:
                                valor_c = fila.get(campo)
                                st.session_state[f"cn_{campo}"] = float(valor_c) if pd.notna(valor_c) else 0.0
                            st.session_state["cn_orden_calculo"] = int(fila["orden_calculo"]) if pd.notna(fila.get("orden_calculo")) else 1
                            st.session_state.vista_concepto = "form"
                            st.rerun()
                    with ac2:
                        if st.button("🗑️", key=f"del_cn_{fila['id']}", help="Eliminar"):
                            conexion = conectar()
                            cursor = conexion.cursor()
                            cursor.execute("DELETE FROM conceptos_nomina WHERE id=?", (int(fila["id"]),))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_concepto"] = f"🗑️ Concepto '{fila['nombre']}' eliminado."
                            st.rerun()

else:
    modo_edicion = st.session_state.cn_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Concepto' if modo_edicion else '➕ Nuevo Concepto'}")

    col1, col2, col3 = st.columns(3)
    with col1:
        codigo = st.text_input("Código", key="cn_codigo")
    with col2:
        nombre = st.text_input("Nombre del Concepto", key="cn_nombre")
    with col3:
        orden_calculo = st.number_input("Orden de Cálculo", min_value=1, step=1, key="cn_orden_calculo")

    col4, col5 = st.columns(2)
    with col4:
        tipo = st.selectbox("Tipo", ["Devengo", "Deducción"], key="cn_tipo")
    with col5:
        naturaleza = st.selectbox("Naturaleza", ["Salarial", "No Salarial", "No Aplica"], key="cn_naturaleza")

    formula_tipo = st.selectbox("Tipo de Fórmula", moldes_formula, key="cn_formula_tipo")

    st.markdown("---")

    if formula_tipo == "Días Trabajados (Asignación Básica)":
        st.caption("Este molde calcula: (Salario ÷ 30) × Días Trabajados. No requiere más campos — los días trabajados los calcula el motor de liquidación según las novedades del periodo.")
        conceptos_base = ""

    elif formula_tipo == "Porcentaje Escalonado por Tope SMMLV (ej: Bonificación por Servicios Prestados)":
        col6, col7, col8 = st.columns(3)
        with col6:
            porcentaje_alto = st.number_input("% si NO supera el tope (ej: 53)", min_value=0.0, max_value=100.0, step=0.1, key="cn_porcentaje_alto")
        with col7:
            porcentaje_bajo = st.number_input("% si SÍ supera el tope (ej: 38)", min_value=0.0, max_value=100.0, step=0.1, key="cn_porcentaje_bajo")
        with col8:
            tope_smmlv = st.number_input("Tope en # de SMMLV (ej: 2)", min_value=0.0, step=0.5, key="cn_tope_smmlv")
        conceptos_base = st.text_input("Conceptos que suman la Base (códigos separados por coma, ej: AB,PTS)", key="cn_conceptos_base")

    elif formula_tipo == "Porcentaje sobre Base":
        col6, col7 = st.columns(2)
        with col6:
            porcentaje = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="cn_porcentaje")
        with col7:
            tope_maximo = st.number_input("Tope Máximo (opcional, $0 = sin tope)", min_value=0.0, step=1000.0, key="cn_tope_maximo")
        conceptos_base = st.text_input("Conceptos que suman la Base (códigos separados por coma, ej: AB,PTS)", key="cn_conceptos_base")

    elif formula_tipo == "Valor Fijo":
        valor_fijo = st.number_input("Valor Fijo ($)", min_value=0.0, step=1000.0, key="cn_valor_fijo")
        conceptos_base = ""

    elif formula_tipo == "Salario + Adicionales (Divisor y Días)":
        st.caption("Este molde calcula: (Salario + adicionales según el concepto) ÷ Divisor ÷ Días Base × Días Fijos (o días reales del periodo, si Días Fijos = 0). Qué adicionales exactos se suman (Prima Técnica, doceavas de BSP/PS) ya está definido en el motor de liquidación para este concepto específico — aquí solo ajustas los números.")
        col6, col7, col8 = st.columns(3)
        with col6:
            divisor_base = st.number_input("Divisor de la Base (ej: 2)", min_value=0.1, step=0.5, key="cn_divisor_base")
        with col7:
            dias_base = st.number_input("Días Base / Denominador (ej: 30 o 360)", min_value=1.0, step=1.0, key="cn_dias_base")
        with col8:
            dias_fijos = st.number_input("Días Fijos a Multiplicar (0 = usar días reales calculados, ej: 15)", min_value=0.0, step=1.0, key="cn_dias_fijos")
        conceptos_base = ""
    else:
        st.caption("Este concepto se calculará con lógica propia programada en el motor de liquidación (para casos que no encajan en un molde estándar, como Retención en la Fuente).")
        conceptos_base = ""

    st.markdown("---")
    col9, col10 = st.columns(2)
    with col9:
        aplica_a = st.text_input("Aplica a (dejar vacío = todos los empleados)", key="cn_aplica_a")
    with col10:
        estado = st.selectbox("Estado", ["Activo", "Inactivo"], key="cn_estado")
    if st.session_state.get("cn_formula_texto"):
        st.text_area("Fórmula (texto original, de referencia)", value=st.session_state.get("cn_formula_texto", ""), disabled=True, height=100)
    observaciones = st.text_area("Observaciones / Base Legal", key="cn_observaciones")

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_concepto = "lista"
            st.session_state["reset_concepto_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM conceptos_nomina WHERE id=?", (st.session_state.cn_id_actual,))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_concepto"] = "🗑️ Concepto eliminado."
            st.session_state.vista_concepto = "lista"
            st.session_state["reset_concepto_pendiente"] = True
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Concepto", type="primary", use_container_width=True):
            if not codigo or not nombre:
                st.warning("⚠️ Debes indicar Código y Nombre.")
            else:
                datos = {
                    "codigo": codigo, "nombre": nombre, "tipo": tipo, "naturaleza": naturaleza,
                    "formula_tipo": formula_tipo, "orden_calculo": orden_calculo,
                    "porcentaje": st.session_state.get("cn_porcentaje", 0.0),
                    "valor_fijo": st.session_state.get("cn_valor_fijo", 0.0),
                    "base_calculo": "", "tope_maximo": st.session_state.get("cn_tope_maximo", 0.0),
                    "porcentaje_alto": st.session_state.get("cn_porcentaje_alto", 0.0),
                    "porcentaje_bajo": st.session_state.get("cn_porcentaje_bajo", 0.0),
                    "tope_smmlv": st.session_state.get("cn_tope_smmlv", 0.0),
                    "divisor_base": st.session_state.get("cn_divisor_base", 1.0),
                    "dias_base": st.session_state.get("cn_dias_base", 30.0),
                    "dias_fijos": st.session_state.get("cn_dias_fijos", 0.0),
                    "conceptos_base": conceptos_base, "aplica_a": aplica_a, "estado": estado,
                    "observaciones": observaciones,
                }
                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    set_clause = ", ".join(f"{k}=?" for k in datos)
                    cursor.execute(f"UPDATE conceptos_nomina SET {set_clause} WHERE id=?", list(datos.values()) + [st.session_state.cn_id_actual])
                    st.session_state["mensaje_exito_concepto"] = f"✅ Concepto '{nombre}' actualizado con éxito."
                else:
                    datos["fecha_creacion"] = pd.Timestamp.now().isoformat()
                    columnas_ins = ", ".join(datos.keys())
                    placeholders = ", ".join(["?"] * len(datos))
                    cursor.execute(f"INSERT INTO conceptos_nomina ({columnas_ins}) VALUES ({placeholders})", list(datos.values()))
                    st.session_state["mensaje_exito_concepto"] = f"✅ Concepto '{nombre}' creado con éxito."
                conexion.commit()
                conexion.close()
                st.session_state.vista_concepto = "lista"
                st.session_state["reset_concepto_pendiente"] = True
                st.rerun()