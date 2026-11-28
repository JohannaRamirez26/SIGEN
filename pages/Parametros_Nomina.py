import streamlit as st
import sqlite3
import pandas as pd
from datetime import date

def conectar():
    return sqlite3.connect("sigen.db")

def formatear_valor(v):
    try:
        return f"{v:,.0f}".replace(",", ".")
    except Exception:
        return str(v)

def campo_valor_miles(label, key, valor_inicial=0.0):
    if key not in st.session_state:
        st.session_state[key] = f"$ {formatear_valor(valor_inicial)}" if valor_inicial else ""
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

st.title("⚙️ Parámetros de Nómina")
st.caption("Valores generales que se usan en las fórmulas de liquidación.")

tabs = st.tabs(["💰 SMMLV", "📊 UVT", "🤝 Fondo de Solidaridad (FSP)", "🧾 Retención en la Fuente", "📋 Topes de Deducciones", "🧾 Rubros y CDP"])

# =========================================================
# PESTAÑA 1: SMMLV (formulario general)
# =========================================================
with tabs[0]:
    conexion = conectar()
    smmlv_df = pd.read_sql_query("SELECT * FROM parametros_nomina WHERE clave='SMMLV' ORDER BY vigencia_anio DESC", conexion)
    tope_df = pd.read_sql_query("SELECT * FROM parametros_nomina WHERE clave='TOPE_IBC_SS' ORDER BY vigencia_anio DESC", conexion)
    conexion.close()

    if "smmlv_version_form" not in st.session_state:
        st.session_state["smmlv_version_form"] = 0

    col_titulo, col_nuevo = st.columns([3, 1])
    with col_titulo:
        st.markdown("#### ➕ Registrar / Actualizar SMMLV")
    with col_nuevo:
        if st.button("➕ Nuevo", use_container_width=True, key="smmlv_btn_nuevo"):
            st.session_state["smmlv_version_form"] += 1
            st.rerun()

    anio_smmlv = st.number_input("Año de Vigencia", min_value=2020, max_value=2100, value=date.today().year, step=1, key=f"smmlv_anio_{st.session_state['smmlv_version_form']}")

    smmlv_actual = smmlv_df[smmlv_df["vigencia_anio"] == anio_smmlv]
    smmlv_previo = float(smmlv_actual["valor"].iloc[0]) if not smmlv_actual.empty else 0.0
    tope_actual = tope_df[tope_df["vigencia_anio"] == anio_smmlv]
    tope_previo = float(tope_actual["valor"].iloc[0]) if not tope_actual.empty else 0.0

    key_valor_smmlv = f"smmlv_valor_{st.session_state['smmlv_version_form']}_{anio_smmlv}"
    valor_smmlv_nuevo = campo_valor_miles(f"Valor del SMMLV para {anio_smmlv}", key_valor_smmlv, smmlv_previo)

    valor_tope_nuevo = st.number_input(f"Tope de Seguridad Social para {anio_smmlv} (en número de SMMLV)",
        min_value=0.0, step=1.0, value=tope_previo, key=f"smmlv_tope_{st.session_state['smmlv_version_form']}_{anio_smmlv}")

    if st.button("✖️ Cancelar", key="smmlv_cancelar"):
        st.session_state["smmlv_version_form"] += 1
        st.rerun()

    if st.button("💾 Guardar", type="primary", key="smmlv_guardar"):
        conexion = conectar()
        cursor = conexion.cursor()
        if not smmlv_actual.empty:
            cursor.execute("UPDATE parametros_nomina SET valor=?, fecha_registro=datetime('now') WHERE id=?",
                (valor_smmlv_nuevo, int(smmlv_actual["id"].iloc[0])))
        else:
            cursor.execute("""
                INSERT INTO parametros_nomina (clave, nombre, valor, vigencia_anio, fecha_registro)
                VALUES ('SMMLV', 'Salario Mínimo Legal Mensual Vigente', ?, ?, datetime('now'))
            """, (valor_smmlv_nuevo, anio_smmlv))

        if not tope_actual.empty:
            cursor.execute("UPDATE parametros_nomina SET valor=?, fecha_registro=datetime('now') WHERE id=?",
                (valor_tope_nuevo, int(tope_actual["id"].iloc[0])))
        else:
            cursor.execute("""
                INSERT INTO parametros_nomina (clave, nombre, valor, vigencia_anio, fecha_registro)
                VALUES ('TOPE_IBC_SS', 'Tope de IBC para Seguridad Social (en número de SMMLV)', ?, ?, datetime('now'))
            """, (valor_tope_nuevo, anio_smmlv))

        conexion.commit()
        conexion.close()
        st.success(f"✅ SMMLV y Tope de Seguridad Social de {anio_smmlv} guardados.")
        st.session_state["smmlv_version_form"] += 1
        st.rerun()

    st.markdown("---")
    st.markdown("#### 📋 Histórico de SMMLV")

    anios_combinados = sorted(set(smmlv_df["vigencia_anio"].tolist()) | set(tope_df["vigencia_anio"].tolist()), reverse=True)
    if not anios_combinados:
        st.info("Aún no hay valores registrados.")
    else:
        filas_historico = []
        for anio in anios_combinados:
            v_smmlv = smmlv_df[smmlv_df["vigencia_anio"] == anio]
            v_tope = tope_df[tope_df["vigencia_anio"] == anio]
            filas_historico.append({
                "Valor SMMLV": f"${formatear_valor(v_smmlv['valor'].iloc[0])}" if not v_smmlv.empty else "—",
                "Topes de Seguridad Social": v_tope["valor"].iloc[0] if not v_tope.empty else "—",
                "Vigencia": anio,
            })
        st.dataframe(pd.DataFrame(filas_historico), use_container_width=True, hide_index=True)
