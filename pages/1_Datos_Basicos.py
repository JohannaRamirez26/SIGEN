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
    return str(valor)

def _limpiar_direccion(valor):
    """Dirección sin caracteres especiales: solo letras (sin tildes), números y espacios, en mayúsculas."""
    import re as _re
    import unicodedata as _ud
    s = "".join(c for c in _ud.normalize("NFD", str(valor or "")) if _ud.category(c) != "Mn").upper()
    return " ".join(_re.sub(r"[^A-Z0-9 ]", " ", s).split())

def descargar_excel(df, nombre):
    buffer = BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    st.download_button("📥 Exportar", data=buffer, file_name=f"{nombre}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

lista_tipo_doc = ["", "RC - Registro Civil", "TI - Tarjeta de Identidad", "CC - Cédula de Ciudadanía",
                   "CE - Cédula de Extranjería", "TE - Tarjeta de Extranjería", "PA - Pasaporte",
                   "DE - Documento de Identificación Extranjero", "NIT - Número de Identificación Tributaria",
                   "PPT - Permiso por Protección Temporal", "PEP - Permiso Especial de Permanencia (histórico)",
                   "CD - Carné Diplomático", "SC - Salvoconducto"]
lista_genero = ["", "Femenino", "Masculino"]
lista_estado_civil = ["", "Soltero(a)", "Casado(a)", "Unión Libre", "Divorciado(a)", "Viudo(a)"]
lista_nivel_educativo = ["", "Bachiller", "Técnico", "Tecnólogo", "Profesional", "Especialización", "Maestría", "Doctorado"]
lista_tipo_cuenta = ["", "Ahorros", "Corriente"]
lista_bancos = ["", "Bancolombia", "Banco de Bogotá", "Davivienda", "BBVA Colombia", "Banco de Occidente",
                "Banco Popular", "Banco AV Villas", "Banco Caja Social", "Banco Agrario de Colombia",
                "Scotiabank Colpatria", "Itaú Colombia", "Banco GNB Sudameris", "Banco Falabella",
                "Banco Pichincha", "Nequi", "Daviplata", "Bancoomeva", "Banco W", "Banco Serfinanza", "Banco Citibank Colombia", "Banco Credifinanciera", "Bancamía", "Banco Finandina",
                "Banco Santander de Negocios", "Banco Cooperativo Coopcentral", "Mibanco", "Banco Unión", "Lulo Bank",
                "Nu Bank", "Davibank"]
lista_clase_libreta = ["", "Primera Clase", "Segunda Clase"]

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:26px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
.tarjeta-sel { border:2px solid #d32f2f; background:#fdecea; }
.tarjeta, .tarjeta h3, .tarjeta p { text-align:center !important; }
.tarjeta h3 { padding:0 !important; }
.tarjeta h3 a, .tarjeta [data-testid="stHeaderActionElements"] { display:none !important; }
div[data-baseweb="input"] input:disabled {
    color: #31333F !important;
    -webkit-text-fill-color: #31333F !important;
    opacity: 1 !important;
    background-color: #F0F2F6 !important;
}
</style>
""", unsafe_allow_html=True)

st.title("🧑‍💼 Empleados")
st.caption("Consulta y administra la información de los empleados de la entidad.")

try:
    from estado_servidores import sincronizar_estados
    sincronizar_estados()
except Exception as _error_estado:
    st.warning("No se pudo sincronizar el estado de los empleados con sus vinculaciones: " + str(_error_estado))

conexion = conectar()
todos_df = pd.read_sql_query("SELECT * FROM servidores", conexion)
deps_df = pd.read_sql_query("SELECT nombre FROM dependencias", conexion)
vinc_df = pd.read_sql_query("SELECT id, cedula, tipo_movimiento, fecha_posesion FROM vinculaciones", conexion)
conexion.close()

opciones_dep = sorted(deps_df["nombre"].unique().tolist())

total = len(todos_df)
# El estado de Servidores ya viene sincronizado con las vinculaciones (ver estado_servidores.py).
cedulas_activas = set(todos_df.loc[todos_df["estado"] == "Activo", "cedula"].tolist()) if not todos_df.empty else set()
activos = len(cedulas_activas)
inactivos = total - activos
mes_actual = date.today().strftime("%Y-%m")
nuevos_mes = 0
proximos_cumplir = 0
cedulas_cumple = set()
if not todos_df.empty:
    nuevos_mes = len(todos_df[todos_df.get("fecha_ingreso", pd.Series(dtype=str)).fillna("").str.startswith(mes_actual)])
    hoy = date.today()
    for _, _fila_c in todos_df.dropna(subset=["fecha_nacimiento"]).iterrows():
        try:
            fn = str(_fila_c["fecha_nacimiento"])
            mes_dia = fn[5:10]
            fecha_cumple = date(hoy.year, int(mes_dia[:2]), int(mes_dia[3:5]))
            diferencia = (fecha_cumple - hoy).days
            if 0 <= diferencia <= 30:
                proximos_cumplir += 1
                cedulas_cumple.add(_fila_c["cedula"])
        except Exception:
            pass

if "filtro_tarjeta" not in st.session_state:
    st.session_state["filtro_tarjeta"] = None
_filtro_actual = st.session_state["filtro_tarjeta"]

cols_resumen = st.columns(5)
for c, (clave, titulo, valor, sub) in zip(cols_resumen, [
    (None, "Total Empleados", total, "Empleados registrados"),
    ("activos", "Activos", activos, "En estado activo"),
    ("inactivos", "Inactivos", inactivos, "Sin vinculación activa"),
    ("nuevos", "Nuevos este mes", nuevos_mes, "Ingresos recientes"),
    ("cumple", "Próx. a cumplir años", proximos_cumplir, "En los próximos 30 días"),
]):
    with c:
        _clase = "tarjeta tarjeta-sel" if clave == _filtro_actual else "tarjeta"
        st.markdown(f"<div class='{_clase}'><p>{titulo}</p><h3>{valor}</h3><p>{sub}</p></div>", unsafe_allow_html=True)
        if st.button("Ver empleados" if clave else "Ver todos", key=f"tarjeta_{clave or 'todos'}", use_container_width=True):
            st.session_state["filtro_tarjeta"] = clave
            st.session_state.vista_empleado = "lista"
            st.rerun()

st.markdown("---")

if "vista_empleado" not in st.session_state:
    st.session_state.vista_empleado = "lista"
if "e_id_actual" not in st.session_state:
    st.session_state.e_id_actual = None

def limpiar_campos_empleado():
    claves_texto = ["e_cedula", "e_primer_nombre", "e_segundo_nombre", "e_primer_apellido", "e_segundo_apellido",
                     "e_correo_pers", "e_correo_inst", "e_telefono", "e_direccion",
                     "e_arl_display", "e_cesantias_display", "e_cuenta",
                     "e_numero_libreta", "e_distrito_militar"]
    for clave in claves_texto:
        st.session_state[clave] = ""

    claves_desplegables = ["e_tipo_doc", "e_genero", "e_estado_civil", "e_nivel_edu", "e_departamento",
                            "e_municipio", "e_tipo_cuenta", "e_clase_libreta", "e_categoria_prof", "e_profesion",
                            "e_eps", "e_pension", "e_caja", "e_banco"]
    for clave in claves_desplegables:
        st.session_state[clave] = ""

    st.session_state["e_estado"] = "Activo"

    for clave_extra in ["e_fecha_nac", "e_fecha_expedicion", "entidad_autocompletada"]:
        if clave_extra in st.session_state:
            del st.session_state[clave_extra]

if st.session_state.get("reset_empleado_pendiente"):
    limpiar_campos_empleado()
    del st.session_state["reset_empleado_pendiente"]

if st.session_state.get("mensaje_exito_empleado"):
    st.success(st.session_state.pop("mensaje_exito_empleado"))

# ----------- CONFIRMACIÓN DE ELIMINACIÓN -----------
if st.session_state.get("confirmar_eliminar_empleado"):
    datos_conf = st.session_state["confirmar_eliminar_empleado"]
    st.warning(f"¿Estás segura de eliminar al empleado '{datos_conf['nombre']}'? Esta acción no se puede deshacer.")
    cconf1, cconf2 = st.columns(2)
    with cconf1:
        if st.button("✅ Sí, eliminar", use_container_width=True):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM servidores WHERE cedula=?", (datos_conf["cedula"],))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_empleado"] = f"🗑️ Empleado {datos_conf['nombre']} eliminado."
            st.session_state.vista_empleado = "lista"
            st.session_state["reset_empleado_pendiente"] = True
            del st.session_state["confirmar_eliminar_empleado"]
            st.rerun()
    with cconf2:
        if st.button("✖️ Cancelar", use_container_width=True):
            del st.session_state["confirmar_eliminar_empleado"]
            st.rerun()
    st.stop()

# ============================================================
# VISTA: LISTA
# ============================================================
if st.session_state.vista_empleado == "lista":
    st.markdown("#### 🔍 Filtros de Búsqueda")
    fcol1, fcol2, fcol3 = st.columns([3, 1, 1])
    with fcol1:
        texto_buscar = st.text_input("Buscar", label_visibility="collapsed", placeholder="Escriba apellido, nombre o documento y presione Enter")
    with fcol2:
        filtro_estado = st.selectbox("Estado", ["Todos", "Activo", "Inactivo"], label_visibility="collapsed")
    with fcol3:
        if st.button("➕ Nuevo Empleado", use_container_width=True):
            st.session_state.e_id_actual = None
            st.session_state["reset_empleado_pendiente"] = True
            st.session_state.vista_empleado = "form"
            st.rerun()

    df = todos_df.copy()
    if texto_buscar and texto_buscar.strip():
        import unicodedata as _ud

        def _sin_tildes(_x):
            return "".join(_ch for _ch in _ud.normalize("NFD", str(_x)) if _ud.category(_ch) != "Mn").lower()

        _base = (df["nombres"].fillna("").astype(str) + " " + df["apellidos"].fillna("").astype(str) + " " +
                 df["cedula"].fillna("").astype(str)).map(_sin_tildes)
        mask = pd.Series(True, index=df.index)
        for _palabra in _sin_tildes(texto_buscar).split():
            mask &= _base.str.contains(_palabra, regex=False)
        df = df[mask]
    if filtro_estado != "Todos":
        df = df[df["estado"] == filtro_estado]
    _ft = st.session_state.get("filtro_tarjeta")
    if _ft == "activos":
        df = df[df["cedula"].isin(cedulas_activas)]
    elif _ft == "inactivos":
        df = df[~df["cedula"].isin(cedulas_activas)]
    elif _ft == "nuevos":
        df = df[df["fecha_ingreso"].fillna("").astype(str).str.startswith(mes_actual)]
    elif _ft == "cumple":
        df = df[df["cedula"].isin(cedulas_cumple)]

    st.markdown(f"#### 📋 Listado de Empleados ({len(df)} encontrados)")
    if _ft:
        _nombre_filtro = {"activos": "Activos", "inactivos": "Inactivos (sin vinculación activa)",
                          "nuevos": "Nuevos este mes", "cumple": "Próximos a cumplir años (30 días)"}.get(_ft, _ft)
        _cf1, _cf2 = st.columns([4, 1])
        _cf1.info("Filtro aplicado desde las tarjetas: " + _nombre_filtro)
        if _cf2.button("✖️ Quitar filtro", use_container_width=True):
            st.session_state["filtro_tarjeta"] = None
            st.rerun()
    if df.empty:
        st.info("No se encontraron empleados con esos criterios.")
    else:
        df["nombre_completo"] = df["nombres"].fillna("") + " " + df["apellidos"].fillna("")
        df["Vinculación actual"] = df["cedula"].map(lambda _c: "Activa" if _c in cedulas_activas else "Sin vinculación activa")
        mostrar = df[["nombre_completo", "cedula", "tipo_documento", "telefono", "estado"]].rename(columns={
            "nombre_completo": "Empleado", "cedula": "Documento", "tipo_documento": "Tipo Doc.",
            "telefono": "Teléfono", "estado": "Estado"})
        _completo = df.drop(columns=[c for c in ["documento_identidad_archivo", "libreta_militar_archivo"] if c in df.columns]).copy()
        _binarias = [c for c in _completo.columns if _completo[c].map(lambda x: isinstance(x, (bytes, bytearray, memoryview))).any()]
        _completo = _completo.drop(columns=_binarias)
        _orden_ini = ["nombre_completo", "cedula", "tipo_documento"]
        if st.session_state.get("filtro_tarjeta") == "cumple":
            _orden_ini = ["nombre_completo", "fecha_nacimiento", "cedula", "tipo_documento"]
        _primeras = [c for c in _orden_ini if c in _completo.columns]
        _completo = _completo[_primeras + [c for c in _completo.columns if c not in _primeras]]
        _nombres_col = {"nombre_completo": "Empleado", "cedula": "Documento", "tipo_documento": "Tipo de documento",
                        "telefono": "Teléfono", "genero": "Género", "eps": "EPS", "arl": "ARL", "direccion": "Dirección",
                        "fondo_pension": "Fondo de pensión", "caja_compensacion": "Caja de compensación",
                        "fondo_cesantias": "Fondo de cesantías", "tipo_vinculacion": "Tipo de vinculación",
                        "nivel_jerarquico": "Nivel jerárquico", "codigo_cargo": "Código del cargo",
                        "asignacion_basica": "Asignación básica", "gastos_representacion": "Gastos de representación",
                        "numero_cuenta": "Número de cuenta", "tipo_cuenta": "Tipo de cuenta",
                        "fecha_nacimiento": "Fecha de nacimiento", "fecha_ingreso": "Fecha de ingreso",
                        "fecha_expedicion_documento": "Fecha de expedición del documento",
                        "correo_personal": "Correo personal", "correo_institucional": "Correo institucional",
                        "nivel_educativo": "Nivel educativo", "profesion": "Profesión", "estado_civil": "Estado civil",
                        "categoria_profesional": "Categoría profesional", "codigo_departamento": "Código departamento",
                        "codigo_municipio": "Código municipio", "clase_libreta_militar": "Clase de libreta militar",
                        "numero_libreta_militar": "Número de libreta militar", "distrito_militar": "Distrito militar",
                        "grupo_trabajo": "Grupo de trabajo", "primer_nombre": "Primer nombre",
                        "segundo_nombre": "Segundo nombre", "primer_apellido": "Primer apellido",
                        "segundo_apellido": "Segundo apellido",
                        "documento_identidad_nombre_archivo": "Archivo del documento de identidad",
                        "libreta_militar_nombre_archivo": "Archivo de la libreta militar"}
        _completo.columns = [_nombres_col.get(c, c.replace("_", " ").capitalize()) for c in _completo.columns]
        _completo = _completo.fillna("")
        descargar_excel(_completo, "empleados")

        st.caption("Use la barra de desplazamiento para ver todas las columnas. "
                   "Seleccione un empleado (casilla de la izquierda) para ver, editar o eliminar.")
        _sel = st.dataframe(_completo, use_container_width=True, hide_index=True,
                            column_config={_col: st.column_config.Column(alignment="center") for _col in _completo.columns},
                            on_select="rerun", selection_mode="single-row", key="tabla_empleados_" + str(abs(hash((texto_buscar, filtro_estado, str(st.session_state.get("filtro_tarjeta")))))))
        _filas_sel = list(_sel.selection.rows) if (_sel is not None and _sel.selection is not None) else []

        for _, fila in df.iloc[_filas_sel[:1]].iterrows():
            st.markdown("**Empleado seleccionado:** " + texto_seguro(fila["nombre_completo"]) + " — " + texto_seguro(fila["cedula"]))
            with st.container():
                ac1, ac2, ac3, _relleno = st.columns([1, 1, 1, 7])
                with ac1:
                    if st.button("👁️", key=f"ver_emp_{fila['cedula']}", help="Ver"):
                        st.session_state.e_id_actual = fila["cedula"]
                        st.session_state.vista_empleado = "ver"
                        st.rerun()
                with ac2:
                    if st.button("✏️", key=f"edit_emp_{fila['cedula']}", help="Editar"):
                        st.session_state.e_id_actual = fila["cedula"]
                        st.session_state["e_tipo_doc"] = fila["tipo_documento"] if fila["tipo_documento"] in lista_tipo_doc else ""
                        st.session_state["e_cedula"] = texto_seguro(fila["cedula"])
                        st.session_state["e_primer_nombre"] = texto_seguro(fila.get("primer_nombre"))
                        st.session_state["e_segundo_nombre"] = texto_seguro(fila.get("segundo_nombre"))
                        st.session_state["e_primer_apellido"] = texto_seguro(fila.get("primer_apellido"))
                        st.session_state["e_segundo_apellido"] = texto_seguro(fila.get("segundo_apellido"))
                        st.session_state["e_genero"] = fila["genero"] if fila["genero"] in lista_genero else ""
                        st.session_state["e_estado_civil"] = fila["estado_civil"] if fila.get("estado_civil") in lista_estado_civil else ""
                        st.session_state["e_correo_pers"] = texto_seguro(fila["correo_personal"])
                        st.session_state["e_correo_inst"] = texto_seguro(fila["correo_institucional"])
                        st.session_state["e_telefono"] = texto_seguro(fila["telefono"])
                        st.session_state["e_direccion"] = texto_seguro(fila["direccion"])
                        st.session_state["e_municipio"] = texto_seguro(fila.get("municipio"))
                        st.session_state["e_departamento"] = texto_seguro(fila.get("departamento"))
                        st.session_state["e_categoria_prof"] = texto_seguro(fila.get("categoria_profesional"))
                        st.session_state["e_profesion"] = texto_seguro(fila.get("profesion"))
                        st.session_state["e_nivel_edu"] = fila["nivel_educativo"] if fila["nivel_educativo"] in lista_nivel_educativo else ""
                        st.session_state["e_eps"] = texto_seguro(fila["eps"])
                        st.session_state["e_pension"] = texto_seguro(fila["fondo_pension"])
                        st.session_state["e_caja"] = texto_seguro(fila["caja_compensacion"])
                        st.session_state["e_banco"] = fila["banco"] if fila["banco"] in lista_bancos else ""
                        st.session_state["e_cuenta"] = texto_seguro(fila["numero_cuenta"])
                        st.session_state["e_tipo_cuenta"] = fila["tipo_cuenta"] if fila.get("tipo_cuenta") in lista_tipo_cuenta else ""
                        st.session_state["e_estado"] = fila["estado"] if fila["estado"] in ["Activo", "Inactivo"] else "Activo"
                        st.session_state["e_clase_libreta"] = fila.get("clase_libreta_militar") if fila.get("clase_libreta_militar") in lista_clase_libreta else ""
                        st.session_state["e_numero_libreta"] = texto_seguro(fila.get("numero_libreta_militar"))
                        st.session_state["e_distrito_militar"] = texto_seguro(fila.get("distrito_militar"))
                        st.session_state["pending_fecha_nac"] = fila["fecha_nacimiento"]
                        st.session_state["pending_fecha_expedicion"] = fila.get("fecha_expedicion_documento")
                        st.session_state.vista_empleado = "form"
                        st.rerun()
                with ac3:
                    if st.button("🗑️", key=f"del_emp_{fila['cedula']}", help="Eliminar"):
                        st.session_state["confirmar_eliminar_empleado"] = {
                            "cedula": fila["cedula"], "nombre": texto_seguro(fila["nombre_completo"])
                        }
                        st.rerun()
# ============================================================
# VISTA: VER (SOLO LECTURA)
# ============================================================
elif st.session_state.vista_empleado == "ver":
    fila_ver = todos_df[todos_df["cedula"] == st.session_state.e_id_actual]
    if fila_ver.empty:
        st.warning("⚠️ No se encontró el empleado.")
        st.session_state.vista_empleado = "lista"
        st.rerun()
    else:
        fila_ver = fila_ver.iloc[0]
        st.markdown(f"#### 👁️ {texto_seguro(fila_ver['nombres'])} {texto_seguro(fila_ver['apellidos'])}")

        col_v1, col_v2 = st.columns(2)
        with col_v1:
            if st.button("⬅️ Volver al Listado", use_container_width=True):
                st.session_state.vista_empleado = "lista"
                st.rerun()
        with col_v2:
            if st.button("✏️ Editar este Empleado", type="primary", use_container_width=True):
                fila = fila_ver
                st.session_state["e_tipo_doc"] = fila["tipo_documento"] if fila["tipo_documento"] in lista_tipo_doc else ""
                st.session_state["e_cedula"] = texto_seguro(fila["cedula"])
                st.session_state["e_primer_nombre"] = texto_seguro(fila.get("primer_nombre"))
                st.session_state["e_segundo_nombre"] = texto_seguro(fila.get("segundo_nombre"))
                st.session_state["e_primer_apellido"] = texto_seguro(fila.get("primer_apellido"))
                st.session_state["e_segundo_apellido"] = texto_seguro(fila.get("segundo_apellido"))
                st.session_state["e_genero"] = fila["genero"] if fila["genero"] in lista_genero else ""
                st.session_state["e_estado_civil"] = fila["estado_civil"] if fila.get("estado_civil") in lista_estado_civil else ""
                st.session_state["e_correo_pers"] = texto_seguro(fila["correo_personal"])
                st.session_state["e_correo_inst"] = texto_seguro(fila["correo_institucional"])
                st.session_state["e_telefono"] = texto_seguro(fila["telefono"])
                st.session_state["e_direccion"] = texto_seguro(fila["direccion"])
                st.session_state["e_municipio"] = texto_seguro(fila.get("municipio"))
                st.session_state["e_departamento"] = texto_seguro(fila.get("departamento"))
                st.session_state["e_categoria_prof"] = texto_seguro(fila.get("categoria_profesional"))
                st.session_state["e_profesion"] = texto_seguro(fila.get("profesion"))
                st.session_state["e_nivel_edu"] = fila["nivel_educativo"] if fila["nivel_educativo"] in lista_nivel_educativo else ""
                st.session_state["e_eps"] = texto_seguro(fila["eps"])
                st.session_state["e_pension"] = texto_seguro(fila["fondo_pension"])
                st.session_state["e_caja"] = texto_seguro(fila["caja_compensacion"])
                st.session_state["e_banco"] = fila["banco"] if fila["banco"] in lista_bancos else ""
                st.session_state["e_cuenta"] = texto_seguro(fila["numero_cuenta"])
                st.session_state["e_tipo_cuenta"] = fila["tipo_cuenta"] if fila.get("tipo_cuenta") in lista_tipo_cuenta else ""
                st.session_state["e_estado"] = fila["estado"] if fila["estado"] in ["Activo", "Inactivo"] else "Activo"
                st.session_state["e_clase_libreta"] = fila.get("clase_libreta_militar") if fila.get("clase_libreta_militar") in lista_clase_libreta else ""
                st.session_state["e_numero_libreta"] = texto_seguro(fila.get("numero_libreta_militar"))
                st.session_state["e_distrito_militar"] = texto_seguro(fila.get("distrito_militar"))
                st.session_state["pending_fecha_nac"] = fila["fecha_nacimiento"]
                st.session_state["pending_fecha_expedicion"] = fila.get("fecha_expedicion_documento")
                st.session_state.vista_empleado = "form"
                st.rerun()

        st.markdown("---")
        st.markdown("##### 1️⃣ Información Personal")
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"**Tipo de Documento**  \n{texto_seguro(fila_ver['tipo_documento'])}")
        c2.markdown(f"**Número de Documento**  \n{texto_seguro(fila_ver['cedula'])}")
        c3.markdown(f"**Fecha de Expedición**  \n{texto_seguro(fila_ver.get('fecha_expedicion_documento'))}")

        c4, c5 = st.columns(2)
        c4.markdown(f"**Primer Nombre**  \n{texto_seguro(fila_ver.get('primer_nombre'))}")
        c5.markdown(f"**Segundo Nombre**  \n{texto_seguro(fila_ver.get('segundo_nombre'))}")

        c6, c7 = st.columns(2)
        c6.markdown(f"**Primer Apellido**  \n{texto_seguro(fila_ver.get('primer_apellido'))}")
        c7.markdown(f"**Segundo Apellido**  \n{texto_seguro(fila_ver.get('segundo_apellido'))}")

        c8, c9, c10, c11 = st.columns(4)
        c8.markdown(f"**Fecha de Nacimiento**  \n{texto_seguro(fila_ver.get('fecha_nacimiento'))}")
        c9.markdown(f"**Género**  \n{texto_seguro(fila_ver.get('genero'))}")
        c10.markdown(f"**Estado Civil**  \n{texto_seguro(fila_ver.get('estado_civil'))}")
        c11.markdown(f"**Nivel Educativo**  \n{texto_seguro(fila_ver.get('nivel_educativo'))}")

        c12, c13, c14 = st.columns(3)
        c12.markdown(f"**Correo Personal**  \n{texto_seguro(fila_ver.get('correo_personal'))}")
        c13.markdown(f"**Correo Institucional**  \n{texto_seguro(fila_ver.get('correo_institucional'))}")
        c14.markdown(f"**Teléfono**  \n{texto_seguro(fila_ver.get('telefono'))}")

        c15, c16 = st.columns(2)
        c15.markdown(f"**Categoría Profesional**  \n{texto_seguro(fila_ver.get('categoria_profesional'))}")
        c16.markdown(f"**Profesión**  \n{texto_seguro(fila_ver.get('profesion'))}")

        st.markdown(f"**Dirección**  \n{texto_seguro(fila_ver.get('direccion'))}")

        c17, c18 = st.columns(2)
        c17.markdown(f"**Departamento**  \n{texto_seguro(fila_ver.get('departamento'))}")
        c18.markdown(f"**Municipio**  \n{texto_seguro(fila_ver.get('municipio'))}")

        conexion_doc_ver = conectar()
        cursor_doc_ver = conexion_doc_ver.cursor()
        cursor_doc_ver.execute("SELECT documento_identidad_archivo, documento_identidad_nombre_archivo, libreta_militar_archivo, libreta_militar_nombre_archivo FROM servidores WHERE cedula=?", (fila_ver["cedula"],))
        fila_docs_ver = cursor_doc_ver.fetchone()
        conexion_doc_ver.close()
        if fila_docs_ver:
            doc_bytes_ver, doc_nombre_ver, lm_bytes_ver, lm_nombre_ver = fila_docs_ver
            if doc_bytes_ver:
                st.download_button(f"📥 Descargar Documento de Identidad ({doc_nombre_ver})", data=doc_bytes_ver, file_name=doc_nombre_ver or "documento", key="ver_descargar_doc_identidad")
            if lm_bytes_ver:
                st.download_button(f"📥 Descargar Libreta Militar ({lm_nombre_ver})", data=lm_bytes_ver, file_name=lm_nombre_ver or "libreta_militar", key="ver_descargar_libreta")

        st.markdown("---")
        st.markdown("##### 🎖️ Información Militar")
        c19, c20, c21 = st.columns(3)
        c19.markdown(f"**Clase Libreta Militar**  \n{texto_seguro(fila_ver.get('clase_libreta_militar'))}")
        c20.markdown(f"**Número Libreta Militar**  \n{texto_seguro(fila_ver.get('numero_libreta_militar'))}")
        c21.markdown(f"**Distrito Militar**  \n{texto_seguro(fila_ver.get('distrito_militar'))}")

        st.markdown("---")
        st.markdown("##### 2️⃣ Información Adicional")
        c22, c23, c24, c25 = st.columns(4)
        c22.markdown(f"**EPS**  \n{texto_seguro(fila_ver.get('eps'))}")
        c23.markdown(f"**Fondo de Pensión**  \n{texto_seguro(fila_ver.get('fondo_pension'))}")
        c24.markdown(f"**Caja de Compensación**  \n{texto_seguro(fila_ver.get('caja_compensacion'))}")
        c25.markdown(f"**ARL**  \n{texto_seguro(fila_ver.get('arl'))}")

        c26, c27, c28, c29 = st.columns(4)
        c26.markdown(f"**Fondo de Cesantías**  \n{texto_seguro(fila_ver.get('fondo_cesantias'))}")
        c27.markdown(f"**Banco**  \n{texto_seguro(fila_ver.get('banco'))}")
        c28.markdown(f"**Número de Cuenta**  \n{texto_seguro(fila_ver.get('numero_cuenta'))}")
        c29.markdown(f"**Tipo de Cuenta**  \n{texto_seguro(fila_ver.get('tipo_cuenta'))}")

        st.markdown(f"**Estado del Empleado**  \n{texto_seguro(fila_ver.get('estado'))}")

# ============================================================
# VISTA: FORMULARIO
# ============================================================
else:
    modo_edicion = st.session_state.e_id_actual is not None
    st.markdown(f"#### {'✏️ Editar Empleado' if modo_edicion else '➕ Nuevo Empleado'}")

    if "pending_fecha_nac" in st.session_state:
        val_fn = st.session_state.pop("pending_fecha_nac")
        es_valida_fn = val_fn is not None and not (isinstance(val_fn, float) and pd.isna(val_fn)) and str(val_fn).strip() != ""
        st.session_state["e_fecha_nac"] = pd.to_datetime(val_fn).date() if es_valida_fn else None
    if "pending_fecha_expedicion" in st.session_state:
        val_fe = st.session_state.pop("pending_fecha_expedicion")
        es_valida_fe = val_fe is not None and not (isinstance(val_fe, float) and pd.isna(val_fe)) and str(val_fe).strip() != ""
        st.session_state["e_fecha_expedicion"] = pd.to_datetime(val_fe).date() if es_valida_fe else None

    st.markdown("##### 1️⃣ Información Personal")
    col1, col2, col3 = st.columns(3)
    with col1:
        tipo_doc = st.selectbox("Tipo de Documento", lista_tipo_doc, key="e_tipo_doc")
    with col2:
        cedula = st.text_input("Número de Documento", key="e_cedula")
        if cedula and cedula.strip() and cedula.strip() != str(st.session_state.e_id_actual or ""):
            _cn_dup = conectar()
            _dup = _cn_dup.execute("SELECT nombres, apellidos FROM servidores WHERE cedula=?", (cedula.strip(),)).fetchone()
            _cn_dup.close()
            if _dup:
                st.error("⚠️ Ya existe un empleado con este documento: " + texto_seguro(_dup[0]) + " " + texto_seguro(_dup[1]))
    with col3:
        fecha_nacimiento = st.date_input("Fecha de Nacimiento", min_value=date(1940, 1, 1), max_value=date.today(), value=None, key="e_fecha_nac")

    col_n1, col_n2 = st.columns(2)
    with col_n1:
        primer_nombre = st.text_input("Primer Nombre", key="e_primer_nombre")
    with col_n2:
        segundo_nombre = st.text_input("Segundo Nombre", key="e_segundo_nombre")

    col_a1, col_a2 = st.columns(2)
    with col_a1:
        primer_apellido = st.text_input("Primer Apellido", key="e_primer_apellido")
    with col_a2:
        segundo_apellido = st.text_input("Segundo Apellido", key="e_segundo_apellido")

    col4, col5, col6, col7 = st.columns(4)
    with col4:
        fecha_expedicion = st.date_input("Fecha de Expedición del Documento", min_value=date(1940, 1, 1), max_value=date.today(), value=None, key="e_fecha_expedicion")
    with col5:
        genero = st.selectbox("Género", lista_genero, key="e_genero")
    with col6:
        estado_civil = st.selectbox("Estado Civil", lista_estado_civil, key="e_estado_civil")
    with col7:
        nivel_edu = st.selectbox("Nivel Educativo", lista_nivel_educativo, key="e_nivel_edu")

    col8, col9, col10 = st.columns(3)
    with col8:
        correo_personal = st.text_input("Correo Electrónico Personal", key="e_correo_pers")
    with col9:
        correo_institucional = st.text_input("Correo Electrónico Institucional", key="e_correo_inst")
    with col10:
        telefono = st.text_input("Teléfono / Celular", key="e_telefono")

    conexion_prof = conectar()
    profesiones_df = pd.read_sql_query("SELECT categoria, profesion FROM profesiones_catalogo", conexion_prof)
    conexion_prof.close()

    col_prof1, col_prof2 = st.columns(2)
    with col_prof1:
        opciones_categoria = [""] + sorted(profesiones_df["categoria"].unique().tolist())
        if st.session_state.get("e_categoria_prof", "") not in opciones_categoria:
            st.session_state["e_categoria_prof"] = ""
        categoria_profesional = st.selectbox("Categoría Profesional", opciones_categoria, key="e_categoria_prof")
    with col_prof2:
        opciones_profesion = [""] + (sorted(profesiones_df[profesiones_df["categoria"] == categoria_profesional]["profesion"].tolist()) if categoria_profesional else [])
        if st.session_state.get("e_profesion", "") not in opciones_profesion:
            st.session_state["e_profesion"] = ""
        profesion = st.selectbox("Profesión", opciones_profesion, key="e_profesion")

    direccion = st.text_input("Dirección de Residencia", key="e_direccion",
                              help="Solo letras, números y espacios. Al guardar se quitan tildes y símbolos como # - . , °")

    conexion_divi = conectar()
    divipola_df = pd.read_sql_query("SELECT DISTINCT codigo_departamento, nombre_departamento FROM divipola_municipios", conexion_divi)
    conexion_divi.close()
    opciones_depto_divi = [""] + sorted(divipola_df["nombre_departamento"].unique().tolist())

    col_d1, col_d2 = st.columns(2)
    with col_d1:
        if st.session_state.get("e_departamento", "") not in opciones_depto_divi:
            st.session_state["e_departamento"] = ""
        departamento = st.selectbox("Departamento", opciones_depto_divi, key="e_departamento")
    with col_d2:
        codigo_departamento = ""
        if departamento:
            fila_depto = divipola_df[divipola_df["nombre_departamento"] == departamento]
            if not fila_depto.empty:
                codigo_departamento = fila_depto["codigo_departamento"].iloc[0]
        st.text_input("Código del Departamento", value=codigo_departamento, disabled=True)

    conexion_muni = conectar()
    if departamento:
        municipios_df = pd.read_sql_query(
            "SELECT codigo_municipio, nombre_municipio FROM divipola_municipios WHERE nombre_departamento=?",
            conexion_muni, params=(departamento,))
    else:
        municipios_df = pd.DataFrame(columns=["codigo_municipio", "nombre_municipio"])
    conexion_muni.close()
    opciones_municipio = [""] + sorted(municipios_df["nombre_municipio"].unique().tolist())

    col_m1, col_m2 = st.columns(2)
    with col_m1:
        if st.session_state.get("e_municipio", "") not in opciones_municipio:
            st.session_state["e_municipio"] = ""
        municipio = st.selectbox("Municipio", opciones_municipio, key="e_municipio")
    with col_m2:
        codigo_municipio = ""
        if municipio:
            fila_muni = municipios_df[municipios_df["nombre_municipio"] == municipio]
            if not fila_muni.empty:
                codigo_municipio = fila_muni["codigo_municipio"].iloc[0]
        st.text_input("Código del Municipio", value=codigo_municipio, disabled=True)

    conexion_doc = conectar()
    cursor_doc = conexion_doc.cursor()
    doc_actual_bytes, doc_actual_nombre = None, None
    if modo_edicion:
        cursor_doc.execute("SELECT documento_identidad_archivo, documento_identidad_nombre_archivo FROM servidores WHERE cedula=?", (st.session_state.e_id_actual,))
        fila_doc = cursor_doc.fetchone()
        if fila_doc:
            doc_actual_bytes, doc_actual_nombre = fila_doc
    conexion_doc.close()

    if doc_actual_bytes:
        st.caption(f"📎 Documento adjunto actual: {doc_actual_nombre}")
        st.download_button("📥 Descargar documento actual", data=doc_actual_bytes, file_name=doc_actual_nombre or "documento", key="descargar_doc_identidad")
    documento_identidad_file = st.file_uploader("Adjuntar Documento de Identidad", type=["pdf", "jpg", "jpeg", "png"], key="e_doc_identidad")

    st.markdown("---")
    st.markdown("##### 🎖️ Información Militar (si aplica)")
    col_lm1, col_lm2, col_lm3 = st.columns(3)
    with col_lm1:
        clase_libreta = st.selectbox("Clase Libreta Militar", lista_clase_libreta, key="e_clase_libreta")
    with col_lm2:
        numero_libreta = st.text_input("Número Libreta Militar", key="e_numero_libreta")
    with col_lm3:
        distrito_militar = st.text_input("Distrito Militar", key="e_distrito_militar")

    conexion_lm = conectar()
    cursor_lm = conexion_lm.cursor()
    lm_actual_bytes, lm_actual_nombre = None, None
    if modo_edicion:
        cursor_lm.execute("SELECT libreta_militar_archivo, libreta_militar_nombre_archivo FROM servidores WHERE cedula=?", (st.session_state.e_id_actual,))
        fila_lm = cursor_lm.fetchone()
        if fila_lm:
            lm_actual_bytes, lm_actual_nombre = fila_lm
    conexion_lm.close()

    if lm_actual_bytes:
        st.caption(f"📎 Libreta militar adjunta actual: {lm_actual_nombre}")
        st.download_button("📥 Descargar libreta militar actual", data=lm_actual_bytes, file_name=lm_actual_nombre or "libreta_militar", key="descargar_libreta_militar")
    libreta_militar_file = st.file_uploader("Adjuntar Libreta Militar", type=["pdf", "jpg", "jpeg", "png"], key="e_libreta_militar")

    st.markdown("---")
    st.markdown("##### 2️⃣ Información Adicional")

    conexion_cat = conectar()
    eps_df = pd.read_sql_query("SELECT nombre, codigo FROM catalogos_prestadores WHERE tipo='EPS'", conexion_cat)
    afp_df = pd.read_sql_query("SELECT nombre, codigo FROM catalogos_prestadores WHERE tipo='AFP'", conexion_cat)
    ccf_df = pd.read_sql_query("SELECT nombre, codigo FROM catalogos_prestadores WHERE tipo='CCF'", conexion_cat)
    conexion_cat.close()
    opciones_eps = [""] + sorted(eps_df["nombre"].unique().tolist())
    opciones_afp = [""] + sorted(afp_df["nombre"].unique().tolist())
    opciones_ccf = [""] + sorted(ccf_df["nombre"].unique().tolist())

    if not modo_edicion and "entidad_autocompletada" not in st.session_state:
        conexion_ent = conectar()
        cursor_ent = conexion_ent.cursor()
        cursor_ent.execute("SELECT caja_compensacion FROM entidad_config WHERE id=1")
        fila_ent = cursor_ent.fetchone()
        conexion_ent.close()
        if fila_ent and fila_ent[0] and fila_ent[0] in opciones_ccf:
            st.session_state["e_caja"] = fila_ent[0]
        st.session_state["entidad_autocompletada"] = True

    conexion_ent2 = conectar()
    cursor_ent2 = conexion_ent2.cursor()
    cursor_ent2.execute("SELECT arl, fondo_cesantias, caja_compensacion FROM entidad_config WHERE id=1")
    fila_ent2 = cursor_ent2.fetchone()
    conexion_ent2.close()
    arl_entidad = fila_ent2[0] if fila_ent2 and fila_ent2[0] else "(sin definir en Información de la Entidad)"
    fondo_cesantias_entidad = fila_ent2[1] if fila_ent2 and fila_ent2[1] else "(sin definir en Información de la Entidad)"
    caja_entidad = fila_ent2[2] if fila_ent2 and fila_ent2[2] else "(sin definir en Información de la Entidad)"

    col17, col18, col19 = st.columns(3)
    with col17:
        if st.session_state.get("e_eps", "") not in opciones_eps:
            st.session_state["e_eps"] = ""
        eps = st.selectbox("EPS", opciones_eps, key="e_eps")
    with col18:
        if st.session_state.get("e_pension", "") not in opciones_afp:
            st.session_state["e_pension"] = ""
        fondo_pension = st.selectbox("Fondo de Pensión (AFP)", opciones_afp, key="e_pension")
    with col19:
        fondo_cesantias = st.selectbox("Fondo de Cesantías", [fondo_cesantias_entidad], key="e_cesantias_display")

    col_arl, col_ccf, _col_vacio = st.columns(3)
    with col_arl:
        arl = st.selectbox("ARL", [arl_entidad], key="e_arl_display")
    with col_ccf:
        caja_compensacion = st.selectbox("Caja de Compensación (CCF)", [caja_entidad], key="e_caja_display")

    col_cta1, col_cta2, col_cta3 = st.columns(3)
    with col_cta1:
        numero_cuenta = st.text_input("Número de Cuenta", key="e_cuenta")
    with col_cta2:
        banco = st.selectbox("Banco", lista_bancos, key="e_banco")
    with col_cta3:
        tipo_cuenta = st.selectbox("Tipo de Cuenta", lista_tipo_cuenta, key="e_tipo_cuenta")

    estado = st.radio("Estado del Empleado", ["Activo", "Inactivo"], key="e_estado", horizontal=True)

    st.markdown("---")
    st.markdown("##### ✅ Lista de Verificación de Campos")
    campos_check_todos = [
        ("Tipo de Documento", tipo_doc), ("Número de Documento", cedula), ("Fecha de Expedición", fecha_expedicion),
        ("Primer Nombre", primer_nombre), ("Segundo Nombre", segundo_nombre),
        ("Primer Apellido", primer_apellido), ("Segundo Apellido", segundo_apellido),
        ("Fecha de Nacimiento", fecha_nacimiento), ("Género", genero), ("Estado Civil", estado_civil),
        ("Nivel Educativo", nivel_edu), ("Correo Personal", correo_personal), ("Correo Institucional", correo_institucional),
        ("Teléfono", telefono), ("Categoría Profesional", categoria_profesional), ("Profesión", profesion),
        ("Dirección", direccion), ("Departamento", departamento), ("Municipio", municipio),
        ("EPS", eps), ("Fondo de Pensión", fondo_pension), ("Caja de Compensación", caja_compensacion),
        ("Banco", banco), ("Número de Cuenta", numero_cuenta), ("Tipo de Cuenta", tipo_cuenta),
    ]
    col_check1, col_check2, col_check3, col_check4 = st.columns(4)
    columnas_check = [col_check1, col_check2, col_check3, col_check4]
    for i, (nombre_campo, valor_campo) in enumerate(campos_check_todos):
        with columnas_check[i % 4]:
            st.markdown(f"{'✅' if valor_campo else '◻️'} {nombre_campo}")

    st.markdown("---")
    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.session_state.vista_empleado = "lista"
            st.session_state["reset_empleado_pendiente"] = True
            st.rerun()
    with col_c2:
        if modo_edicion and st.button("🗑️ Eliminar", use_container_width=True):
            st.session_state["confirmar_eliminar_empleado"] = {
                "cedula": st.session_state.e_id_actual,
                "nombre": f"{primer_nombre} {primer_apellido}".strip()
            }
            st.rerun()
    with col_c3:
        if st.button("💾 Guardar Empleado", type="primary", use_container_width=True):
            if cedula and primer_nombre and primer_apellido and fecha_nacimiento:
                primer_nombre = " ".join(str(primer_nombre or "").split())
                segundo_nombre = " ".join(str(segundo_nombre or "").split())
                primer_apellido = " ".join(str(primer_apellido or "").split())
                segundo_apellido = " ".join(str(segundo_apellido or "").split())
                direccion = _limpiar_direccion(direccion)
                nombres_combinado = " ".join(f"{primer_nombre} {segundo_nombre}".split())
                apellidos_combinado = " ".join(f"{primer_apellido} {segundo_apellido}".split())

                doc_bytes_final = doc_actual_bytes
                doc_nombre_final = doc_actual_nombre
                if documento_identidad_file is not None:
                    doc_bytes_final = documento_identidad_file.read()
                    doc_nombre_final = documento_identidad_file.name

                lm_bytes_final = lm_actual_bytes
                lm_nombre_final = lm_actual_nombre
                if libreta_militar_file is not None:
                    lm_bytes_final = libreta_militar_file.read()
                    lm_nombre_final = libreta_militar_file.name

                conexion = conectar()
                cursor = conexion.cursor()
                if modo_edicion:
                    cursor.execute("""
                        UPDATE servidores SET tipo_documento=?, cedula=?, primer_nombre=?, segundo_nombre=?,
                        primer_apellido=?, segundo_apellido=?, nombres=?, apellidos=?, fecha_nacimiento=?,
                        fecha_expedicion_documento=?, genero=?, estado_civil=?, correo_personal=?, correo_institucional=?,
                        telefono=?, direccion=?, municipio=?, codigo_municipio=?, departamento=?, codigo_departamento=?,
                        nivel_educativo=?, profesion=?, categoria_profesional=?,
                        eps=?, fondo_pension=?, caja_compensacion=?, arl=?, fondo_cesantias=?, banco=?,
                        numero_cuenta=?, tipo_cuenta=?, estado=?, clase_libreta_militar=?, numero_libreta_militar=?,
                        distrito_militar=?, documento_identidad_archivo=?, documento_identidad_nombre_archivo=?,
                        libreta_militar_archivo=?, libreta_militar_nombre_archivo=?
                        WHERE cedula=?
                    """, (tipo_doc, cedula, primer_nombre, segundo_nombre, primer_apellido, segundo_apellido,
                          nombres_combinado, apellidos_combinado, str(fecha_nacimiento),
                          str(fecha_expedicion) if fecha_expedicion else "", genero, estado_civil,
                          correo_personal, correo_institucional, telefono, direccion, municipio, codigo_municipio,
                          departamento, codigo_departamento, nivel_edu, profesion, categoria_profesional,
                          eps, fondo_pension, caja_compensacion, arl, fondo_cesantias,
                          banco, numero_cuenta, tipo_cuenta, estado, clase_libreta, numero_libreta,
                          distrito_militar, doc_bytes_final, doc_nombre_final, lm_bytes_final, lm_nombre_final,
                          st.session_state.e_id_actual))
                    conexion.commit()
                    conexion.close()
                    st.session_state["mensaje_exito_empleado"] = f"✅ Empleado {nombres_combinado} {apellidos_combinado} actualizado con éxito."
                    st.session_state.vista_empleado = "lista"
                    st.session_state["reset_empleado_pendiente"] = True
                    st.rerun()
                else:
                    try:
                        cursor.execute("""
                            INSERT INTO servidores (tipo_documento, cedula, primer_nombre, segundo_nombre,
                            primer_apellido, segundo_apellido, nombres, apellidos, fecha_nacimiento,
                            fecha_expedicion_documento, genero, estado_civil, correo_personal, correo_institucional,
                            telefono, direccion, municipio, codigo_municipio, departamento, codigo_departamento,
                            nivel_educativo, profesion, categoria_profesional,
                            eps, fondo_pension, caja_compensacion, arl, fondo_cesantias, banco,
                            numero_cuenta, tipo_cuenta, estado, clase_libreta_militar, numero_libreta_militar,
                            distrito_militar, documento_identidad_archivo, documento_identidad_nombre_archivo,
                            libreta_militar_archivo, libreta_militar_nombre_archivo)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (tipo_doc, cedula, primer_nombre, segundo_nombre, primer_apellido, segundo_apellido,
                              nombres_combinado, apellidos_combinado, str(fecha_nacimiento),
                              str(fecha_expedicion) if fecha_expedicion else "", genero, estado_civil,
                              correo_personal, correo_institucional, telefono, direccion, municipio, codigo_municipio,
                              departamento, codigo_departamento, nivel_edu, profesion, categoria_profesional,
                              eps, fondo_pension, caja_compensacion, arl, fondo_cesantias,
                              banco, numero_cuenta, tipo_cuenta, estado, clase_libreta, numero_libreta,
                              distrito_militar, doc_bytes_final, doc_nombre_final, lm_bytes_final, lm_nombre_final))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_empleado"] = f"✅ Empleado {nombres_combinado} {apellidos_combinado} creado con éxito."
                        st.session_state.vista_empleado = "lista"
                        st.session_state["reset_empleado_pendiente"] = True
                        st.rerun()
                    except sqlite3.IntegrityError:
                        conexion.close()
                        st.error("⚠️ Ya existe un empleado con ese número de documento.")
            else:
                faltantes_emp = []
                if not cedula: faltantes_emp.append("Número de Documento")
                if not primer_nombre: faltantes_emp.append("Primer Nombre")
                if not primer_apellido: faltantes_emp.append("Primer Apellido")
                if not fecha_nacimiento: faltantes_emp.append("Fecha de Nacimiento")
                st.warning("⚠️ Faltan estos datos por diligenciar: " + ", ".join(faltantes_emp))