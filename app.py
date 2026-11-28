import os as _os_tz, time as _time_tz
_os_tz.environ["TZ"] = "America/Bogota"
if hasattr(_time_tz, "tzset"):
    _time_tz.tzset()
import io
import streamlit as st
import sel_vacio  # listas desplegables vacías
import permisos_ui
import sqlite3
import uuid
from datetime import datetime

st.set_page_config(page_title="SIGEN - Nómina Pública", layout="wide")
import estilo
import inicio
estilo.aplicar_estilo()

import seguridad as _seg


def conectar():
    return sqlite3.connect("sigen.db")

if "usuario_autenticado" not in st.session_state:
    st.session_state.usuario_autenticado = None

if st.session_state.usuario_autenticado is None:
    token_url = st.query_params.get("token")
    if token_url:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute("SELECT correo, nombre, rol, entidad, last_activity FROM sesiones WHERE token=?", (token_url,))
        resultado = cursor.fetchone()
        if resultado:
            minutos_inactivo = 999
            if resultado[4]:
                try:
                    ultima_actividad = datetime.strptime(resultado[4], "%Y-%m-%d %H:%M:%S")
                    minutos_inactivo = (datetime.now() - ultima_actividad).total_seconds() / 60
                except Exception:
                    minutos_inactivo = 999

            if minutos_inactivo > 5:
                cursor.execute("DELETE FROM sesiones WHERE token=?", (token_url,))
                conexion.commit()
                conexion.close()
                st.query_params.clear()
            else:
                cursor.execute("UPDATE sesiones SET last_activity=datetime('now') WHERE token=?", (token_url,))
                conexion.commit()
                conexion.close()
                st.session_state.usuario_autenticado = {
                    "correo": resultado[0], "nombre": resultado[1], "rol": resultado[2], "entidad": resultado[3]
                }
                st.session_state.session_token = token_url
        else:
            conexion.close()


# ---------- Doble verificación (TOTP: Google / Microsoft Authenticator) ----------
def _totp_columnas():
    con = conectar()
    cols = [r[1] for r in con.execute("PRAGMA table_info(usuarios)")]
    if "totp_secret" not in cols:
        con.execute("ALTER TABLE usuarios ADD COLUMN totp_secret TEXT")
    if "totp_activo" not in cols:
        con.execute("ALTER TABLE usuarios ADD COLUMN totp_activo INTEGER DEFAULT 0")
    con.commit()
    con.close()


def _iniciar_sesion(p):
    token = str(uuid.uuid4())
    con = conectar()
    con.execute("INSERT INTO sesiones (token, correo, nombre, rol, entidad, fecha_creacion, last_activity) "
                "VALUES (?, ?, ?, ?, ?, datetime('now'), datetime('now'))",
                (token, p["correo"], p["nombre"], p["rol"], p["entidad"]))
    con.commit()
    con.close()
    for k in ("_2fa_pendiente", "_2fa_secreto_nuevo", "_2fa_intentos"):
        st.session_state.pop(k, None)
    st.session_state.usuario_autenticado = {"correo": p["correo"], "nombre": p["nombre"], "rol": p["rol"], "entidad": p["entidad"]}
    st.session_state.session_token = token
    st.query_params["token"] = token
    st.rerun()


def _cancelar_2fa():
    for k in ("_2fa_pendiente", "_2fa_secreto_nuevo", "_2fa_intentos"):
        st.session_state.pop(k, None)


