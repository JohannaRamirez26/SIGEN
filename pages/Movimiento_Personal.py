import streamlit as st
import sqlite3
import pandas as pd
from datetime import date
from io import BytesIO
import plotly.express as px

def conectar():
    return sqlite3.connect("sigen.db")

def formatear_valor(v):
    try:
        return f"{v:,.0f}".replace(",", ".")
    except Exception:
        return str(v)

def campo_valor_miles(label, key, valor_defecto=0.0):
    if key not in st.session_state:
        st.session_state[key] = f"$ {formatear_valor(valor_defecto)}" if valor_defecto else ""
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


def texto_seguro(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    return str(valor)

def a_fecha(valor):
    if valor is None or valor == "":
        return None
    try:
        return pd.to_datetime(valor).date()
    except Exception:
        return None

def descargar_excel(df, nombre):
    buffer = BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    st.download_button("📥 Exportar a Excel", data=buffer, file_name=f"{nombre}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

lista_tipo_movimiento = ["", "Ingreso", "Encargo", "Encargo de Funciones", "Nuevo Nombramiento", "Reingreso",
    "Prórroga de Encargo", "Reubicación o Traslado", "Traslado", "Comisión de Servicios",
    "Comisión de Estudios", "Cambio de Tipo de Nombramiento", "Retiro"]
lista_tipo_vinculacion = ["", "Nombramiento en carrera administrativa", "Nombramiento ordinario", "Nombramiento provisional", "Nombramiento en periodo de prueba"]
lista_tipos_acto = ["", "Resolución", "Decreto", "Acuerdo", "Acta", "Oficio", "Otro"]
lista_niveles = ["", "Directivo", "Asesor", "Profesional", "Técnico", "Auxiliar"]
lista_causales_retiro = ["",
    "Por declaratoria de insubsistencia del nombramiento en los empleos de libre nombramiento y remoción",
    "Por declaratoria de insubsistencia del nombramiento, como consecuencia del resultado no satisfactorio en la evaluación del desempeño laboral de un empleado de carrera administrativa",
    "Por renuncia regularmente aceptada",
    "Retiro por haber obtenido la pensión de jubilación o vejez",
    "Por invalidez absoluta",
    "Por edad de retiro forzoso",
    "Por destitución, como consecuencia de proceso disciplinario",
    "Por declaratoria de vacancia del empleo en el caso de abandono del mismo",
    "Por revocatoria del nombramiento por no acreditar los requisitos para el desempeño del empleo, de conformidad con el Artículo 5 de la Ley 190 de 1995, y las normas que lo adicionen o modifiquen",
    "Por orden o decisión judicial",
    "Por supresión del empleo",
    "Por muerte",
    "Por las demás que determinen la Constitución Política y las leyes"]
mapa_tipo_retiro = {
    "Por declaratoria de insubsistencia del nombramiento en los empleos de libre nombramiento y remoción": "Involuntario",
    "Por declaratoria de insubsistencia del nombramiento, como consecuencia del resultado no satisfactorio en la evaluación del desempeño laboral de un empleado de carrera administrativa": "Involuntario",
    "Por renuncia regularmente aceptada": "Voluntario",
    "Retiro por haber obtenido la pensión de jubilación o vejez": "Voluntario",
    "Por invalidez absoluta": "Otro",
    "Por edad de retiro forzoso": "Involuntario",
    "Por destitución, como consecuencia de proceso disciplinario": "Involuntario",
    "Por declaratoria de vacancia del empleo en el caso de abandono del mismo": "Involuntario",
    "Por revocatoria del nombramiento por no acreditar los requisitos para el desempeño del empleo, de conformidad con el Artículo 5 de la Ley 190 de 1995, y las normas que lo adicionen o modifiquen": "Involuntario",
    "Por orden o decisión judicial": "Involuntario",
    "Por supresión del empleo": "Involuntario",
    "Por muerte": "Otro",
    "Por las demás que determinen la Constitución Política y las leyes": "Otro",
    # causales anteriores (para movimientos ya registrados)
    "Renuncia aceptada": "Voluntario", "Pensión": "Voluntario", "Vencimiento del período": "Voluntario",
    "Insubsistencia": "Involuntario", "Terminación del nombramiento": "Involuntario",
    "Supresión del cargo": "Involuntario", "Destitución": "Involuntario", "Abandono del cargo": "Involuntario",
    "Fallecimiento": "Otro", "Otra causal": "Otro",
}

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
.tarjeta h3 { margin:0; font-size:22px; }
.tarjeta p { margin:0; color:#666; font-size:13px; }
div[data-baseweb="input"] input:disabled,
.stTextInput input:disabled,
input:disabled {
    color: #31333F !important;
    -webkit-text-fill-color: #31333F !important;
    opacity: 1 !important;
    background-color: #F0F2F6 !important;
    border: 1px solid rgba(49, 51, 63, 0.2) !important;
}
[data-testid="stWidgetLabel"] p,
[data-testid="stWidgetLabel"] label {
    opacity: 1 !important;
    color: #31333F !important;
}
.paso-timeline { text-align:center; background:#EEF2FF; border-radius:10px; padding:10px 4px; font-size:13px; }
</style>
""", unsafe_allow_html=True)

st.title("📌 Movimiento del Personal")
st.caption("Registra ingresos, encargos, nombramientos, traslados, retiros y demás novedades de la carrera del empleado.")

conexion = conectar()
empleados_df = pd.read_sql_query("SELECT * FROM servidores", conexion)
cargos_df = pd.read_sql_query("SELECT cargo, codigo, grado, dependencia, nivel, tipo_vinculacion, cantidad_cargos FROM planta_personal", conexion)
grupos_trabajo_df = pd.read_sql_query("SELECT dependencia_nombre, nombre FROM grupos_trabajo", conexion)
salarios_df = pd.read_sql_query("SELECT cargo, codigo, grado, salario FROM salarios", conexion)
deps_df = pd.read_sql_query("SELECT nombre FROM dependencias", conexion)
periodos_df = pd.read_sql_query("SELECT fecha_inicial, fecha_final, estado FROM mes_liquidar", conexion)
divipola_df = pd.read_sql_query("SELECT DISTINCT codigo_departamento, nombre_departamento, codigo_municipio, nombre_municipio FROM divipola_municipios", conexion)
conexion.close()

if empleados_df.empty:
    st.warning("⚠️ No hay empleados registrados. Ve primero a la pantalla de Empleados.")
    st.stop()

empleados_df["nombre_completo"] = empleados_df["nombres"].fillna("") + " " + empleados_df["apellidos"].fillna("")
empleados_df["etiqueta"] = empleados_df["cedula"] + " - " + empleados_df["nombre_completo"]
opciones_dep = sorted(deps_df["nombre"].unique().tolist())
opciones_departamentos_com = sorted(divipola_df["nombre_departamento"].unique().tolist())

ocupados_conteo = empleados_df[empleados_df["estado"] == "Activo"].groupby(["cargo", "codigo_cargo", "grado"]).size().to_dict()

if "editando_movimiento_id" not in st.session_state:
    st.session_state["editando_movimiento_id"] = None

if "version_selector_empleado" not in st.session_state:
    st.session_state["version_selector_empleado"] = 0

if st.session_state.get("reset_movimiento_pendiente"):
    for clave in list(st.session_state.keys()):
        if clave.startswith("v_") or clave.startswith("ing_") or clave.startswith("enc_") or clave.startswith("ef_") \
           or clave.startswith("asc_") or clave.startswith("rei_") or clave.startswith("pe_") or clave.startswith("reu_") \
           or clave.startswith("tra_") or clave.startswith("cs_") or clave.startswith("ce_") \
           or clave.startswith("ctn_") or clave.startswith("ret_") or clave.startswith("combo_ant_") \
           or clave == "documentos_pendientes_vinc":
            del st.session_state[clave]
    if st.session_state.get("volver_a_busqueda_pendiente"):
        st.session_state["version_selector_empleado"] += 1
    st.session_state["volver_a_busqueda_pendiente"] = False
    st.session_state["reset_movimiento_pendiente"] = False
    st.session_state["mostrar_form_mov"] = False

if st.session_state.get("mensaje_exito_movimiento"):
    st.success(st.session_state.pop("mensaje_exito_movimiento"))

if st.session_state.get("pending_cargar_movimiento"):
    fh = st.session_state.pop("pending_cargar_movimiento")
    tm = fh["tipo_movimiento"]
    st.session_state["v_tipo_mov"] = tm
    st.session_state["v_fecha_posesion"] = a_fecha(fh["fecha_posesion"])
    st.session_state["v_fecha_efectos"] = a_fecha(fh["fecha_efectos_fiscales"])
    st.session_state["v_tipo_acto"] = texto_seguro(fh["tipo_acto_administrativo"])
    st.session_state["v_numero_acto"] = texto_seguro(fh["numero_acto_administrativo"])
    st.session_state["v_fecha_acto"] = a_fecha(fh["fecha_acto_administrativo"])
    st.session_state["v_acta_posesion"] = texto_seguro(fh["numero_acta_posesion"])
    st.session_state["v_radicado_acto"] = texto_seguro(fh.get("radicado_acto"))
    st.session_state["v_tipo_vacancia"] = texto_seguro(fh["tipo_vacancia"])
    st.session_state["v_reemplaza_a"] = texto_seguro(fh["reemplaza_a"])
    st.session_state["v_observaciones"] = texto_seguro(fh["observaciones"])

    def cargar_cascada(prefijo, con_tipovinc):
        st.session_state[f"{prefijo}_cargo"] = texto_seguro(fh["cargo"])
        st.session_state[f"{prefijo}_codigo"] = texto_seguro(fh["codigo_cargo"])
        st.session_state[f"{prefijo}_grado"] = texto_seguro(fh["grado"])
        st.session_state[f"{prefijo}_dep"] = texto_seguro(fh["dependencia"])
        st.session_state[f"{prefijo}_asignacion"] = f"$ {formatear_valor(float(fh['asignacion_basica'] or 0))}"
        st.session_state[f"combo_ant_{prefijo}"] = (texto_seguro(fh["cargo"]), texto_seguro(fh["codigo_cargo"]), texto_seguro(fh["grado"]))
        if con_tipovinc:
            st.session_state[f"{prefijo}_tipovinc"] = texto_seguro(fh["tipo_vinculacion"])

    if tm == "Ingreso":
        cargar_cascada("ing", True)
    elif tm == "Encargo":
        cargar_cascada("enc", False)
        st.session_state["enc_fecha_fin"] = a_fecha(fh["fecha_fin_movimiento"])
    elif tm == "Encargo de Funciones":
        cargar_cascada("ef", False)
        st.session_state["ef_fecha_fin"] = a_fecha(fh["fecha_fin_movimiento"])
    elif tm == "Nuevo Nombramiento":
        cargar_cascada("asc", True)
    elif tm == "Reingreso":
        cargar_cascada("rei", True)
    elif tm == "Prórroga de Encargo":
        st.session_state["pe_nueva_fecha"] = a_fecha(fh["fecha_fin_movimiento"])
        st.session_state["pe_meses"] = float(fh["cantidad_meses"] or 0)
    elif tm == "Reubicación o Traslado":
        st.session_state["reu_dep_destino"] = texto_seguro(fh["dependencia"])
    elif tm == "Traslado":
        cargar_cascada("tra", False)
    elif tm == "Comisión de Servicios":
        st.session_state["cs_tipo"] = texto_seguro(fh["tipo_comision"])
        st.session_state["cs_departamento"] = texto_seguro(fh["departamento_comision"])
        st.session_state["cs_municipio"] = texto_seguro(fh["ciudad"])
        st.session_state["cs_destino"] = texto_seguro(fh["sede"])
        st.session_state["cs_fecha_fin"] = a_fecha(fh["fecha_fin_movimiento"])
        st.session_state["cs_viaticos"] = float(fh["viaticos"] or 0)
    elif tm == "Comisión de Estudios":
        st.session_state["ce_institucion"] = texto_seguro(fh["institucion"])
        st.session_state["ce_programa"] = texto_seguro(fh["programa"])
        st.session_state["ce_duracion"] = texto_seguro(fh["duracion"])
        st.session_state["ce_remunerada"] = texto_seguro(fh["comision_remunerada"])
        st.session_state["ce_retorno"] = a_fecha(fh["fecha_retorno"])
    elif tm == "Cambio de Tipo de Nombramiento":
        st.session_state["ctn_tipo_nuevo"] = texto_seguro(fh["naturaleza_empleo"])
        st.session_state["ctn_justificacion"] = texto_seguro(fh["justificacion"])
    elif tm == "Retiro":
        st.session_state["ret_ultimo_dia"] = a_fecha(fh["fecha_posesion"])
        st.session_state["ret_causal"] = texto_seguro(fh["causal_retiro"])
        st.session_state["ret_autoridad"] = texto_seguro(fh.get("autoridad_expide"))
        st.session_state["ret_liq_nomina"] = texto_seguro(fh.get("liquidacion_ultima_nomina")) or "Pendiente"
        st.session_state["ret_liq_vacaciones"] = texto_seguro(fh.get("liquidacion_vacaciones")) or "Pendiente"
        st.session_state["ret_liq_bonif_servicios"] = texto_seguro(fh.get("liquidacion_bonificacion_servicios")) or "Pendiente"
        st.session_state["ret_liq_prima_servicios"] = texto_seguro(fh.get("liquidacion_prima_servicios")) or "Pendiente"
        st.session_state["ret_liq_indemnizacion_vac"] = texto_seguro(fh.get("liquidacion_indemnizacion_vacaciones")) or "Pendiente"
        st.session_state["ret_liq_prima_vacaciones"] = texto_seguro(fh.get("liquidacion_prima_vacaciones")) or "Pendiente"
        st.session_state["ret_liq_bonif_recreacion"] = texto_seguro(fh.get("liquidacion_bonificacion_recreacion")) or "Pendiente"
        st.session_state["ret_liq_prima_navidad"] = texto_seguro(fh.get("liquidacion_prima_navidad")) or "Pendiente"
        st.session_state["ret_liq_cesantias"] = texto_seguro(fh.get("liquidacion_cesantias")) or "Pendiente"
        st.session_state["ret_liq_ajuste_cesantias"] = texto_seguro(fh.get("liquidacion_ajuste_cesantias")) or "Pendiente"
        valor_bonif_dir = texto_seguro(fh.get("liquidacion_bonificacion_direccion"))
        st.session_state["ret_liq_bonif_direccion"] = valor_bonif_dir if valor_bonif_dir in ["Pendiente", "Generado"] else "Pendiente"
        st.session_state["ret_liq_pazsalvo"] = texto_seguro(fh.get("liquidacion_paz_salvo")) or "Pendiente"
        st.session_state["ret_liq_tipo_acto"] = texto_seguro(fh.get("liquidacion_tipo_acto"))
        st.session_state["ret_liq_numero_acto"] = texto_seguro(fh.get("liquidacion_numero_acto"))
        st.session_state["ret_liq_fecha_acto"] = a_fecha(fh.get("liquidacion_fecha_acto"))
        st.session_state["ret_entrega_equipos"] = texto_seguro(fh.get("entrega_equipos")) or "No"
        st.session_state["ret_entrega_carne"] = texto_seguro(fh.get("entrega_carne")) or "No"
        st.session_state["ret_paz_th"] = texto_seguro(fh.get("paz_salvo_th")) or "No"
        st.session_state["ret_paz_tec"] = texto_seguro(fh.get("paz_salvo_tecnologia")) or "No"
        st.session_state["ret_paz_fin"] = texto_seguro(fh.get("paz_salvo_financiera")) or "No"
        st.session_state["ret_entrega_obs"] = texto_seguro(fh.get("entrega_observaciones"))

    st.session_state["editando_movimiento_id"] = int(fh["id"])

# ============================================================
# SECCIÓN 1: SELECCIONAR EMPLEADO
# ============================================================
st.markdown("##### 1️⃣ Información del Empleado")
seleccion_emp = st.selectbox("🔍 Buscar por cédula, nombre o apellido", [""] + list(empleados_df["etiqueta"]),
    key=f"sel_emp_movimiento_{st.session_state['version_selector_empleado']}")

if not seleccion_emp:
    st.info("👆 Busca y selecciona un empleado para ver su situación actual y registrar un movimiento.")
    st.stop()

fila_emp = empleados_df[empleados_df["etiqueta"] == seleccion_emp].iloc[0]
cedula_emp = fila_emp["cedula"]

if "cedula_anterior_movimiento" not in st.session_state:
    st.session_state["cedula_anterior_movimiento"] = cedula_emp

if st.session_state["cedula_anterior_movimiento"] != cedula_emp and not st.session_state.get("editando_movimiento_id"):
    st.session_state["cedula_anterior_movimiento"] = cedula_emp
    for clave in list(st.session_state.keys()):
        if clave.startswith("v_") or clave.startswith("ing_") or clave.startswith("enc_") or clave.startswith("ef_") \
           or clave.startswith("asc_") or clave.startswith("rei_") or clave.startswith("pe_") or clave.startswith("reu_") \
           or clave.startswith("tra_") or clave.startswith("cs_") or clave.startswith("ce_") \
           or clave.startswith("ctn_") or clave.startswith("ret_") or clave.startswith("combo_ant_") \
           or clave == "documentos_pendientes_vinc":
            del st.session_state[clave]
    st.rerun()

st.session_state["cedula_anterior_movimiento"] = cedula_emp

conexion = conectar()
ultima_vinc = pd.read_sql_query(
    "SELECT * FROM vinculaciones WHERE cedula=? ORDER BY fecha_posesion DESC, id DESC LIMIT 1",
    conexion, params=(cedula_emp,))
conexion.close()

dep_actual = texto_seguro(fila_emp.get("dependencia"))
cargo_actual = texto_seguro(fila_emp.get("cargo"))
codigo_actual = texto_seguro(fila_emp.get("codigo_cargo"))
cargo_actual_grado = texto_seguro(fila_emp.get("grado"))
nivel_actual = texto_seguro(fila_emp.get("nivel_jerarquico"))
cargo_actual_salario = float(fila_emp.get("asignacion_basica") or 0)
fecha_ingreso_actual = texto_seguro(fila_emp.get("fecha_ingreso"))
estado_actual = texto_seguro(fila_emp.get("estado")) or "Activo"
tipovinc_actual = texto_seguro(fila_emp.get("tipo_vinculacion"))

if ultima_vinc.empty:
    st.info("ℹ️ Este empleado aún no tiene movimientos registrados. Registra su **Ingreso** a continuación.")
else:
    col_e1, col_e2 = st.columns(2)
    with col_e1:
        st.text_input("Dependencia actual", value=dep_actual, disabled=True)
    with col_e2:
        st.text_input("Grupo de Trabajo", value=texto_seguro(fila_emp.get("grupo_trabajo")) or "No Aplica", disabled=True)

    col_e3, col_e4, col_e5 = st.columns(3)
    with col_e3:
        st.text_input("Cargo actual", value=cargo_actual, disabled=True)
    with col_e4:
        st.text_input("Código actual", value=codigo_actual, disabled=True)
    with col_e5:
        st.text_input("Grado actual", value=cargo_actual_grado, disabled=True)

    col_e6, col_e7, col_e8, col_e9 = st.columns(4)
    with col_e6:
        st.text_input("Salario actual", value=f"$ {formatear_valor(cargo_actual_salario)}", disabled=True)
    with col_e7:
        st.text_input("Fecha de ingreso", value=fecha_ingreso_actual, disabled=True)
    with col_e8:
        st.text_input("Estado actual", value=estado_actual, disabled=True)
    with col_e9:
        st.text_input("Tipo de vinculación actual", value=tipovinc_actual, disabled=True)

    if texto_seguro(ultima_vinc.iloc[0].get("tipo_movimiento")) == "Retiro":
        _f_ret_emp = texto_seguro(ultima_vinc.iloc[0].get("ultimo_dia_laborado")) or texto_seguro(ultima_vinc.iloc[0].get("fecha_posesion"))
        if _f_ret_emp:
            col_e10, _col_e11 = st.columns([1, 3])
            with col_e10:
                st.text_input("Fecha de retiro", value=_f_ret_emp, disabled=True)

if st.session_state["editando_movimiento_id"]:
    st.warning(f"✏️ Estás editando el movimiento ID {st.session_state['editando_movimiento_id']}. Modifica los campos abajo y presiona 'Actualizar Movimiento', o cancela.")
    if st.button("✖️ Cancelar edición", key="btn_cancelar_edicion"):
        st.session_state["editando_movimiento_id"] = None
        st.session_state["reset_movimiento_pendiente"] = True
        st.rerun()

st.markdown("---")

# ============================================================
# SECCIÓN 2: IDENTIFICACIÓN DEL MOVIMIENTO + ACTO ADMINISTRATIVO
# ============================================================
if "mostrar_form_mov" not in st.session_state:
    st.session_state["mostrar_form_mov"] = False
_mostrar_form_mov = (str(st.session_state["mostrar_form_mov"]) == str(cedula_emp)) or bool(st.session_state.get("editando_movimiento_id"))
_cv1, _cv2, _cv3 = st.columns([1, 1.3, 3])
with _cv1:
    if st.button("⬅️ Volver", key="btn_volver_mov", use_container_width=True):
        st.session_state["editando_movimiento_id"] = None
        st.session_state["reset_movimiento_pendiente"] = True
        st.session_state["volver_a_busqueda_pendiente"] = True
        st.rerun()
with _cv2:
    if not _mostrar_form_mov:
        if st.button("➕ Nuevo registro", type="primary", key="btn_nuevo_registro_mov", use_container_width=True):
            st.session_state["mostrar_form_mov"] = str(cedula_emp)
            st.rerun()
a = None
c = None
c1 = None
c10 = None
c2 = None
c3 = None
c4 = None
c5 = None
c6 = None
c7 = None
c8 = None
c9 = None
col = None
cursor = None
d = None
if _mostrar_form_mov:
    st.markdown("##### 2️⃣ Identificación del Movimiento y Acto Administrativo")

    col1, col2, col3 = st.columns(3)
    with col1:
        tipo_movimiento = st.selectbox("Tipo de Movimiento", lista_tipo_movimiento, key="v_tipo_mov")
    with col2:
        if tipo_movimiento != "Retiro":
            fecha_movimiento = st.date_input("Fecha de Inicio del Movimiento", value=None, key="v_fecha_posesion")
        else:
            fecha_movimiento = None
    with col3:
        if tipo_movimiento != "Retiro":
            fecha_efectos = st.date_input("Fecha de Efectos Fiscales", value=None, key="v_fecha_efectos")
        else:
            fecha_efectos = None

    tipo_vacancia = ""
    reemplaza_a = ""
    if tipo_movimiento in ["Encargo", "Encargo de Funciones"]:
        tipo_vacancia = st.selectbox("Tipo de Vacancia", ["", "Vacancia Definitiva", "Vacancia Temporal"], key="v_tipo_vacancia")

    col4, col5, col6, col7 = st.columns(4)
    with col4:
        tipo_acto = st.selectbox("Tipo de Acto Administrativo", lista_tipos_acto, key="v_tipo_acto")
    with col5:
        numero_acto = st.text_input("Número del Acto Administrativo", key="v_numero_acto")
    with col6:
        fecha_acto = st.date_input("Fecha del Acto Administrativo", value=None, key="v_fecha_acto")
    with col7:
        if tipo_movimiento != "Retiro":
            numero_acta_posesion = st.text_input("Número de Acta de Posesión", key="v_acta_posesion")
        else:
            numero_acta_posesion = ""

    if tipo_movimiento != "Retiro":
        radicado_acto = st.text_input("Radicado del Acto Administrativo", key="v_radicado_acto")
    else:
        radicado_acto = ""

    st.markdown("---")

    # ============================================================
    # SECCIÓN 3: CAMPOS DINÁMICOS SEGÚN EL TIPO DE MOVIMIENTO
    # ============================================================
    dependencia_pos = cargo_pos = codigo_pos = grado_pos = nivel_pos = ""
    grupo_trabajo_pos = ""
    asignacion_basica_pos = 0.0
    naturaleza_empleo = area_funcional = jefe_inmediato = lugar_trabajo = modalidad_trabajo = dedicacion = ""
    cargo_origen = dependencia_origen = sede = ciudad = pais = institucion = ""
    programa = duracion = comision_remunerada = tipo_anterior = justificacion = causal_retiro = ""
    funciones_asumidas = ""
    tipo_comision_val = departamento_comision_val = ""
    autoridad_expide = tipo_retiro = ""
    liq_ultima_nomina = liq_vacaciones = liq_bonif_servicios = liq_prima_servicios = "Pendiente"
    liq_indemnizacion_vac = liq_prima_vacaciones = liq_bonif_recreacion = "Pendiente"
    liq_prima_navidad = liq_cesantias = liq_ajuste_cesantias = liq_paz_salvo = "Pendiente"
    liq_bonif_direccion = "No aplica"
    liq_tipo_acto = liq_numero_acto = ""
    liq_fecha_acto = None
    entrega_equipos = entrega_carne = paz_salvo_th = paz_salvo_tec = paz_salvo_fin = "No"
    entrega_observaciones = ""
    viaticos = diferencia_salarial = cantidad_meses = 0.0
    fecha_retorno = fecha_fin_movimiento = ultimo_dia_laborado = None

    def selector_cargo_cascada(prefijo, tipo_vinc_default=True, solo_vacantes=False, mostrar_salario=True):
        if solo_vacantes:
            def tiene_cupo(r):
                ocupados_aqui = ocupados_conteo.get((r["cargo"], r["codigo"], r["grado"]), 0)
                total_cargos = int(r["cantidad_cargos"]) if pd.notna(r["cantidad_cargos"]) else 1
                return ocupados_aqui < total_cargos
            fuente = cargos_df[cargos_df.apply(tiene_cupo, axis=1)]
            if fuente.empty:
                st.warning("⚠️ No hay cargos vacantes disponibles en Planta de Personal en este momento.")
        else:
            fuente = cargos_df

        c1, c2, c3 = st.columns(3)
        with c1:
            op_cargo = [""] + sorted(fuente["cargo"].unique().tolist())
            if st.session_state.get(f"{prefijo}_cargo", "") not in op_cargo:
                st.session_state[f"{prefijo}_cargo"] = ""
            cargo_sel = st.selectbox("Cargo" + (" (solo vacantes)" if solo_vacantes else ""), op_cargo, key=f"{prefijo}_cargo")
        with c2:
            op_cod = [""] + (sorted(fuente[fuente["cargo"] == cargo_sel]["codigo"].unique().tolist()) if cargo_sel else [])
            if st.session_state.get(f"{prefijo}_codigo", "") not in op_cod:
                st.session_state[f"{prefijo}_codigo"] = ""
            codigo_sel = st.selectbox("Código", op_cod, key=f"{prefijo}_codigo")
        with c3:
            op_grado = [""] + (sorted(fuente[(fuente["cargo"] == cargo_sel) & (fuente["codigo"] == codigo_sel)]["grado"].unique().tolist()) if cargo_sel and codigo_sel else [])
            if st.session_state.get(f"{prefijo}_grado", "") not in op_grado:
                st.session_state[f"{prefijo}_grado"] = ""
            grado_sel = st.selectbox("Grado", op_grado, key=f"{prefijo}_grado")

        nivel_auto, dep_auto, tipovinc_auto, salario_auto = "", "", "", 0.0
        if cargo_sel and codigo_sel and grado_sel:
            fp = cargos_df[
                (cargos_df["cargo"].astype(str).str.strip() == str(cargo_sel).strip()) &
                (cargos_df["codigo"].astype(str).str.strip() == str(codigo_sel).strip()) &
                (cargos_df["grado"].astype(str).str.strip() == str(grado_sel).strip())
            ]
            if not fp.empty:
                fp_con_nivel = fp[fp["nivel"].notna() & (fp["nivel"].astype(str).str.strip() != "")]
                fila_preferida = fp_con_nivel.iloc[0] if not fp_con_nivel.empty else fp.iloc[0]
                nivel_auto = texto_seguro(fila_preferida["nivel"])
                dep_auto = texto_seguro(fila_preferida["dependencia"])
                tipovinc_auto = texto_seguro(fila_preferida["tipo_vinculacion"])
            fs = salarios_df[
                (salarios_df["cargo"].astype(str).str.strip() == str(cargo_sel).strip()) &
                (salarios_df["codigo"].astype(str).str.strip() == str(codigo_sel).strip()) &
                (salarios_df["grado"].astype(str).str.strip() == str(grado_sel).strip())
            ]
            if not fs.empty:
                salario_auto = float(fs["salario"].iloc[0])

        if cargo_sel and codigo_sel and grado_sel:
            deps_disponibles = sorted(fuente[
                (fuente["cargo"] == cargo_sel) & (fuente["codigo"] == codigo_sel) & (fuente["grado"] == grado_sel)
            ]["dependencia"].dropna().unique().tolist())
        else:
            deps_disponibles = []

        opciones_dep_filtradas = [""] + deps_disponibles
        if st.session_state.get(f"{prefijo}_dep", "") not in opciones_dep_filtradas:
            st.session_state[f"{prefijo}_dep"] = dep_auto if dep_auto in opciones_dep_filtradas else ""

        if mostrar_salario:
            c4, c5, c6 = st.columns(3)
        else:
            c4, c5 = st.columns(2)
        with c4:
            dependencia_sel = st.selectbox("Dependencia", opciones_dep_filtradas, key=f"{prefijo}_dep")
        with c5:
            st.text_input("Nivel", value=nivel_auto, disabled=True)

        asignacion_sel = 0.0
        if mostrar_salario:
            with c6:
                if st.session_state.get(f"combo_ant_{prefijo}") != (cargo_sel, codigo_sel, grado_sel):
                    st.session_state[f"combo_ant_{prefijo}"] = (cargo_sel, codigo_sel, grado_sel)
                    st.session_state[f"{prefijo}_asignacion"] = f"$ {formatear_valor(salario_auto)}" if salario_auto else ""
                asignacion_sel = campo_valor_miles("Asignación Básica", f"{prefijo}_asignacion")
        grupos_de_esta_dep = grupos_trabajo_df[grupos_trabajo_df["dependencia_nombre"] == dependencia_sel]["nombre"].tolist()
        grupo_trabajo_sel = st.selectbox("Grupo de Trabajo", ["No Aplica"] + sorted(grupos_de_esta_dep), key=f"{prefijo}_grupo")
        tipo_nombramiento_sel = ""
        if tipo_vinc_default:
            tipo_nombramiento_sel = st.selectbox("Tipo de Nombramiento", lista_tipo_vinculacion,
                index=lista_tipo_vinculacion.index(tipovinc_auto) if tipovinc_auto in lista_tipo_vinculacion else 0, key=f"{prefijo}_tipovinc")

        return cargo_sel, codigo_sel, grado_sel, nivel_auto, dependencia_sel, asignacion_sel, tipo_nombramiento_sel, grupo_trabajo_sel

    if tipo_movimiento == "Ingreso":
        st.markdown("###### Datos del Ingreso")
        cargo_pos, codigo_pos, grado_pos, nivel_pos, dependencia_pos, asignacion_basica_pos, naturaleza_empleo, grupo_trabajo_pos = selector_cargo_cascada("ing", solo_vacantes=(not st.session_state["editando_movimiento_id"]))

    elif tipo_movimiento == "Encargo":
        st.markdown("###### Datos del Encargo")
        cargo_pos, codigo_pos, grado_pos, nivel_pos, dependencia_pos, asignacion_basica_pos, _, grupo_trabajo_pos = selector_cargo_cascada("enc", tipo_vinc_default=False)

        if tipo_vacancia == "Vacancia Temporal" and cargo_pos and codigo_pos and grado_pos:
            ocupantes_cargo = empleados_df[
                (empleados_df["cargo"] == cargo_pos) & (empleados_df["codigo_cargo"] == codigo_pos) &
                (empleados_df["grado"] == grado_pos) & (empleados_df["estado"] == "Activo")
            ]
            opciones_reemplaza = [""] + sorted((ocupantes_cargo["cedula"] + " - " + ocupantes_cargo["nombre_completo"]).tolist())
            reemplaza_a = st.selectbox("Reemplaza a", opciones_reemplaza, key="v_reemplaza_a")
            if len(opciones_reemplaza) == 1:
                st.info("ℹ️ No hay ningún empleado activo actualmente en ese cargo para reemplazar.")

        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Fecha de Inicio", value=str(fecha_movimiento) if fecha_movimiento else "", disabled=True, key="disp_fecha_ini_enc")
        with c2:
            fecha_fin_movimiento = st.date_input("Fecha Fin", value=None, key="enc_fecha_fin")

    elif tipo_movimiento == "Encargo de Funciones":
        st.markdown("###### Datos del Encargo de Funciones")
        st.caption("Este movimiento no genera pago adicional de salario.")
        cargo_pos, codigo_pos, grado_pos, nivel_pos, dependencia_pos, asignacion_basica_pos, _, grupo_trabajo_pos = selector_cargo_cascada("ef", tipo_vinc_default=False, mostrar_salario=False)

        if tipo_vacancia == "Vacancia Temporal" and cargo_pos and codigo_pos and grado_pos:
            ocupantes_cargo = empleados_df[
                (empleados_df["cargo"] == cargo_pos) & (empleados_df["codigo_cargo"] == codigo_pos) &
                (empleados_df["grado"] == grado_pos) & (empleados_df["estado"] == "Activo")
            ]
            opciones_reemplaza = [""] + sorted((ocupantes_cargo["cedula"] + " - " + ocupantes_cargo["nombre_completo"]).tolist())
            reemplaza_a = st.selectbox("Reemplaza a", opciones_reemplaza, key="v_reemplaza_a")

        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Fecha de Inicio", value=str(fecha_movimiento) if fecha_movimiento else "", disabled=True, key="disp_fecha_ini_ef")
        with c2:
            fecha_fin_movimiento = st.date_input("Fecha Fin", value=None, key="ef_fecha_fin")

    elif tipo_movimiento == "Nuevo Nombramiento":
        st.markdown("###### Datos del Nuevo Nombramiento")
        st.markdown("**Empleo Anterior**")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.text_input("Cargo Anterior", value=cargo_actual, disabled=True, key="disp_cargo_ant_asc")
        with c2:
            st.text_input("Código Anterior", value=codigo_actual, disabled=True, key="disp_codigo_ant_asc")
        with c3:
            st.text_input("Grado Anterior", value=cargo_actual_grado, disabled=True, key="disp_grado_ant_asc")
        with c4:
            st.text_input("Dependencia Anterior", value=dep_actual, disabled=True, key="disp_dep_ant_asc")
        st.text_input("Salario Anterior", value=f"$ {formatear_valor(cargo_actual_salario)}", disabled=True, key="disp_salario_ant_asc")

        st.markdown("**Nuevo Cargo**")
        cargo_pos, codigo_pos, grado_pos, nivel_pos, dependencia_pos, asignacion_basica_pos, naturaleza_empleo, grupo_trabajo_pos = selector_cargo_cascada("asc")

    elif tipo_movimiento == "Reingreso":
        st.markdown("###### Datos del Reingreso")
        conexion = conectar()
        ultimo_retiro_df = pd.read_sql_query(
            "SELECT fecha_posesion, causal_retiro FROM vinculaciones WHERE cedula=? AND tipo_movimiento='Retiro' ORDER BY fecha_posesion DESC LIMIT 1",
            conexion, params=(cedula_emp,))
        conexion.close()
        ultimo_retiro_txt = f"{ultimo_retiro_df['fecha_posesion'].iloc[0]} — {ultimo_retiro_df['causal_retiro'].iloc[0]}" if not ultimo_retiro_df.empty else "Sin retiro previo registrado"
        st.text_input("Último Retiro", value=ultimo_retiro_txt, disabled=True, key="disp_ultimo_retiro")
        cargo_pos, codigo_pos, grado_pos, nivel_pos, dependencia_pos, asignacion_basica_pos, naturaleza_empleo, grupo_trabajo_pos = selector_cargo_cascada("rei")

    elif tipo_movimiento == "Prórroga de Encargo":
        st.markdown("###### Datos de la Prórroga")
        st.markdown("**Encargo Vigente**")
        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            st.text_input("Cargo", value=cargo_actual, disabled=True, key="disp_cargo_pe")
        with c2:
            st.text_input("Código", value=codigo_actual, disabled=True, key="disp_codigo_pe")
        with c3:
            st.text_input("Grado", value=cargo_actual_grado, disabled=True, key="disp_grado_pe")
        with c4:
            st.text_input("Salario", value=f"$ {formatear_valor(cargo_actual_salario)}", disabled=True, key="disp_salario_pe")
        with c5:
            st.text_input("Dependencia", value=dep_actual, disabled=True, key="disp_dep_pe")

        c6, c7, c8 = st.columns(3)
        with c6:
            st.text_input("Fecha de Inicio", value=str(fecha_movimiento) if fecha_movimiento else "", disabled=True, key="disp_fecha_ini_pe")
        with c7:
            st.text_input("Número de Acto Administrativo", value=numero_acto, disabled=True, key="disp_numacto_pe")
        with c8:
            st.text_input("Fecha del Acto Administrativo", value=str(fecha_acto) if fecha_acto else "", disabled=True, key="disp_fechaacto_pe")

        c9, c10 = st.columns(2)
        with c9:
            cantidad_meses = st.number_input("Cantidad de Meses (opcional)", min_value=0.0, step=1.0, key="pe_meses")
        with c10:
            fecha_fin_movimiento = st.date_input("Fecha Final", value=None, key="pe_nueva_fecha")

    elif tipo_movimiento == "Reubicación o Traslado":
        st.markdown("###### Datos de la Reubicación o Traslado")
        c1, c2 = st.columns(2)
        with c1:
            dependencia_origen = st.text_input("Dependencia Origen", value=dep_actual, disabled=True, key="disp_dep_origen_reu")
        with c2:
            dependencia_pos = st.selectbox("Dependencia Destino", [""] + opciones_dep, key="reu_dep_destino")

    elif tipo_movimiento == "Traslado":
        st.markdown("###### Datos del Traslado")
        dependencia_origen = st.text_input("Dependencia Origen", value=dep_actual, disabled=True, key="disp_dep_origen_tra")
        cargo_pos, codigo_pos, grado_pos, nivel_pos, dependencia_pos, asignacion_basica_pos, naturaleza_empleo, grupo_trabajo_pos = selector_cargo_cascada("tra", tipo_vinc_default=False)

    elif tipo_movimiento == "Comisión de Servicios":
        st.markdown("###### Datos de la Comisión de Servicios")
        tipo_comision_val = st.selectbox("Tipo de Comisión", ["", "Nacional", "Internacional"], key="cs_tipo")

        if tipo_comision_val == "Nacional":
            c1, c2, c3 = st.columns(3)
            with c1:
                departamento_comision_val = st.selectbox("Departamento", [""] + opciones_departamentos_com, key="cs_departamento")
            with c2:
                municipios_disp = [""] + (sorted(divipola_df[divipola_df["nombre_departamento"] == departamento_comision_val]["nombre_municipio"].unique().tolist()) if departamento_comision_val else [])
                if st.session_state.get("cs_municipio", "") not in municipios_disp:
                    st.session_state["cs_municipio"] = ""
                ciudad = st.selectbox("Municipio", municipios_disp, key="cs_municipio")
            with c3:
                sede = st.text_input("Destino (Entidad u Organismo)", key="cs_destino")
        elif tipo_comision_val == "Internacional":
            sede = st.text_input("Destino", key="cs_destino")

        c4, c5 = st.columns(2)
        with c4:
            fecha_fin_movimiento = st.date_input("Fecha Fin", value=None, key="cs_fecha_fin")
        with c5:
            viaticos = st.number_input("Viáticos", min_value=0.0, step=1000.0, key="cs_viaticos")
        st.caption("Fecha de Inicio: usa la Fecha de Inicio del Movimiento en la Sección 2.")

    elif tipo_movimiento == "Comisión de Estudios":
        st.markdown("###### Datos de la Comisión de Estudios")
        c1, c2 = st.columns(2)
        with c1:
            institucion = st.text_input("Institución", key="ce_institucion")
        with c2:
            programa = st.text_input("Programa", key="ce_programa")
        c3, c4, c5 = st.columns(3)
        with c3:
            duracion = st.text_input("Duración", key="ce_duracion")
        with c4:
            comision_remunerada = st.selectbox("Comisión Remunerada", ["", "Sí", "No"], key="ce_remunerada")
        with c5:
            fecha_retorno = st.date_input("Fecha de Retorno", value=None, key="ce_retorno")

    elif tipo_movimiento == "Cambio de Tipo de Nombramiento":
        st.markdown("###### Cambio de Tipo de Nombramiento")
        cargo_pos, codigo_pos, grado_pos, dependencia_pos = cargo_actual, codigo_actual, cargo_actual_grado, dep_actual
        nivel_pos = nivel_actual
        asignacion_basica_pos = cargo_actual_salario

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.text_input("Cargo", value=cargo_actual, disabled=True, key="disp_cargo_ctn")
        with c2:
            st.text_input("Código", value=codigo_actual, disabled=True, key="disp_codigo_ctn")
        with c3:
            st.text_input("Grado", value=cargo_actual_grado, disabled=True, key="disp_grado_ctn")
        with c4:
            st.text_input("Dependencia", value=dep_actual, disabled=True, key="disp_dep_ctn")

        c5, c6 = st.columns(2)
        with c5:
            st.text_input("Tipo de Nombramiento Anterior", value=tipovinc_actual, disabled=True, key="disp_tipovinc_ant_ctn")
            tipo_anterior = tipovinc_actual
        with c6:
            tipo_nuevo = st.selectbox("Tipo de Nombramiento Nuevo", lista_tipo_vinculacion, key="ctn_tipo_nuevo")
            naturaleza_empleo = tipo_nuevo

        c7, c8, c9 = st.columns(3)
        with c7:
            st.text_input("Fecha de Inicio", value=str(fecha_movimiento) if fecha_movimiento else "", disabled=True, key="disp_fecha_ini_ctn")
        with c8:
            st.text_input("Número de Acto Administrativo", value=numero_acto, disabled=True, key="disp_numacto_ctn")
        with c9:
            st.text_input("Fecha del Acto Administrativo", value=str(fecha_acto) if fecha_acto else "", disabled=True, key="disp_fechaacto_ctn")

        justificacion = st.text_area("Justificación", key="ctn_justificacion")

    elif tipo_movimiento == "Retiro":
        st.markdown("###### Datos del Retiro")

        c1, c2 = st.columns(2)
        with c1:
            fecha_retiro_val = st.date_input("Fecha de Retiro", value=None, key="ret_ultimo_dia")
        with c2:
            _opc_causal = list(lista_causales_retiro)
            _causal_actual = st.session_state.get("ret_causal", "")
            if _causal_actual and _causal_actual not in _opc_causal:
                _opc_causal.append(_causal_actual)
            causal_retiro = st.selectbox("Causal de Retiro", _opc_causal, key="ret_causal")

        fecha_movimiento = fecha_retiro_val
        ultimo_dia_laborado = fecha_retiro_val

        tipo_retiro = mapa_tipo_retiro.get(causal_retiro, "")
        autoridad_expide = st.text_input("Autoridad que Expide el Acto", key="ret_autoridad")

        st.markdown("---")
        st.markdown("###### 📊 Liquidación Final (Vista Previa)")
        st.caption("Estos valores se calcularán en firme cuando construyamos la Fase de Liquidación con tus fórmulas. Por ahora puedes marcar el estado de cada concepto.")
        opciones_liq = ["Pendiente", "Generado"]

        es_director_general = (cargo_actual == "Director General" and codigo_actual == "104" and cargo_actual_grado == "03")

        liq_vacaciones = "Pendiente"
        liq_cesantias = "Pendiente"

        lf1, lf2, lf3 = st.columns(3)
        with lf1:
            liq_ultima_nomina = st.selectbox("Última Nómina", opciones_liq, key="ret_liq_nomina")
        with lf2:
            liq_bonif_servicios = st.selectbox("Bonificación por Servicios Prestados", opciones_liq, key="ret_liq_bonif_servicios")
        with lf3:
            liq_prima_servicios = st.selectbox("Prima de Servicios", opciones_liq, key="ret_liq_prima_servicios")

        lf4, lf5, lf6 = st.columns(3)
        with lf4:
            liq_indemnizacion_vac = st.selectbox("Indemnización de Vacaciones", opciones_liq, key="ret_liq_indemnizacion_vac")
        with lf5:
            liq_prima_vacaciones = st.selectbox("Prima de Vacaciones", opciones_liq, key="ret_liq_prima_vacaciones")
        with lf6:
            liq_bonif_recreacion = st.selectbox("Bonificación de Recreación", opciones_liq, key="ret_liq_bonif_recreacion")

        lf7, lf8, lf9 = st.columns(3)
        with lf7:
            liq_prima_navidad = st.selectbox("Prima de Navidad", opciones_liq, key="ret_liq_prima_navidad")
        with lf8:
            liq_ajuste_cesantias = st.selectbox("Ajuste de Cesantías", opciones_liq, key="ret_liq_ajuste_cesantias")
        with lf9:
            if es_director_general:
                liq_bonif_direccion = st.selectbox("Bonificación de Dirección", opciones_liq, key="ret_liq_bonif_direccion")
            else:
                liq_bonif_direccion = "No aplica"
                st.text_input("Bonificación de Dirección", value="No aplica", disabled=True, key="disp_bonifdireccion_ret", help="Solo Director General, código 104, grado 03")

        liq_paz_salvo = st.selectbox("Paz y Salvo", opciones_liq, key="ret_liq_pazsalvo")

        st.markdown("**Acto Administrativo de la Liquidación**")
        lac1, lac2, lac3 = st.columns(3)
        with lac1:
            liq_tipo_acto = st.selectbox("Tipo de Acto Administrativo", lista_tipos_acto, key="ret_liq_tipo_acto")
        with lac2:
            liq_numero_acto = st.text_input("Número del Acto Administrativo", key="ret_liq_numero_acto")
        with lac3:
            liq_fecha_acto = st.date_input("Fecha del Acto Administrativo", value=None, key="ret_liq_fecha_acto")

        st.markdown("---")
        st.markdown("###### 📦 Entrega del Cargo")
        ecol1, ecol2, ecol3 = st.columns(3)
        with ecol1:
            entrega_equipos = st.selectbox("Entrega de Equipos", ["No", "Sí"], key="ret_entrega_equipos")
            entrega_carne = st.selectbox("Entrega de Carné", ["No", "Sí"], key="ret_entrega_carne")
        with ecol2:
            paz_salvo_th = st.selectbox("Paz y Salvo Talento Humano", ["No", "Sí"], key="ret_paz_th")
            paz_salvo_tec = st.selectbox("Paz y Salvo Tecnología", ["No", "Sí"], key="ret_paz_tec")
        with ecol3:
            paz_salvo_fin = st.selectbox("Paz y Salvo Financiera", ["No", "Sí"], key="ret_paz_fin")
        entrega_observaciones = st.text_area("Observaciones de la Entrega", key="ret_entrega_obs")

        st.markdown("---")
        st.markdown("###### 🧭 Línea de Tiempo de Cierre Laboral")
        pasos_cierre = ["1️⃣ Registro del Retiro", "2️⃣ Última Nómina", "3️⃣ Liquidación Definitiva", "4️⃣ Paz y Salvo", "5️⃣ Archivo en Hoja de Vida"]
        cols_timeline = st.columns(len(pasos_cierre))
        for c, paso in zip(cols_timeline, pasos_cierre):
            with c:
                st.markdown(f"<div class='paso-timeline'>{paso}</div>", unsafe_allow_html=True)

    st.markdown("---")

    if tipo_movimiento == "Retiro":
        st.markdown("###### 📋 Resumen del Retiro")
        resumen_estado = "En edición (Actualizando)" if st.session_state["editando_movimiento_id"] else "Nuevo registro (se generará al guardar)"
        rcol1, rcol2, rcol3, rcol4 = st.columns(4)
        with rcol1:
            st.markdown(f"<div class='tarjeta'><p>Empleado</p><h3 style='font-size:16px'>{fila_emp['nombre_completo']}</h3></div>", unsafe_allow_html=True)
        with rcol2:
            st.markdown(f"<div class='tarjeta'><p>Causal</p><h3 style='font-size:16px'>{causal_retiro or '—'}</h3></div>", unsafe_allow_html=True)
        with rcol3:
            st.markdown(f"<div class='tarjeta'><p>Fecha de Retiro</p><h3 style='font-size:16px'>{fecha_movimiento or '—'}</h3></div>", unsafe_allow_html=True)
        with rcol4:
            st.markdown(f"<div class='tarjeta'><p>Estado</p><h3 style='font-size:16px'>{resumen_estado}</h3></div>", unsafe_allow_html=True)
        st.markdown("---")

    observaciones_vinc = st.text_area("Observaciones", key="v_observaciones", max_chars=250)

    st.markdown("---")

    # ============================================================
    # ALERTAS INTELIGENTES
    # ============================================================
    alertas_bloqueantes = []
    alertas_advertencia = []

    if fecha_movimiento and fecha_acto and fecha_movimiento < fecha_acto:
        alertas_bloqueantes.append("La Fecha de Inicio del Movimiento no puede ser anterior a la Fecha del Acto Administrativo.")

    if fecha_movimiento:
        fm = pd.Timestamp(fecha_movimiento)
        periodo_cubre = periodos_df[
            (pd.to_datetime(periodos_df["fecha_inicial"]) <= fm) &
            (pd.to_datetime(periodos_df["fecha_final"]) >= fm)
        ]
        if periodo_cubre.empty:
            alertas_bloqueantes.append("No existe un periodo en 'Mes a Liquidar' que cubra la fecha del movimiento. Crea primero ese periodo antes de registrar la novedad.")
        elif not (periodo_cubre["estado"] == "Abierto").any():
            alertas_bloqueantes.append("El periodo correspondiente a la fecha del movimiento está Cerrado en 'Mes a Liquidar'. No se pueden registrar novedades en periodos cerrados.")

    if tipo_movimiento == "Retiro":
        if not causal_retiro:
            alertas_bloqueantes.append("Debes seleccionar la Causal de Retiro.")
        if not tipo_acto or not numero_acto:
            alertas_bloqueantes.append("Debe existir un Acto Administrativo (Tipo y Número) para registrar el retiro.")
        if fecha_movimiento and fecha_ingreso_actual:
            fecha_ing_dt = a_fecha(fecha_ingreso_actual)
            if fecha_ing_dt and fecha_movimiento < fecha_ing_dt:
                alertas_bloqueantes.append("La Fecha del Retiro no puede ser anterior a la Fecha de Ingreso del empleado.")

        conexion = conectar()
        encargos_activos = pd.read_sql_query("""
            SELECT tipo_movimiento, fecha_posesion FROM vinculaciones
            WHERE cedula=? AND tipo_movimiento IN ('Encargo', 'Encargo de Funciones')
            AND (fecha_fin_movimiento IS NULL OR fecha_fin_movimiento='' OR fecha_fin_movimiento >= ?)
        """, conexion, params=(cedula_emp, str(fecha_movimiento) if fecha_movimiento else "9999-12-31"))
        novedades_abiertas = 0
        try:
            cursor_tmp = conexion.cursor()
            cursor_tmp.execute("SELECT COUNT(*) FROM ausencias_laborales WHERE cedula=? AND (fecha_final IS NULL OR fecha_final='' OR fecha_final >= ?)",
                                (cedula_emp, str(fecha_movimiento) if fecha_movimiento else "9999-12-31"))
            novedades_abiertas += cursor_tmp.fetchone()[0]
        except Exception:
            pass
        conexion.close()

        if not encargos_activos.empty:
            alertas_advertencia.append(f"Este empleado tiene {len(encargos_activos)} encargo(s) sin fecha fin registrada. Revisa si deben cerrarse antes del retiro.")
        if novedades_abiertas > 0:
            alertas_advertencia.append(f"Este empleado tiene {novedades_abiertas} ausencia(s) laboral(es) sin fecha final que se traslapan con la fecha de retiro. Verifica si deben cerrarse.")

    if tipo_movimiento in ["Ingreso", "Nuevo Nombramiento", "Reingreso", "Traslado"] and cargo_pos and codigo_pos and grado_pos:
        cargo_existe = not cargos_df[(cargos_df["cargo"] == cargo_pos) & (cargos_df["codigo"] == codigo_pos) & (cargos_df["grado"] == grado_pos)].empty
        if not cargo_existe:
            alertas_bloqueantes.append("El cargo seleccionado no existe en Planta de Personal con esa combinación de Código y Grado.")

        fila_planta_actual = cargos_df[(cargos_df["cargo"] == cargo_pos) & (cargos_df["codigo"] == codigo_pos) & (cargos_df["grado"] == grado_pos)]
        total_cargos_disp = int(fila_planta_actual["cantidad_cargos"].iloc[0]) if not fila_planta_actual.empty and pd.notna(fila_planta_actual["cantidad_cargos"].iloc[0]) else 1
        ocupados_aqui = ocupados_conteo.get((cargo_pos, codigo_pos, grado_pos), 0)
        if ocupados_aqui >= total_cargos_disp:
            conexion = conectar()
            ocupantes = pd.read_sql_query(
                "SELECT nombres, apellidos FROM servidores WHERE cargo=? AND codigo_cargo=? AND grado=? AND estado='Activo' AND cedula != ?",
                conexion, params=(cargo_pos, codigo_pos, grado_pos, cedula_emp))
            conexion.close()
            if not ocupantes.empty:
                nombres_ocupantes = ", ".join((ocupantes["nombres"].fillna("") + " " + ocupantes["apellidos"].fillna("")).tolist())
                alertas_advertencia.append(f"Este Cargo/Código/Grado tiene {total_cargos_disp} plaza(s) en total y ya está(n) ocupada(s) todas por: {nombres_ocupantes}. Verifica la disponibilidad de la plaza.")

        fila_sal = salarios_df[(salarios_df["cargo"] == cargo_pos) & (salarios_df["codigo"] == codigo_pos) & (salarios_df["grado"] == grado_pos)]
        if not fila_sal.empty:
            salario_oficial = float(fila_sal["salario"].iloc[0])
            if abs(asignacion_basica_pos - salario_oficial) > 1:
                alertas_advertencia.append(f"La Asignación Básica ingresada (${formatear_valor(asignacion_basica_pos)}) no coincide con el salario registrado para este grado en 'Salarios' (${formatear_valor(salario_oficial)}).")

    if alertas_bloqueantes or alertas_advertencia:
        st.markdown("##### 🚨 Alertas Inteligentes")
        for a in alertas_bloqueantes:
            st.error(f"⛔ {a}")
        for a in alertas_advertencia:
            st.warning(f"⚠️ {a}")
        st.markdown("---")

    # ============================================================
    # DOCUMENTOS SOPORTE
    # ============================================================
    st.markdown("##### 4️⃣ Documentos Soporte")
    if tipo_movimiento == "Retiro":
        opciones_doc_soporte = ["Resolución de Retiro", "Carta de Renuncia", "Paz y Salvo", "Acta de Entrega", "Otro"]
    else:
        opciones_doc_soporte = ["Resolución", "Decreto", "Oficio", "Acta", "Acuerdo", "Acto Administrativo",
            "Documento de Identidad", "Título Profesional", "Hoja de Vida", "Certificado Laboral",
            "Certificado de Antecedentes", "Otro"]

    col_doc1, col_doc2 = st.columns(2)
    with col_doc1:
        tipo_documento_soporte = st.selectbox("Tipo de Documento", opciones_doc_soporte, key="v_tipo_doc_soporte")
    with col_doc2:
        archivo_soporte = st.file_uploader("Adjuntar Archivo (PDF, JPG, PNG — máx. 10MB)", type=["pdf", "jpg", "jpeg", "png"], key="v_archivo_soporte")

    if "documentos_pendientes_vinc" not in st.session_state:
        st.session_state["documentos_pendientes_vinc"] = []

    if st.button("➕ Agregar Documento a la Lista", key="btn_agregar_documento"):
        if archivo_soporte is not None:
            contenido = archivo_soporte.read()
            st.session_state["documentos_pendientes_vinc"].append({
                "tipo": tipo_documento_soporte, "nombre": archivo_soporte.name,
                "contenido": contenido, "tamano_kb": round(len(contenido) / 1024, 1),
            })
            st.rerun()
        else:
            st.warning("⚠️ Selecciona un archivo antes de agregarlo.")

    if st.session_state["documentos_pendientes_vinc"]:
        st.markdown("**Documentos a adjuntar con este movimiento:**")
        for i, doc in enumerate(st.session_state["documentos_pendientes_vinc"]):
            cdoc1, cdoc2, cdoc3, cdoc4 = st.columns([2, 1.5, 1, 0.5])
            cdoc1.write(f"📄 {doc['nombre']}")
            cdoc2.write(doc["tipo"])
            cdoc3.write(f"{doc['tamano_kb']} KB")
            with cdoc4:
                if st.button("🗑️", key=f"quitar_doc_pend_{i}"):
                    st.session_state["documentos_pendientes_vinc"].pop(i)
                    st.rerun()

    if tipo_movimiento == "Retiro":
        tipos_cargados = set(d["tipo"] for d in st.session_state["documentos_pendientes_vinc"])
        obligatorios = ["Resolución de Retiro", "Carta de Renuncia", "Paz y Salvo", "Acta de Entrega"]
        faltantes_doc = [o for o in obligatorios if o not in tipos_cargados]
        if faltantes_doc:
            st.caption("📎 Documentos obligatorios aún no adjuntados: " + ", ".join(faltantes_doc) + " (Carta de Renuncia solo si aplica).")

    st.markdown("---")

    # ============================================================
    # GUARDAR
    # ============================================================
    col_g1, col_g2, col_g3 = st.columns(3)
    with col_g1:
        if st.button("✖️ Cancelar", use_container_width=True, key="btn_cancelar_movimiento"):
            st.session_state["editando_movimiento_id"] = None
            st.session_state["reset_movimiento_pendiente"] = True
            st.rerun()
    with col_g3:
        boton_texto = "✏️ Actualizar Movimiento" if st.session_state["editando_movimiento_id"] else "💾 Registrar Movimiento"
        if st.button(boton_texto, type="primary", use_container_width=True, key="btn_guardar_movimiento"):
            if alertas_bloqueantes:
                st.error("⛔ No es posible guardar mientras existan alertas bloqueantes.")
            elif tipo_movimiento and fecha_movimiento:
                conexion = conectar()
                cursor = conexion.cursor()

                datos_guardar = {
                    "cedula": cedula_emp,
                    "tipo_movimiento": tipo_movimiento,
                    "tipo_vinculacion": naturaleza_empleo,
                    "fecha_posesion": str(fecha_movimiento),
                    "tipo_acto_administrativo": tipo_acto,
                    "numero_acto_administrativo": numero_acto,
                    "fecha_acto_administrativo": str(fecha_acto) if fecha_acto else "",
                    "fecha_efectos_fiscales": str(fecha_efectos) if fecha_efectos else "",
                    "numero_acta_posesion": numero_acta_posesion,
                    "observaciones": observaciones_vinc,
                    "dependencia": dependencia_pos,
                    "cargo": cargo_pos,
                    "codigo_cargo": codigo_pos,
                    "grado": grado_pos,
                    "nivel": nivel_pos,
                    "asignacion_basica": asignacion_basica_pos,
                    "naturaleza_empleo": naturaleza_empleo,
                    "area_funcional": area_funcional,
                    "jefe_inmediato": jefe_inmediato,
                    "lugar_trabajo": lugar_trabajo,
                    "modalidad_trabajo": modalidad_trabajo,
                    "dedicacion": dedicacion,
                    "cargo_origen": cargo_origen,
                    "dependencia_origen": dependencia_origen,
                    "sede": sede,
                    "ciudad": ciudad,
                    "pais": pais,
                    "institucion": institucion,
                    "programa": programa,
                    "duracion": duracion,
                    "comision_remunerada": comision_remunerada,
                    "fecha_retorno": str(fecha_retorno) if fecha_retorno else "",
                    "tipo_anterior": tipo_anterior,
                    "justificacion": justificacion,
                    "causal_retiro": causal_retiro,
                    "ultimo_dia_laborado": str(ultimo_dia_laborado) if ultimo_dia_laborado else "",
                    "funciones_asumidas": funciones_asumidas,
                    "reemplaza_a": reemplaza_a,
                    "fecha_fin_movimiento": str(fecha_fin_movimiento) if fecha_fin_movimiento else "",
                    "viaticos": viaticos,
                    "diferencia_salarial": diferencia_salarial,
                    "tipo_vacancia": tipo_vacancia,
                    "cantidad_meses": cantidad_meses,
                    "tipo_comision": tipo_comision_val,
                    "departamento_comision": departamento_comision_val,
                    "radicado_acto": radicado_acto,
                    "autoridad_expide": autoridad_expide,
                    "tipo_retiro": tipo_retiro,
                    "liquidacion_ultima_nomina": liq_ultima_nomina,
                    "liquidacion_vacaciones": liq_vacaciones,
                    "liquidacion_bonificacion_servicios": liq_bonif_servicios,
                    "liquidacion_prima_servicios": liq_prima_servicios,
                    "liquidacion_indemnizacion_vacaciones": liq_indemnizacion_vac,
                    "liquidacion_prima_vacaciones": liq_prima_vacaciones,
                    "liquidacion_bonificacion_recreacion": liq_bonif_recreacion,
                    "liquidacion_prima_navidad": liq_prima_navidad,
                    "liquidacion_cesantias": liq_cesantias,
                    "liquidacion_ajuste_cesantias": liq_ajuste_cesantias,
                    "liquidacion_bonificacion_direccion": liq_bonif_direccion,
                    "liquidacion_paz_salvo": liq_paz_salvo,
                    "entrega_equipos": entrega_equipos,
                    "entrega_carne": entrega_carne,
                    "paz_salvo_th": paz_salvo_th,
                    "paz_salvo_tecnologia": paz_salvo_tec,
                    "paz_salvo_financiera": paz_salvo_fin,
                    "entrega_observaciones": entrega_observaciones,
                    "liquidacion_tipo_acto": liq_tipo_acto,
                    "liquidacion_numero_acto": liq_numero_acto,
                    "liquidacion_fecha_acto": str(liq_fecha_acto) if liq_fecha_acto else "", "grupo_trabajo": grupo_trabajo_pos,
                }

                if st.session_state["editando_movimiento_id"]:
                    set_clause = ", ".join(f"{col}=?" for col in datos_guardar.keys())
                    cursor.execute(
                        f"UPDATE vinculaciones SET {set_clause} WHERE id=?",
                        list(datos_guardar.values()) + [st.session_state["editando_movimiento_id"]]
                    )
                    vinculacion_id = st.session_state["editando_movimiento_id"]
                    mensaje_resultado = f"✅ Movimiento '{tipo_movimiento}' actualizado con éxito."
                else:
                    prefijo_codigo = "RET" if tipo_movimiento == "Retiro" else "MOV"
                    anio_mov = fecha_movimiento.year
                    cursor.execute("SELECT COUNT(*) FROM vinculaciones WHERE codigo_movimiento LIKE ?", (f"{prefijo_codigo}-{anio_mov}-%",))
                    secuencial = cursor.fetchone()[0] + 1
                    codigo_movimiento = f"{prefijo_codigo}-{anio_mov}-{secuencial:05d}"

                    columnas_insert = list(datos_guardar.keys()) + ["fecha_registro", "codigo_movimiento"]
                    placeholders_insert = ", ".join(["?"] * len(datos_guardar)) + ", datetime('now'), ?"
                    cursor.execute(
                        f"INSERT INTO vinculaciones ({', '.join(columnas_insert)}) VALUES ({placeholders_insert})",
                        list(datos_guardar.values()) + [codigo_movimiento]
                    )
                    vinculacion_id = cursor.lastrowid
                    mensaje_resultado = f"✅ Movimiento '{tipo_movimiento}' registrado con éxito. Código: {codigo_movimiento}"

                for doc in st.session_state["documentos_pendientes_vinc"]:
                    cursor.execute("""
                        INSERT INTO vinculacion_documentos (vinculacion_id, tipo_documento, nombre_archivo, contenido, tamano_kb)
                        VALUES (?, ?, ?, ?, ?)
                    """, (vinculacion_id, doc["tipo"], doc["nombre"], doc["contenido"], doc["tamano_kb"]))

                if tipo_movimiento in ["Ingreso", "Nuevo Nombramiento", "Reingreso", "Traslado", "Cambio de Tipo de Nombramiento"] and cargo_pos:
                    cursor.execute("""
                        UPDATE servidores SET dependencia=?, cargo=?, codigo_cargo=?, grado=?, nivel_jerarquico=?,
                        tipo_vinculacion=?, asignacion_basica=?, grupo_trabajo=?, estado='Activo' WHERE cedula=?
                    """, (dependencia_pos, cargo_pos, codigo_pos, grado_pos, nivel_pos, naturaleza_empleo,
                          asignacion_basica_pos, grupo_trabajo_pos, cedula_emp))
                    if tipo_movimiento == "Ingreso":
                        cursor.execute("UPDATE servidores SET fecha_ingreso=? WHERE cedula=?", (str(fecha_movimiento), cedula_emp))
                elif tipo_movimiento == "Retiro":
                    pass  # pasa a Inactivo cuando se cierra el mes del retiro (estado_servidores.py)

                conexion.commit()
                conexion.close()
                try:
                    from estado_servidores import sincronizar_estados
                    sincronizar_estados()
                except Exception:
                    pass
                st.session_state["mensaje_exito_movimiento"] = f"{mensaje_resultado} ({fila_emp['nombre_completo']})"
                st.session_state["editando_movimiento_id"] = None
                st.session_state["reset_movimiento_pendiente"] = True
                st.session_state["volver_a_busqueda_pendiente"] = True
                st.rerun()
            else:
                st.warning("⚠️ Debes seleccionar el Tipo de Movimiento y su fecha (Fecha de Inicio del Movimiento, o Fecha de Retiro en el caso de Retiro).")

st.markdown("---")

# ============================================================
# CONFIRMAR ELIMINACIÓN
# ============================================================
if st.session_state.get("confirmar_eliminar_movimiento"):
    datos_conf = st.session_state["confirmar_eliminar_movimiento"]
    st.warning(f"¿Estás segura de eliminar el movimiento '{datos_conf['tipo']}' del {datos_conf['fecha']}? Esta acción no se puede deshacer.")
    cconf1, cconf2 = st.columns(2)
    with cconf1:
        if st.button("✅ Sí, eliminar", use_container_width=True, key="btn_confirmar_eliminar_mov"):
            conexion = conectar()
            cursor = conexion.cursor()
            cursor.execute("DELETE FROM vinculacion_documentos WHERE vinculacion_id=?", (datos_conf["id"],))
            cursor.execute("DELETE FROM vinculaciones WHERE id=?", (datos_conf["id"],))
            conexion.commit()
            conexion.close()
            st.session_state["mensaje_exito_movimiento"] = "🗑️ Movimiento eliminado."
            del st.session_state["confirmar_eliminar_movimiento"]
            st.rerun()
    with cconf2:
        if st.button("✖️ Cancelar", use_container_width=True, key="btn_cancelar_eliminar_mov"):
            del st.session_state["confirmar_eliminar_movimiento"]
            st.rerun()
    st.stop()
if st.session_state.get("pending_ver_movimiento"):
    mv = st.session_state.pop("pending_ver_movimiento")
    with st.container(border=True):
        st.markdown(f"#### 👁️ Detalle del Movimiento — {texto_seguro(mv.get('codigo_movimiento'))}")
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"**Tipo de Movimiento**  \n{texto_seguro(mv.get('tipo_movimiento'))}")
        c2.markdown(f"**Fecha**  \n{texto_seguro(mv.get('fecha_posesion'))}")
        c3.markdown(f"**Tipo de Vinculación**  \n{texto_seguro(mv.get('tipo_vinculacion'))}")

        c4, c5, c6, c7 = st.columns(4)
        c4.markdown(f"**Dependencia**  \n{texto_seguro(mv.get('dependencia'))}")
        c5.markdown(f"**Cargo**  \n{texto_seguro(mv.get('cargo'))}")
        c6.markdown(f"**Código**  \n{texto_seguro(mv.get('codigo_cargo'))}")
        c7.markdown(f"**Grado**  \n{texto_seguro(mv.get('grado'))}")

        c8, c9 = st.columns(2)
        c8.markdown(f"**Asignación Básica**  \n${formatear_valor(float(mv.get('asignacion_basica') or 0))}")
        c9.markdown(f"**Grupo de Trabajo**  \n{texto_seguro(mv.get('grupo_trabajo')) or 'No Aplica'}")

        st.markdown("---")
        c10, c11, c12 = st.columns(3)
        c10.markdown(f"**Tipo de Acto Administrativo**  \n{texto_seguro(mv.get('tipo_acto_administrativo'))}")
        c11.markdown(f"**Número del Acto**  \n{texto_seguro(mv.get('numero_acto_administrativo'))}")
        c12.markdown(f"**Fecha del Acto**  \n{texto_seguro(mv.get('fecha_acto_administrativo'))}")

        if mv.get("tipo_movimiento") == "Retiro":
            st.markdown("---")
            st.markdown("**Causal de Retiro**  \n" + texto_seguro(mv.get("causal_retiro")))

        st.markdown(f"**Observaciones**  \n{texto_seguro(mv.get('observaciones')) or '—'}")

        conexion = conectar()
        docs_ver_mov = pd.read_sql_query("SELECT id, nombre_archivo, contenido FROM vinculacion_documentos WHERE vinculacion_id=?", conexion, params=(int(mv["id"]),))
        conexion.close()
        if not docs_ver_mov.empty:
            st.markdown("**Documentos adjuntos:**")
            for _, d in docs_ver_mov.iterrows():
                st.download_button(f"📥 {d['nombre_archivo']}", data=d["contenido"], file_name=d["nombre_archivo"], key=f"ver_desc_doc_{d['id']}")

        if st.button("✖️ Cerrar Detalle", key="cerrar_ver_movimiento"):
            st.rerun()
            
# ============================================================
# HISTORIAL Y LÍNEA DE TIEMPO
# ============================================================
st.markdown("##### 5️⃣ Historial de Movimientos del Empleado")
conexion = conectar()
historial_df = pd.read_sql_query("SELECT * FROM vinculaciones WHERE cedula=? ORDER BY fecha_posesion DESC", conexion, params=(cedula_emp,))
conexion.close()

if historial_df.empty:
    st.info("Este empleado aún no tiene movimientos registrados.")
else:
    descargar_excel(historial_df, f"movimientos_{cedula_emp}")

    _ret_df = historial_df[historial_df["tipo_movimiento"].astype(str) == "Retiro"]
    if not _ret_df.empty:
        _rt = _ret_df.iloc[0]

        def _v(c):
            return texto_seguro(_rt.get(c)) or "—"

        def _dato(col, etiqueta, valor):
            col.markdown("**" + etiqueta + "**")
            col.write(valor)

        with st.expander("📌 Retiro registrado de este empleado", expanded=True):
            st.caption("Para modificar estos datos use el botón de editar (lápiz) del movimiento de retiro en la tabla.")
            st.markdown("###### 📋 Resumen del Retiro")
            a1, a2, a3, a4 = st.columns(4)
            _dato(a1, "Código", _v("codigo_movimiento"))
            _dato(a2, "Fecha de retiro", texto_seguro(_rt.get("ultimo_dia_laborado")) or _v("fecha_posesion"))
            _dato(a3, "Causal de retiro", _v("causal_retiro"))
            _dato(a4, "Tipo de retiro", _v("tipo_retiro"))
            b1, b2, b3, b4 = st.columns(4)
            _dato(b1, "Acto administrativo", (texto_seguro(_rt.get("tipo_acto_administrativo")) + " " + texto_seguro(_rt.get("numero_acto_administrativo"))).strip() or "—")
            _dato(b2, "Fecha del acto", _v("fecha_acto_administrativo"))
            _dato(b3, "Autoridad que expide", _v("autoridad_expide"))
            _dato(b4, "Observaciones", _v("observaciones"))

            st.markdown("---")
            st.markdown("###### 📊 Liquidación Final (Vista Previa)")
            _liq = [("liquidacion_ultima_nomina", "Última nómina"), ("liquidacion_vacaciones", "Vacaciones"),
                    ("liquidacion_prima", "Prima"), ("liquidacion_cesantias", "Cesantías"),
                    ("liquidacion_intereses_cesantias", "Intereses de cesantías"), ("liquidacion_ajuste_cesantias", "Ajuste de cesantías"),
                    ("liquidacion_bonificacion_servicios", "Bonificación por servicios"), ("liquidacion_prima_servicios", "Prima de servicios"),
                    ("liquidacion_prima_vacaciones", "Prima de vacaciones"), ("liquidacion_indemnizacion_vacaciones", "Indemnización de vacaciones"),
                    ("liquidacion_bonificacion_recreacion", "Bonificación de recreación"), ("liquidacion_prima_navidad", "Prima de navidad"),
                    ("liquidacion_bonificacion_direccion", "Bonificación de dirección"), ("liquidacion_paz_salvo", "Paz y salvo")]
            for _ini in range(0, len(_liq), 4):
                _cols = st.columns(4)
                for _cc, (_k, _et) in zip(_cols, _liq[_ini:_ini + 4]):
                    _dato(_cc, _et, _v(_k))
            l1, l2, l3 = st.columns(3)
            _dato(l1, "Tipo de acto (liquidación)", _v("liquidacion_tipo_acto"))
            _dato(l2, "Número del acto (liquidación)", _v("liquidacion_numero_acto"))
            _dato(l3, "Fecha del acto (liquidación)", _v("liquidacion_fecha_acto"))

            st.markdown("---")
            st.markdown("###### 📦 Entrega del Cargo")
            e1, e2, e3, e4 = st.columns(4)
            _dato(e1, "Entrega de equipos", _v("entrega_equipos"))
            _dato(e2, "Entrega de carné", _v("entrega_carne"))
            _dato(e3, "Paz y salvo Talento Humano", _v("paz_salvo_th"))
            _dato(e4, "Paz y salvo Tecnología", _v("paz_salvo_tecnologia"))
            f1, f2 = st.columns([1, 3])
            _dato(f1, "Paz y salvo Financiera", _v("paz_salvo_financiera"))
            _dato(f2, "Observaciones de la entrega", _v("entrega_observaciones"))

            st.markdown("---")
            st.markdown("###### 🧭 Línea de Tiempo de Cierre Laboral")
            _estados_liq = [texto_seguro(_rt.get(k)) for k, _ in _liq if k != "liquidacion_paz_salvo"]
            _ok = [
                True,
                texto_seguro(_rt.get("liquidacion_ultima_nomina")) == "Generado",
                all(e in ("Generado", "No aplica", "") for e in _estados_liq),
                all(texto_seguro(_rt.get(k)) == "Sí" for k in ("paz_salvo_th", "paz_salvo_tecnologia", "paz_salvo_financiera")),
                False,
            ]
            _pasos = ["1️⃣ Registro del Retiro", "2️⃣ Última Nómina", "3️⃣ Liquidación Definitiva", "4️⃣ Paz y Salvo", "5️⃣ Archivo en Hoja de Vida"]
            for _cp, _p, _o in zip(st.columns(len(_pasos)), _pasos, _ok):
                with _cp:
                    st.markdown("<div class='paso-timeline'>" + ("✅ " if _o else "⬜ ") + _p + "</div>", unsafe_allow_html=True)

    tab_tabla, tab_linea = st.tabs(["📋 Tabla", "📈 Línea de Tiempo Laboral"])

    with tab_tabla:
        st.markdown("""<style>
.st-key-lista_movimientos { overflow-x: auto; width: 100%; }
.st-key-lista_movimientos [data-testid="stHorizontalBlock"] { min-width: 2100px; flex-wrap: nowrap !important; align-items: center; }
.st-key-lista_movimientos [data-testid="stColumn"] [data-testid="stHorizontalBlock"] { min-width: 0 !important; }
</style>""", unsafe_allow_html=True)
        with st.container(key="lista_movimientos"):
            encabezado_h = st.columns([1.1, 1.3, 1, 1.3, 1.8, 1.5, 1.8, 1, 1.4, 1.6, 1.1, 0.8, 1.5])
            for c, t in zip(encabezado_h, ["Código", "Novedad", "Fecha de novedad", "Vinculación", "Dependencia", "Grupo de Trabajo", "Cargo", "Grado", "Salario", "Acto Admin.", "F. Acto", "Docs", "Acciones"]):
                c.markdown(f"**{t}**")
            st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
            for _, fh in historial_df.iterrows():
                with st.container():
                    fc = st.columns([1.1, 1.3, 1, 1.3, 1.8, 1.5, 1.8, 1, 1.4, 1.6, 1.1, 0.8, 1.5], vertical_alignment="center")
                    fc[0].write(texto_seguro(fh["codigo_movimiento"]))
                    fc[1].write(texto_seguro(fh["tipo_movimiento"]))
                    fc[2].write(texto_seguro(fh["fecha_posesion"]))
                    fc[3].write(texto_seguro(fh["tipo_vinculacion"]))
                    fc[4].write(texto_seguro(fh["dependencia"]))
                    fc[5].write(texto_seguro(fh.get("grupo_trabajo")) or "—")
                    fc[6].write(texto_seguro(fh["cargo"]))
                    fc[7].write(texto_seguro(fh["grado"]))
                    fc[8].write("—" if pd.isna(fh["asignacion_basica"]) else "$" + f"{float(fh['asignacion_basica']):,.0f}".replace(",", "."))
                    fc[9].write(f"{texto_seguro(fh['tipo_acto_administrativo'])} {texto_seguro(fh['numero_acto_administrativo'])}")
                    fc[10].write(texto_seguro(fh["fecha_acto_administrativo"]) or "—")
                    with fc[11]:
                        conexion = conectar()
                        docs_mov = pd.read_sql_query("SELECT id, nombre_archivo, contenido FROM vinculacion_documentos WHERE vinculacion_id=?", conexion, params=(int(fh["id"]),))
                        conexion.close()
                        if not docs_mov.empty:
                            with st.popover(f"📎 {len(docs_mov)}"):
                                for _, d in docs_mov.iterrows():
                                    st.download_button(f"📥 {d['nombre_archivo']}", data=d["contenido"], file_name=d["nombre_archivo"], key=f"desc_doc_{d['id']}")
                        else:
                            st.write("—")

                    periodo_cerrado = False
                    if fh["fecha_posesion"]:
                        try:
                            fm2 = pd.to_datetime(fh["fecha_posesion"])
                            coincide = periodos_df[
                                (pd.to_datetime(periodos_df["fecha_inicial"]) <= fm2) &
                                (pd.to_datetime(periodos_df["fecha_final"]) >= fm2)
                            ]
                            if not coincide.empty and (coincide["estado"] == "Cerrado").any():
                                periodo_cerrado = True
                        except Exception:
                            pass

                    with fc[12]:
                        ac1, ac2, ac3 = st.columns(3, vertical_alignment="center")
                        with ac1:
                            if st.button("👁️", key=f"ver_mov_{fh['id']}", help="Ver", use_container_width=True):
                                st.session_state["pending_ver_movimiento"] = fh.to_dict()
                                st.rerun()
                        with ac2:
                            if periodo_cerrado:
                                st.button("✏️", key=f"editar_mov_bloqueado_{fh['id']}", help="El periodo está Cerrado, no se puede editar", disabled=True, use_container_width=True)
                            else:
                                if st.button("✏️", key=f"editar_mov_{fh['id']}", help="Editar", use_container_width=True):
                                    st.session_state["pending_cargar_movimiento"] = fh.to_dict()
                                    st.rerun()
                        with ac3:
                            if periodo_cerrado:
                                st.button("🗑️", key=f"eliminar_mov_bloqueado_{fh['id']}", help="El periodo está Cerrado, no se puede eliminar", disabled=True, use_container_width=True)
                            else:
                                if st.button("🗑️", key=f"eliminar_mov_{fh['id']}", help="Eliminar", use_container_width=True):
                                    st.session_state["confirmar_eliminar_movimiento"] = {
                                        "id": int(fh["id"]), "tipo": texto_seguro(fh["tipo_movimiento"]), "fecha": texto_seguro(fh["fecha_posesion"])
                                    }
                                    st.rerun()

        with st.expander("📑 Ver todos los datos de cada novedad"):
            _todo = historial_df.drop(columns=[c for c in ["id"] if c in historial_df.columns]).copy()
            _vacias = [c for c in _todo.columns if _todo[c].map(lambda x: (x is None) or (isinstance(x, float) and pd.isna(x)) or str(x).strip() in ("", "0", "0.0")).all()]
            _todo = _todo.drop(columns=_vacias)
            _orden = [c for c in ["codigo_movimiento", "tipo_movimiento", "fecha_posesion"] if c in _todo.columns]
            _todo = _todo[_orden + [c for c in _todo.columns if c not in _orden]]
            _ren = {"codigo_movimiento": "Código", "tipo_movimiento": "Novedad", "fecha_posesion": "Fecha de novedad"}
            _todo.columns = [_ren.get(c, c.replace("_", " ").capitalize()) for c in _todo.columns]
            st.dataframe(_todo.fillna(""), use_container_width=True, hide_index=True)

    with tab_linea:
        import plotly.graph_objects as go
        _tl = historial_df.dropna(subset=["fecha_posesion"]).copy()
        _tl["_f"] = pd.to_datetime(_tl["fecha_posesion"], errors="coerce")
        _tl = _tl.dropna(subset=["_f"]).sort_values(["_f", "id"]).reset_index(drop=True)
        if _tl.empty:
            st.info("No hay suficientes datos con fecha para construir la línea de tiempo.")
        else:
            _hoy = pd.Timestamp(date.today())
            _intervalos = []
            _retiros = []
            _hitos = []
            _inicio_serv = None
            for _i in range(len(_tl)):
                _r = _tl.iloc[_i]
                _tipo = texto_seguro(_r["tipo_movimiento"])
                _f = _r["_f"]
                _hitos.append({"f": _f, "tipo": _tipo, "cargo": texto_seguro(_r["cargo"]), "cod": texto_seguro(_r.get("codigo_cargo")),
                               "grado": texto_seguro(_r["grado"]), "dep": texto_seguro(_r["dependencia"]),
                               "causal": texto_seguro(_r.get("causal_retiro"))})
                if _tipo == "Retiro":
                    _retiros.append(_f)
                    if _inicio_serv is not None:
                        _intervalos.append((_inicio_serv, _f))
                        _inicio_serv = None
                elif _inicio_serv is None:
                    _inicio_serv = _f
            _vigente = _inicio_serv is not None
            if _vigente:
                _intervalos.append((_inicio_serv, _hoy))

            _dias_anio_tot = {}
            for _a, _b in _intervalos:
                for _y in range(_a.year, _b.year + 1):
                    _ini = max(_a, pd.Timestamp(_y, 1, 1))
                    _fin2 = min(_b, pd.Timestamp(_y, 12, 31))
                    if _fin2 >= _ini:
                        _dias_anio_tot[_y] = _dias_anio_tot.get(_y, 0) + (_fin2 - _ini).days + 1
            _dias_tot = sum(min(v, 365) for v in _dias_anio_tot.values())
            _txt_serv = str(_dias_tot // 365) + " años, " + str((_dias_tot % 365) // 30) + " meses, " + str((_dias_tot % 365) % 30) + " días"
            _tarjetas = [
                ("Fecha de vinculación", _intervalos[0][0].strftime("%d/%m/%Y") if _intervalos else "—", 1),
                ("Fecha de retiro", _retiros[-1].strftime("%d/%m/%Y") if _retiros else "Vigente", 1),
                ("Tiempo de servicio", _txt_serv, 1.6),
            ]
            st.markdown(
                "<div style='display:flex;gap:12px;flex-wrap:wrap;margin-bottom:8px'>" + "".join(
                    "<div style='flex:" + str(p) + ";min-width:150px;border:1px solid rgba(128,128,128,.35);border-radius:8px;padding:6px 12px'>"
                    "<div style='font-size:0.72rem;opacity:.7'>" + et + "</div>"
                    "<div style='font-size:0.92rem;font-weight:600'>" + val + "</div></div>"
                    for et, val, p in _tarjetas) + "</div>", unsafe_allow_html=True)

            # ---- Linea de tiempo de hitos ----
            _colores = {"Ingreso": "#2E75B6", "Reingreso": "#27AE60", "Retiro": "#C0392B"}
            _paleta = ["#8E44AD", "#E67E22", "#16A085", "#7F8C8D", "#D4AC0D", "#2C3E50"]
            for _h in _hitos:
                if _h["tipo"] not in _colores:
                    _colores[_h["tipo"]] = _paleta[(len(_colores) - 3) % len(_paleta)]

            _fechas = [h["f"] for h in _hitos] + [b for _, b in _intervalos]
            _f_min, _f_max = min(_fechas), max(_fechas)
            _span = max((_f_max - _f_min).days, 30)
            _pad = pd.Timedelta(days=max(25, int(_span * 0.14)))
            _niveles = [0.6, -0.6, 1.3, -1.3]
            _n = len(_hitos)
            _tope = (0.6 if _n <= 2 else 1.3) + 0.95

            fig = go.Figure()
            for _a, _b in _intervalos:
                fig.add_trace(go.Scatter(x=[_a, _b], y=[0, 0], mode="lines", line=dict(width=10, color="rgba(46,117,182,0.55)"),
                                         hoverinfo="skip", showlegend=False))
            for _k, _h in enumerate(_hitos):
                _y = _niveles[_k % 4]
                _col = _colores[_h["tipo"]]
                _fecha_txt = _h["f"].strftime("%d/%m/%Y")
                _l = ["<b>" + _h["tipo"] + "</b>", _fecha_txt]
                if _h["tipo"] == "Retiro":
                    if _h["causal"]:
                        _l.append(_h["causal"][:38] + ("…" if len(_h["causal"]) > 38 else ""))
                else:
                    if _h["cargo"]:
                        _l.append(_h["cargo"][:30] + ("…" if len(_h["cargo"]) > 30 else ""))
                    _cg = ("Código " + _h["cod"] if _h["cod"] else "") + (" · " if _h["cod"] and _h["grado"] else "") + ("Grado " + _h["grado"] if _h["grado"] else "")
                    if _cg:
                        _l.append(_cg)
                _hover = "<br>".join(_l) + ("<br>" + _h["dep"] if _h["dep"] else "")
                fig.add_trace(go.Scatter(x=[_h["f"], _h["f"]], y=[0, _y], mode="lines", line=dict(width=1.5, color="rgba(128,128,128,0.7)"),
                                         hoverinfo="skip", showlegend=False))
                fig.add_trace(go.Scatter(x=[_h["f"]], y=[0], mode="markers", marker=dict(size=18, color=_col, line=dict(width=3, color="white")),
                                         hovertext=_hover, hoverinfo="text", showlegend=False))
                fig.add_trace(go.Scatter(x=[_h["f"]], y=[_y], mode="text", text=["<br>".join(_l)],
                                         textposition="top center" if _y > 0 else "bottom center",
                                         textfont=dict(size=12, color=_col), hoverinfo="skip", showlegend=False))
            if _vigente:
                fig.add_trace(go.Scatter(x=[_hoy], y=[0], mode="markers+text", text=["Hoy"], textposition="bottom center",
                                         marker=dict(size=10, symbol="diamond", color="#7F8C8D"), hoverinfo="skip", showlegend=False))
            _dt, _fmt = ("M12", "%Y") if _span > 1100 else (("M6", "%b %Y") if _span > 400 else (("M2", "%b %Y") if _span > 150 else ("M1", "%b %Y")))
            fig.update_xaxes(range=[_f_min - _pad, _f_max + _pad], dtick=_dt, tickformat=_fmt, showgrid=True, title="")
            fig.update_yaxes(range=[-_tope, _tope], visible=False)
            fig.update_layout(height=300 if _n <= 2 else 430, margin=dict(t=10, b=30, l=10, r=10))
            st.plotly_chart(fig, use_container_width=True)

            # ---- Dias de servicio por anio ----
            _por_anio = {}
            for _a, _b in _intervalos:
                for _y in range(_a.year, _b.year + 1):
                    _ini = max(_a, pd.Timestamp(_y, 1, 1))
                    _fin2 = min(_b, pd.Timestamp(_y, 12, 31))
                    if _fin2 >= _ini:
                        _por_anio[_y] = _por_anio.get(_y, 0) + (_fin2 - _ini).days + 1
            if _por_anio:
                st.markdown("**Días de servicio por año**")
                _df_anio = pd.DataFrame({"Año": [str(k) for k in sorted(_por_anio)],
                                         "Días de servicio": [min(_por_anio[k], 365) for k in sorted(_por_anio)]})
                _pal_b = ["#2E75B6", "#27AE60", "#E67E22", "#8E44AD", "#16A085", "#D4AC0D", "#C0392B", "#2C3E50"]
                fig2 = go.Figure(go.Bar(x=_df_anio["Año"], y=_df_anio["Días de servicio"],
                                        text=[str(v) + " días" for v in _df_anio["Días de servicio"]], textposition="outside", textfont=dict(size=10), constraintext="none",
                                        marker_color=[_pal_b[i % len(_pal_b)] for i in range(len(_df_anio))], width=0.35,
                                        hovertemplate="%{x}: %{y} días<extra></extra>"))
                fig2.update_xaxes(type="category", title="", domain=[0, min(1.0, max(0.4, len(_df_anio) * 78 / 900))])
                fig2.update_yaxes(title="Días", range=[0, 400])
                fig2.update_layout(height=380, margin=dict(t=20, b=30))
                st.plotly_chart(fig2, use_container_width=True)