# =========================================================
# PESTAÑA 2: UVT
# =========================================================
with tabs[1]:
    st.markdown("#### 📊 Valor de la UVT (Unidad de Valor Tributario)")

    conexion = conectar()
    uvt_df = pd.read_sql_query("SELECT * FROM parametros_nomina WHERE clave='UVT' ORDER BY vigencia_anio DESC, id DESC", conexion)
    conexion.close()

    if "uvt_version_form" not in st.session_state:
        st.session_state["uvt_version_form"] = 0

    col_u1, col_u2 = st.columns(2)
    with col_u1:
        anio_uvt = st.number_input("Año de Vigencia", min_value=2020, max_value=2100, value=date.today().year, step=1, key=f"uvt_anio_{st.session_state['uvt_version_form']}")
    valor_uvt_actual = uvt_df[uvt_df["vigencia_anio"] == anio_uvt]
    valor_uvt_previo = float(valor_uvt_actual["valor"].iloc[0]) if not valor_uvt_actual.empty else 0.0

    with col_u2:
        key_valor_uvt = f"uvt_valor_{st.session_state['uvt_version_form']}_{anio_uvt}"
        valor_uvt_nuevo = campo_valor_miles(f"Valor de la UVT para {anio_uvt}", key_valor_uvt, valor_uvt_previo)

    if st.button("✖️ Cancelar", key="uvt_cancelar"):
        st.session_state["uvt_version_form"] += 1
        st.rerun()

    if st.button("💾 Guardar UVT", type="primary", key="uvt_guardar"):
        conexion = conectar()
        cursor = conexion.cursor()
        if not valor_uvt_actual.empty:
            cursor.execute("UPDATE parametros_nomina SET valor=?, fecha_registro=datetime('now') WHERE id=?",
                (valor_uvt_nuevo, int(valor_uvt_actual["id"].iloc[0])))
            st.success(f"✅ UVT de {anio_uvt} actualizada a ${formatear_valor(valor_uvt_nuevo)}.")
        else:
            cursor.execute("""
                INSERT INTO parametros_nomina (clave, nombre, valor, vigencia_anio, fecha_registro)
                VALUES ('UVT', 'Valor de la UVT (Unidad de Valor Tributario) anual', ?, ?, datetime('now'))
            """, (valor_uvt_nuevo, anio_uvt))
            st.success(f"✅ UVT de {anio_uvt} registrada como ${formatear_valor(valor_uvt_nuevo)}.")
        conexion.commit()
        conexion.close()
        st.session_state["uvt_version_form"] += 1
        st.rerun()

    st.markdown("---")
    st.markdown("#### 📋 Histórico de UVT")
    if uvt_df.empty:
        st.info("Aún no hay valores de UVT registrados.")
    else:
        mostrar_uvt = uvt_df[["valor", "vigencia_anio"]].copy()
        mostrar_uvt["valor"] = mostrar_uvt["valor"].apply(lambda v: f"${formatear_valor(v)}")
        mostrar_uvt = mostrar_uvt.rename(columns={"valor": "Valor UVT", "vigencia_anio": "Vigencia"})
        st.dataframe(mostrar_uvt, use_container_width=True, hide_index=True)