def _paso_2fa():
    p = st.session_state["_2fa_pendiente"]
    c1, c2, c3 = st.columns([1, 1, 1])
    with c2:
        st.markdown("#### Verificación en dos pasos")
        try:
            import pyotp
            import qrcode
        except Exception:
            st.error("Falta instalar las librerías de la doble verificación (pyotp y qrcode). Ejecute: pip install pyotp qrcode[pil]")
            st.button("Volver", on_click=_cancelar_2fa, key="_2fa_volver_err")
            return
        _totp_columnas()
        con = conectar()
        fila = con.execute("SELECT totp_secret, totp_activo FROM usuarios WHERE correo=?", (p["correo"],)).fetchone()
        con.close()
        secreto, activo = (fila[0], fila[1]) if fila else (None, 0)
        enrolando = not (activo and secreto)
        if enrolando:
            secreto = st.session_state.get("_2fa_secreto_nuevo")
            if not secreto:
                secreto = pyotp.random_base32()
                st.session_state["_2fa_secreto_nuevo"] = secreto
            uri = pyotp.TOTP(secreto).provisioning_uri(name=p["correo"], issuer_name="SIGEN")
            buf = io.BytesIO()
            qrcode.make(uri).save(buf, format="PNG")
            st.caption("Primera vez: escanee este código QR con Google Authenticator o Microsoft Authenticator y escriba el código de 6 dígitos que le muestra.")
            st.image(buf.getvalue(), width=220)
            st.caption("Si no puede escanear, escriba esta clave en la aplicación:")
            st.code(secreto)
        else:
            st.caption("Escriba el código de 6 dígitos que muestra su aplicación autenticadora.")
        codigo = st.text_input("Código de verificación", max_chars=6, key="_2fa_codigo")
        if st.button("Verificar", type="primary", use_container_width=True, key="_2fa_ok"):
            n = st.session_state.get("_2fa_intentos", 0)
            if pyotp.TOTP(secreto).verify((codigo or "").strip(), valid_window=1):
                if enrolando:
                    con = conectar()
                    con.execute("UPDATE usuarios SET totp_secret=?, totp_activo=1 WHERE correo=?", (secreto, p["correo"]))
                    con.commit()
                    con.close()
                _iniciar_sesion(p)
            else:
                n += 1
                st.session_state["_2fa_intentos"] = n
                if n >= 5:
                    _cancelar_2fa()
                    st.session_state["_2fa_bloqueo"] = True
                    st.rerun()
                st.error("Código incorrecto. Intentos restantes: %d" % (5 - n))
        st.button("⬅️ Cancelar", on_click=_cancelar_2fa, use_container_width=True, key="_2fa_cancelar")



# Fondo azul de la página de acceso (el mismo degradado del menú). False = fondo claro de antes (#F4F7FB).
LOGIN_AZUL = True


