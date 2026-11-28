import streamlit as st
import sqlite3
import pandas as pd
from datetime import date
from io import BytesIO

import seguridad as _seg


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

modulos_disponibles = ["Parametrización", "Datos Básicos", "Novedades", "Liquidación", "Reportes", "Integración", "Cierre"]
permisos_default_por_rol = {
    "Administrador": modulos_disponibles.copy(),
    "Digitador": ["Datos Básicos", "Novedades"],
    "Consulta": ["Datos Básicos", "Novedades", "Reportes"],
}
lista_genero = ["", "Femenino", "Masculino", "Otro", "Prefiero no reportar"]
lista_rol = ["Administrador", "Digitador", "Consulta"]
lista_tipo_doc = ["", "Cédula de Ciudadanía", "Cédula de Extranjería", "Pasaporte"]

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:26px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
</style>
""", unsafe_allow_html=True)

st.title("👥 Usuarios")
st.caption("Administra los usuarios que tienen acceso al sistema.")

conexion = conectar()
todos_df = pd.read_sql_query("SELECT * FROM usuarios", conexion)
cargos_df_full = pd.read_sql_query("SELECT cargo, codigo, grado FROM planta_personal", conexion)
deps_df = pd.read_sql_query("SELECT nombre FROM dependencias", conexion)
conexion.close()
opciones_dep = sorted(deps_df["nombre"].unique().tolist())

# ----------- TARJETAS DE RESUMEN -----------
total = len(todos_df)
activos = len(todos_df[todos_df["estado"] == "Activo"]) if not todos_df.empty else 0
inactivos = total - activos
mes_actual = date.today().strftime("%Y-%m")
nuevos_mes = len(todos_df[todos_df["fecha_creacion"].fillna("").str.startswith(mes_actual)]) if not todos_df.empty else 0

cols_resumen = st.columns(5)
for c, (titulo, valor, sub) in zip(cols_resumen, [
    ("Total Usuarios", total, "Usuarios registrados"),
    ("Usuarios Activos", activos, "Con acceso al sistema"),
    ("Nuevos este mes", nuevos_mes, "Usuarios creados"),
    ("Usuarios Inactivos", inactivos, "Sin acceso al sistema"),
    ("Roles definidos", len(lista_rol), "Perfiles de acceso"),
]):
    with c:
        st.markdown(f"<div class='tarjeta'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)

st.markdown("---")

if "vista_usuario" not in st.session_state:
    st.session_state.vista_usuario = "lista"
if "u_id_actual" not in st.session_state:
    st.session_state.u_id_actual = None

def limpiar_campos_usuario():
    for clave in ["u_tipo_doc", "u_cedula", "u_nombres", "u_apellidos", "u_correo", "u_telefono",
                  "u_dependencia", "u_cargo", "u_codigo", "u_grado", "u_clave", "u_estado", "u_rol",
                  "u_observaciones", "u_genero"]:
        if clave in st.session_state:
            del st.session_state[clave]
    for modulo in modulos_disponibles:
        if f"perm_{modulo}" in st.session_state:
            del st.session_state[f"perm_{modulo}"]

if st.session_state.get("reset_usuario_pendiente"):
    limpiar_campos_usuario()
    del st.session_state["reset_usuario_pendiente"]

if st.session_state.get("mensaje_exito_usuario"):
    st.success(st.session_state.pop("mensaje_exito_usuario"))

# ============================================================
# VISTA: LISTA
# ============================================================
if st.session_state.vista_usuario == "lista":
    st.markdown("#### 🔍 Filtros de Búsqueda")
    fcol1, fcol2, fcol3, fcol4 = st.columns([3, 1, 1, 1])
    with fcol1:
        texto_buscar = st.text_input("Nombre, documento o correo", label_visibility="collapsed",
            placeholder="Buscar por nombre, documento o correo...")
    with fcol2:
        filtro_rol = st.selectbox("Rol", ["Todos los roles"] + lista_rol, label_visibility="collapsed")
    with fcol3:
        filtro_estado = st.selectbox("Estado", ["Todos", "Activo", "Inactivo"], label_visibility="collapsed")
    with fcol4:
        if st.button("➕ Nuevo Usuario", use_container_width=True):
            st.session_state.u_id_actual = None
            st.session_state["reset_usuario_pendiente"] = True
            st.session_state.vista_usuario = "form"
            st.rerun()

    df = todos_df.copy()
    if texto_buscar:
        mask = (df["nombre"].fillna("").str.contains(texto_buscar, case=False) |
                df["cedula"].fillna("").str.contains(texto_buscar, case=False) |
                df["correo"].fillna("").str.contains(texto_buscar, case=False))
        df = df[mask]
    if filtro_rol != "Todos los roles":
        df = df[df["rol"] == filtro_rol]
    if filtro_estado != "Todos":
        df = df[df["estado"] == filtro_estado]

    st.markdown(f"#### 📋 Listado de Usuarios ({len(df)} encontrados)")

    if df.empty:
        st.info("No se encontraron usuarios con esos criterios.")
    else:
        mostrar = df[["cedula", "nombre", "correo", "rol", "estado", "dependencia"]].rename(columns={
            "cedula": "Documento", "nombre": "Nombre", "correo": "Correo", "rol": "Rol",
            "estado": "Estado", "dependencia": "Dependencia"})
        descargar_excel(mostrar, "usuarios")

        encabezado = st.columns([2.2, 1.3, 2.2, 1, 1, 1.2])
        for c, titulo_col in zip(encabezado, ["Usuario", "Documento", "Correo", "Rol", "Estado", "Acciones"]):
            c.markdown(f"**{titulo_col}**")
        st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)

        for _, fila in df.iterrows():
            fc = st.columns([2.2, 1.3, 2.2, 1, 1, 1.2])
            fc[0].write(texto_seguro(fila["nombre"]))
            fc[1].write(texto_seguro(fila["cedula"]))
            fc[2].write(texto_seguro(fila["correo"]))
            fc[3].write(texto_seguro(fila["rol"]))
            fc[4].write(texto_seguro(fila["estado"]))
            with fc[5]:
                ac1, ac2 = st.columns(2)
                with ac1:
                    if st.button("👁️", key=f"ver_usuario_{fila['id']}", help="Ver / Editar"):
                        st.session_state.u_id_actual = int(fila["id"])
                        st.session_state["u_tipo_doc"] = fila["tipo_documento"] if fila["tipo_documento"] in lista_tipo_doc else ""
                        st.session_state["u_cedula"] = texto_seguro(fila["cedula"])
                        st.session_state["u_nombres"] = texto_seguro(fila["nombres"]) or texto_seguro(fila["nombre"])
                        st.session_state["u_apellidos"] = texto_seguro(fila["apellidos"])
                        st.session_state["u_genero"] = fila["genero"] if fila["genero"] in lista_genero else ""
                        st.session_state["u_correo"] = texto_seguro(fila["correo"])
                        st.session_state["u_telefono"] = texto_seguro(fila["telefono"])
                        st.session_state["u_dependencia"] = fila["dependencia"] if fila["dependencia"] in opciones_dep else ""
                        st.session_state["u_cargo"] = texto_seguro(fila["cargo"])
                        st.session_state["u_codigo"] = texto_seguro(fila.get("codigo_cargo"))
                        st.session_state["u_grado"] = texto_seguro(fila.get("grado"))
                        st.session_state["u_clave"] = ""
                        st.session_state["u_estado"] = fila["estado"] if fila["estado"] in ["Activo", "Inactivo"] else "Activo"
                        st.session_state["u_rol"] = fila["rol"] if fila["rol"] in lista_rol else lista_rol[0]
                        st.session_state["u_observaciones"] = texto_seguro(fila["observaciones"])
                        permisos_actuales = [p.strip() for p in texto_seguro(fila["permisos"]).split(",") if p.strip()]
                        for modulo in modulos_disponibles:
                            st.session_state[f"perm_{modulo}"] = modulo in permisos_actuales
                        st.session_state.vista_usuario = "form"
                        st.rerun()
                with ac2:
                    if st.button("🗑️", key=f"del_usuario_{fila['id']}", help="Eliminar"):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM usuarios WHERE id=?", (int(fila["id"]),))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_usuario"] = f"🗑️ Usuario {texto_seguro(fila['nombre'])} eliminado."
                        st.rerun()

    st.markdown("---")
    st.markdown("#### 🛡️ Roles del Sistema")
    cols_roles = st.columns(len(lista_rol))
    for c, rol_item in zip(cols_roles, lista_rol):
        cantidad = len(todos_df[todos_df["rol"] == rol_item]) if not todos_df.empty else 0
        with c:
            st.markdown(f"<div class='tarjeta'><p>{rol_item}</p><h3>{cantidad}</h3><p>usuarios</p></div>", unsafe_allow_html=True)

# ============================================================
# VISTA: FORMULARIO (Nuevo / Editar)
# ============================================================
else:
    modo_edicion = st.session_state.u_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Usuario' if modo_edicion else '➕ Nuevo Usuario'}")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("##### 👤 Información Personal")
        if not modo_edicion:
            _ced_actual = str(st.session_state.get("u_cedula", "")).strip()
            if _ced_actual != st.session_state.get("u_ultima_ced_buscada", ""):
                st.session_state["u_ultima_ced_buscada"] = _ced_actual
                st.session_state.pop("u_msg_ced", None)
                if _ced_actual:
                    import core_liquidacion as _cl_u
                    _cx = _cl_u.conectar()
                    _f = _cx.execute(
                        "SELECT tipo_documento, nombres, apellidos, correo_institucional, telefono, dependencia, cargo, codigo_cargo, grado, genero FROM servidores WHERE CAST(cedula AS TEXT)=?",
                        (_ced_actual,)).fetchone()
                    _cx.close()
                    if _f:
                        if _f[0] in lista_tipo_doc:
                            st.session_state["u_tipo_doc"] = _f[0]
                        st.session_state["u_nombres"] = str(_f[1] or "")
                        st.session_state["u_apellidos"] = str(_f[2] or "")
                        st.session_state["u_correo"] = str(_f[3] or "")
                        st.session_state["u_telefono"] = str(_f[4] or "")
                        if _f[9] in lista_genero:
                            st.session_state["u_genero"] = _f[9]
                        if _f[5] in opciones_dep:
                            st.session_state["u_dependencia"] = _f[5]
                        _cargo_srv = str(_f[6] or "").strip()
                        if _cargo_srv in cargos_df_full["cargo"].unique().tolist():
                            st.session_state["u_cargo"] = _cargo_srv
                            _cods = cargos_df_full[cargos_df_full["cargo"] == _cargo_srv]["codigo"].unique().tolist()
                            _cod_ok = [c for c in _cods if str(c) == str(_f[7] or "").strip()]
                            if _cod_ok:
                                st.session_state["u_codigo"] = _cod_ok[0]
                                _grs = cargos_df_full[(cargos_df_full["cargo"] == _cargo_srv) & (cargos_df_full["codigo"] == _cod_ok[0])]["grado"].unique().tolist()
                                _gr_ok = [g for g in _grs if str(g) == str(_f[8] or "").strip()]
                                if _gr_ok:
                                    st.session_state["u_grado"] = _gr_ok[0]
                        st.session_state["u_msg_ced"] = ("success", "✅ Datos cargados desde Servidores. Revise y complete lo que falte.")
                    else:
                        st.session_state["u_msg_ced"] = ("info", "ℹ️ No existe un servidor con esa cédula. Digite los datos manualmente.")
            if st.session_state.get("u_msg_ced"):
                getattr(st, st.session_state["u_msg_ced"][0])(st.session_state["u_msg_ced"][1])

        tipo_doc = st.selectbox("Tipo de Documento", lista_tipo_doc, key="u_tipo_doc")
        cedula = st.text_input("Número de Documento", key="u_cedula")
        nombres = st.text_input("Nombres", key="u_nombres")
        apellidos = st.text_input("Apellidos", key="u_apellidos")
        correo = st.text_input("Correo Electrónico Institucional", key="u_correo")
        telefono = st.text_input("Teléfono de Contacto", key="u_telefono")

        st.markdown("##### 💼 Información Laboral")
        opciones_dep_form = [""] + opciones_dep
        dependencia = st.selectbox("Dependencia", opciones_dep_form, key="u_dependencia")

        opciones_cargo_u = [""] + sorted(cargos_df_full["cargo"].unique().tolist())
        cargo = st.selectbox("Cargo", opciones_cargo_u, key="u_cargo")

        codigos_disp_u = [""] + (sorted(cargos_df_full[cargos_df_full["cargo"] == cargo]["codigo"].unique().tolist()) if cargo else [])
        if st.session_state.get("u_codigo", "") not in codigos_disp_u:
            st.session_state["u_codigo"] = ""
        codigo_cargo = st.selectbox("Código", codigos_disp_u, key="u_codigo")

        grados_disp_u = [""] + (sorted(cargos_df_full[(cargos_df_full["cargo"] == cargo) & (cargos_df_full["codigo"] == codigo_cargo)]["grado"].unique().tolist()) if cargo and codigo_cargo else [])
        if st.session_state.get("u_grado", "") not in grados_disp_u:
            st.session_state["u_grado"] = ""
        grado = st.selectbox("Grado", grados_disp_u, key="u_grado")

    with col_b:
        st.markdown("##### 🔐 Información de Acceso")
        clave = st.text_input("Clave" + (" (vacío = no cambiar)" if modo_edicion else ""), type="password", key="u_clave")
        if modo_edicion and (st.session_state.get("usuario_autenticado") or {}).get("rol") == "Administrador":
            if st.button("🔐 Reiniciar verificación en dos pasos", key="u_reset_2fa", help="El usuario volverá a ver el código QR en su próximo ingreso."):
                _c2 = conectar()
                try:
                    _c2.execute("UPDATE usuarios SET totp_secret=NULL, totp_activo=0 WHERE id=?", (st.session_state.u_id_actual,))
                    _c2.commit()
                    st.success("Verificación reiniciada: en su próximo ingreso el usuario verá el código QR de nuevo.")
                except Exception:
                    st.info("Este usuario todavía no ha configurado la verificación en dos pasos.")
                _c2.close()
        estado = st.radio("Estado del Usuario", ["Activo", "Inactivo"], key="u_estado", horizontal=True)

        st.markdown("##### 🛡️ Rol y Permisos")
        rol = st.selectbox("Rol Principal", lista_rol, key="u_rol")
        genero = st.selectbox("Género", lista_genero, key="u_genero")
        with st.expander("Permisos por Módulo", expanded=False):
            permisos_seleccionados = []
            for modulo in modulos_disponibles:
                marcado = modulo in permisos_default_por_rol.get(rol, []) if not modo_edicion else st.session_state.get(f"perm_{modulo}", False)
                if st.checkbox(modulo, value=marcado, key=f"perm_{modulo}"):
                    permisos_seleccionados.append(modulo)

        observaciones = st.text_area("Observaciones (opcional)", key="u_observaciones", max_chars=250)

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns([1, 1, 1])
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_usuario = "lista"
            st.session_state["reset_usuario_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM usuarios WHERE id=?", (st.session_state.u_id_actual,))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_usuario"] = "🗑️ Usuario eliminado."
            st.session_state.vista_usuario = "lista"
            st.session_state["reset_usuario_pendiente"] = True
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Usuario", type="primary", use_container_width=True):
            if nombres and apellidos and correo:
                nombre_completo = f"{nombres} {apellidos}"
                permisos_texto = ", ".join(permisos_seleccionados)
                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    if clave:
                        cursor.execute("""
                            UPDATE usuarios SET tipo_documento=?, cedula=?, nombres=?, apellidos=?, nombre=?, genero=?,
                            correo=?, telefono=?, dependencia=?, cargo=?, codigo_cargo=?, grado=?, clave=?, estado=?,
                            rol=?, permisos=?, observaciones=? WHERE id=?
                        """, (tipo_doc, cedula, nombres, apellidos, nombre_completo, genero, correo, telefono,
                              dependencia, cargo, codigo_cargo, grado, _seg.hash_clave(clave), estado, rol, permisos_texto,
                              observaciones, st.session_state.u_id_actual))
                    else:
                        cursor.execute("""
                            UPDATE usuarios SET tipo_documento=?, cedula=?, nombres=?, apellidos=?, nombre=?, genero=?,
                            correo=?, telefono=?, dependencia=?, cargo=?, codigo_cargo=?, grado=?, estado=?,
                            rol=?, permisos=?, observaciones=? WHERE id=?
                        """, (tipo_doc, cedula, nombres, apellidos, nombre_completo, genero, correo, telefono,
                              dependencia, cargo, codigo_cargo, grado, estado, rol, permisos_texto,
                              observaciones, st.session_state.u_id_actual))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_usuario"] = f"✅ Usuario {nombre_completo} actualizado con éxito."
                    st.session_state.vista_usuario = "lista"
                    st.session_state["reset_usuario_pendiente"] = True
                    st.rerun()
                else:
                    try:
                        cursor.execute("""
                            INSERT INTO usuarios (tipo_documento, cedula, nombres, apellidos, nombre, genero,
                            correo, telefono, dependencia, cargo, codigo_cargo, grado, clave, rol, permisos,
                            estado, observaciones, fecha_creacion)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                        """, (tipo_doc, cedula, nombres, apellidos, nombre_completo, genero, correo, telefono,
                              dependencia, cargo, codigo_cargo, grado, _seg.hash_clave(clave), rol, permisos_texto, estado, observaciones))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_usuario"] = f"✅ Usuario {nombre_completo} creado con éxito."
                        st.session_state.vista_usuario = "lista"
                        st.session_state["reset_usuario_pendiente"] = True
                        st.rerun()
                    except sqlite3.IntegrityError:
                        conexion.close()
                        st.error("⚠️ Ya existe un usuario con ese correo.")
            else:
                faltantes_usr = []
                if not nombres: faltantes_usr.append("Nombres")
                if not apellidos: faltantes_usr.append("Apellidos")
                if not correo: faltantes_usr.append("Correo Electrónico")
                st.warning("⚠️ Faltan estos datos por diligenciar: " + ", ".join(faltantes_usr))