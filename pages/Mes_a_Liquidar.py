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
lista_tipos_proceso = ["", "Nómina Global", "Nómina Adicional", "Nómina de Prestaciones Sociales",
    "Nómina de Retroactivo", "Nómina Prima de Navidad", "Nómina Prima de Servicios"]

def contar_movimientos_en_periodo(fecha_inicial, fecha_final):
    conexion = conectar()
    cursor = conexion.cursor()
    total = 0
    consultas = [
        ("SELECT COUNT(*) FROM ausencias_laborales WHERE fecha_inicial BETWEEN ? AND ?", (fecha_inicial, fecha_final)),
        ("SELECT COUNT(*) FROM vacaciones WHERE fecha_inicial BETWEEN ? AND ?", (fecha_inicial, fecha_final)),
        ("SELECT COUNT(*) FROM novedades_periodicas WHERE fecha_inicial BETWEEN ? AND ?", (fecha_inicial, fecha_final)),
        ("SELECT COUNT(*) FROM detalle_vinculacion WHERE fecha_inicio BETWEEN ? AND ?", (fecha_inicial, fecha_final)),
    ]
    for consulta, parametros in consultas:
        try:
            cursor.execute(consulta, parametros)
            total += cursor.fetchone()[0]
        except sqlite3.OperationalError:
            pass
    conexion.close()
    return total

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:26px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
</style>
""", unsafe_allow_html=True)

st.title("📅 Mes a Liquidar")
st.caption("Selecciona y configura los periodos de nómina que deseas liquidar.")

conexion = conectar()
todos_df = pd.read_sql_query("SELECT * FROM mes_liquidar ORDER BY id DESC", conexion)
conexion.close()

total = len(todos_df)
abiertos = len(todos_df[todos_df["estado"] == "Abierto"]) if not todos_df.empty else 0
cerrados = total - abiertos

cols_resumen = st.columns(3)
for c, (titulo, valor, sub) in zip(cols_resumen, [
    ("Total Procesos", total, "Periodos registrados"),
    ("Periodos Abiertos", abiertos, "Disponibles para liquidar"),
    ("Periodos Cerrados", cerrados, "Ya finalizados"),
]):
    with c:
        st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)

st.markdown("---")

if "vista_mes" not in st.session_state:
    st.session_state.vista_mes = "lista"
if "m_id_actual" not in st.session_state:
    st.session_state.m_id_actual = None

def limpiar_campos_mes():
    for clave in ["m_nombre_proceso", "m_fecha_inicial", "m_fecha_final", "m_fecha_liquidacion", "m_estado"]:
        if clave in st.session_state:
            del st.session_state[clave]

if st.session_state.get("reset_mes_pendiente"):
    limpiar_campos_mes()
    del st.session_state["reset_mes_pendiente"]

if st.session_state.get("mensaje_exito_mes"):
    st.success(st.session_state.pop("mensaje_exito_mes"))

if st.session_state.get("confirmar_eliminar_mes"):
    datos_conf = st.session_state["confirmar_eliminar_mes"]
    _con_tp = conectar()
    _tp = _con_tp.execute("SELECT tipo_proceso FROM mes_liquidar WHERE id=?", (datos_conf["id"],)).fetchone()
    _con_tp.close()
    if _tp and _tp[0] == "Nómina de Prestaciones Sociales":
        cantidad_mov = 0
    else:
        cantidad_mov = contar_movimientos_en_periodo(datos_conf["fecha_inicial"], datos_conf["fecha_final"])
    _con_lq = conectar()
    _n_lq = _con_lq.execute("SELECT COUNT(*) FROM nomina_liquidada WHERE periodo_id=?", (datos_conf["id"],)).fetchone()[0]
    _con_lq.close()
    if _n_lq > 0:
        st.error(f"⚠️ No es posible eliminar el proceso '{datos_conf['nombre']}': tiene una liquidación. Primero bórrela en Liquidación > Borrar Liquidación.")
        if st.button("Entendido", key="mes_entendido_liq"):
            del st.session_state["confirmar_eliminar_mes"]
            st.rerun()
    elif cantidad_mov > 0:
        st.error(f"⚠️ No es posible eliminar el proceso '{datos_conf['nombre']}': existen {cantidad_mov} movimiento(s) de novedades registrados dentro de ese periodo. Elimina o reubica esas novedades primero.")
        if st.button("Entendido"):
            del st.session_state["confirmar_eliminar_mes"]
            st.rerun()
    else:
        st.warning(f"¿Estás segura de eliminar el proceso '{datos_conf['nombre']}'? Esta acción no se puede deshacer.")
        cconf1, cconf2 = st.columns(2)
        with cconf1:
            if st.button("✅ Sí, eliminar", use_container_width=True):
                conexion = conectar()
                cursor = conexion.cursor()
                cursor.execute("DELETE FROM mes_liquidar WHERE id=?", (datos_conf["id"],))
                conexion.commit()
                conexion.close()
                st.session_state["mensaje_exito_mes"] = f"🗑️ Proceso '{datos_conf['nombre']}' eliminado."
                st.session_state.vista_mes = "lista"
                st.session_state["reset_mes_pendiente"] = True
                del st.session_state["confirmar_eliminar_mes"]
                st.rerun()
        with cconf2:
            if st.button("✖️ Cancelar", use_container_width=True):
                del st.session_state["confirmar_eliminar_mes"]
                st.rerun()

# ============================================================
# VISTA: LISTA
# ============================================================
if st.session_state.vista_mes == "lista":
    st.markdown("#### 🔍 Filtros de Búsqueda")
    fcol1, fcol2, fcol3 = st.columns([3, 1, 1])
    with fcol1:
        texto_buscar = st.text_input("Buscar", label_visibility="collapsed", placeholder="Buscar por nombre del proceso...")
    with fcol2:
        filtro_estado = st.selectbox("Estado", ["Todos", "Abierto", "Cerrado"], label_visibility="collapsed", key="mes_filtro_estado")
    with fcol3:
        if st.button("➕ Nuevo Proceso", use_container_width=True):
            st.session_state.m_id_actual = None
            st.session_state["reset_mes_pendiente"] = True
            st.session_state.vista_mes = "form"
            st.rerun()

    df = todos_df.copy()
    if texto_buscar:
        df = df[df["nombre_proceso"].fillna("").str.contains(texto_buscar, case=False)]
    if filtro_estado != "Todos":
        df = df[df["estado"] == filtro_estado]

    st.markdown(f"#### 📋 Procesos Registrados ({len(df)} encontrados)")
    if df.empty:
        st.info("No se encontraron procesos con esos criterios.")
    else:
        mostrar = df[["codigo_proceso", "nombre_proceso", "tipo_proceso", "fecha_inicial", "fecha_final", "fecha_liquidacion", "dias", "estado"]].rename(columns={
            "codigo_proceso": "Código", "nombre_proceso": "Nombre del Proceso", "tipo_proceso": "Tipo de Proceso", "fecha_inicial": "Fecha Inicial",
            "fecha_final": "Fecha Final", "fecha_liquidacion": "Fecha Liquidación", "dias": "Días", "estado": "Estado"})
        descargar_excel(mostrar, "mes_liquidar")

        encabezado = st.columns([0.9, 1.4, 1.2, 0.9, 0.9, 0.9, 0.5, 0.8, 1.4])
        for c, titulo_col in zip(encabezado, ["Código", "Nombre del Proceso", "Tipo de Proceso", "F. Inicial", "F. Final", "F. Liquidación", "Días", "Estado", "Acciones"]):
            c.markdown(f"**{titulo_col}**")
        st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)

        for _, fila in df.iterrows():
            fc = st.columns([0.9, 1.4, 1.2, 0.9, 0.9, 0.9, 0.5, 0.8, 1.4])
            fc[0].write(texto_seguro(fila["codigo_proceso"]))
            fc[1].write(texto_seguro(fila["nombre_proceso"]))
            fc[2].write(texto_seguro(fila.get("tipo_proceso")))
            fc[3].write(texto_seguro(fila["fecha_inicial"]))
            fc[4].write(texto_seguro(fila["fecha_final"]))
            fc[5].write(texto_seguro(fila["fecha_liquidacion"]))
            fc[6].write(texto_seguro(fila["dias"]))
            fc[7].write(texto_seguro(fila["estado"]))
            with fc[8]:
                ac1, ac2, ac3 = st.columns(3)
                with ac1:
                    if st.button("👁️", key=f"ver_mes_{fila['id']}", help="Ver", use_container_width=True):
                        st.session_state.m_id_ver = int(fila["id"])
                        st.session_state.vista_mes = "ver"
                        st.rerun()
                with ac2:
                    if st.button("✏️", key=f"edit_mes_{fila['id']}", help="Editar", use_container_width=True):
                        st.session_state.m_id_actual = int(fila["id"])
                        st.session_state["m_nombre_proceso"] = texto_seguro(fila["nombre_proceso"])
                        st.session_state["m_codigo_actual"] = texto_seguro(fila["codigo_proceso"])
                        st.session_state["m_tipo_proceso"] = fila.get("tipo_proceso") if fila.get("tipo_proceso") in lista_tipos_proceso else ""
                        st.session_state["m_fecha_inicial"] = pd.to_datetime(fila["fecha_inicial"]).date() if fila["fecha_inicial"] else None
                        st.session_state["m_fecha_final"] = pd.to_datetime(fila["fecha_final"]).date() if fila["fecha_final"] else None
                        st.session_state["m_fecha_liquidacion"] = pd.to_datetime(fila["fecha_liquidacion"]).date() if fila["fecha_liquidacion"] else None
                        st.session_state["m_estado"] = fila["estado"] if fila["estado"] in ["Abierto", "Cerrado"] else "Abierto"
                        st.session_state.vista_mes = "form"
                        st.rerun()
                with ac3:
                    if st.button("🗑️", key=f"del_mes_{fila['id']}", help="Eliminar", use_container_width=True):
                        st.session_state["confirmar_eliminar_mes"] = {
                            "id": int(fila["id"]),
                            "nombre": texto_seguro(fila["nombre_proceso"]),
                            "fecha_inicial": texto_seguro(fila["fecha_inicial"]),
                            "fecha_final": texto_seguro(fila["fecha_final"]),
                        }
                        st.rerun()
# ============================================================
# VISTA: VER (SOLO LECTURA)
# ============================================================
elif st.session_state.vista_mes == "ver":
    fila_ver = todos_df[todos_df["id"] == st.session_state.get("m_id_ver")]
    if fila_ver.empty:
        st.warning("⚠️ No se encontró el proceso.")
        st.session_state.vista_mes = "lista"
        st.rerun()
    else:
        fila_ver = fila_ver.iloc[0]
        st.markdown(f"#### 👁️ {texto_seguro(fila_ver['nombre_proceso'])}")

        col_v1, col_v2 = st.columns(2)
        with col_v1:
            if st.button("⬅️ Volver al Listado", use_container_width=True):
                st.session_state.vista_mes = "lista"
                st.rerun()
        with col_v2:
            if st.button("✏️ Editar este Proceso", type="primary", use_container_width=True):
                fila = fila_ver
                st.session_state.m_id_actual = int(fila["id"])
                st.session_state["m_nombre_proceso"] = texto_seguro(fila["nombre_proceso"])
                st.session_state["m_codigo_actual"] = texto_seguro(fila["codigo_proceso"])
                st.session_state["m_tipo_proceso"] = fila.get("tipo_proceso") if fila.get("tipo_proceso") in lista_tipos_proceso else ""
                st.session_state["m_fecha_inicial"] = pd.to_datetime(fila["fecha_inicial"]).date() if fila["fecha_inicial"] else None
                st.session_state["m_fecha_final"] = pd.to_datetime(fila["fecha_final"]).date() if fila["fecha_final"] else None
                st.session_state["m_fecha_liquidacion"] = pd.to_datetime(fila["fecha_liquidacion"]).date() if fila["fecha_liquidacion"] else None
                st.session_state["m_estado"] = fila["estado"] if fila["estado"] in ["Abierto", "Cerrado"] else "Abierto"
                st.session_state.vista_mes = "form"
                st.rerun()

        st.markdown("---")
        c1, c2 = st.columns(2)
        c1.markdown(f"**Código del Proceso**  \n{texto_seguro(fila_ver['codigo_proceso'])}")
        c2.markdown(f"**Tipo de Proceso**  \n{texto_seguro(fila_ver.get('tipo_proceso'))}")

        c3, c4, c5 = st.columns(3)
        c3.markdown(f"**Fecha Inicial**  \n{texto_seguro(fila_ver['fecha_inicial'])}")
        c4.markdown(f"**Fecha Final**  \n{texto_seguro(fila_ver['fecha_final'])}")
        c5.markdown(f"**Fecha de Liquidación**  \n{texto_seguro(fila_ver['fecha_liquidacion'])}")

        c6, c7 = st.columns(2)
        c6.markdown(f"**Días**  \n{texto_seguro(fila_ver['dias'])}")
        c7.markdown(f"**Estado**  \n{texto_seguro(fila_ver['estado'])}")

# ============================================================
# VISTA: FORMULARIO
# ============================================================

else:   
    modo_edicion = st.session_state.m_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Proceso' if modo_edicion else '➕ Nuevo Proceso'}")

    if modo_edicion:
        st.text_input("Código del Proceso", value=st.session_state.get("m_codigo_actual", ""), disabled=True)

    nombre_proceso = st.text_input("Nombre del Proceso", key="m_nombre_proceso")
    tipo_proceso = st.selectbox("Tipo de Proceso", lista_tipos_proceso, key="m_tipo_proceso")

    col1, col2, col3 = st.columns(3)
    with col1:
        fecha_inicial = st.date_input("Fecha Inicial", value=None, key="m_fecha_inicial")
    with col2:
        fecha_final = st.date_input("Fecha Final", value=None, key="m_fecha_final")
    with col3:
        fecha_liquidacion = st.date_input("Fecha de Liquidación", value=None, key="m_fecha_liquidacion")

    if modo_edicion:
        import core_liquidacion as _cl_mes
        _es_admin_mes = _cl_mes.es_administrador(st.session_state.get("session_token"))
        estado = st.radio("Estado", ["Abierto", "Cerrado"], key="m_estado", horizontal=True, disabled=not _es_admin_mes)
        if not _es_admin_mes:
            st.caption("Solo un usuario con rol Administrador puede cambiar el estado de un periodo.")
    else:
        estado = "Abierto"
        st.info("ℹ️ El proceso se creará en estado **Abierto**.")

    st.markdown("---")
    st.markdown("##### ✅ Lista de Verificación")
    campos_check_mes = [("Nombre del Proceso", nombre_proceso), ("Fecha Inicial", fecha_inicial),
                         ("Fecha Final", fecha_final), ("Fecha de Liquidación", fecha_liquidacion)]
    col_ch1, col_ch2, col_ch3, col_ch4 = st.columns(4)
    for c, (nombre_c, valor_c) in zip([col_ch1, col_ch2, col_ch3, col_ch4], campos_check_mes):
        c.markdown(f"{'✅' if valor_c else '◻️'} {nombre_c}")

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_mes = "lista"
            st.session_state["reset_mes_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            st.session_state["confirmar_eliminar_mes"] = {
                "id": st.session_state.m_id_actual,
                "nombre": nombre_proceso,
                "fecha_inicial": str(fecha_inicial) if fecha_inicial else "",
                "fecha_final": str(fecha_final) if fecha_final else "",
            }
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Proceso", type="primary", use_container_width=True):
            error_secuencia = None
            if not modo_edicion and nombre_proceso and tipo_proceso and fecha_inicial:
                conexion = conectar()
                if tipo_proceso in ("Nómina Global", "Nómina Adicional"):
                    pendientes_df = pd.read_sql_query("""
                        SELECT nombre_proceso, fecha_inicial FROM mes_liquidar
                        WHERE tipo_proceso='Nómina Global' AND fecha_inicial < ? AND estado != 'Cerrado'
                        ORDER BY fecha_inicial
                    """, conexion, params=(str(fecha_inicial),))
                    if not pendientes_df.empty:
                        nombres_pendientes = ", ".join(pendientes_df["nombre_proceso"].tolist())
                        error_secuencia = f"No puedes abrir este proceso: el/los siguiente(s) mes(es) de Nómina Global aún no están Cerrados: {nombres_pendientes}."
                elif tipo_proceso == "Nómina Prima de Servicios":
                    junio_df = pd.read_sql_query("""
                        SELECT estado FROM mes_liquidar
                        WHERE tipo_proceso='Nómina Global' AND strftime('%Y-%m', fecha_inicial) = ?
                    """, conexion, params=(f"{fecha_inicial.year}-06",))
                    if junio_df.empty:
                        error_secuencia = f"No puedes abrir la Prima de Servicios: no existe el proceso de Nómina Global de junio de {fecha_inicial.year}."
                    elif junio_df.iloc[0]["estado"] != "Cerrado":
                        error_secuencia = f"No puedes abrir la Prima de Servicios: el mes de junio de {fecha_inicial.year} (Nómina Global) aún no está Cerrado."
                elif tipo_proceso == "Nómina Prima de Navidad":
                    noviembre_df = pd.read_sql_query("""
                        SELECT estado FROM mes_liquidar
                        WHERE tipo_proceso='Nómina Global' AND strftime('%Y-%m', fecha_inicial) = ?
                    """, conexion, params=(f"{fecha_inicial.year}-11",))
                    if noviembre_df.empty:
                        error_secuencia = f"No puedes abrir la Prima de Navidad: no existe el proceso de Nómina Global de noviembre de {fecha_inicial.year}."
                    elif noviembre_df.iloc[0]["estado"] != "Cerrado":
                        error_secuencia = f"No puedes abrir la Prima de Navidad: el mes de noviembre de {fecha_inicial.year} (Nómina Global) aún no está Cerrado."
                conexion.close()

            if error_secuencia:
                st.error(f"⛔ {error_secuencia}")
            elif nombre_proceso and tipo_proceso and fecha_inicial and fecha_final and fecha_liquidacion:
                dias = (fecha_final - fecha_inicial).days + 1
                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    cursor.execute("""
                        UPDATE mes_liquidar SET nombre_proceso=?, tipo_proceso=?, fecha_inicial=?, fecha_final=?,
                        fecha_liquidacion=?, dias=?, estado=? WHERE id=?
                    """, (nombre_proceso, tipo_proceso, str(fecha_inicial), str(fecha_final), str(fecha_liquidacion),
                          dias, estado, st.session_state.m_id_actual))
                    conexion.commit()
                    conexion.close()
                    try:
                        from estado_servidores import sincronizar_estados
                        sincronizar_estados()
                    except Exception:
                        pass
                    st.session_state["mensaje_exito_mes"] = f"✅ Proceso '{nombre_proceso}' actualizado con éxito."
                else:
                    prefijo = fecha_inicial.strftime("%Y%m")
                    cursor.execute("SELECT COUNT(*) FROM mes_liquidar WHERE codigo_proceso LIKE ?", (f"{prefijo}-%",))
                    siguiente_numero = cursor.fetchone()[0] + 1
                    codigo_proceso = f"{prefijo}-{str(siguiente_numero).zfill(2)}"
                    cursor.execute("""
                        INSERT INTO mes_liquidar (codigo_proceso, nombre_proceso, tipo_proceso, fecha_inicial, fecha_final, fecha_liquidacion, dias, estado)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'Abierto')
                    """, (codigo_proceso, nombre_proceso, tipo_proceso, str(fecha_inicial), str(fecha_final), str(fecha_liquidacion), dias))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_mes"] = f"✅ Proceso '{nombre_proceso}' creado con éxito. Código: {codigo_proceso} ({dias} días, estado Abierto)."
                st.session_state.vista_mes = "lista"
                st.session_state["reset_mes_pendiente"] = True
                st.rerun()
            else:
                faltantes_mes = []
                if not nombre_proceso: faltantes_mes.append("Nombre del Proceso")
                if not tipo_proceso: faltantes_mes.append("Tipo de Proceso")
                if not fecha_inicial: faltantes_mes.append("Fecha Inicial")
                if not fecha_final: faltantes_mes.append("Fecha Final")
                if not fecha_liquidacion: faltantes_mes.append("Fecha de Liquidación")
                st.warning("⚠️ Faltan estos datos por diligenciar: " + ", ".join(faltantes_mes))