def pagina_login():
    if LOGIN_AZUL:
        st.markdown(
            "<style>"
            ".stApp{background:linear-gradient(180deg,#11386A 0%,#0C2D58 55%,#08213F 100%) !important;}"
            ".stApp h1,.stApp h4{color:#FFFFFF !important;}"
            "[data-testid='stWidgetLabel'] p,[data-testid='stCaptionContainer'] p{color:#E6EEF9 !important;}"
            "[data-stale='true'],.stale-element,[data-testid='stAppViewBlockContainer'] [data-stale='true']{opacity:0 !important;transition:none !important;}"
            "</style>", unsafe_allow_html=True)
    st.markdown("<h1 style='text-align:center;'>🏛️ SIGEN</h1>", unsafe_allow_html=True)
    st.markdown("<h4 style='text-align:center;'>Sistema de Información General de Nómina</h4>", unsafe_allow_html=True)
    if st.session_state.get("_2fa_bloqueo"):
        st.error("Demasiados códigos incorrectos. Ingrese de nuevo su usuario y clave.")
        st.session_state.pop("_2fa_bloqueo", None)
    if st.session_state.get("_2fa_pendiente"):
        _paso_2fa()
        return

    if "mostrar_recuperar" not in st.session_state:
        st.session_state.mostrar_recuperar = False
    if "usuario_verificado_recuperar" not in st.session_state:
        st.session_state.usuario_verificado_recuperar = False

    col1, col2, col3 = st.columns([1, 1, 1])
    with col2:
        if not st.session_state.mostrar_recuperar:
            entidad = st.text_input("Entidad", key="login_entidad")
            usuario = st.text_input("Usuario (correo)", key="login_usuario")
            clave = st.text_input("Clave", type="password", key="login_clave")

            if st.button("Acceder", use_container_width=True):
                conexion = conectar()
                cursor = conexion.cursor()
                cursor.execute("SELECT correo, nombre, rol, clave FROM usuarios WHERE correo=? AND estado='Activo'", (usuario,))
                resultado = cursor.fetchone()
                if resultado and not _seg.verificar_clave(clave, resultado[3]):
                    resultado = None
                elif resultado and not _seg.es_hash(resultado[3]):
                    cursor.execute("UPDATE usuarios SET clave=? WHERE correo=?", (_seg.hash_clave(clave), resultado[0]))
                    conexion.commit()
                if resultado:
                    resultado = resultado[:3]
                if resultado:
                    conexion.close()
                    _pend = {"correo": resultado[0], "nombre": resultado[1], "rol": resultado[2], "entidad": entidad}
                    if str(_pend["rol"]).strip().lower() == "consulta":
                        _iniciar_sesion(_pend)  # el usuario de consulta (solo lectura) entra sin segundo paso
                    st.session_state["_2fa_pendiente"] = _pend
                    st.rerun()
                else:
                    conexion.close()
                    st.error("⚠️ Usuario o clave incorrectos, o el usuario está inactivo.")

            if st.button("¿Olvidaste tu contraseña?", use_container_width=True):
                st.session_state.mostrar_recuperar = True
                st.rerun()

        else:
            st.markdown("#### 🔑 Recuperar Contraseña")
            st.caption("Ingresa tu correo y cédula registrados para poder definir una nueva clave.")
            r_correo = st.text_input("Correo Electrónico", key="rec_correo")
            r_cedula = st.text_input("Cédula", key="rec_cedula")

            if not st.session_state.usuario_verificado_recuperar:
                if st.button("Verificar", use_container_width=True):
                    conexion = conectar()
                    cursor = conexion.cursor()
                    cursor.execute("SELECT id FROM usuarios WHERE correo=? AND cedula=?", (r_correo, r_cedula))
                    existe = cursor.fetchone()
                    conexion.close()
                    if existe:
                        st.session_state.usuario_verificado_recuperar = True
                        st.rerun()
                    else:
                        st.error("⚠️ No se encontró un usuario con ese correo y cédula.")
            else:
                nueva_clave = st.text_input("Nueva Clave", type="password", key="rec_nueva_clave")
                confirmar_clave = st.text_input("Confirmar Nueva Clave", type="password", key="rec_confirmar_clave")
                if st.button("Restablecer Contraseña", use_container_width=True):
                    if nueva_clave and nueva_clave == confirmar_clave:
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("UPDATE usuarios SET clave=? WHERE correo=? AND cedula=?",
                                       (_seg.hash_clave(nueva_clave), r_correo, r_cedula))
                        conexion.commit()
                        conexion.close()
                        st.success("✅ Contraseña actualizada. Ya puedes iniciar sesión.")
                        st.session_state.mostrar_recuperar = False
                        st.session_state.usuario_verificado_recuperar = False
                        st.rerun()
                    else:
                        st.warning("⚠️ Las contraseñas no coinciden.")

            if st.button("⬅️ Volver al inicio de sesión", use_container_width=True):
                st.session_state.mostrar_recuperar = False
                st.session_state.usuario_verificado_recuperar = False
                st.rerun()