# =========================================================
# PESTAÑA 3: FONDO DE SOLIDARIDAD (FSP)
# =========================================================
with tabs[2]:
    st.markdown("#### 🤝 Tramos del Fondo de Solidaridad Pensional")
    st.caption("Editable: agrega, modifica o elimina filas directamente en la tabla, y da clic en Guardar.")

    conexion = conectar()
    anios_fsp_df = pd.read_sql_query("SELECT DISTINCT vigencia_anio FROM parametros_fsp ORDER BY vigencia_anio DESC", conexion)
    conexion.close()
    anios_fsp = anios_fsp_df["vigencia_anio"].tolist()

    col_a1, col_a2 = st.columns([2, 1])
    with col_a1:
        anio_fsp_sel = st.selectbox("Año de Vigencia", anios_fsp + ["➕ Nuevo Año"], key="fsp_anio_sel")
    if anio_fsp_sel == "➕ Nuevo Año":
        with col_a2:
            anio_fsp_nuevo = st.number_input("Escribe el año", min_value=2020, max_value=2100, value=date.today().year, step=1, key="fsp_anio_nuevo")
        anio_fsp_usar = int(anio_fsp_nuevo)
        tabla_fsp_editar = pd.DataFrame(columns=["tope_desde_smmlv", "tope_hasta_smmlv", "porcentaje_solidaridad", "porcentaje_subsistencia"])
    else:
        anio_fsp_usar = int(anio_fsp_sel)
        conexion = conectar()
        tabla_fsp_editar = pd.read_sql_query("""
            SELECT tope_desde_smmlv, tope_hasta_smmlv, porcentaje_solidaridad, porcentaje_subsistencia
            FROM parametros_fsp WHERE vigencia_anio=? ORDER BY tope_desde_smmlv
        """, conexion, params=(anio_fsp_usar,))
        conexion.close()

    tabla_fsp_editada = st.data_editor(
        tabla_fsp_editar, num_rows="dynamic", use_container_width=True, key="fsp_editor",
        column_config={
            "tope_desde_smmlv": st.column_config.NumberColumn("Desde (SMMLV)", required=True),
            "tope_hasta_smmlv": st.column_config.NumberColumn("Hasta (SMMLV) — vacío = sin límite"),
            "porcentaje_solidaridad": st.column_config.NumberColumn("% Solidaridad", required=True),
            "porcentaje_subsistencia": st.column_config.NumberColumn("% Subsistencia", required=True),
        }
    )

    if st.button("✖️ Cancelar", key="fsp_cancelar"):
        for _k in ("fsp_editor", "fsp_anio_sel", "fsp_anio_nuevo"):
            st.session_state.pop(_k, None)
        st.rerun()

    if st.button("💾 Guardar Tramos FSP", type="primary", key="fsp_guardar"):
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute("DELETE FROM parametros_fsp WHERE vigencia_anio=?", (anio_fsp_usar,))
        for _, fila in tabla_fsp_editada.iterrows():
            if pd.isna(fila["tope_desde_smmlv"]):
                continue
            cursor.execute("""
                INSERT INTO parametros_fsp (tope_desde_smmlv, tope_hasta_smmlv, porcentaje_solidaridad, porcentaje_subsistencia, vigencia_anio)
                VALUES (?, ?, ?, ?, ?)
            """, (fila["tope_desde_smmlv"],
                  None if pd.isna(fila["tope_hasta_smmlv"]) else fila["tope_hasta_smmlv"],
                  fila["porcentaje_solidaridad"], fila["porcentaje_subsistencia"], anio_fsp_usar))
        conexion.commit()
        conexion.close()
        st.success(f"✅ Tramos FSP de {anio_fsp_usar} guardados.")
        st.rerun()

# =========================================================
# PESTAÑA 4: RETENCIÓN EN LA FUENTE (ART. 383)
# =========================================================
with tabs[3]:
    st.markdown("#### 🧾 Tramos de Retención en la Fuente (Artículo 383 E.T.)")
    st.caption("Editable: agrega, modifica o elimina filas directamente en la tabla, y da clic en Guardar.")

    conexion = conectar()
    anios_ret_df = pd.read_sql_query("SELECT DISTINCT vigencia_anio FROM parametros_retencion ORDER BY vigencia_anio DESC", conexion)
    conexion.close()
    anios_ret = anios_ret_df["vigencia_anio"].tolist()

    col_r1, col_r2 = st.columns([2, 1])
    with col_r1:
        anio_ret_sel = st.selectbox("Año de Vigencia", anios_ret + ["➕ Nuevo Año"], key="ret_anio_sel")
    if anio_ret_sel == "➕ Nuevo Año":
        with col_r2:
            anio_ret_nuevo = st.number_input("Escribe el año", min_value=2020, max_value=2100, value=date.today().year, step=1, key="ret_anio_nuevo")
        anio_ret_usar = int(anio_ret_nuevo)
        tabla_ret_editar = pd.DataFrame(columns=["tope_desde_uvt", "tope_hasta_uvt", "tarifa_marginal", "uvt_a_restar", "uvt_base_adicional"])
    else:
        anio_ret_usar = int(anio_ret_sel)
        conexion = conectar()
        tabla_ret_editar = pd.read_sql_query("""
            SELECT tope_desde_uvt, tope_hasta_uvt, tarifa_marginal, uvt_a_restar, uvt_base_adicional
            FROM parametros_retencion WHERE vigencia_anio=? ORDER BY tope_desde_uvt
        """, conexion, params=(anio_ret_usar,))
        conexion.close()

    tabla_ret_editada = st.data_editor(
        tabla_ret_editar, num_rows="dynamic", use_container_width=True, key="ret_editor",
        column_config={
            "tope_desde_uvt": st.column_config.NumberColumn("Desde (UVT)", required=True),
            "tope_hasta_uvt": st.column_config.NumberColumn("Hasta (UVT) — vacío = sin límite"),
            "tarifa_marginal": st.column_config.NumberColumn("Tarifa Marginal (%)", required=True),
            "uvt_a_restar": st.column_config.NumberColumn("UVT a Restar (Impuesto)", required=True),
            "uvt_base_adicional": st.column_config.NumberColumn("UVT Base Adicional", required=True),
        }
    )

    if st.button("✖️ Cancelar", key="ret_cancelar"):
        for _k in ("ret_editor", "ret_anio_sel", "ret_anio_nuevo"):
            st.session_state.pop(_k, None)
        st.rerun()

    if st.button("💾 Guardar Tramos de Retención", type="primary", key="ret_guardar"):
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute("DELETE FROM parametros_retencion WHERE vigencia_anio=?", (anio_ret_usar,))
        for _, fila in tabla_ret_editada.iterrows():
            if pd.isna(fila["tope_desde_uvt"]):
                continue
            cursor.execute("""
                INSERT INTO parametros_retencion (tope_desde_uvt, tope_hasta_uvt, tarifa_marginal, uvt_a_restar, uvt_base_adicional, vigencia_anio)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (fila["tope_desde_uvt"],
                  None if pd.isna(fila["tope_hasta_uvt"]) else fila["tope_hasta_uvt"],
                  fila["tarifa_marginal"], fila["uvt_a_restar"], fila["uvt_base_adicional"], anio_ret_usar))
        conexion.commit()
        conexion.close()
        st.success(f"✅ Tramos de Retención de {anio_ret_usar} guardados.")
        st.rerun()

# =========================================================
# PESTAÑA 5: TOPES DE DEDUCCIONES (RETENCIÓN)
# =========================================================
with tabs[4]:
    st.markdown("#### 📋 Topes de Deducciones para Retención en la Fuente")
    st.caption("Intereses de Vivienda, Dependientes, Medicina Prepagada, y los topes del 25%/40% de Renta Exenta.")

    conexion = conectar()
    anios_topes_df = pd.read_sql_query("SELECT DISTINCT vigencia_anio FROM topes_deducciones_retencion ORDER BY vigencia_anio DESC", conexion)
    conexion.close()
    anios_topes = anios_topes_df["vigencia_anio"].tolist()

    col_t1, col_t2 = st.columns([2, 1])
    with col_t1:
        anio_topes_sel = st.selectbox("Año de Vigencia", anios_topes + ["➕ Nuevo Año"], key="topes_anio_sel")
    if anio_topes_sel == "➕ Nuevo Año":
        with col_t2:
            anio_topes_nuevo = st.number_input("Escribe el año", min_value=2020, max_value=2100, value=date.today().year, step=1, key="topes_anio_nuevo")
        anio_topes_usar = int(anio_topes_nuevo)
        tabla_topes_editar = pd.DataFrame({
            "concepto": ["Intereses de Vivienda", "Dependientes", "Medicina Prepagada",
                         "Renta Exenta 25% (tope anual en UVT)", "Renta Exenta y Deducciones 40% (tope anual en UVT)"],
            "tope_uvt_mensual": [100, 32, 16, 790, 1340],
        })
    else:
        anio_topes_usar = int(anio_topes_sel)
        conexion = conectar()
        tabla_topes_editar = pd.read_sql_query("""
            SELECT concepto, tope_uvt_mensual FROM topes_deducciones_retencion WHERE vigencia_anio=? ORDER BY id
        """, conexion, params=(anio_topes_usar,))
        conexion.close()

    tabla_topes_editada = st.data_editor(
        tabla_topes_editar, num_rows="dynamic", use_container_width=True, key="topes_editor",
        column_config={
            "concepto": st.column_config.TextColumn("Concepto", required=True),
            "tope_uvt_mensual": st.column_config.NumberColumn("Tope (en UVT)", required=True),
        }
    )

    if st.button("✖️ Cancelar", key="topes_cancelar"):
        for _k in ("topes_editor", "topes_anio_sel", "topes_anio_nuevo"):
            st.session_state.pop(_k, None)
        st.rerun()

    if st.button("💾 Guardar Topes", type="primary", key="topes_guardar"):
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute("DELETE FROM topes_deducciones_retencion WHERE vigencia_anio=?", (anio_topes_usar,))
        for _, fila in tabla_topes_editada.iterrows():
            if not fila["concepto"]:
                continue
            cursor.execute("""
                INSERT INTO topes_deducciones_retencion (concepto, tope_uvt_mensual, vigencia_anio)
                VALUES (?, ?, ?)
            """, (fila["concepto"], fila["tope_uvt_mensual"], anio_topes_usar))
        conexion.commit()
        conexion.close()
        st.success(f"✅ Topes de {anio_topes_usar} guardados.")
        st.rerun()

# =========================================================
# PESTAÑA 6: RUBROS Y CDP (antes estaba en Parámetros Integración ERP)
# =========================================================
with tabs[5]:
    import cdp_control
    cdp_control.editor_rubros()