usuarios_pg = st.Page("pages/Usuarios.py", title="Usuarios", icon="👥")
copias_pg = st.Page("pages/Copias_Seguridad.py", title="Copias de seguridad", icon="💾", url_path="copias-seguridad")
planta_pg = st.Page("pages/Planta.py", title="Planta de Personal", icon="🏢")
salarios_pg = st.Page("pages/Salarios.py", title="Salarios", icon="💰")
mes_pg = st.Page("pages/Mes_a_Liquidar.py", title="Mes a Liquidar", icon="📅")
dependencias_pg = st.Page("pages/Dependencias.py", title="Dependencias", icon="🏛️")
entidad_pg = st.Page("pages/Entidad.py", title="Info. de la Entidad", icon="🏢")
grupos_pg = st.Page("pages/Grupos_Trabajo.py", title="Grupos de Trabajo", icon="👥")
parametros_nomina_pg = st.Page("pages/Parametros_Nomina.py", title="Parámetros de Nómina", icon="⚙️")
terceros_pg = st.Page("pages/Terceros.py", title="Terceros", icon="🏦")
parametros_pila_pg = st.Page("pages/Parametros_PILA.py", title="Parámetros PILA", icon="🧾")
conceptos_nov_pg = st.Page("pages/Conceptos_Novedades.py", title="Conceptos de Novedades", icon="🧩")
conceptos_nomina_pg = st.Page("pages/Conceptos_Nomina.py", title="Conceptos de Nómina", icon="🧮")
liquidacion_pg = st.Page("pages/Liquidacion.py", title="Liquidación", icon="🧾")
borrar_liq_pg = st.Page("pages/Borrar_Liquidacion.py", title="Borrar Liquidación", icon="🗑️")
cerrar_liq_pg = st.Page("pages/Cerrar_Liquidacion.py", title="Cerrar Liquidación", icon="🔒")
datos_basicos = st.Page("pages/1_Datos_Basicos.py", title="Empleados", icon="🧑‍💼")
vinculacion_pg = st.Page("pages/Movimiento_Personal.py", title="Movimiento del Personal", icon="📌")
novedades = st.Page("pages/2_Novedades_de_Nomina.py", title="Novedades de Nómina", icon="🗓️")
reportes_pg = st.Page("pages/Reportes.py", title="Reportes Nómina", icon="📊")
reportes_integ_pg = st.Page("pages/Reportes_Integracion.py", title="Reportes Integración", icon="🔗")
integ_param_pg = st.Page("pages/Integracion_Parametros.py", title="Parámetros Integración ERP", icon="🔗")
festivos_pg = st.Page("pages/Festivos.py", title="Festivos", icon="📆")
cdp_pg = st.Page("pages/Control_CDP.py", title="Control de CDP", icon="💰", url_path="control_cdp")
PAG = {"cdp": cdp_pg, "empleados": datos_basicos, "novedades": novedades, "liquidacion": liquidacion_pg, "reportes": reportes_pg,
       "config": parametros_nomina_pg, "mes": mes_pg}


def pagina_inicio():
    inicio.mostrar(PAG)


inicio_pg = st.Page(pagina_inicio, title="Inicio", icon="🏠", url_path="inicio", default=True)
login_pg = st.Page(pagina_login, title="Acceso", icon="🔐")

if st.session_state.usuario_autenticado is None:
    pagina_actual = st.navigation([login_pg], position="hidden")
else:
    col_titulo, col_usuario, col_salir = st.columns([4, 2.6, 1.1], vertical_alignment="center")
    with col_titulo:
        estilo.encabezado(st.session_state.usuario_autenticado)
    with col_usuario:
        st.markdown(estilo.usuario_html(st.session_state.usuario_autenticado), unsafe_allow_html=True)
    with col_salir:
        if st.button("Cerrar sesión"):
            token_actual = st.query_params.get("token")
            if token_actual:
                conexion = conectar()
                cursor = conexion.cursor()
                cursor.execute("DELETE FROM sesiones WHERE token=?", (token_actual,))
                conexion.commit()
                conexion.close()
            st.session_state.usuario_autenticado = None
            st.query_params.clear()
            st.rerun()

    estilo.lema_lateral()
    pagina_actual = st.navigation({
        "": [inicio_pg],
        "Parametrización": [usuarios_pg, copias_pg, planta_pg, salarios_pg, mes_pg, dependencias_pg, grupos_pg, parametros_nomina_pg, conceptos_nomina_pg, entidad_pg, terceros_pg, parametros_pila_pg, conceptos_nov_pg, integ_param_pg, festivos_pg],
        "Gestión": [datos_basicos, vinculacion_pg, novedades],
        "Liquidación": [liquidacion_pg, borrar_liq_pg, cerrar_liq_pg],
        "Reportes": [reportes_pg, reportes_integ_pg, cdp_pg],
        "Consulta de integración": [st.Page("pages/Lotes_Aprobados.py", title="Lotes aprobados", icon="✅", url_path="lotes-aprobados")],
        "Financiera (simulado)": [st.Page("pages/Financiera_Simulado.py", title="Financiera (simulado)", icon="🏦", url_path="financiera")],
    }, expanded=True)     

if st.session_state.usuario_autenticado is not None and st.session_state.get("session_token"):
    conexion = conectar()
    cursor = conexion.cursor()
    cursor.execute("UPDATE sesiones SET last_activity=datetime('now') WHERE token=?", (st.session_state.session_token,))
    conexion.commit()
    conexion.close()
    st.query_params["token"] = st.session_state.session_token

from calendario_es import calendarios_en_espanol
calendarios_en_espanol()

pagina_actual.run()