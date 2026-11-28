import streamlit as st
import sqlite3
import pandas as pd
from datetime import date, timedelta
from io import BytesIO
import holidays

class _FestivosCO:
    """Festivos de Colombia: usa la tabla 'festivos' (pantalla Festivos) y, si el año no está en la tabla, el calendario automático."""
    def __init__(self):
        self._lib = holidays.CO()
        self._tabla = {}
        try:
            _c = sqlite3.connect("sigen.db")
            for (_f,) in _c.execute("SELECT fecha FROM festivos"):
                self._tabla.setdefault(str(_f)[:4], set()).add(str(_f)[:10])
            _c.close()
        except Exception:
            pass

    def __contains__(self, f):
        _anio = str(f.year)
        if _anio in self._tabla:
            return f.strftime("%Y-%m-%d") in self._tabla[_anio]
        return f in self._lib


co_holidays = _FestivosCO()

def conectar():
    return sqlite3.connect("sigen.db")

def limpiar_numeros_session():
    claves_float = ["np_porcentaje", "np_valor_base"]
    claves_dinero = ["np_valor", "np_monto_embargar", "np_valor_descontar_manual"]
    claves_int = ["np_cuotas", "np_cuotas_pagadas"]
    for clave in claves_float:
        valor = st.session_state.get(clave)
        if isinstance(valor, str):
            limpio = valor.replace("%", "").replace("$", "").strip()
            try:
                st.session_state[clave] = float(limpio) if limpio else 0.0
            except ValueError:
                st.session_state[clave] = 0.0
    for clave in claves_dinero:
        valor = st.session_state.get(clave)
        if isinstance(valor, str):
            limpio = valor.replace("$", "").replace(".", "").strip()
            try:
                st.session_state[clave] = float(limpio) if limpio else 0.0
            except ValueError:
                st.session_state[clave] = 0.0
    for clave in claves_int:
        valor = st.session_state.get(clave)
        if isinstance(valor, str):
            limpio = valor.strip()
            try:
                st.session_state[clave] = int(float(limpio)) if limpio else 0
            except ValueError:
                st.session_state[clave] = 0

def formatear_valor(v):
    try:
        return f"{v:,.0f}".replace(",", ".")
    except Exception:
        return str(v)
    
def texto_seguro(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    return str(valor)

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
    st.download_button("📥 Exportar a Excel", data=buffer, file_name=f"{nombre}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

def es_dia_habil(f):
    return f.weekday() < 5 and f not in co_holidays

def siguiente_dia_habil(f):
    siguiente = f + timedelta(days=1)
    while not es_dia_habil(siguiente):
        siguiente += timedelta(days=1)
    return siguiente

def sumar_dias_habiles(fecha_inicio, cantidad):
    if cantidad <= 0:
        return fecha_inicio
    contador = 0
    actual = fecha_inicio
    while True:
        if es_dia_habil(actual):
            contador += 1
            if contador >= cantidad:
                return actual
        actual += timedelta(days=1)

def contar_dias_habiles_entre(inicio, fin):
    if fin < inicio:
        return 0
    total = 0
    actual = inicio
    while actual <= fin:
        if es_dia_habil(actual):
            total += 1
        actual += timedelta(days=1)
    return total

def calcular_periodos_vacaciones(cedula, fecha_ingreso_str):
    if not fecha_ingreso_str:
        return []
    try:
        fecha_ingreso = pd.to_datetime(fecha_ingreso_str).date()
    except Exception:
        return []

    hoy = date.today()
    periodos = []
    n = 1
    while True:
        try:
            inicio = fecha_ingreso.replace(year=fecha_ingreso.year + (n - 1))
        except ValueError:
            inicio = fecha_ingreso.replace(month=2, day=28, year=fecha_ingreso.year + (n - 1))
        try:
            aniversario_siguiente = fecha_ingreso.replace(year=fecha_ingreso.year + n)
        except ValueError:
            aniversario_siguiente = fecha_ingreso.replace(month=2, day=28, year=fecha_ingreso.year + n)

        if aniversario_siguiente > hoy:
            break
        fin = aniversario_siguiente - timedelta(days=1)
        periodos.append({"periodo": n, "fecha_inicio": inicio, "fecha_fin": fin, "dias_generados": 15})
        n += 1

    conexion = conectar()
    tomados_df = pd.read_sql_query(
        "SELECT dias FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones','Reanudar Vacaciones')",
        conexion, params=(cedula,))
    devueltos_df = pd.read_sql_query(
        "SELECT dias FROM vacaciones WHERE cedula=? AND subtipo IN ('Aplazar Vacaciones','Interrumpir Vacaciones')",
        conexion, params=(cedula,))
    conexion.close()

    total_tomados = int(tomados_df["dias"].sum()) if not tomados_df.empty else 0
    total_devueltos = int(devueltos_df["dias"].sum()) if not devueltos_df.empty else 0
    consumo_neto = max(0, total_tomados - total_devueltos)

    restante = consumo_neto
    for p in periodos:
        consumir = min(p["dias_generados"], restante)
        p["dias_disfrutados"] = consumir
        p["dias_pendientes"] = p["dias_generados"] - consumir
        restante -= consumir

    return periodos


def asignar_periodo_causado(periodos, df_disfrutes):
    mapa = {}
    disponibles = [dict(p) for p in periodos]
    for p in disponibles:
        p["restante"] = p["dias_generados"]
    for _, row in df_disfrutes.sort_values("id").iterrows():
        dias_row = int(row["dias"] or 0)
        fechas_inicio_involucradas = []
        fechas_fin_involucradas = []
        for p in disponibles:
            if dias_row <= 0:
                break
            if p["restante"] > 0:
                tomar = min(p["restante"], dias_row)
                p["restante"] -= tomar
                dias_row -= tomar
                fechas_inicio_involucradas.append(p["fecha_inicio"])
                fechas_fin_involucradas.append(p["fecha_fin"])
        if fechas_inicio_involucradas:
            mapa[row["id"]] = (min(fechas_inicio_involucradas), max(fechas_fin_involucradas))
        else:
            mapa[row["id"]] = (None, None)
    return mapa

st.markdown("""
<style>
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
</style>
""", unsafe_allow_html=True)

st.title("🗓️ Novedades de Nómina")

conexion = conectar()
servidores_df = pd.read_sql_query("SELECT cedula, nombres, apellidos, fecha_ingreso FROM servidores", conexion)
conexion.close()

if servidores_df.empty:
    st.warning("⚠️ No hay servidores registrados. Ve primero a la pantalla de Empleados.")
    st.stop()

servidores_df["etiqueta"] = servidores_df["cedula"] + " - " + servidores_df["nombres"] + " " + servidores_df["apellidos"]
limpiar_numeros_session()
conexion = conectar()
periodos_df = pd.read_sql_query("SELECT fecha_inicial, fecha_final, estado FROM mes_liquidar", conexion)
cie10_df = pd.read_sql_query("SELECT codigo, descripcion FROM cie10_catalogo", conexion)
conexion.close()

def validar_periodo_abierto(fecha_val):
    if not fecha_val:
        return None
    fm = pd.Timestamp(fecha_val)
    cubre = periodos_df[
        (pd.to_datetime(periodos_df["fecha_inicial"]) <= fm) &
        (pd.to_datetime(periodos_df["fecha_final"]) >= fm)
    ]
    if cubre.empty:
        return "La fecha es inferior al periodo que se está liquidando. Registre una fecha que se encuentre en el mismo periodo."
    if not (cubre["estado"] == "Abierto").any():
        return "La fecha es inferior al periodo que se está liquidando. Registre una fecha que se encuentre en el mismo periodo."
    return None

lista_acto_administrativo = ["", "No aplica", "Resolución", "Decreto", "Oficio", "Libranza", "Acta", "Acuerdo", "Otro"]

subtipos_ausencia = {
    "Incapacidad": ["Incapacidad General", "Accidente de Trabajo", "Enfermedad Laboral", "Licencia de Maternidad", "Licencia de Paternidad"],
    "Licencia Remunerada": ["Licencia de Luto", "Calamidad Doméstica"],
    "Licencia No Remunerada": ["Licencia No Remunerada Ordinaria"],
    "Permiso": ["Permiso Remunerado", "Permiso Académico", "Permiso Sindical"],
    "Comisión": ["Comisión de Servicios", "Comisión de Estudios"],
    "Suspensión": ["Suspensión Disciplinaria", "Suspensión Provisional", "Otra Suspensión"],
}
tipos_con_prorroga = ["Incapacidad"]
LICENCIAS_MP = ("Licencia de Maternidad", "Licencia de Paternidad")

conceptos_periodicos = [
    "Libranza", "Prima Técnica Salarial", "Prima Técnica No Salarial",
    "Prima de Coordinación", "Aporte Adicional", "Aporte Estatutario", "Aporte",
    "Cuota Sindical", "Embargo", "Póliza Exequial", "Plan de Salud",
    "Plan Funerario Vital Coopminprosoc", "Plan Funerario Prever Coopminprosoc",
    "Plan Funerario EMI Coopminprosoc", "Plan Funerario Recordar Coopminprosoc", "Plan Funerario Olivos Coopminprosoc",
    "Ahorro Programado FAVI", "Aportes FAVI", "Cuota Solidaridad FAVI", "Bingo Solidario FAVI",
    "Aportes Cosalud", "Proexequial Family", "Proexequial Manager",
    "Proexequial Premium + Mascota", "Proexequial VIP",
    "Plan Colectivo Emermedica", "Plan Colectivo Inclusión Emermedica", "Retención Voluntaria",
]
_GRUPOS_BASE = {
    "Libranza": "Libranza", "Prima Técnica Salarial": "Prima", "Prima Técnica No Salarial": "Prima",
    "Prima de Coordinación": "Prima", "Aporte Adicional": "Aporte a cooperativa", "Aporte Estatutario": "Aporte a cooperativa",
    "Aporte": "Aporte a cooperativa", "Cuota Sindical": "Cuota sindical", "Embargo": "Embargo",
    "Póliza Exequial": "Póliza exequial", "Plan de Salud": "Plan de salud",
    "Retención Voluntaria": "Retención voluntaria",
}


def _tabla_conceptos_nov():
    try:
        _con = conectar()
        _df = pd.read_sql_query("SELECT nombre, grupo, estado FROM conceptos_novedades ORDER BY id", _con)
        _con.close()
        return _df
    except Exception:
        return pd.DataFrame(columns=["nombre", "grupo", "estado"])


def _conceptos_activos(base):
    _df = _tabla_conceptos_nov()
    if _df.empty:
        lista = list(base)
    else:
        lista = [str(r["nombre"]) for _, r in _df.iterrows() if str(r["estado"]) != "Inactivo"]
    actual = st.session_state.get("np_concepto")
    if actual and actual not in lista:
        lista.append(actual)
    return lista


def _grupo_concepto(nombre):
    _df = _tabla_conceptos_nov()
    _f = _df[_df["nombre"] == nombre]
    if not _f.empty and str(_f.iloc[0]["grupo"]).strip():
        return str(_f.iloc[0]["grupo"])
    return _GRUPOS_BASE.get(nombre, "Descuento general" if nombre else "")


def _nombres_terceros():
    try:
        _con = conectar()
        _df = pd.read_sql_query("SELECT nombre FROM terceros ORDER BY nombre", _con)
        _con.close()
        return [str(x) for x in _df["nombre"].tolist() if str(x).strip()]
    except Exception:
        return []


def _op_terceros(clave):
    ops = [""] + _nombres_terceros()
    actual = st.session_state.get(clave)
    if actual and actual not in ops:
        ops.append(actual)
    return ops


lista_bancos_cooperativas = ["Bancolombia", "Banco de Bogotá", "Davivienda", "BBVA Colombia", "Banco de Occidente",
    "Banco Popular", "Banco AV Villas", "Banco Caja Social", "Banco Agrario de Colombia", "Scotiabank Colpatria",
    "Itaú Colombia", "Banco GNB Sudameris", "Banco Falabella", "Banco Pichincha", "Banco W", "Banco Serfinanza",
    "Cotrafa", "Coopminprosoc","FAVI","Coomeva", "Confiar Cooperativa Financiera", "JFK Cooperativa Financiera",
    "Cooperativa Financiera de Antioquia", "Fincomercio", "Coofinep", "Codesarrollo",
    "Capital & Soluciones", "Capital & Soluciones (Fideicomiso Master Trust)", "Compensar", "Cosalud"]
lista_entidades_exequial = ["Coopminprosoc","FAVI","Los Olivos", "Jardines de la Colina", "San Jorge Servicios Exequiales", "Coomeva Exequial", "Recordar", "Otro"]
lista_planes_salud = ["Colsanitas Medicina Prepagada", "Sura Medicina Prepagada", "Colmédica Medicina Prepagada",
    "Coomeva Medicina Prepagada", "Cafesalud Medicina Prepagada", "Medplus Medicina Prepagada", "Emermédica"]
lista_fueros_sindicales = ["Asoness", "Sintraestatal", "Fenaltrase", "Sintrasalud", "Utradec", "Fecode", "Otro"]
lista_tipos_embargo = ["Embargo Judicial", "Embargo de Alimentos", "Embargo Coactivo", "Embargo Fiscal", "Otro"]
lista_juzgados = ["", "Juzgado Civil Municipal", "Juzgado Civil del Circuito", "Juzgado Laboral del Circuito",
    "Juzgado de Familia", "Juzgado Penal Municipal", "Juzgado Administrativo", "Otro"]
niveles_altos_prima_tecnica = ["Directivo", "Asesor"]
niveles_bajos_prima_coordinacion = ["Profesional", "Técnico", "Auxiliar"]
mapa_prefijo_novedad = {
    "Libranza": "LIB", "Prima Técnica Salarial": "PTS", "Prima Técnica No Salarial": "PTN",
    "Prima de Coordinación": "PDC", "Aporte a Cooperativa": "COOP", "Cuota Sindical": "SIND",
    "Embargo": "EMB", "Póliza Exequial": "POL", "Plan de Salud": "SAL", "Otro Descuento Periódico": "OTR",
    "Retención Voluntaria": "RETV",
}

tabs = st.tabs(["🩺 Ausencias Laborales", "🏖️ Vacaciones", "🔁 Novedades Periódicas", "🧾 Información Tributaria"])

# =========================================================
# PESTAÑA 1: AUSENCIAS LABORALES
# =========================================================
with tabs[0]:
    if "vista_ausencia" not in st.session_state:
        st.session_state["vista_ausencia"] = "lista"
    if "editando_ausencia_id" not in st.session_state:
        st.session_state["editando_ausencia_id"] = None

    lista_medicina_prepagada = ["Colsanitas Medicina Prepagada", "Sura Medicina Prepagada",
        "Colmédica Medicina Prepagada", "Coomeva Medicina Prepagada", "Cafesalud Medicina Prepagada",
        "Medplus Medicina Prepagada", "Emermédica"]
    conexion = conectar()
    eps_entidad_df = pd.read_sql_query("SELECT nombre FROM catalogos_prestadores WHERE tipo='EPS'", conexion)
    conexion.close()
    opciones_entidad_expide = [""] + sorted(eps_entidad_df["nombre"].unique().tolist()) + lista_medicina_prepagada + ["Otro"]

    def limpiar_campos_ausencia():
        for k in ["aus_tipo", "aus_subtipo", "aus_prorroga", "aus_incapacidad_prorroga_de", "aus_cie10", "aus_entidad", "aus_entidad_otro",
                  "aus_num_inc", "aus_fr_ini", "aus_fr_fin", "aus_num_dias_real", "combo_ant_aus_dias",
                  "aus_fl_ini", "aus_fl_fin", "aus_num_dias_liq", "combo_ant_aus_dias_liq",
                  "aus_tipo_acto", "aus_num_acto", "aus_fecha_acto", "aus_motivo", "aus_fr_fin_edit", "aus_cie10_na"]:
            if k in st.session_state:
                del st.session_state[k]

    st.markdown("##### 🔍 Selecciona el Servidor Público")
    seleccion = st.selectbox("Buscar por cédula, nombre o apellido", [""] + list(servidores_df["etiqueta"]), key="sel_ausencia")

    if not seleccion:
        st.info("👆 Selecciona un servidor público para registrar o consultar sus ausencias.")
    else:
        def _volver_busq_aus():
            limpiar_campos_ausencia()
            st.session_state["vista_ausencia"] = "lista"
            st.session_state["editando_ausencia_id"] = None
            st.session_state["sel_ausencia"] = ""

        st.button("⬅️ Volver a la búsqueda", on_click=_volver_busq_aus, key="volver_ausencias")
        cedula_sel = seleccion.split(" - ")[0]

        if st.session_state.get("mensaje_exito_ausencia"):
            st.success(st.session_state.pop("mensaje_exito_ausencia"))

        # -------- VISTA LISTA --------
        if st.session_state["vista_ausencia"] == "lista":
            if st.button("➕ Nueva Ausencia"):
                st.session_state["editando_ausencia_id"] = None
                limpiar_campos_ausencia()
                st.session_state["vista_ausencia"] = "form"
                st.rerun()

            if st.session_state.get("confirmar_eliminar_ausencia"):
                datos_conf = st.session_state["confirmar_eliminar_ausencia"]
                st.warning(f"¿Estás segura de eliminar la ausencia '{datos_conf['tipo']}' del {datos_conf['fecha']}?")
                cc1, cc2 = st.columns(2)
                with cc1:
                    if st.button("✅ Sí, eliminar", key="conf_del_aus"):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM ausencias_laborales WHERE id=?", (datos_conf["id"],))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_ausencia"] = "🗑️ Ausencia eliminada con éxito."
                        del st.session_state["confirmar_eliminar_ausencia"]
                        st.rerun()
                with cc2:
                    if st.button("✖️ Cancelar", key="cancel_del_aus"):
                        del st.session_state["confirmar_eliminar_ausencia"]
                        st.rerun()

            st.markdown("#### 📋 Ausencias de este Empleado")
            conexion = conectar()
            df_aus_full = pd.read_sql_query("SELECT * FROM ausencias_laborales WHERE cedula=? ORDER BY id DESC", conexion, params=(cedula_sel,))
            conexion.close()

            if df_aus_full.empty:
                st.info("Este empleado aún no tiene ausencias registradas.")
            else:
                descargar_excel(df_aus_full, f"ausencias_{cedula_sel}")

                encabezado_a = st.columns([0.8, 0.9, 1.1, 0.9, 0.9, 0.9, 0.9, 0.5, 1.4])
                for c, t in zip(encabezado_a, ["Código", "Tipo", "Subtipo", "F. Real Inicial", "F. Real Final", "F. Liq. Inicial", "F. Liq. Final", "Días", "Acciones"]):
                    c.markdown(f"**{t}**")
                st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                for _, fa in df_aus_full.iterrows():
                    fc = st.columns([0.8, 0.9, 1.1, 0.9, 0.9, 0.9, 0.9, 0.5, 1.4])
                    fc[0].write(fa["codigo_ausencia"] or "—")
                    fc[1].write(fa["ausencia_tipo"])
                    fc[2].write(fa["ausencia_subtipo"])
                    fc[3].write(fa["fecha_inicial"] or "—")
                    fc[4].write(fa["fecha_final"] or "—")
                    fc[5].write(fa.get("fecha_liquidacion_inicial") or "—")
                    fc[6].write(fa.get("fecha_liquidacion_final") or "—")
                    fc[7].write(str(fa["dias_calendario"]))
                    with fc[8]:
                        ac1, ac2, ac3 = st.columns(3)
                        with ac1:
                            if st.button("👁️", key=f"ver_aus_{fa['id']}", help="Ver", use_container_width=True):
                                st.session_state["ver_ausencia_id"] = int(fa["id"])
                                st.rerun()
                        with ac2:
                            if st.button("✏️", key=f"edit_aus_{fa['id']}", help="Editar", use_container_width=True):
                                st.session_state["pending_cargar_ausencia"] = fa.to_dict()
                                st.session_state["vista_ausencia"] = "form"
                                st.rerun()
                        with ac3:
                            if st.button("🗑️", key=f"del_aus_{fa['id']}", help="Eliminar", use_container_width=True):
                                st.session_state["confirmar_eliminar_ausencia"] = {
                                    "id": int(fa["id"]), "tipo": fa["ausencia_tipo"], "fecha": fa["fecha_inicial"]
                                }
                                st.rerun()

                if st.session_state.get("ver_ausencia_id"):
                    conexion = conectar()
                    fila_ver_aus = pd.read_sql_query("SELECT * FROM ausencias_laborales WHERE id=?", conexion, params=(st.session_state["ver_ausencia_id"],))
                    conexion.close()
                    if not fila_ver_aus.empty:
                        av = fila_ver_aus.iloc[0]
                        with st.container(border=True):
                            st.markdown(f"#### 👁️ Detalle de la Ausencia — {av['codigo_ausencia'] or '—'}")
                            c1, c2 = st.columns(2)
                            c1.markdown(f"**Tipo**  \n{av['ausencia_tipo']}")
                            c2.markdown(f"**Subtipo**  \n{av['ausencia_subtipo']}")

                            c3, c4, c5 = st.columns(3)
                            c3.markdown(f"**Fecha Real Inicial**  \n{av['fecha_inicial'] or '—'}")
                            c4.markdown(f"**Fecha Real Final**  \n{av['fecha_final'] or '—'}")
                            c5.markdown(f"**Días**  \n{av['dias_calendario']}")

                            c6, c7 = st.columns(2)
                            c6.markdown(f"**Fecha Liquidación Inicial**  \n{av.get('fecha_liquidacion_inicial') or '—'}")
                            c7.markdown(f"**Fecha Liquidación Final**  \n{av.get('fecha_liquidacion_final') or '—'}")

                            if av["ausencia_tipo"] == "Incapacidad":
                                c8, c9, c10 = st.columns(3)
                                c8.markdown(f"**Código Diagnóstico**  \n{av.get('codigo_diagnostico') or '—'}")
                                c9.markdown(f"**Entidad que Expide**  \n{av.get('entidad_expedicion') or '—'}")
                                c10.markdown(f"**Número de Incapacidad**  \n{av.get('numero_incapacidad') or '—'}")

                            c11, c12, c13 = st.columns(3)
                            c11.markdown(f"**Tipo de Acto**  \n{av.get('tipo_acto_administrativo') or '—'}")
                            c12.markdown(f"**Número del Acto**  \n{av.get('numero_acto_administrativo') or '—'}")
                            c13.markdown(f"**Fecha del Acto**  \n{av.get('fecha_acto_administrativo') or '—'}")

                            st.markdown(f"**Información Adicional**  \n{av.get('motivo') or '—'}")

                            if st.button("✖️ Cerrar Detalle", key="cerrar_ver_ausencia"):
                                del st.session_state["ver_ausencia_id"]
                                st.rerun()

        # -------- VISTA FORM --------
        else:
            if st.session_state.get("pending_cargar_ausencia"):
                fa = st.session_state.pop("pending_cargar_ausencia")
                st.session_state["aus_tipo"] = fa["ausencia_tipo"]
                st.session_state["aus_subtipo"] = fa["ausencia_subtipo"]
                st.session_state["aus_prorroga"] = fa.get("prorroga") or "No"
                if fa.get("incapacidad_prorroga_de"):
                    conexion = conectar()
                    fila_original = pd.read_sql_query("""
                        SELECT fecha_inicial, fecha_final FROM ausencias_laborales
                        WHERE cedula=? AND ausencia_tipo='Incapacidad' AND numero_incapacidad=?
                        ORDER BY fecha_inicial DESC LIMIT 1
                    """, conexion, params=(cedula_sel, fa["incapacidad_prorroga_de"]))
                    conexion.close()
                    if not fila_original.empty:
                        st.session_state["aus_incapacidad_prorroga_de"] = (
                            f"N° {fa['incapacidad_prorroga_de']} — del {fila_original.iloc[0]['fecha_inicial']} al {fila_original.iloc[0]['fecha_final']}"
                        )
                codigo_c = fa.get("codigo_diagnostico") or ""
                concepto_c = fa.get("concepto_diagnostico") or ""
                st.session_state["aus_cie10"] = f"{codigo_c} - {concepto_c}" if codigo_c else ""
                entidad_cargada = fa.get("entidad_expedicion") or ""
                if entidad_cargada in opciones_entidad_expide:
                    st.session_state["aus_entidad"] = entidad_cargada
                elif entidad_cargada:
                    st.session_state["aus_entidad"] = "Otro"
                    st.session_state["aus_entidad_otro"] = entidad_cargada
                st.session_state["aus_num_inc"] = fa.get("numero_incapacidad") or ""
                st.session_state["aus_fr_ini"] = pd.to_datetime(fa["fecha_inicial"]).date() if fa["fecha_inicial"] else None
                if fa["fecha_inicial"] and fa["fecha_final"]:
                    try:
                        fi_c = pd.to_datetime(fa["fecha_inicial"]).date()
                        ff_c = pd.to_datetime(fa["fecha_final"]).date()
                        st.session_state["aus_num_dias_real"] = (ff_c - fi_c).days + 1
                    except Exception:
                        pass
                st.session_state["aus_fl_ini"] = pd.to_datetime(fa["fecha_liquidacion_inicial"]).date() if fa.get("fecha_liquidacion_inicial") else None
                st.session_state["aus_fl_ini"] = pd.to_datetime(fa["fecha_liquidacion_inicial"]).date() if fa.get("fecha_liquidacion_inicial") else None
                st.session_state["aus_fl_fin"] = pd.to_datetime(fa["fecha_liquidacion_final"]).date() if fa.get("fecha_liquidacion_final") else None
                if fa.get("fecha_liquidacion_inicial") and fa.get("fecha_liquidacion_final"):
                    try:
                        fli_c = pd.to_datetime(fa["fecha_liquidacion_inicial"]).date()
                        flf_c = pd.to_datetime(fa["fecha_liquidacion_final"]).date()
                        st.session_state["aus_num_dias_liq"] = (flf_c - fli_c).days + 1
                        st.session_state["combo_ant_aus_dias_liq"] = (fli_c, (flf_c - fli_c).days + 1)
                    except Exception:
                        pass
                st.session_state["aus_tipo_acto"] = fa.get("tipo_acto_administrativo") or ""
                st.session_state["aus_num_acto"] = fa.get("numero_acto_administrativo") or ""
                st.session_state["aus_fecha_acto"] = pd.to_datetime(fa["fecha_acto_administrativo"]).date() if fa.get("fecha_acto_administrativo") else None
                st.session_state["aus_motivo"] = fa.get("motivo") or ""
                st.session_state["editando_ausencia_id"] = int(fa["id"])

            st.markdown(f"##### {'✏️ Editar Ausencia' if st.session_state['editando_ausencia_id'] else '➕ Registrar Ausencia'}")

            col1, col2 = st.columns(2)
            with col1:
                tipo_ausencia = st.selectbox("Ausencia Tipo", [""] + list(subtipos_ausencia.keys()), key="aus_tipo")
            with col2:
                subtipos_disp = [""] + subtipos_ausencia.get(tipo_ausencia, [])
                if st.session_state.get("aus_subtipo") not in subtipos_disp:
                    st.session_state["aus_subtipo"] = ""
                subtipo_ausencia = st.selectbox("Ausencia SubTipo", subtipos_disp, key="aus_subtipo")

            prorroga = "No"
            if tipo_ausencia in tipos_con_prorroga and subtipo_ausencia not in LICENCIAS_MP:
                prorroga = st.selectbox("Prórroga", ["No", "Sí"], key="aus_prorroga")

            incapacidad_prorroga_de = ""
            if prorroga == "Sí":
                conexion = conectar()
                incapacidades_previas_df = pd.read_sql_query("""
                    SELECT id, numero_incapacidad, fecha_inicial, fecha_final FROM ausencias_laborales
                    WHERE cedula=? AND ausencia_tipo='Incapacidad'
                    AND numero_incapacidad IS NOT NULL AND numero_incapacidad != ''
                    ORDER BY fecha_inicial DESC
                """, conexion, params=(cedula_sel,))
                conexion.close()

                if st.session_state.get("editando_ausencia_id"):
                    incapacidades_previas_df = incapacidades_previas_df[
                        incapacidades_previas_df["id"] != st.session_state["editando_ausencia_id"]]

                if incapacidades_previas_df.empty:
                    st.warning("⚠️ Este empleado no tiene ninguna incapacidad anterior registrada para prorrogar.")

                opciones_incapacidad_previa = [""] + [
                    f"N° {fila['numero_incapacidad']} — del {fila['fecha_inicial']} al {fila['fecha_final']}"
                    for _, fila in incapacidades_previas_df.iterrows()
                ]
                seleccion_incapacidad_previa = st.selectbox(
                    "¿De cuál incapacidad es la prórroga?", opciones_incapacidad_previa, key="aus_incapacidad_prorroga_de")
                if seleccion_incapacidad_previa:
                    incapacidad_prorroga_de = seleccion_incapacidad_previa.split(" — ")[0].replace("N° ", "")

            codigo_diagnostico = ""
            concepto_diagnostico = ""
            entidad_expedicion = ""
            numero_incapacidad = ""
            if tipo_ausencia == "Incapacidad":
                col3, col4, col5 = st.columns(3)
                with col3:
                    if subtipo_ausencia not in LICENCIAS_MP:
                        opciones_cie10 = [""] + (cie10_df["codigo"] + " - " + cie10_df["descripcion"]).tolist()
                        seleccion_cie10 = st.selectbox("Código de Diagnóstico (CIE-10)", opciones_cie10, key="aus_cie10")
                        if seleccion_cie10:
                            codigo_diagnostico = seleccion_cie10.split(" - ")[0]
                            concepto_diagnostico = seleccion_cie10.split(" - ", 1)[1]
                    else:
                        st.text_input("Código de Diagnóstico (CIE-10)", value="No aplica", disabled=True, key="aus_cie10_na")
                with col4:
                    seleccion_entidad = st.selectbox("Entidad que Expide", opciones_entidad_expide, key="aus_entidad")
                    entidad_expedicion = "" if seleccion_entidad == "Otro" else seleccion_entidad
                with col5:
                    numero_incapacidad = st.text_input("Número de Incapacidad", key="aus_num_inc")
                if seleccion_entidad == "Otro":
                    entidad_expedicion = st.text_input("Escribe la Entidad", key="aus_entidad_otro")

            usa_dias_habiles = (tipo_ausencia.strip().lower() == "licencia no remunerada") or (subtipo_ausencia.strip().lower() == "licencia de luto")

            st.markdown("###### Fecha Real de la Ausencia")

            if usa_dias_habiles:
                col8, col9, col10, col10b = st.columns(4)
                with col8:
                    fecha_real_ini = st.date_input("Fecha Inicial", value=None, key="aus_fr_ini")
                with col9:
                    num_dias_habiles_real = st.number_input("Días Hábiles", min_value=0, value=0, key="aus_num_dias_habiles_real")

                fecha_real_fin = sumar_dias_habiles(fecha_real_ini, int(num_dias_habiles_real)) if fecha_real_ini and num_dias_habiles_real else None
                num_dias_ausencia = (fecha_real_fin - fecha_real_ini).days + 1 if fecha_real_fin else 0

                st.session_state["aus_dias_calendario_disp"] = str(num_dias_ausencia) if num_dias_ausencia else ""
                with col10:
                    st.text_input("Días Calendario", disabled=True, key="aus_dias_calendario_disp")

                st.session_state["aus_fr_fin_disp"] = str(fecha_real_fin) if fecha_real_fin else ""
                with col10b:
                    st.text_input("Fecha Final", disabled=True, key="aus_fr_fin_disp")
            elif subtipo_ausencia in LICENCIAS_MP:
                def _cb_mp_ini_dias():
                    _i = st.session_state.get("aus_fr_ini")
                    _n = st.session_state.get("aus_num_dias_real") or 0
                    _f = st.session_state.get("aus_fr_fin_edit")
                    if _i and _n:
                        st.session_state["aus_fr_fin_edit"] = _i + timedelta(days=int(_n) - 1)
                    elif _i and _f and _f >= _i:
                        st.session_state["aus_num_dias_real"] = (_f - _i).days + 1

                def _cb_mp_fin():
                    _i = st.session_state.get("aus_fr_ini")
                    _f = st.session_state.get("aus_fr_fin_edit")
                    if _i and _f and _f >= _i:
                        st.session_state["aus_num_dias_real"] = (_f - _i).days + 1

                _i0 = st.session_state.get("aus_fr_ini")
                _n0 = st.session_state.get("aus_num_dias_real") or 0
                if not _i0:
                    st.session_state["aus_fr_fin_edit"] = None
                elif _n0 and not st.session_state.get("aus_fr_fin_edit"):
                    st.session_state["aus_fr_fin_edit"] = _i0 + timedelta(days=int(_n0) - 1)

                col8, col9, col10 = st.columns(3)
                with col8:
                    fecha_real_ini = st.date_input("Fecha Inicial", value=None, key="aus_fr_ini", on_change=_cb_mp_ini_dias)
                with col9:
                    num_dias_ausencia = st.number_input("Número de Días", min_value=0, value=0, key="aus_num_dias_real", on_change=_cb_mp_ini_dias)
                with col10:
                    fecha_real_fin = st.date_input("Fecha Final", value=None, key="aus_fr_fin_edit", on_change=_cb_mp_fin)
                if fecha_real_ini and fecha_real_fin and fecha_real_fin >= fecha_real_ini:
                    num_dias_ausencia = (fecha_real_fin - fecha_real_ini).days + 1
                elif fecha_real_ini and num_dias_ausencia and not fecha_real_fin:
                    fecha_real_fin = fecha_real_ini + timedelta(days=int(num_dias_ausencia) - 1)
            else:
                col8, col9, col10 = st.columns(3)
                with col8:
                    fecha_real_ini = st.date_input("Fecha Inicial", value=None, key="aus_fr_ini")
                with col9:
                    num_dias_ausencia = st.number_input("Número de Días", min_value=0, value=0, key="aus_num_dias_real")

                fecha_real_fin = fecha_real_ini + timedelta(days=int(num_dias_ausencia) - 1) if fecha_real_ini and num_dias_ausencia else None
                st.session_state["aus_fr_fin_disp"] = str(fecha_real_fin) if fecha_real_fin else ""
                with col10:
                    st.text_input("Fecha Final", disabled=True, key="aus_fr_fin_disp")

            dias_real = int(num_dias_ausencia) if fecha_real_ini and num_dias_ausencia else 0

            st.markdown("###### Fecha de Liquidación de la Ausencia")
            col11, col12 = st.columns(2)
            with col11:
                fecha_liq_ini = st.date_input("Fecha de Inicio", value=None, key="aus_fl_ini")

            fecha_liq_fin = fecha_liq_ini + timedelta(days=int(num_dias_ausencia) - 1) if fecha_liq_ini and num_dias_ausencia else None
            st.session_state["aus_fl_fin_disp"] = str(fecha_liq_fin) if fecha_liq_fin else ""
            with col12:
                st.text_input("Fecha Final", disabled=True, key="aus_fl_fin_disp")
            dias_liq = int(num_dias_ausencia) if fecha_liq_ini and num_dias_ausencia else 0
            
            st.markdown("###### Acto Administrativo")
            col14, col15, col16 = st.columns(3)
            with col14:
                tipo_acto_aus = st.selectbox("Tipo de Acto Administrativo", lista_acto_administrativo, key="aus_tipo_acto")
            with col15:
                numero_acto_aus = st.text_input("Número del Acto Administrativo", key="aus_num_acto")
            with col16:
                fecha_acto_aus = st.date_input("Fecha del Acto Administrativo", value=None, key="aus_fecha_acto")

            motivo = st.text_area("Información Adicional", key="aus_motivo")

            st.markdown("---")
            st.markdown("##### ✅ Lista de Verificación")
            campos_check_aus = [
                ("Ausencia Tipo", tipo_ausencia), ("Ausencia SubTipo", subtipo_ausencia),
                ("Fecha Real Inicial", fecha_real_ini), ("Fecha Real Final", fecha_real_fin),
                ("Fecha Liquidación Inicial", fecha_liq_ini), ("Fecha Liquidación Final", fecha_liq_fin),
                ("Tipo de Acto Administrativo", tipo_acto_aus), ("Número de Acto", numero_acto_aus),
                ("Fecha de Acto", fecha_acto_aus),
            ]
            if tipo_ausencia == "Incapacidad":
                campos_check_aus += [
                    *([("Código Diagnóstico", codigo_diagnostico)] if subtipo_ausencia not in LICENCIAS_MP else []), ("Entidad que Expide", entidad_expedicion),
                    ("Número de Incapacidad", numero_incapacidad),
                ]
            cc1, cc2, cc3, cc4 = st.columns(4)
            for i, (nombre_c, valor_c) in enumerate(campos_check_aus):
                with [cc1, cc2, cc3, cc4][i % 4]:
                    st.markdown(f"{'✅' if valor_c else '◻️'} {nombre_c}")

            st.markdown("---")
            alertas_bloq_aus = []
            alertas_adv_aus = []

            if tipo_ausencia:
                error_periodo = validar_periodo_abierto(fecha_liq_ini)
                if error_periodo:
                    alertas_bloq_aus.append(error_periodo)

                if fecha_real_ini and fecha_real_fin and fecha_real_fin < fecha_real_ini:
                    alertas_bloq_aus.append("La Fecha Final de la Ausencia Real no puede ser anterior a la Fecha Inicial.")
                if fecha_liq_ini and fecha_liq_fin and fecha_liq_fin < fecha_liq_ini:
                    alertas_bloq_aus.append("La Fecha Final de Liquidación no puede ser anterior a la Fecha Inicial de Liquidación.")

                if tipo_ausencia == "Incapacidad" and subtipo_ausencia not in LICENCIAS_MP:
                    if not codigo_diagnostico:
                        alertas_bloq_aus.append("Debes seleccionar un Código de Diagnóstico (CIE-10) para una Incapacidad.")
                    if not numero_incapacidad:
                        alertas_bloq_aus.append("Debes indicar el Número de Incapacidad.")

                if prorroga == "Sí" and not incapacidad_prorroga_de:
                    alertas_bloq_aus.append("Marcaste esta ausencia como Prórroga: debes seleccionar de cuál incapacidad anterior es la prórroga.")

                if subtipo_ausencia in LICENCIAS_MP:
                    _cx_gen = conectar()
                    _fila_gen = _cx_gen.execute("SELECT genero FROM servidores WHERE cedula=?", (cedula_sel,)).fetchone()
                    _cx_gen.close()
                    _gen = str((_fila_gen[0] if _fila_gen else "") or "").strip().lower()
                    if not _gen:
                        alertas_bloq_aus.append("El servidor no tiene el género registrado. Regístralo en Servidores antes de crear una licencia de maternidad o paternidad.")
                    elif subtipo_ausencia == "Licencia de Maternidad" and _gen != "femenino":
                        alertas_bloq_aus.append("La Licencia de Maternidad solo se puede registrar a servidoras de género Femenino.")
                    elif subtipo_ausencia == "Licencia de Paternidad" and _gen == "femenino":
                        alertas_bloq_aus.append("La Licencia de Paternidad no se puede registrar a servidoras de género Femenino.")
                    try:
                        _dias_lic = int(dias_real or 0)
                    except Exception:
                        _dias_lic = 0
                    if _dias_lic:
                        _dias_ley = 126 if subtipo_ausencia == "Licencia de Maternidad" else 14
                        if _dias_lic != _dias_ley:
                            alertas_adv_aus.append("La %s dura %d días calendario (%s) y registraste %d."
                                                   % (subtipo_ausencia, _dias_ley,
                                                      "18 semanas" if _dias_ley == 126 else "2 semanas, Ley 2114 de 2021", _dias_lic))

            if tipo_ausencia and cedula_sel and fecha_real_ini and fecha_real_fin:
                try:
                    import datetime as _dtv
                    _cxv = conectar()
                    _filas_v = _cxv.execute("SELECT id, subtipo, fecha_inicial, fecha_final, registro_origen_id FROM vacaciones WHERE cedula=?", (cedula_sel,)).fetchall()
                    _otras_v = _cxv.execute("SELECT id, codigo_ausencia, ausencia_tipo, ausencia_subtipo, fecha_inicial, fecha_final FROM ausencias_laborales WHERE cedula=?", (cedula_sel,)).fetchall()
                    _cxv.close()
                    _edit_v = st.session_state.get("editando_ausencia_id")
                    _pausas_v = {int(_f[4]): str(_f[2])[:10] for _f in _filas_v if _f[1] in ("Aplazar Vacaciones", "Interrumpir Vacaciones") and _f[4]}
                    for _idv, _subv, _fiv, _ffv, _orgv in _filas_v:
                        if _subv not in ("Disfrutar Vacaciones", "Reanudar Vacaciones"):
                            continue
                        _av = _dtv.date.fromisoformat(str(_fiv)[:10])
                        _bv = _dtv.date.fromisoformat(str(_ffv)[:10])
                        if int(_idv) in _pausas_v:
                            _bv = min(_bv, _dtv.date.fromisoformat(_pausas_v[int(_idv)]) - _dtv.timedelta(days=1))
                        if _av <= _bv and _av <= fecha_real_fin and _bv >= fecha_real_ini:
                            alertas_bloq_aus.append("Existe novedad de vacaciones en este periodo (del %s al %s). Para registrar esta ausencia debes interrumpir o aplazar primero esas vacaciones en Novedades de Vacaciones." % (_av, _bv))
                    for _ida, _coda, _tia, _sua, _fia, _ffa in _otras_v:
                        if _edit_v and int(_ida) == int(_edit_v):
                            continue
                        if not _fia or not _ffa:
                            continue
                        _aa = _dtv.date.fromisoformat(str(_fia)[:10])
                        _ba = _dtv.date.fromisoformat(str(_ffa)[:10])
                        if _aa <= fecha_real_fin and _ba >= fecha_real_ini:
                            alertas_bloq_aus.append("Existe otra ausencia (%s: %s - %s, del %s al %s) que se cruza con este periodo. Las ausencias no pueden cruzarse entre sí." % (_coda, _tia, _sua, _aa, _ba))
                except Exception:
                    pass

            _toast_lic = [a for a in alertas_bloq_aus + alertas_adv_aus
                          if a.startswith(("La Licencia de ", "El servidor no tiene el género", "Existe novedad de vacaciones", "Existe otra ausencia"))]
            st.markdown("""<style>
/* alertas-licencias-rojo */
div[data-testid="stToastContainer"] div[data-testid="stToast"] {
    background-color: #fdecea !important; border: 1px solid #d32f2f !important;
    border-left: 8px solid #d32f2f !important; border-radius: 8px !important; }
div[data-testid="stToastContainer"] div[data-testid="stToast"] * {
    color: #7f1d1d !important; font-weight: 600 !important; }
</style>""", unsafe_allow_html=True)
            _firma_toast = "|".join(_toast_lic)
            if _firma_toast != st.session_state.get("_toast_lic_firma", ""):
                for _a in _toast_lic:
                    st.toast(_a, icon="⛔" if _a in alertas_bloq_aus else "⚠️")
                st.session_state["_toast_lic_firma"] = _firma_toast

            if tipo_ausencia and (alertas_bloq_aus or alertas_adv_aus):
                st.markdown("##### 🚨 Alertas Inteligentes")
                for a in alertas_bloq_aus:
                    st.error(f"⛔ {a}")
                for a in alertas_adv_aus:
                    st.warning(f"⚠️ {a}")

            st.markdown("---")
            col_c1, col_c2 = st.columns(2)
            with col_c1:
                if st.button("✖️ Cancelar", use_container_width=True):
                    st.session_state["editando_ausencia_id"] = None
                    limpiar_campos_ausencia()
                    st.session_state["vista_ausencia"] = "lista"
                    st.rerun()
            with col_c2:
                boton_texto_aus = "✏️ Actualizar Ausencia" if st.session_state["editando_ausencia_id"] else "💾 Guardar Ausencia"
                if st.button(boton_texto_aus, type="primary", use_container_width=True):
                    if alertas_bloq_aus:
                        st.error("⛔ No es posible guardar mientras existan alertas bloqueantes.")
                        for _a in _toast_lic:
                            if _a in alertas_bloq_aus:
                                st.toast(_a, icon="⛔")
                    elif not tipo_ausencia or not fecha_real_ini or not fecha_real_fin:
                        st.warning("⚠️ Debes indicar el Tipo de Ausencia y la Fecha Real Inicial y Final.")
                    else:
                        conexion = conectar()
                        cursor = conexion.cursor()
                        if st.session_state["editando_ausencia_id"]:
                            dias_habiles_guardar = int(num_dias_habiles_real) if usa_dias_habiles and fecha_real_ini and num_dias_habiles_real else None
                            cursor.execute("""
                                UPDATE ausencias_laborales SET ausencia_tipo=?, ausencia_subtipo=?, prorroga=?,
                                incapacidad_prorroga_de=?,
                                codigo_diagnostico=?, concepto_diagnostico=?, entidad_expedicion=?, numero_incapacidad=?,
                                fecha_inicial=?, fecha_final=?, dias_calendario=?, dias_habiles=?,
                                fecha_liquidacion_inicial=?, fecha_liquidacion_final=?, dias_liquidacion=?,
                                tipo_acto_administrativo=?, numero_acto_administrativo=?, fecha_acto_administrativo=?,
                                motivo=? WHERE id=?
                            """, (tipo_ausencia, subtipo_ausencia, prorroga, incapacidad_prorroga_de,
                                  codigo_diagnostico, concepto_diagnostico,
                                  entidad_expedicion, numero_incapacidad, str(fecha_real_ini), str(fecha_real_fin), dias_real, dias_habiles_guardar,
                                  str(fecha_liq_ini) if fecha_liq_ini else "", str(fecha_liq_fin) if fecha_liq_fin else "", dias_liq,
                                  tipo_acto_aus, numero_acto_aus, str(fecha_acto_aus) if fecha_acto_aus else "", motivo,
                                  st.session_state["editando_ausencia_id"]))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_ausencia"] = "✅ Los datos fueron actualizados con éxito."
                        else:
                            anio_aus = fecha_real_ini.year
                            cursor.execute("SELECT COUNT(*) FROM ausencias_laborales WHERE codigo_ausencia LIKE ?", (f"AUS-{anio_aus}-%",))
                            secuencial = cursor.fetchone()[0] + 1
                            codigo_ausencia = f"AUS-{anio_aus}-{secuencial:05d}"
                            dias_habiles_guardar = int(num_dias_habiles_real) if usa_dias_habiles and fecha_real_ini and num_dias_habiles_real else None
                            cursor.execute("""
                                INSERT INTO ausencias_laborales (cedula, ausencia_tipo, ausencia_subtipo, prorroga,
                                incapacidad_prorroga_de,
                                codigo_diagnostico, concepto_diagnostico, entidad_expedicion, numero_incapacidad,
                                fecha_inicial, fecha_final, dias_calendario, dias_habiles,
                                fecha_liquidacion_inicial, fecha_liquidacion_final, dias_liquidacion,
                                tipo_acto_administrativo, numero_acto_administrativo, fecha_acto_administrativo,
                                motivo, codigo_ausencia)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (cedula_sel, tipo_ausencia, subtipo_ausencia, prorroga, incapacidad_prorroga_de,
                                  codigo_diagnostico, concepto_diagnostico,
                                  entidad_expedicion, numero_incapacidad, str(fecha_real_ini), str(fecha_real_fin), dias_real, dias_habiles_guardar,
                                  str(fecha_liq_ini) if fecha_liq_ini else "", str(fecha_liq_fin) if fecha_liq_fin else "", dias_liq,
                                  tipo_acto_aus, numero_acto_aus, str(fecha_acto_aus) if fecha_acto_aus else "", motivo, codigo_ausencia))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_ausencia"] = f"✅ Ausencia registrada con éxito. Código: {codigo_ausencia}"

                        st.session_state["editando_ausencia_id"] = None
                        limpiar_campos_ausencia()
                        st.session_state["vista_ausencia"] = "lista"
                        st.rerun()

# =========================================================
# PESTAÑA 2: VACACIONES
# =========================================================
with tabs[1]:
    if "version_selector_vacaciones" not in st.session_state:
        st.session_state["version_selector_vacaciones"] = 0
    if "editando_vacacion_id" not in st.session_state:
        st.session_state["editando_vacacion_id"] = None

    if st.session_state.get("mensaje_exito_vacacion"):
        st.markdown("""
        <style>
        div[data-testid="stToast"] {
            background-color: #d4edda;
            color: #155724;
        }
        </style>
        """, unsafe_allow_html=True)
        st.toast(st.session_state.pop("mensaje_exito_vacacion"), icon="✅")

    subtipo_vacaciones = st.radio("Tipo de Novedad",
        ["Disfrutar o Reanudar Vacaciones", "Aplazar o Interrumpir Vacaciones"],
        horizontal=True, key="vac_subtipo")

    seleccion_v = st.selectbox("Selecciona el Servidor Público", [""] + list(servidores_df["etiqueta"]),
        key=f"sel_vacaciones_{st.session_state['version_selector_vacaciones']}")

    if not seleccion_v:
        st.info("👆 Selecciona un servidor público para gestionar sus novedades de vacaciones.")
    else:
        if st.button("⬅️ Volver a la búsqueda", key="volver_vacaciones"):
            st.session_state["version_selector_vacaciones"] += 1
            st.rerun()

        cedula_sel_v = seleccion_v.split(" - ")[0]
        fila_emp_v = servidores_df[servidores_df["cedula"] == cedula_sel_v].iloc[0]
        fecha_ingreso_v = fila_emp_v.get("fecha_ingreso")

        if not fecha_ingreso_v:
            st.warning("⚠️ Este empleado no tiene Fecha de Ingreso registrada (se define en 'Movimiento del Personal' al registrar su Ingreso). No es posible calcular el saldo de vacaciones sin esa fecha.")
        else:
            periodos_vac = calcular_periodos_vacaciones(cedula_sel_v, fecha_ingreso_v)
            saldo_total_pendiente = sum(p["dias_pendientes"] for p in periodos_vac)
            st.info(f"📊 Saldo total pendiente por disfrutar: **{saldo_total_pendiente} días hábiles**")

            if subtipo_vacaciones == "Disfrutar o Reanudar Vacaciones":
                periodos_disponibles = [p for p in periodos_vac if p["dias_pendientes"] > 0]

                st.markdown("##### 📋 Periodos Pendientes por Disfrutar")
                if not periodos_disponibles:
                    st.info("Este empleado no tiene periodos con saldo pendiente por disfrutar.")
                else:
                    encabezado_p = st.columns([0.8, 1.5, 1.5, 1.8, 1.3])
                    for c, t in zip(encabezado_p, ["Periodo", "Fecha Inicio", "Fecha Fin", "Días Hábiles Pendientes", "Acción"]):
                        c.markdown(f"**{t}**")
                    st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                    hay_reanude_pendiente = any(p.get("dias_disfrutados", 0) > 0 for p in periodos_disponibles)

                    for p in periodos_disponibles:
                        accion_label = "Reanudar" if p.get("dias_disfrutados", 0) > 0 else "Disfrutar"
                        fp = st.columns([0.8, 1.5, 1.5, 1.8, 1.3])
                        fp[0].write(str(p["periodo"]))
                        fp[1].write(str(p["fecha_inicio"]))
                        fp[2].write(str(p["fecha_fin"]))
                        fp[3].write(str(p["dias_pendientes"]))
                        with fp[4]:
                            if st.button(f"📌 {accion_label}", key=f"sel_periodo_{cedula_sel_v}_{p['periodo']}"):
                                hay_periodo_mas_antiguo_pendiente = any(
                                    p2["periodo"] < p["periodo"] and p2["dias_pendientes"] > 0 for p2 in periodos_disponibles
                                )
                                if accion_label == "Reanudar" and hay_reanude_pendiente and any(
                                    p2["periodo"] < p["periodo"] and p2.get("dias_disfrutados", 0) > 0 for p2 in periodos_disponibles
                                ):
                                    st.session_state["error_orden_vacaciones"] = "reanudar_orden"
                                elif accion_label == "Disfrutar" and hay_reanude_pendiente:
                                    st.session_state["error_orden_vacaciones"] = "reanudar_pendiente"
                                elif accion_label == "Disfrutar" and hay_periodo_mas_antiguo_pendiente:
                                    st.session_state["error_orden_vacaciones"] = "periodo_mas_antiguo"
                                else:
                                    if "periodo_vac_seleccionado" in st.session_state:
                                        del st.session_state["periodo_vac_seleccionado"]
                                    st.session_state["periodo_vac_seleccionado"] = p["periodo"]
                                    st.session_state["subtipo_vac_accion"] = f"{accion_label} Vacaciones"
                                    if "error_orden_vacaciones" in st.session_state:
                                        del st.session_state["error_orden_vacaciones"]
                                st.rerun()

                error_orden_actual = st.session_state.get("error_orden_vacaciones")
                if error_orden_actual == "reanudar_pendiente":
                    st.error("⛔ Este empleado tiene un periodo pendiente por Reanudar. Debe reanudarlo antes de poder Disfrutar un periodo nuevo.")
                elif error_orden_actual == "periodo_mas_antiguo":
                    st.error("⛔ Este periodo no se puede disfrutar, debe disfrutar primero el periodo más antiguo")
                periodo_sel_num = st.session_state.get("periodo_vac_seleccionado")
                periodo_elegido = next((p for p in periodos_disponibles if p["periodo"] == periodo_sel_num), None)
                subtipo_a_guardar = st.session_state.get("subtipo_vac_accion", "Disfrutar Vacaciones")

                if not periodo_elegido:
                    st.info("👆 Selecciona un periodo de la tabla de arriba para continuar.")
                else:
                    st.success(f"{subtipo_a_guardar} — Periodo {periodo_elegido['periodo']} — {periodo_elegido['dias_pendientes']} días hábiles pendientes.")
                    st.caption(f"ℹ️ Este periodo se causa completamente hasta el {periodo_elegido['fecha_fin']}. La fecha de inicio del disfrute debe ser posterior a esa fecha.")

                    col1, col2, col3 = st.columns(3)
                    with col1:
                        fecha_inicial_v = st.date_input("Fecha de Inicio", value=None, key="vac_fecha_ini")

                    fecha_antes_de_causacion = fecha_inicial_v is not None and fecha_inicial_v <= periodo_elegido["fecha_fin"]
                    fecha_no_habil = fecha_inicial_v is not None and not fecha_antes_de_causacion and not es_dia_habil(fecha_inicial_v)
                    fecha_inicio_invalida = fecha_antes_de_causacion or fecha_no_habil

                    if fecha_antes_de_causacion:
                        st.error(f"⛔ La Fecha de Inicio no puede ser igual o anterior al {periodo_elegido['fecha_fin']}, fecha en que se completa el periodo causado")
                    elif fecha_no_habil:
                        st.error("⛔ La fecha de inicio debe ser un día hábil.")

                    if fecha_inicio_invalida:
                        fecha_final_v = None
                        dias_calendario_v = 0
                        fecha_retorno = None
                        with col2:
                            st.text_input("Fecha Final (automática)", value="", disabled=True)
                        with col3:
                            st.text_input("Días Calendario", value="", disabled=True)
                        st.text_input("Fecha de Retorno (siguiente día hábil, automática)", value="", disabled=True)
                    else:
                        fecha_final_v = None
                        dias_calendario_v = 0
                        fecha_retorno = None
                        if fecha_inicial_v:
                            fecha_final_v = sumar_dias_habiles(fecha_inicial_v, periodo_elegido["dias_pendientes"])
                            dias_calendario_v = (fecha_final_v - fecha_inicial_v).days + 1
                            fecha_retorno = siguiente_dia_habil(fecha_final_v)
                        with col2:
                            st.text_input("Fecha Final (automática)", value=str(fecha_final_v) if fecha_final_v else "", disabled=True)
                        with col3:
                            st.text_input("Días Calendario", value=str(dias_calendario_v) if dias_calendario_v else "", disabled=True)
                        st.text_input("Fecha de Retorno (siguiente día hábil, automática)", value=str(fecha_retorno) if fecha_retorno else "", disabled=True)

                    col5, col6, col7 = st.columns(3)
                    with col5:
                        acto_administrativo_v = st.selectbox("Acto Administrativo", lista_acto_administrativo[1:], key="vac_acto")
                    with col6:
                        fecha_acto_v = st.date_input("Fecha Acto Administrativo", value=None, key="vac_fecha_acto")
                    with col7:
                        numero_acto_v = st.text_input("Número Acto Administrativo", key="vac_num_acto")

                    observaciones_v = st.text_area("Observaciones", key="vac_obs")

                    if st.button("✖️ Cancelar", key="cancelar_disfrutar"):
                        for _k in [k for k in list(st.session_state.keys()) if str(k).startswith("vac_") and k != "vac_subtipo"]:
                            del st.session_state[_k]
                        for _k in ("periodo_vac_seleccionado", "subtipo_vac_accion"):
                            st.session_state.pop(_k, None)
                        st.session_state["version_selector_vacaciones"] = st.session_state.get("version_selector_vacaciones", 0) + 1
                        st.rerun()
                    if st.button("💾 Guardar", type="primary", key="guardar_disfrutar"):
                        errores_vac = []
                        if not fecha_inicial_v:
                            errores_vac.append("Debes indicar la Fecha de Inicio.")
                        elif fecha_inicio_invalida:
                            errores_vac.append("Corrige la Fecha de Inicio según las alertas mostradas arriba antes de guardar.")
                        if fecha_inicial_v and fecha_final_v:  # choque con ausencias (vacaciones)
                            try:
                                _fi_n = pd.to_datetime(fecha_inicial_v).date()
                                _ff_n = pd.to_datetime(fecha_final_v).date()
                                _cx_n = conectar()
                                _aus_n = _cx_n.execute("SELECT ausencia_tipo, ausencia_subtipo, fecha_inicial, fecha_final, fecha_liquidacion_inicial, fecha_liquidacion_final, codigo_ausencia FROM ausencias_laborales WHERE cedula=?", (cedula_sel_v,)).fetchall()
                                _cx_n.close()
                                for _tn, _sn, _ri, _rf, _li, _lf, _cn in _aus_n:
                                    for _an, _bn in ((_ri, _rf), (_li, _lf)):
                                        if not _an or not _bn:
                                            continue
                                        _an = pd.to_datetime(_an).date()
                                        _bn = pd.to_datetime(_bn).date()
                                        if _an <= _ff_n and _bn >= _fi_n:
                                            errores_vac.append("Existe una ausencia (%s: %s - %s, del %s al %s) que se cruza con estas vacaciones. Las vacaciones no pueden cruzarse con otras ausencias." % (_cn, _tn, _sn, _an, _bn))
                                            break
                            except Exception:
                                pass
                        if errores_vac:
                            for e in errores_vac:
                                st.error(f"⛔ {e}")
                        else:
                            conexion = conectar()
                            cursor = conexion.cursor()
                            anio_vac = fecha_inicial_v.year
                            cursor.execute("SELECT COUNT(*) FROM vacaciones WHERE codigo_vacacion LIKE ?", (f"VAC-{anio_vac}-%",))
                            secuencial_vac = cursor.fetchone()[0] + 1
                            codigo_vacacion_nuevo = f"VAC-{anio_vac}-{secuencial_vac:05d}"
                            cursor.execute("""
                                INSERT INTO vacaciones (cedula, subtipo, fecha_inicial, fecha_final, fecha_retorno,
                                dias, acto_administrativo, fecha_acto_administrativo, numero_acto_administrativo, observaciones, codigo_vacacion)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (cedula_sel_v, subtipo_a_guardar, str(fecha_inicial_v), str(fecha_final_v),
                                  str(fecha_retorno), periodo_elegido["dias_pendientes"], acto_administrativo_v,
                                  str(fecha_acto_v) if fecha_acto_v else "", numero_acto_v, observaciones_v, codigo_vacacion_nuevo))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_vacacion"] = "Vacaciones registradas con éxito."
                            if "subtipo_vac_accion" in st.session_state:
                                del st.session_state["subtipo_vac_accion"]
                            st.rerun()

            else:
                st.markdown("##### 📋 Periodos de Vacaciones Programados")
                conexion = conectar()
                df_vac_previas = pd.read_sql_query("""
                    SELECT id, fecha_inicial, fecha_final, dias FROM vacaciones
                    WHERE cedula = ? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
                    ORDER BY id DESC
                """, conexion, params=(cedula_sel_v,))
                conexion.close()

                mapa_causado = asignar_periodo_causado(periodos_vac, df_vac_previas) if not df_vac_previas.empty else {}

                if df_vac_previas.empty:
                    st.info("Este empleado no tiene periodos de vacaciones programados para aplazar o interrumpir.")
                else:
                    filas_valores = []
                    for r in df_vac_previas.itertuples():
                        fi_causado, ff_causado = mapa_causado.get(r.id, (None, None))
                        filas_valores.append([
                            str(r.id), str(r.fecha_inicial), str(r.fecha_final),
                            str(fi_causado) if fi_causado else "—", str(ff_causado) if ff_causado else "—",
                            str(r.dias),
                        ])

                    columnas_multi = pd.MultiIndex.from_tuples([
                        ("", "ID"),
                        ("Periodo Programado", "Fecha Inicial"),
                        ("Periodo Programado", "Fecha Final"),
                        ("Periodo Causado", "Fecha Inicial"),
                        ("Periodo Causado", "Fecha Final"),
                        ("", "Días Hábiles"),
                    ])
                    df_tabla_pausa = pd.DataFrame(filas_valores, columns=columnas_multi)
                    st.dataframe(df_tabla_pausa, use_container_width=True)

                    col_id, col_btn1, col_btn2 = st.columns([3, 1, 1])
                    with col_id:
                        opciones_id = [str(r.id) for r in df_vac_previas.itertuples()]; etiquetas_pausa = {str(r.id): f"ID {r.id} | Programado: {r.fecha_inicial} a {r.fecha_final} | Causado: {mapa_causado.get(r.id, (None, None))[0] or '—'} a {mapa_causado.get(r.id, (None, None))[1] or '—'}" for r in df_vac_previas.itertuples()}
                        _sp_sel = st.selectbox("Vacaciones a aplazar o interrumpir", opciones_id, format_func=lambda x: etiquetas_pausa[x], index=None, placeholder="Escoja las vacaciones", key="sel_id_pausa")
                        id_elegido_pausa = int(_sp_sel) if _sp_sel is not None else None
                    with col_btn1:
                        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                        if st.button("⏸️ Interrumpir", use_container_width=True, disabled=id_elegido_pausa is None):
                            st.session_state["registro_pausa_id"] = id_elegido_pausa
                            st.session_state["accion_pausa"] = "Interrumpir Vacaciones"
                            st.rerun()
                    with col_btn2:
                        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                        if st.button("📌 Aplazar", use_container_width=True, disabled=id_elegido_pausa is None):
                            st.session_state["registro_pausa_id"] = id_elegido_pausa
                            st.session_state["accion_pausa"] = "Aplazar Vacaciones"
                            st.rerun()

                registro_pausa_id = st.session_state.get("registro_pausa_id")
                accion_pausa = st.session_state.get("accion_pausa")
                registro_elegido = None
                if registro_pausa_id and not df_vac_previas.empty:
                    coincidencias = df_vac_previas[df_vac_previas["id"] == registro_pausa_id]
                    if not coincidencias.empty:
                        registro_elegido = coincidencias.iloc[0]

                if registro_elegido is None:
                    st.info("👆 Elige un ID de la tabla y presiona 'Interrumpir' o 'Aplazar' para continuar.")
                else:
                    st.success(f"{accion_pausa} — ID {registro_elegido['id']}: vacaciones programadas del {registro_elegido['fecha_inicial']} al {registro_elegido['fecha_final']}"); dias_pendientes_calc = None
                    error_validacion = None
                    conexion_ord = conectar()
                    df_pausas_ord = pd.read_sql_query("SELECT registro_origen_id FROM vacaciones WHERE cedula=? AND subtipo IN ('Aplazar Vacaciones', 'Interrumpir Vacaciones') AND registro_origen_id IS NOT NULL", conexion_ord, params=(cedula_sel_v,))
                    conexion_ord.close()
                    ids_ya_pausados = set(int(x) for x in df_pausas_ord["registro_origen_id"].dropna())
                    pendientes_pausa = [r for r in df_vac_previas.itertuples() if int(r.id) not in ids_ya_pausados]
                    if int(registro_elegido["id"]) in ids_ya_pausados:
                        error_validacion = "Estas vacaciones ya fueron aplazadas o interrumpidas."
                    elif pendientes_pausa:
                        mas_antigua = min(pendientes_pausa, key=lambda r: (str(mapa_causado.get(r.id, (None, None))[0] or r.fecha_inicial), r.id))
                        if int(mas_antigua.id) != int(registro_elegido["id"]):
                            fi_ant = mapa_causado.get(mas_antigua.id, (None, None))[0] or mas_antigua.fecha_inicial
                            error_validacion = f"Debes aplazar o interrumpir primero las vacaciones más antiguas (ID {mas_antigua.id}, periodo causado desde {fi_ant}). No se puede aplazar o interrumpir unas más recientes antes."

                    col_fecha, col_dias, col_vacio = st.columns([1, 1, 2])
                    with col_fecha:
                       fecha_inicio_pausa = (st.text_input("Fecha de Aplazamiento (automática)", value=str(pd.to_datetime(registro_elegido["fecha_inicial"]).date()), disabled=True), pd.to_datetime(registro_elegido["fecha_inicial"]).date())[1] if accion_pausa == "Aplazar Vacaciones" else st.date_input("Fecha de Interrupción", value=None, key="vac_fecha_pausa")

                    if fecha_inicio_pausa:
                        try:
                            fecha_ini_original = pd.to_datetime(registro_elegido["fecha_inicial"]).date()
                        except Exception:
                            fecha_ini_original = None

                        if fecha_ini_original:
                            if accion_pausa == "Aplazar Vacaciones":
                                if fecha_inicio_pausa > fecha_ini_original:
                                    error_validacion = "Para aplazar vacaciones, el servidor público no tuvo que haber disfrutado ningún día de vacaciones."
                                else:
                                    dias_pendientes_calc = int(registro_elegido["dias"])
                            else:
                                dias_disfrutados = contar_dias_habiles_entre(fecha_ini_original, fecha_inicio_pausa - timedelta(days=1))
                                if dias_disfrutados < 1:
                                    error_validacion = "El servidor debe haber disfrutado mínimo 1 día de vacaciones."
                                else:
                                    dias_pendientes_calc = max(0, int(registro_elegido["dias"]) - dias_disfrutados)

                    with col_dias:
                        st.text_input("Días Hábiles Pendientes",
                            value=str(dias_pendientes_calc) if dias_pendientes_calc is not None else "", disabled=True)

                    if error_validacion:
                        st.error(f"⛔ {error_validacion}")

                    col3, col4, col5 = st.columns(3)
                    with col3:
                        acto_administrativo_a = st.selectbox("Acto Administrativo", lista_acto_administrativo[1:], key="acto_a")
                    with col4:
                        fecha_acto_a = st.date_input("Fecha Acto Administrativo", value=None, key="fecha_acto_a")
                    with col5:
                        numero_acto_a = st.text_input("Número Acto Administrativo", key="num_acto_a")

                    observaciones_a = st.text_area("Observaciones", key="obs_a")

                    if st.button("✖️ Cancelar", key="cancelar_pausa"):
                        for _k in [k for k in list(st.session_state.keys()) if str(k).startswith("vac_") and k != "vac_subtipo"]:
                            del st.session_state[_k]
                        for _k in ("acto_a", "fecha_acto_a", "num_acto_a", "obs_a", "registro_pausa_id"):
                            st.session_state.pop(_k, None)
                        st.session_state["version_selector_vacaciones"] = st.session_state.get("version_selector_vacaciones", 0) + 1
                        st.rerun()
                    if st.button("💾 Guardar", type="primary", key="guardar_pausa"):
                        if not fecha_inicio_pausa:
                            st.warning("⚠️ Debes indicar la fecha.")
                        elif error_validacion:
                            st.error(f"⛔ {error_validacion}")
                        else:
                            conexion = conectar()
                            cursor = conexion.cursor()
                            anio_pausa = fecha_inicio_pausa.year
                            cursor.execute("SELECT COUNT(*) FROM vacaciones WHERE codigo_vacacion LIKE ?", (f"VAC-{anio_pausa}-%",))
                            secuencial_pausa = cursor.fetchone()[0] + 1
                            codigo_pausa_nuevo = f"VAC-{anio_pausa}-{secuencial_pausa:05d}"
                            cursor.execute("""
                                INSERT INTO vacaciones (cedula, subtipo, fecha_inicial, dias,
                                acto_administrativo, fecha_acto_administrativo, numero_acto_administrativo, observaciones, codigo_vacacion, registro_origen_id)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (cedula_sel_v, accion_pausa, str(fecha_inicio_pausa), dias_pendientes_calc,
                                  acto_administrativo_a, str(fecha_acto_a) if fecha_acto_a else "", numero_acto_a, observaciones_a, codigo_pausa_nuevo,
                                  st.session_state.get("registro_pausa_id")))
                            conexion.commit()
                            conexion.close()
                            if "aplaz" in str(accion_pausa).lower():
                                st.session_state["mensaje_exito_vacacion"] = "Vacaciones aplazadas con éxito."
                            else:
                                st.session_state["mensaje_exito_vacacion"] = "Vacaciones interrumpidas con éxito."
                            del st.session_state["registro_pausa_id"]
                            del st.session_state["accion_pausa"]
                            st.rerun()

            # =========================================================
            # CONFIRMAR ELIMINACIÓN
            # =========================================================
            if st.session_state.get("confirmar_eliminar_vacacion"):
                datos_conf_v = st.session_state["confirmar_eliminar_vacacion"]
                st.warning(f"¿Estás segura de eliminar la novedad '{datos_conf_v['subtipo']}' del {datos_conf_v['fecha']}? Esta acción no se puede deshacer.")
                cconf1v, cconf2v = st.columns(2)
                with cconf1v:
                    if st.button("✅ Sí, eliminar", key="conf_del_vac"):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM vacaciones WHERE id=?", (datos_conf_v["id"],))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_vacacion"] = "🗑️ Novedad de vacaciones eliminada con éxito."
                        del st.session_state["confirmar_eliminar_vacacion"]
                        st.rerun()
                with cconf2v:
                    if st.button("✖️ Cancelar", key="cancel_del_vac"):
                        del st.session_state["confirmar_eliminar_vacacion"]
                        st.rerun()

            if st.session_state.get("ver_vacacion_id"):
                conexion = conectar()
                fila_ver_vac = pd.read_sql_query("SELECT * FROM vacaciones WHERE id=?", conexion, params=(st.session_state["ver_vacacion_id"],))
                conexion.close()
                if not fila_ver_vac.empty:
                    fv = fila_ver_vac.iloc[0]

                    dias_calendario_ver = ""
                    if fv["fecha_inicial"] and fv["fecha_final"]:
                        try:
                            fi_ver = pd.to_datetime(fv["fecha_inicial"]).date()
                            ff_ver = pd.to_datetime(fv["fecha_final"]).date()
                            dias_calendario_ver = (ff_ver - fi_ver).days + 1
                        except Exception:
                            pass

                    fi_causado_ver, ff_causado_ver = "—", "—"
                    if fv["subtipo"] in ["Disfrutar Vacaciones", "Reanudar Vacaciones"]:
                        conexion = conectar()
                        df_disfrutes_ver = pd.read_sql_query("""
                            SELECT id, fecha_inicial, fecha_final, dias FROM vacaciones
                            WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones') ORDER BY id
                        """, conexion, params=(fv["cedula"],))
                        conexion.close()
                        mapa_causado_ver = asignar_periodo_causado(periodos_vac, df_disfrutes_ver) if not df_disfrutes_ver.empty else {}
                        fi_causado_val, ff_causado_val = mapa_causado_ver.get(fv["id"], (None, None))
                        fi_causado_ver = str(fi_causado_val) if fi_causado_val else "—"
                        ff_causado_ver = str(ff_causado_val) if ff_causado_val else "—"

                    with st.container(border=True):
                        st.markdown(f"#### 👁️ Detalle de la Novedad de Vacaciones — {fv.get('codigo_vacacion') or '—'}")
                        c1, c2 = st.columns(2)
                        c1.markdown(f"**Subtipo**  \n{fv['subtipo']}")
                        c2.markdown(f"**Días Hábiles**  \n{fv['dias']}")

                        c9, c10 = st.columns(2)
                        c9.markdown(f"**Fecha Inicio Periodo Causado**  \n{fi_causado_ver}")
                        c10.markdown(f"**Fecha Final Periodo Causado**  \n{ff_causado_ver}")

                        c3, c4, c5 = st.columns(3)
                        c3.markdown(f"**Fecha Inicial Disfrute**  \n{fv['fecha_inicial'] or '—'}")
                        c4.markdown(f"**Fecha Final Disfrute**  \n{fv['fecha_final'] or '—'}")
                        c5.markdown(f"**Días Calendario**  \n{dias_calendario_ver or '—'}")

                        c11 = st.columns(1)[0]
                        c11.markdown(f"**Fecha de Retorno**  \n{fv['fecha_retorno'] or '—'}")

                        c6, c7, c8 = st.columns(3)
                        c6.markdown(f"**Acto Administrativo**  \n{fv['acto_administrativo'] or '—'}")
                        c7.markdown(f"**Número del Acto**  \n{fv['numero_acto_administrativo'] or '—'}")
                        c8.markdown(f"**Fecha del Acto**  \n{fv['fecha_acto_administrativo'] or '—'}")
                        st.markdown(f"**Observaciones**  \n{fv['observaciones'] or '—'}")
                        if st.button("✖️ Cerrar Detalle", key="cerrar_ver_vacacion"):
                            del st.session_state["ver_vacacion_id"]
                            st.rerun()

            if st.session_state.get("editando_vacacion_id"):
                conexion = conectar()
                fila_edit_vac = pd.read_sql_query("SELECT * FROM vacaciones WHERE id=?", conexion, params=(st.session_state["editando_vacacion_id"],))
                conexion.close()
                if not fila_edit_vac.empty:
                    fe = fila_edit_vac.iloc[0]
                    with st.container(border=True):
                        st.markdown(f"#### ✏️ Editar Novedad de Vacaciones — ID {fe['id']}")
                        st.caption("Por integridad de los cálculos, solo se pueden editar los datos del Acto Administrativo y las Observaciones. Si necesitas cambiar las fechas, elimina esta novedad y regístrala de nuevo.")
                        ce1, ce2, ce3 = st.columns(3)
                        with ce1:
                            acto_edit = st.selectbox("Acto Administrativo", lista_acto_administrativo[1:],
                                index=(lista_acto_administrativo[1:].index(fe["acto_administrativo"]) if fe["acto_administrativo"] in lista_acto_administrativo[1:] else 0),
                                key="edit_vac_acto")
                        with ce2:
                            numero_edit = st.text_input("Número Acto Administrativo", value=fe["numero_acto_administrativo"] or "", key="edit_vac_numero")
                        with ce3:
                            fecha_edit = st.date_input("Fecha Acto Administrativo",
                                value=pd.to_datetime(fe["fecha_acto_administrativo"]).date() if fe["fecha_acto_administrativo"] else None,
                                key="edit_vac_fecha")
                        obs_edit = st.text_area("Observaciones", value=fe["observaciones"] or "", key="edit_vac_obs")

                        ceb1, ceb2 = st.columns(2)
                        with ceb1:
                            if st.button("✖️ Cancelar", key="cancelar_edit_vac"):
                                del st.session_state["editando_vacacion_id"]
                                st.rerun()
                        with ceb2:
                            if st.button("💾 Guardar Cambios", type="primary", key="guardar_edit_vac"):
                                conexion = conectar()
                                cursor = conexion.cursor()
                                cursor.execute("""
                                    UPDATE vacaciones SET acto_administrativo=?, numero_acto_administrativo=?,
                                    fecha_acto_administrativo=?, observaciones=? WHERE id=?
                                """, (acto_edit, numero_edit, str(fecha_edit) if fecha_edit else "", obs_edit, fe["id"]))
                                conexion.commit()
                                conexion.close()
                                st.session_state["mensaje_exito_vacacion"] = "Novedad de vacaciones actualizada con éxito."
                                del st.session_state["editando_vacacion_id"]
                                st.rerun()

            st.markdown("---")
            st.markdown("#### 📋 Todas las Novedades de Vacaciones de este Empleado")
            conexion = conectar()
            df_vac_full = pd.read_sql_query("SELECT * FROM vacaciones WHERE cedula = ? ORDER BY id DESC", conexion, params=(cedula_sel_v,))
            conexion.close()

            if df_vac_full.empty:
                st.info("Este empleado aún no tiene novedades de vacaciones registradas.")
            else:
                df_disfrutes_export = df_vac_full[df_vac_full["subtipo"].isin(["Disfrutar Vacaciones", "Reanudar Vacaciones"])]
                mapa_causado_export = asignar_periodo_causado(periodos_vac, df_disfrutes_export) if not df_disfrutes_export.empty else {}

                filas_export_vac = []
                for _, r in df_vac_full.iterrows():
                    origen_exp = r.get("registro_origen_id")
                    id_causado_exp = int(origen_exp) if pd.notna(origen_exp) else r["id"]
                    fi_causado, ff_causado = mapa_causado_export.get(id_causado_exp, (None, None))
                    dias_calendario_exp = ""
                    if r["fecha_inicial"] and r["fecha_final"]:
                        try:
                            fi_exp = pd.to_datetime(r["fecha_inicial"]).date()
                            ff_exp = pd.to_datetime(r["fecha_final"]).date()
                            dias_calendario_exp = (ff_exp - fi_exp).days + 1
                        except Exception:
                            pass
                    filas_export_vac.append({
                        "Código": r.get("codigo_vacacion") or "—", "Subtipo": r["subtipo"],
                        "Fecha Inicio Periodo Causado": fi_causado if fi_causado else "",
                        "Fecha Final Periodo Causado": ff_causado if ff_causado else "",
                        "Días Hábiles": r["dias"],
                        "Fecha Inicial Disfrute": r["fecha_inicial"] or "",
                        "Fecha Final Disfrute": r["fecha_final"] or "",
                        "Días Calendario": dias_calendario_exp,
                        "Fecha de Retorno": r["fecha_retorno"] or "",
                        "Número Acto Administrativo": r["numero_acto_administrativo"] or "",
                        "Fecha Acto Administrativo": r["fecha_acto_administrativo"] or "",
                    })

                descargar_excel(pd.DataFrame(filas_export_vac), f"vacaciones_{cedula_sel_v}")

                st.markdown("""<style>
                .st-key-lista_vacaciones {overflow-x: auto; padding-bottom: 8px;}
                .st-key-lista_vacaciones [data-testid="stHorizontalBlock"] {min-width: 1700px; flex-wrap: nowrap !important; align-items: center;}
                .st-key-lista_vacaciones [data-testid="stColumn"] [data-testid="stHorizontalBlock"] {min-width: 0 !important;}
                </style>""", unsafe_allow_html=True)
                anchos_vf = [1.1, 1.3, 1.2, 1.2, 1.2, 1.2, 0.8, 0.8, 1.3, 1.2, 1.6]
                with st.container(key="lista_vacaciones"):
                    encabezado_vf = st.columns(anchos_vf)
                    for c, t in zip(encabezado_vf, ["Código", "Subtipo", "Inicio Causación", "Fin Causación", "Inicio Disfrute", "Fin Disfrute", "Días Háb.", "Días Cal.", "N° Resolución", "Fecha Resolución", "Acciones"]):
                        c.markdown(f"**{t}**")
                    st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                    for _, rv in df_vac_full.iterrows():
                        origen_rv = rv.get("registro_origen_id")
                        id_causado_rv = int(origen_rv) if pd.notna(origen_rv) else rv["id"]
                        fi_c, ff_c = mapa_causado_export.get(id_causado_rv, (None, None))
                        dias_cal = "—"
                        if rv["fecha_inicial"] and rv["fecha_final"]:
                            try:
                                dias_cal = (pd.to_datetime(rv["fecha_final"]).date() - pd.to_datetime(rv["fecha_inicial"]).date()).days + 1
                            except Exception:
                                pass
                        fcv = st.columns(anchos_vf)
                        fcv[0].write(str(rv.get("codigo_vacacion") or "—"))
                        fcv[1].write(str(rv["subtipo"]))
                        fcv[2].write(str(fi_c) if fi_c else "—")
                        fcv[3].write(str(ff_c) if ff_c else "—")
                        fcv[4].write(str(rv["fecha_inicial"] or "—"))
                        fcv[5].write(str(rv["fecha_final"] or "—"))
                        fcv[6].write(str(rv["dias"]))
                        fcv[7].write(str(dias_cal))
                        fcv[8].write(str(rv["numero_acto_administrativo"] or "—"))
                        fcv[9].write(str(rv["fecha_acto_administrativo"] or "—"))
                        with fcv[10]:
                            acv1, acv2, acv3 = st.columns(3)
                            with acv1:
                                if st.button("👁️", key=f"ver_vac_{rv['id']}", help="Ver"):
                                    st.session_state["ver_vacacion_id"] = int(rv["id"])
                                    st.rerun()
                            with acv2:
                                if st.button("✏️", key=f"editar_vac_{rv['id']}", help="Editar"):
                                    st.session_state["editando_vacacion_id"] = int(rv["id"])
                                    st.rerun()
                            with acv3:
                                if st.button("🗑️", key=f"eliminar_vac_{rv['id']}", help="Eliminar"):
                                    st.session_state["confirmar_eliminar_vacacion"] = {
                                        "id": int(rv["id"]), "subtipo": rv["subtipo"], "fecha": rv["fecha_inicial"] or rv["fecha_inicial"]
                                    }
                                    st.rerun()
# =========================================================
# PESTAÑA 3: NOVEDADES PERIÓDICAS
# =========================================================
with tabs[2]:
    if "vista_periodica" not in st.session_state:
        st.session_state["vista_periodica"] = "lista"
    if "editando_periodica_id" not in st.session_state:
        st.session_state["editando_periodica_id"] = None

    def limpiar_campos_periodica():
        claves = ["np_concepto","np_fecha_inicial","np_fecha_final","np_cuotas","combo_ant_np",
            "combo_ant_np_concepto","np_valor","np_acto_administrativo","np_fecha_acto_administrativo",
            "np_numero_acto_administrativo","np_observaciones","np_modo_calculo","np_porcentaje","np_entidad",
            "np_entidad_otro","np_linea_libranza","np_linea_nueva","np_banco_libranza","np_numero_credito",
            "np_cuotas_pagadas","np_cuotas_modo","np_tipo_embargo","np_tipo_embargo_otro","np_numero_proceso",
            "np_juzgado","np_juzgado_otro","np_demandante","np_tipo_doc_demandante","np_documento_demandante",
            "np_monto_embargar","np_fecha_oficio","np_numero_oficio","np_radicado","np_valor_descontar_manual",
            "np_fuero_sindical","np_archivo_emb","np_archivo_doc","np_tipo_documento_soporte",
            "np_numero_documento_soporte","np_fecha_documento_soporte"]
        for k in claves:
            if k in st.session_state:
                del st.session_state[k]

    seleccion_np = st.selectbox("Selecciona el Servidor Público", [""] + list(servidores_df["etiqueta"]), key="sel_periodica")

    if not seleccion_np:
        st.info("👆 Selecciona un servidor público para gestionar sus novedades periódicas.")
    else:
        def _volver_busq_np():
            limpiar_campos_periodica()
            st.session_state["vista_periodica"] = "lista"
            st.session_state["editando_periodica_id"] = None
            st.session_state["sel_periodica"] = ""

        st.button("⬅️ Volver a la búsqueda", on_click=_volver_busq_np, key="volver_periodicas")
        cedula_sel_np = seleccion_np.split(" - ")[0]

        if st.session_state.get("mensaje_exito_periodica"):
            st.success(st.session_state.pop("mensaje_exito_periodica"))

        # -------- VISTA LISTA --------
                
        if st.session_state["vista_periodica"] == "lista":
            if st.button("➕ Nueva Novedad Periódica"):
                st.session_state["editando_periodica_id"] = None
                limpiar_campos_periodica()
                st.session_state["vista_periodica"] = "form"
                st.rerun()

            if st.session_state.get("confirmar_eliminar_periodica"):
                datos_conf = st.session_state["confirmar_eliminar_periodica"]
                st.warning(f"¿Estás segura de eliminar la novedad '{datos_conf['concepto']}'?")
                cc1, cc2 = st.columns(2)
                with cc1:
                    if st.button("✅ Sí, eliminar", key="conf_del_np"):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM novedades_periodicas WHERE id=?", (datos_conf["id"],))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_periodica"] = "🗑️ Novedad eliminada con éxito."
                        del st.session_state["confirmar_eliminar_periodica"]
                        st.rerun()
                with cc2:
                    if st.button("✖️ Cancelar", key="cancel_del_np"):
                        del st.session_state["confirmar_eliminar_periodica"]
                        st.rerun()
            if st.session_state.get("ver_periodica_id"):
                conexion = conectar()
                fila_ver_np = pd.read_sql_query("SELECT * FROM novedades_periodicas WHERE id=?", conexion, params=(st.session_state["ver_periodica_id"],))
                conexion.close()
                if not fila_ver_np.empty:
                    fv = fila_ver_np.iloc[0]
                    with st.container(border=True):
                        st.markdown(f"#### 👁️ Detalle — {fv.get('codigo_novedad') or '—'}")
                        c1, c2 = st.columns(2)
                        c1.markdown(f"**Concepto**  \n{fv['concepto']}")
                        c2.markdown(f"**Valor**  \n${formatear_valor(fv['valor'])}")

                        _campos_det = [
                            ("Modo de cálculo", "modo_calculo", "t"), ("Porcentaje", "porcentaje", "pct"), ("Valor base", "valor_base", "$"),
                            ("Fecha inicial", "fecha_inicial", "t"), ("Fecha final", "fecha_final", "t"), ("Cuotas", "cuotas", "n"),
                            ("Cuotas pagadas", "cuotas_pagadas", "n"), ("Valor total", "valor_total", "$"), ("Valor acumulado", "valor_acumulado", "$"),
                            ("Saldo pendiente", "saldo_pendiente", "$"), ("Entidad", "entidad", "t"), ("Línea", "linea_libranza", "t"),
                            ("Banco", "banco_libranza", "t"), ("N° crédito", "numero_credito", "t"), ("Tipo de embargo", "tipo_embargo", "t"),
                            ("N° proceso", "numero_proceso", "t"), ("Juzgado", "juzgado", "t"), ("Demandante", "demandante", "t"),
                            ("Tipo doc. demandante", "tipo_doc_demandante", "t"), ("Documento demandante", "documento_demandante", "t"),
                            ("Monto a embargar", "monto_embargar", "$"), ("Valor a descontar (manual)", "valor_descontar_manual", "$"),
                            ("Base del embargo", "base_embargo", "t"), ("Fecha oficio", "fecha_oficio", "t"), ("N° oficio", "numero_oficio", "t"),
                            ("Radicado", "radicado", "t"), ("Fuero sindical", "fuero_sindical", "t"), ("Acto administrativo", "acto_administrativo", "t"),
                            ("N° acto administrativo", "numero_acto_administrativo", "t"), ("Fecha acto administrativo", "fecha_acto_administrativo", "t"),
                            ("Tipo doc. soporte", "tipo_documento_soporte", "t"), ("N° doc. soporte", "numero_documento_soporte", "t"),
                            ("Fecha doc. soporte", "fecha_documento_soporte", "t"), ("Modo de cuotas", "cuotas_modo", "t"),
                            ("Aplica prima de servicios", "aplica_prima_servicios", "t"), ("Aplica prima de navidad", "aplica_prima_navidad", "t"),
                        ]
                        _items_det = []
                        for _lab, _col, _tp in _campos_det:
                            _v = fv.get(_col)
                            if _v is None or (isinstance(_v, float) and pd.isna(_v)) or str(_v).strip() in ("", "0", "0.0"):
                                continue
                            if _tp == "pct":
                                _txt = "{:g} %".format(float(_v))
                            elif _tp == "$":
                                _txt = "$" + formatear_valor(_v)
                            elif _tp == "n":
                                _txt = str(int(float(_v)))
                            else:
                                _txt = str(_v)
                            _items_det.append((_lab, _txt))
                        for _k in range(0, len(_items_det), 3):
                            _cols_det = st.columns(3)
                            for _cd, (_lab, _txt) in zip(_cols_det, _items_det[_k:_k + 3]):
                                _cd.markdown(f"**{_lab}**  \n{_txt}")

                        st.markdown(f"**Observaciones**  \n{fv.get('observaciones') or '—'}")
                        if st.button("✖️ Cerrar Detalle", key="cerrar_ver_np"):
                            del st.session_state["ver_periodica_id"]
                            st.rerun()

            st.markdown("#### 📋 Novedades Periódicas de este Empleado")
            conexion = conectar()
            df_np_full = pd.read_sql_query("SELECT * FROM novedades_periodicas WHERE cedula=? ORDER BY id DESC", conexion, params=(cedula_sel_np,))
            conexion.close()

            if df_np_full.empty:
                st.info("Este empleado aún no tiene novedades periódicas registradas.")
            else:
                df_export_np = df_np_full.copy()
                df_export_np.loc[df_export_np["fecha_final"].isna() | (df_export_np["fecha_final"] == ""), "cuotas"] = None
                columnas_ordenadas = ["id", "cedula", "codigo_novedad", "concepto"] + [c for c in df_export_np.columns if c not in ("id", "cedula", "codigo_novedad", "concepto")]
                descargar_excel(df_export_np[columnas_ordenadas], f"novedades_periodicas_{cedula_sel_np}")
                
                st.markdown("""<style>
                .st-key-lista_periodicas {overflow-x: auto; padding-bottom: 8px;}
                .st-key-lista_periodicas [data-testid="stHorizontalBlock"] {min-width: 1500px; flex-wrap: nowrap !important; align-items: center;}
                .st-key-lista_periodicas [data-testid="stColumn"] [data-testid="stHorizontalBlock"] {min-width: 0 !important;}
                </style>""", unsafe_allow_html=True)
                anchos_np = [1.1, 1.3, 1.6, 1, 1, 0.6, 1, 1, 1.6]
                with st.container(key="lista_periodicas"):
                    encabezado_np = st.columns(anchos_np)
                    for c, t in zip(encabezado_np, ["Código", "Concepto", "Banco / Entidad", "Fecha Inicial", "Fecha Final", "Cuotas", "Valor", "Valor Total", "Acciones"]):
                        c.markdown(f"**{t}**")
                    st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                    for _, fn in df_np_full.iterrows():
                        banco_fila = texto_seguro(fn.get("banco_libranza")) or texto_seguro(fn.get("entidad")) or "—"
                        fc = st.columns(anchos_np)
                        fc[0].write(fn.get("codigo_novedad") or "—")
                        fc[1].write(fn["concepto"])
                        fc[2].write(banco_fila)
                        fc[3].write(fn["fecha_inicial"])
                        fc[4].write(fn["fecha_final"])
                        fc[5].write(fn["cuotas"] if (pd.notna(fn.get("fecha_final")) and str(fn.get("fecha_final")).strip()) else "")
                        fc[6].write(f"${formatear_valor(fn['valor'])}")
                        fc[7].write(f"${formatear_valor(fn['valor_total'])}")
                        with fc[8]:
                            ac1, ac2, ac3 = st.columns(3)
                            with ac1:
                                if st.button("👁️", key=f"ver_np_{fn['id']}", help="Ver"):
                                    st.session_state["ver_periodica_id"] = int(fn["id"])
                                    st.rerun()
                            with ac2:
                                if st.button("✏️", key=f"edit_np_{fn['id']}", help="Editar"):
                                    st.session_state["pending_cargar_periodica"] = fn.to_dict()
                                    st.session_state["vista_periodica"] = "form"
                                    st.rerun()
                            with ac3:
                                if st.button("🗑️", key=f"del_np_{fn['id']}", help="Eliminar"):
                                    st.session_state["confirmar_eliminar_periodica"] = {"id": int(fn["id"]), "concepto": fn["concepto"]}
                                    st.rerun()
                                                    
        # -------- VISTA FORM --------
                
        else:
            campos_float = ["porcentaje", "valor_base", "monto_embargar", "valor_descontar_manual", "valor"]
            campos_int = ["cuotas_pagadas", "cuotas"]

            if st.session_state.get("pending_cargar_periodica"):
                fn = st.session_state.pop("pending_cargar_periodica")
                for campo in ["concepto","fecha_inicial","fecha_final","valor","cuotas","acto_administrativo",
                    "numero_acto_administrativo","fecha_acto_administrativo","observaciones","modo_calculo",
                    "porcentaje","entidad","linea_libranza","banco_libranza","numero_credito","cuotas_pagadas",
                    "tipo_embargo","numero_proceso","juzgado","demandante","tipo_doc_demandante",
                    "documento_demandante","monto_embargar","fecha_oficio","numero_oficio","radicado",
                    "valor_descontar_manual","fuero_sindical","tipo_documento_soporte","numero_documento_soporte",
                    "fecha_documento_soporte","cuotas_modo","aplica_prima_servicios","aplica_prima_navidad","base_embargo"]:
                    valor_c = fn.get(campo)
                    if campo in ("fecha_inicial","fecha_final","fecha_acto_administrativo","fecha_oficio","fecha_documento_soporte"):
                        st.session_state[f"np_{campo}"] = pd.to_datetime(valor_c).date() if valor_c else None
                    elif campo in campos_float:
                        try:
                            st.session_state[f"np_{campo}"] = float(valor_c) if valor_c not in (None, "") and not (isinstance(valor_c, float) and pd.isna(valor_c)) else 0.0
                        except (ValueError, TypeError):
                            st.session_state[f"np_{campo}"] = 0.0
                    elif campo in campos_int:
                        try:
                            st.session_state[f"np_{campo}"] = int(float(valor_c)) if valor_c not in (None, "") and not (isinstance(valor_c, float) and pd.isna(valor_c)) else 0
                        except (ValueError, TypeError):
                            st.session_state[f"np_{campo}"] = 0
                    else:
                        st.session_state[f"np_{campo}"] = texto_seguro(valor_c)
                st.session_state["np_aplica_ps"] = (fn.get("aplica_prima_servicios") == "Sí")
                st.session_state["np_aplica_pn"] = (fn.get("aplica_prima_navidad") == "Sí")
                st.session_state["editando_periodica_id"] = int(fn["id"])
                st.session_state["combo_ant_np_concepto"] = fn.get("concepto")
                st.session_state["np_just_loaded"] = True

            just_loaded_pending = st.session_state.pop("np_just_loaded", False)

            st.markdown(f"##### {'✏️ Editar Novedad Periódica' if st.session_state['editando_periodica_id'] else '➕ Registrar Novedad Periódica'}")

            conexion = conectar()
            fila_srv = pd.read_sql_query("SELECT asignacion_basica, nivel_jerarquico, cargo FROM servidores WHERE cedula=?", conexion, params=(cedula_sel_np,))
            lineas_libranza_df = pd.read_sql_query("SELECT codigo, nombre FROM lineas_libranza ORDER BY id", conexion)
            conexion.close()
            asignacion_basica_emp = float(fila_srv["asignacion_basica"].iloc[0]) if not fila_srv.empty and fila_srv["asignacion_basica"].iloc[0] else 0.0
            nivel_emp = fila_srv["nivel_jerarquico"].iloc[0] if not fila_srv.empty else ""
            cargo_emp = fila_srv["cargo"].iloc[0] if not fila_srv.empty else ""
            es_nivel_alto = (nivel_emp in niveles_altos_prima_tecnica) or ("jefe" in (cargo_emp or "").lower())
            es_nivel_bajo = nivel_emp in niveles_bajos_prima_coordinacion and not es_nivel_alto

            col_concepto, col_codigo = st.columns([3, 1])
            with col_concepto:
                concepto = st.selectbox("Concepto", [""] + _conceptos_activos(conceptos_periodicos), key="np_concepto")
            with col_codigo:
                if concepto:
                    if st.session_state["editando_periodica_id"]:
                        conexion = conectar()
                        cod_actual = pd.read_sql_query("SELECT codigo_novedad FROM novedades_periodicas WHERE id=?", conexion, params=(st.session_state["editando_periodica_id"],))
                        conexion.close()
                        codigo_mostrar = cod_actual["codigo_novedad"].iloc[0] if not cod_actual.empty else "Se generará al guardar"
                    else:
                        codigo_mostrar = "Se generará al guardar"
                    st.text_input("Código", value=codigo_mostrar, disabled=True, key="np_codigo_display")

            if not just_loaded_pending and st.session_state.get("combo_ant_np_concepto") is not None and st.session_state.get("combo_ant_np_concepto") != concepto:
                editando_guardado = st.session_state.get("editando_periodica_id")
                limpiar_campos_periodica()
                st.session_state["np_concepto"] = concepto
                st.session_state["editando_periodica_id"] = editando_guardado
                st.session_state["combo_ant_np_concepto"] = concepto
                st.rerun()
            st.session_state["combo_ant_np_concepto"] = concepto

            fecha_inicial_np = fecha_final_np = fecha_acto_np = fecha_oficio_np = fecha_documento_soporte_np = None
            cuotas = 1
            valor = valor_total = porcentaje_val = valor_base = 0.0
            acto_administrativo_np = numero_acto_np = observaciones_np = ""
            modo_calculo = entidad_val = linea_libranza_val = banco_libranza_val = ""
            numero_credito = cuotas_pagadas = saldo_pendiente = ""
            tipo_embargo_val = numero_proceso = juzgado = demandante = tipo_doc_demandante = documento_demandante = ""
            monto_embargar = valor_descontar_manual = 0.0
            numero_oficio = radicado = fuero_sindical_val = ""
            tipo_documento_soporte_val = numero_documento_soporte_val = ""
            cuotas_modo = ""
            entidad_gen_req = False
            documentos_pendientes_np = st.session_state.get("np_docs_pendientes", [])

            _gr = _grupo_concepto(concepto)
            grupo_libranza = _gr == "Libranza"
            grupo_prima = _gr == "Prima"
            grupo_coop = _gr == "Aporte a cooperativa"
            grupo_sindical = _gr == "Cuota sindical"
            grupo_embargo = _gr == "Embargo"
            grupo_exequial = _gr in ("Póliza exequial", "Descuento a tercero")
            grupo_salud = _gr == "Plan de salud"
            grupo_retvol = _gr == "Retención voluntaria"
            grupo_con_docto_soporte = grupo_libranza or grupo_coop or grupo_sindical or grupo_embargo or grupo_exequial or grupo_retvol
            grupo_bloqueado = False

            alerta_cargo_bloqueante = None
            if concepto in ["Prima Técnica Salarial", "Prima Técnica No Salarial"] and not es_nivel_alto:
                alerta_cargo_bloqueante = "Esta novedad no es permitida para este cargo."
            if concepto == "Prima de Coordinación" and not es_nivel_bajo:
                alerta_cargo_bloqueante = "Esta novedad no es permitida para este cargo."

            if concepto and alerta_cargo_bloqueante:
                grupo_prima = False
                grupo_bloqueado = True

            if grupo_libranza:
                col1, col2 = st.columns(2)
                with col1:
                    op_lineas = [""] + lineas_libranza_df["nombre"].tolist() + ["Otro"]
                    linea_sel = st.selectbox("Línea", op_lineas, key="np_linea_libranza")
                    if linea_sel == "Otro":
                        linea_libranza_val = st.text_input("Nombre de la nueva línea", key="np_linea_nueva")
                    else:
                        linea_libranza_val = linea_sel
                with col2:
                    banco_libranza_val = st.selectbox("Tercero (Banco o Cooperativa)", _op_terceros("np_banco_libranza"), key="np_banco_libranza")
                    st.caption("Si no aparece, créelo en Parametrización > Terceros.")

                col3, col4 = st.columns(2)
                with col3:
                    numero_credito = st.text_input("Número del Crédito", key="np_numero_credito")
                with col4:
                    fecha_inicial_np = st.date_input("Fecha Inicial", value=None, key="np_fecha_inicial")

                col_ps, col_pn = st.columns(2)
                with col_ps:
                    aplica_ps_val = "Sí" if st.checkbox("Aplica para Prima de Servicios", key="np_aplica_ps") else "No"
                with col_pn:
                    aplica_pn_val = "Sí" if st.checkbox("Aplica para Prima de Navidad", key="np_aplica_pn") else "No"

                error_periodo_libranza = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_libranza:
                    st.error(f"⛔ {error_periodo_libranza}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    col5, col6 = st.columns(2)
                with col5:
                    if aplica_ps_val == "Sí" or aplica_pn_val == "Sí":
                        st.session_state["np_cuotas"] = 1
                        cuotas = st.number_input("Número de Cuotas", min_value=1, value=1, disabled=True, key="np_cuotas")
                    else:
                        cuotas = st.number_input("Número de Cuotas", min_value=1, value=1, key="np_cuotas")
                with col6:
                    valor = campo_valor_miles("Valor Cuota Mensual", "np_valor")

                if not grupo_bloqueado:
                    cuotas_pagadas_calc = 0
                    if fecha_inicial_np:
                        meses_transcurridos = (date.today().year - fecha_inicial_np.year) * 12 + (date.today().month - fecha_inicial_np.month)
                        if date.today().day < fecha_inicial_np.day:
                            meses_transcurridos -= 1
                        cuotas_pagadas_calc = max(0, min(int(cuotas), meses_transcurridos))
                    cuotas_pagadas = cuotas_pagadas_calc

                    combo_actual_np = (fecha_inicial_np, cuotas)
                    if fecha_inicial_np and cuotas and st.session_state.get("combo_ant_np") != combo_actual_np:
                        st.session_state["combo_ant_np"] = combo_actual_np
                        fc = (pd.Timestamp(fecha_inicial_np) + pd.DateOffset(months=int(cuotas))) - pd.Timedelta(days=1)
                        st.session_state["np_fecha_final"] = fc.date()
                    fecha_final_np = st.date_input("Fecha Final", value=None, key="np_fecha_final")
                    
                    novedad_calculada = f"Libranza {banco_libranza_val}".strip() if banco_libranza_val else "Libranza"
                    st.text_input("Novedad", value=novedad_calculada, disabled=True)

                    valor_total = valor * cuotas
                    cuotas_faltantes = max(0, cuotas - cuotas_pagadas_calc)
                    saldo_pendiente_calc = max(0.0, valor_total - (valor * cuotas_pagadas_calc))
                    col7, col8, col9, col10 = st.columns(4)
                    with col7:
                        st.text_input("Valor Total", value=f"${formatear_valor(valor_total)}", disabled=True)
                    with col8:
                        st.text_input("Cuotas Pagadas", value=str(cuotas_pagadas_calc), disabled=True)
                    with col9:
                        st.text_input("Cuotas Faltantes", value=str(cuotas_faltantes), disabled=True)
                    with col10:
                        st.text_input("Saldo Pendiente", value=f"${formatear_valor(saldo_pendiente_calc)}", disabled=True)
                    saldo_pendiente = saldo_pendiente_calc

            elif grupo_prima:
                st.text_input("Asignación Básica del Empleado", value=f"${formatear_valor(asignacion_basica_emp)}", disabled=True)
                col1, col2 = st.columns(2)
                with col1:
                    fecha_inicial_np = st.date_input("Fecha de Inicio", value=None, key="np_fecha_inicial")
                with col2:
                    fecha_final_np = st.date_input("Fecha Final (no obligatoria)", value=None, key="np_fecha_final")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    modo_calculo = st.radio("Modo de Cálculo", ["Porcentaje", "Valor Fijo"], horizontal=True, key="np_modo_calculo")
                    col3, col4 = st.columns(2)
                    if modo_calculo == "Porcentaje":
                        with col3:
                            porcentaje_val = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                        valor_base = asignacion_basica_emp
                        valor = valor_base * porcentaje_val / 100
                        with col4:
                            st.text_input("Valor de la Prima", value=f"${formatear_valor(valor)}", disabled=True)
                    else:
                        with col3:
                            valor = campo_valor_miles("Valor de la Prima ($)", "np_valor")
                    cuotas = 1
                    valor_total = valor

            elif grupo_coop:
                col1, col2 = st.columns(2)
                with col1:
                    op_entidad_coop = _op_terceros("np_entidad")
                    entidad_sel = st.selectbox("Entidad", op_entidad_coop, key="np_entidad")
                    entidad_val = st.text_input("Nombre de la Entidad", key="np_entidad_otro") if entidad_sel == "Otro" else entidad_sel
                with col2:
                    fecha_inicial_np = st.date_input("Fecha Inicial", value=None, key="np_fecha_inicial")

                novedad_calculada_coop = f"{concepto} {entidad_val}".strip() if entidad_val else concepto
                st.text_input("Novedad", value=novedad_calculada_coop, disabled=True)

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    col_a, col_b = st.columns(2)
                    with col_a:
                        cuotas_modo = st.radio("Tipo de Aporte", ["Indefinido", "Por Cuotas"], horizontal=True, key="np_cuotas_modo")
                    with col_b:
                        modo_calculo = st.radio("Modo de Cálculo", ["Valor Fijo", "Porcentaje"], horizontal=True, key="np_modo_calculo")

                    col3, col4, col5 = st.columns(3)
                    with col3:
                        if cuotas_modo == "Por Cuotas":
                            cuotas = st.number_input("Número de Cuotas", min_value=1, value=1, key="np_cuotas")
                        else:
                            cuotas = 1
                            st.text_input("Número de Cuotas", value="No aplica (Indefinido)", disabled=True)
                    with col4:
                        if modo_calculo == "Porcentaje":
                            porcentaje_val = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                        else:
                            valor = campo_valor_miles("Valor Mensual", "np_valor")
                    with col5:
                        if modo_calculo == "Porcentaje":
                            valor_base = asignacion_basica_emp
                            valor = float(int(valor_base * porcentaje_val / 100 + 0.5))
                            st.text_input("Valor Calculado", value=f"${formatear_valor(valor)}", disabled=True)
                        elif cuotas_modo == "Por Cuotas":
                            st.text_input("Valor Total", value=f"${formatear_valor(valor * cuotas)}", disabled=True, key="np_valor_total_coop")

                    if cuotas_modo == "Por Cuotas":
                        combo_actual_np = (fecha_inicial_np, cuotas)
                        if fecha_inicial_np and cuotas and st.session_state.get("combo_ant_np") != combo_actual_np:
                            st.session_state["combo_ant_np"] = combo_actual_np
                            fc = (pd.Timestamp(fecha_inicial_np) + pd.DateOffset(months=int(cuotas))) - pd.Timedelta(days=1)
                            st.session_state["np_fecha_final"] = fc.date()
                        fecha_final_np = st.date_input("Fecha Final", value=None, key="np_fecha_final")
                    valor_total = valor * cuotas

            elif grupo_sindical:
                st.text_input("Asignación Básica del Empleado", value=f"${formatear_valor(asignacion_basica_emp)}", disabled=True)
                col1, col2 = st.columns(2)
                with col1:
                    fuero_sindical_val = st.selectbox("Fuero Sindical", [""] + lista_fueros_sindicales, key="np_fuero_sindical")
                with col2:
                    fecha_inicial_np = st.date_input("Fecha de Inicio", value=None, key="np_fecha_inicial")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    fecha_final_np = st.date_input("Fecha Final (no obligatoria)", value=None, key="np_fecha_final")
                    porcentaje_val = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                    valor_base = asignacion_basica_emp
                    valor = valor_base * porcentaje_val / 100
                    st.text_input("Valor de la Cuota Sindical", value=f"${formatear_valor(valor)}", disabled=True)
                    cuotas = 1
                    valor_total = valor

            elif grupo_embargo:
                conexion = conectar()
                tipos_embargo_df = pd.read_sql_query("SELECT codigo, nombre FROM tipos_embargo_catalogo ORDER BY id", conexion)
                juzgados_df = pd.read_sql_query("SELECT codigo, nombre FROM juzgados_catalogo ORDER BY id", conexion)
                conexion.close()
                op_tipo_embargo = [""] + tipos_embargo_df["nombre"].tolist() + ["Otro"]
                op_juzgado = [""] + juzgados_df["nombre"].tolist() + ["Otro"]

                col1, col2 = st.columns(2)
                with col1:
                    tipo_embargo_sel = st.selectbox("Tipo de Embargo", op_tipo_embargo, key="np_tipo_embargo")
                with col2:
                    numero_proceso = st.text_input("Número del Proceso", key="np_numero_proceso")

                base_embargo_val = st.selectbox("Base del Embargo", ["", "Salario y Prestaciones", "Solo Salario"], key="np_base_embargo")
                if tipo_embargo_sel == "Otro":
                    tipo_embargo_val = st.text_input("Especifica el Tipo de Embargo", key="np_tipo_embargo_otro")
                else:
                    tipo_embargo_val = tipo_embargo_sel

                col3, col4 = st.columns(2)
                with col3:
                    juzgado_sel = st.selectbox("Juzgado", op_juzgado, key="np_juzgado")
                with col4:
                    demandante = st.text_input("Nombre del Demandante", key="np_demandante")
                if juzgado_sel == "Otro":
                    juzgado = st.text_input("Especifica el Juzgado", key="np_juzgado_otro")
                else:
                    juzgado = juzgado_sel
                    
                col5, col6 = st.columns(2)
                with col5:
                    tipo_doc_demandante = st.selectbox("Tipo de Documento del Demandante", ["", "CC", "CE", "NIT", "PA"], key="np_tipo_doc_demandante")
                with col6:
                    documento_demandante = st.text_input("Documento del Demandante", key="np_documento_demandante")
                col7, col8 = st.columns(2)
                with col7:
                    monto_embargar = campo_valor_miles("Monto a Embargar", "np_monto_embargar")
                with col8:
                    fecha_inicial_np = st.date_input("Fecha de Inicio", value=None, key="np_fecha_inicial")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    col11, col12 = st.columns(2)
                    with col11:
                        radicado = st.text_input("Radicado", key="np_radicado")
                    with col12:
                        st.write("")
                    col13, col14 = st.columns(2)
                    with col13:
                        porcentaje_val = st.number_input("Porcentaje a Descontar (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                    with col14:
                        valor_descontar_manual = campo_valor_miles("Valor a Descontar (opcional)", "np_valor_descontar_manual")
                    valor = valor_descontar_manual if valor_descontar_manual > 0 else (monto_embargar * porcentaje_val / 100)
                    acumulado_previo = 0.0
                    if st.session_state["editando_periodica_id"]:
                        conexion = conectar()
                        fila_ac = pd.read_sql_query("SELECT valor_acumulado FROM novedades_periodicas WHERE id=?", conexion, params=(st.session_state["editando_periodica_id"],))
                        conexion.close()
                        acumulado_previo = float(fila_ac["valor_acumulado"].iloc[0] or 0) if not fila_ac.empty else 0.0
                    saldo_pendiente_calc = max(0.0, monto_embargar - acumulado_previo)
                    st.text_input("Saldo Pendiente", value=f"${formatear_valor(saldo_pendiente_calc)}", disabled=True)
                    saldo_pendiente = saldo_pendiente_calc
                    cuotas = 1
                    valor_total = monto_embargar

                    st.markdown("###### Documento Soporte")
                    col_ds1, col_ds2, col_ds3 = st.columns(3)
                    with col_ds1:
                        tipo_documento_soporte_val = st.selectbox("Tipo de Documento Soporte", lista_acto_administrativo, key="np_tipo_documento_soporte")
                    with col_ds2:
                        numero_documento_soporte_val = st.text_input("Número de Documento Soporte", key="np_numero_documento_soporte")
                    with col_ds3:
                        fecha_documento_soporte_np = st.date_input("Fecha del Documento Soporte", value=None, key="np_fecha_documento_soporte")

                    st.markdown("###### Documentos Soporte")
                    archivo_emb = st.file_uploader("Adjuntar documento", type=["pdf", "jpg", "jpeg", "png"], key="np_archivo_emb")
                    if st.button("➕ Agregar Documento", key="np_add_doc"):
                        if archivo_emb is not None:
                            documentos_pendientes_np.append({"nombre": archivo_emb.name, "contenido": archivo_emb.read()})
                            st.session_state["np_docs_pendientes"] = documentos_pendientes_np
                            st.rerun()
                    for d in documentos_pendientes_np:
                        st.write(f"📄 {d['nombre']}")

            elif grupo_exequial:
                col1, col2 = st.columns(2)
                with col1:
                    op_entidad_exeq = _op_terceros("np_entidad")
                    entidad_sel = st.selectbox("Entidad", op_entidad_exeq, key="np_entidad")
                    entidad_val = st.text_input("Nombre de la Entidad", key="np_entidad_otro") if entidad_sel == "Otro" else entidad_sel
                with col2:
                    fecha_inicial_np = st.date_input("Fecha Inicial", value=None, key="np_fecha_inicial")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    modo_calculo = st.radio("Modo de Cálculo", ["Valor Fijo", "Porcentaje"], horizontal=True, key="np_modo_calculo")
                    col3, col4 = st.columns(2)
                    with col3:
                        fecha_final_np = st.date_input("Fecha Final", value=None, key="np_fecha_final")
                    with col4:
                        if modo_calculo == "Porcentaje":
                            porcentaje_val = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                            valor_base = asignacion_basica_emp
                            valor = valor_base * porcentaje_val / 100
                        else:
                            valor = campo_valor_miles("Valor Mensual", "np_valor")
                    cuotas = 1
                    valor_total = valor

            elif grupo_salud:
                col1, col2 = st.columns(2)
                with col1:
                    entidad_val = st.selectbox("Entidad", _op_terceros("np_entidad"), key="np_entidad")
                with col2:
                    fecha_inicial_np = st.date_input("Fecha Inicial", value=None, key="np_fecha_inicial")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    modo_calculo = st.radio("Modo de Cálculo", ["Valor Fijo", "Porcentaje"], horizontal=True, key="np_modo_calculo")
                    col3, col4 = st.columns(2)
                    with col3:
                        fecha_final_np = st.date_input("Fecha Final", value=None, key="np_fecha_final")
                    with col4:
                        if modo_calculo == "Porcentaje":
                            porcentaje_val = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                            valor_base = asignacion_basica_emp
                            valor = valor_base * porcentaje_val / 100
                        else:
                            valor = campo_valor_miles("Valor Mensual", "np_valor")
                    cuotas = 1
                    valor_total = valor

            elif grupo_retvol and not grupo_bloqueado:
                col1, col2 = st.columns(2)
                with col1:
                    fecha_inicial_np = st.date_input("Fecha Inicial", value=None, key="np_fecha_inicial")
                with col2:
                    fecha_final_np = st.date_input("Fecha Final (opcional)", value=None, key="np_fecha_final")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    cuotas = 1
                    modo_calculo = "Valor Fijo"
                    valor = campo_valor_miles("Valor mensual a retener", "np_valor")
                    valor_total = valor
                    st.caption("Se descuenta cada mes desde la Fecha Inicial. Sin Fecha Final queda indefinida hasta que se registre la fecha de terminación.")

                st.text_input("Novedad", value=concepto, disabled=True)

            elif concepto and not grupo_bloqueado:
                entidad_gen_pago = True
                entidad_gen_req = True
                op_entidad_gen = _op_terceros("np_entidad")
                entidad_sel = st.selectbox("Entidad", op_entidad_gen, key="np_entidad")
                entidad_val = st.text_input("Nombre de la Entidad", key="np_entidad_otro") if entidad_sel == "Otro" else entidad_sel
                col1, col2 = st.columns(2)
                with col1:
                    fecha_inicial_np = st.date_input("Fecha Inicial", value=None, key="np_fecha_inicial")
                with col2:
                    tipo_duracion_np = st.radio("Duración", ["Indefinido", "Por Cuotas"], horizontal=True, key="np_tipo_duracion")

                error_periodo_grupo = validar_periodo_abierto(fecha_inicial_np) if fecha_inicial_np else None
                if error_periodo_grupo:
                    st.error(f"⛔ {error_periodo_grupo}")
                    grupo_bloqueado = True
                    st.session_state["np_alerta_ya_mostrada"] = True
                else:
                    st.session_state["np_alerta_ya_mostrada"] = False

                if not grupo_bloqueado:
                    if tipo_duracion_np == "Por Cuotas":
                        cuotas = st.number_input("Número de Cuotas", min_value=1, value=1, key="np_cuotas")
                        combo_actual_np = (fecha_inicial_np, cuotas)
                        if fecha_inicial_np and cuotas and st.session_state.get("combo_ant_np") != combo_actual_np:
                            st.session_state["combo_ant_np"] = combo_actual_np
                            fc = (pd.Timestamp(fecha_inicial_np) + pd.DateOffset(months=int(cuotas))) - pd.Timedelta(days=1)
                            st.session_state["np_fecha_final"] = fc.date()
                    else:
                        cuotas = 1
                        st.text_input("Número de Cuotas", value="No aplica (Indefinido)", disabled=True, key="np_cuotas_disp_generico")

                    fecha_final_np = st.date_input("Fecha Final", value=None, key="np_fecha_final")
                    modo_calculo = st.radio("Modo de Cálculo", ["Valor Fijo", "Porcentaje"], horizontal=True, key="np_modo_calculo")
                    if modo_calculo == "Porcentaje":
                        porcentaje_val = st.number_input("Porcentaje (%)", min_value=0.0, max_value=100.0, step=0.1, key="np_porcentaje")
                        valor_base = asignacion_basica_emp
                        valor = valor_base * porcentaje_val / 100
                        st.text_input("Valor", value=f"${formatear_valor(valor)}", disabled=True)
                    else:
                        valor = campo_valor_miles("Valor (cuota mensual)", "np_valor")
                    valor_total = valor * cuotas if tipo_duracion_np == "Por Cuotas" else valor
                    st.text_input("Valor Total", value=f"${formatear_valor(valor_total)}", disabled=True, key="np_valor_total_generico")

                st.text_input("Novedad", value=concepto, disabled=True)

            alertas_np = []
            error_periodo_np = None
            if fecha_inicial_np and fecha_final_np and fecha_final_np < fecha_inicial_np:
                alertas_np.append("La Fecha Final no puede ser anterior a la Fecha Inicial.")
            if concepto and fecha_inicial_np:
                error_periodo_np = validar_periodo_abierto(fecha_inicial_np)
                if error_periodo_np:
                    alertas_np.append(error_periodo_np)
            if alerta_cargo_bloqueante:
                alertas_np.append(alerta_cargo_bloqueante)

            if error_periodo_np and error_periodo_np in alertas_np and st.session_state.get("np_alerta_ya_mostrada"):
                alertas_np_mostrar = [a for a in alertas_np if a != error_periodo_np]
            else:
                alertas_np_mostrar = alertas_np

            if concepto and alertas_np_mostrar:
                st.markdown("##### 🚨 Alertas Inteligentes")
                for a in alertas_np_mostrar:
                    st.error(f"⛔ {a}")

            st.markdown("---")
                  
            # Documento Soporte / Acto Administrativo (grupos con documento genérico: libranza, coop, sindical)
            if grupo_con_docto_soporte and not grupo_embargo:
                st.markdown("###### Solicitud del servidor (radicado)" if grupo_retvol else "###### Documento Soporte")
                col_ds1, col_ds2, col_ds3 = st.columns(3)
                with col_ds1:
                    tipo_documento_soporte_val = st.selectbox("Tipo de Documento", lista_acto_administrativo, key="np_tipo_documento_soporte")
                with col_ds2:
                    numero_documento_soporte_val = st.text_input("Número de Radicado" if grupo_retvol else "Número de Documento", key="np_numero_documento_soporte")
                with col_ds3:
                    fecha_documento_soporte_np = st.date_input("Fecha del Radicado" if grupo_retvol else "Fecha del Documento", value=None, key="np_fecha_documento_soporte")
                archivo_doc = st.file_uploader("Adjuntar Documento Soporte", type=["pdf", "jpg", "jpeg", "png"], key="np_archivo_doc")
                if st.button("➕ Agregar Documento", key="np_add_doc_2"):
                    if archivo_doc is not None:
                        documentos_pendientes_np.append({"nombre": archivo_doc.name, "contenido": archivo_doc.read()})
                        st.session_state["np_docs_pendientes"] = documentos_pendientes_np
                        st.rerun()
                for d in documentos_pendientes_np:
                    st.write(f"📄 {d['nombre']}")
                acto_administrativo_np = "Documento Soporte"
            elif not grupo_embargo and concepto and not grupo_con_docto_soporte and not grupo_bloqueado:
                st.markdown("###### Acto Administrativo")
                col5, col6, col7 = st.columns(3)
                with col5:
                    acto_administrativo_np = st.selectbox("Tipo de Acto Administrativo", lista_acto_administrativo, key="np_acto_administrativo")
                with col6:
                    numero_acto_np = st.text_input("Número Acto Administrativo", key="np_numero_acto_administrativo")
                with col7:
                    fecha_acto_np = st.date_input("Fecha Acto Administrativo", value=None, key="np_fecha_acto_administrativo")

            if concepto and not grupo_bloqueado:
                observaciones_np = st.text_area("Observaciones", key="np_observaciones")
                
            # Histórico (solo Prima y Sindical), después de diligenciar, antes del listado general
            if grupo_prima or grupo_sindical:
                st.markdown("###### Histórico de Porcentajes / Valores")
                conexion = conectar()
                hist_np_df = pd.read_sql_query("""
                    SELECT fecha_inicial, fecha_final, porcentaje, valor, valor_base
                    FROM novedades_periodicas WHERE cedula=? AND concepto=? ORDER BY fecha_inicial DESC
                """, conexion, params=(cedula_sel_np, concepto))
                conexion.close()
                if hist_np_df.empty:
                    st.caption("Este empleado aún no tiene registros previos de este concepto.")
                else:
                    st.dataframe(hist_np_df, use_container_width=True, hide_index=True)

            st.markdown("---")
            if concepto and not alerta_cargo_bloqueante:
                st.markdown("##### ✅ Lista de Verificación")
                campos_check_np = [("Concepto", concepto), ("Fecha Inicial", fecha_inicial_np), ("Valor", valor)]
                if grupo_libranza:
                    campos_check_np += [("Línea", linea_libranza_val), ("Banco o Cooperativa", banco_libranza_val),
                        ("Número del Crédito", numero_credito), ("Número de Cuotas", cuotas), ("Fecha Final", fecha_final_np)]
                elif grupo_prima:
                    campos_check_np += [("Fecha Final", fecha_final_np), ("Modo de Cálculo", modo_calculo)]
                    if modo_calculo == "Porcentaje":
                        campos_check_np.append(("Porcentaje", porcentaje_val))
                elif grupo_coop:
                    campos_check_np += [("Entidad", entidad_val), ("Tipo de Aporte", cuotas_modo), ("Modo de Cálculo", modo_calculo)]
                elif grupo_sindical:
                    campos_check_np += [("Fuero Sindical", fuero_sindical_val), ("Porcentaje", porcentaje_val)]
                elif grupo_embargo:
                    campos_check_np += [("Tipo de Embargo", tipo_embargo_val), ("Número del Proceso", numero_proceso),
                        ("Juzgado", juzgado), ("Nombre del Demandante", demandante), ("Documento del Demandante", documento_demandante),
                        ("Monto a Embargar", monto_embargar), ("Radicado", radicado)]
                elif grupo_exequial or grupo_salud:
                    campos_check_np += [("Entidad", entidad_val), ("Fecha Final", fecha_final_np)]
                elif entidad_gen_req:
                    campos_check_np += [("Entidad", entidad_val)]
                if grupo_con_docto_soporte:
                    campos_check_np += [("Tipo de Documento Soporte", tipo_documento_soporte_val),
                        ("Número de Documento Soporte", numero_documento_soporte_val)]
                cc1, cc2, cc3, cc4 = st.columns(4)
                for i, (nombre_c, valor_c) in enumerate(campos_check_np):
                    with [cc1, cc2, cc3, cc4][i % 4]:
                        st.markdown(f"{'✅' if valor_c else '◻️'} {nombre_c}")
                   
            col_c1, col_c2 = st.columns(2)
            with col_c1:
                if st.button("✖️ Cancelar", use_container_width=True, key="cancelar_np"):
                    st.session_state["editando_periodica_id"] = None
                    st.session_state["np_docs_pendientes"] = []
                    limpiar_campos_periodica()
                    st.session_state["vista_periodica"] = "lista"
                    st.rerun()
            with col_c2:
                if not grupo_bloqueado:
                    boton_texto_np = "✏️ Actualizar Novedad" if st.session_state["editando_periodica_id"] else "💾 Guardar Novedad Periódica"
                    if st.button(boton_texto_np, type="primary", use_container_width=True, key="guardar_np"):
                        if alertas_np:
                            st.error("⛔ No es posible guardar mientras existan alertas bloqueantes.")
                        elif not concepto or not fecha_inicial_np:
                            st.warning("⚠️ Debes indicar el Concepto y la Fecha Inicial.")
                        elif entidad_gen_req and not entidad_val:
                            st.warning("⚠️ Debes seleccionar la Entidad (si no está en la lista, elige «Otro» y escribe el nombre).")
                        elif grupo_retvol and not valor:
                            st.warning("⚠️ Debes indicar el Valor mensual a retener.")
                        else:
                            if st.session_state.get("np_linea_libranza") == "Otro" and linea_libranza_val and linea_libranza_val not in lineas_libranza_df["nombre"].tolist():
                                conexion = conectar()
                                cursor = conexion.cursor()
                                cursor.execute("SELECT COUNT(*) FROM lineas_libranza")
                                nuevo_num = cursor.fetchone()[0] + 1
                                cursor.execute("INSERT INTO lineas_libranza (codigo, nombre) VALUES (?, ?)", (f"LIB-{nuevo_num:03d}", linea_libranza_val))
                                conexion.commit()
                                conexion.close()

                            if st.session_state.get("np_tipo_embargo") == "Otro" and tipo_embargo_val:
                                conexion = conectar()
                                cursor = conexion.cursor()
                                cursor.execute("SELECT nombre FROM tipos_embargo_catalogo WHERE nombre=?", (tipo_embargo_val,))
                                if not cursor.fetchone():
                                    cursor.execute("SELECT COUNT(*) FROM tipos_embargo_catalogo")
                                    nuevo_num_emb = cursor.fetchone()[0] + 1
                                    cursor.execute("INSERT INTO tipos_embargo_catalogo (codigo, nombre) VALUES (?, ?)", (f"EMB-T-{nuevo_num_emb:03d}", tipo_embargo_val))
                                conexion.commit()
                                conexion.close()
                            
                            if st.session_state.get("np_juzgado") == "Otro" and juzgado:
                                conexion = conectar()
                                cursor = conexion.cursor()
                                cursor.execute("SELECT nombre FROM juzgados_catalogo WHERE nombre=?", (juzgado,))
                                if not cursor.fetchone():
                                    cursor.execute("SELECT COUNT(*) FROM juzgados_catalogo")
                                    nuevo_num_juz = cursor.fetchone()[0] + 1
                                    cursor.execute("INSERT INTO juzgados_catalogo (codigo, nombre) VALUES (?, ?)", (f"JUZ-{nuevo_num_juz:03d}", juzgado))
                                conexion.commit()
                                conexion.close()

                            conexion = conectar()
                            cursor = conexion.cursor()
                            datos = {
                                "concepto": concepto, "fecha_inicial": str(fecha_inicial_np),
                                "aplica_prima_servicios": aplica_ps_val if grupo_libranza else "No",
                                "aplica_prima_navidad": aplica_pn_val if grupo_libranza else "No",
                                "base_embargo": base_embargo_val if grupo_embargo else "Salario y Prestaciones",
                                "novedad_calculada": (
                                      f"Libranza {banco_libranza_val}".strip() if grupo_libranza and banco_libranza_val
                                    else f"{concepto} {entidad_val}".strip() if grupo_coop and entidad_val
                                    else f"{concepto} {fuero_sindical_val}".strip() if grupo_sindical and fuero_sindical_val
                                    else concepto
                                ),
                                "fecha_final": str(fecha_final_np) if fecha_final_np else "",
                                "valor": valor, "cuotas": cuotas, "valor_total": valor_total,
                                "acto_administrativo": acto_administrativo_np,
                                "fecha_acto_administrativo": str(fecha_acto_np) if fecha_acto_np else "",
                                "numero_acto_administrativo": numero_acto_np, "observaciones": observaciones_np,
                                "modo_calculo": modo_calculo, "porcentaje": porcentaje_val, "valor_base": valor_base,
                                "entidad": entidad_val, "linea_libranza": linea_libranza_val, "banco_libranza": banco_libranza_val,
                                "numero_credito": numero_credito, "cuotas_pagadas": cuotas_pagadas, "saldo_pendiente": saldo_pendiente,
                                "tipo_embargo": tipo_embargo_val, "numero_proceso": numero_proceso, "juzgado": juzgado,
                                "demandante": demandante, "tipo_doc_demandante": tipo_doc_demandante,
                                "documento_demandante": documento_demandante, "monto_embargar": monto_embargar,
                                "fecha_oficio": str(fecha_oficio_np) if fecha_oficio_np else "", "numero_oficio": numero_oficio,
                                "radicado": radicado, "valor_descontar_manual": valor_descontar_manual,
                                "fuero_sindical": fuero_sindical_val, "tipo_documento_soporte": tipo_documento_soporte_val,
                                "numero_documento_soporte": numero_documento_soporte_val,
                                "fecha_documento_soporte": str(fecha_documento_soporte_np) if fecha_documento_soporte_np else "",
                                "cuotas_modo": cuotas_modo,
                            }
                            if st.session_state["editando_periodica_id"]:
                                nid = st.session_state["editando_periodica_id"]
                                set_clause = ", ".join(f"{k}=?" for k in datos)
                                cursor.execute(f"UPDATE novedades_periodicas SET {set_clause} WHERE id=?", list(datos.values()) + [nid])
                                novedad_id = nid
                                mensaje = "✅ Los datos fueron actualizados con éxito."
                            else:
                                prefijo = mapa_prefijo_novedad.get(concepto, "NOV")
                                anio_nov = fecha_inicial_np.year
                                cursor.execute("SELECT COUNT(*) FROM novedades_periodicas WHERE codigo_novedad LIKE ?", (f"{prefijo}-{anio_nov}-%",))
                                secuencial = cursor.fetchone()[0] + 1
                                codigo_novedad = f"{prefijo}-{anio_nov}-{secuencial:05d}"
                                datos["cedula"] = cedula_sel_np
                                datos["valor_acumulado"] = 0
                                datos["codigo_novedad"] = codigo_novedad
                                columnas_ins = ", ".join(datos.keys())
                                placeholders = ", ".join(["?"] * len(datos))
                                cursor.execute(f"INSERT INTO novedades_periodicas ({columnas_ins}) VALUES ({placeholders})", list(datos.values()))
                                novedad_id = cursor.lastrowid
                                mensaje = f"✅ Novedad '{concepto}' registrada con éxito. Código: {codigo_novedad}"

                            for d in documentos_pendientes_np:
                                cursor.execute("INSERT INTO novedades_periodicas_documentos (novedad_id, nombre_archivo, contenido) VALUES (?, ?, ?)",
                                    (novedad_id, d["nombre"], d["contenido"]))

                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_periodica"] = mensaje
                            st.session_state["editando_periodica_id"] = None
                            st.session_state["np_docs_pendientes"] = []
                            limpiar_campos_periodica()
                            st.session_state["vista_periodica"] = "lista"
                            st.rerun()
                                    
# =========================================================
# PESTAÑA 4: INFORMACIÓN TRIBUTARIA
# =========================================================
with tabs[3]:
    if "vista_tributaria" not in st.session_state:
        st.session_state["vista_tributaria"] = "lista"
    if "editando_tributaria_id" not in st.session_state:
        st.session_state["editando_tributaria_id"] = None

    lista_procedimiento = ["", "Procedimiento 1", "Procedimiento 2"]
    lista_categorias_dependientes = [
        "Hijos hasta 18 años",
        "Hijos entre 18 y 25 años estudiando",
        "Hijos mayores de 18 años en situación de dependencia",
        "Cónyuge o compañero(a) permanente en situación de dependencia",
        "Padres y hermanos en situación de dependencia",
    ]
    lista_tipo_doc_dependiente = ["", "RC - Registro Civil", "TI - Tarjeta de Identidad", "CC - Cédula de Ciudadanía", "CE - Cédula de Extranjería"]

    conexion = conectar()
    fondos_avfp_df = pd.read_sql_query("SELECT codigo, nombre FROM fondos_avfp ORDER BY id", conexion)
    conexion.close()

    def limpiar_campos_tributaria():
        for i in range(4):
            for k in [f"trib_dep_tipo_{i}", f"trib_dep_tipodoc_{i}", f"trib_dep_numdoc_{i}", f"trib_dep_nombre_{i}"]:
                if k in st.session_state:
                    del st.session_state[k]
        for i in range(4):
            for k in [f"rex_tipo_{i}", f"rex_entidad_{i}", f"rex_cuenta_{i}", f"rex_valor_{i}",
                      f"rex_fecha_inicio_{i}", f"rex_cuotas_{i}", f"rex_fecha_final_{i}",
                      f"rex_num_radicado_{i}", f"rex_fecha_radicado_{i}"]:
                if k in st.session_state:
                    del st.session_state[k]
        for k in ["trib_procedimiento", "trib_porcentaje", "trib_fecha_inicio", "trib_fecha_final",
                  "trib_num_radicado", "trib_fecha_radicado", "trib_intereses", "trib_medicina", "trib_registra_deducibles"]:
            if k in st.session_state:
                del st.session_state[k]

    def editar_tributaria(reg_id):
        conexion = conectar()
        fila_completa = pd.read_sql_query("SELECT * FROM tributaria_registros WHERE id=?", conexion, params=(int(reg_id),)).iloc[0]
        deps_previos = pd.read_sql_query("SELECT * FROM tributaria_dependientes WHERE tributaria_id=?", conexion, params=(int(reg_id),))
        rex_previos = pd.read_sql_query("SELECT * FROM tributaria_rentas_exentas WHERE cedula=?", conexion, params=(cedula_trib,))
        conexion.close()
        st.session_state["trib_procedimiento"] = fila_completa.get("procedimiento") or ""
        st.session_state["trib_porcentaje"] = float(fila_completa.get("porcentaje_retencion") or 0)
        st.session_state["trib_fecha_inicio"] = pd.to_datetime(fila_completa["fecha_inicio"]).date() if fila_completa.get("fecha_inicio") else None
        st.session_state["trib_fecha_final"] = pd.to_datetime(fila_completa["fecha_final"]).date() if fila_completa.get("fecha_final") else None
        st.session_state["trib_num_radicado"] = fila_completa.get("numero_radicado") or ""
        st.session_state["trib_fecha_radicado"] = pd.to_datetime(fila_completa["fecha_radicado"]).date() if fila_completa.get("fecha_radicado") else None
        st.session_state["trib_intereses"] = float(fila_completa.get("valor_intereses_hipotecarios") or 0)
        st.session_state["trib_medicina"] = float(fila_completa.get("valor_medicina_prepagada") or 0)
        tiene_deducibles_prev = (
            bool(fila_completa.get("fecha_inicio"))
            or float(fila_completa.get("valor_intereses_hipotecarios") or 0) > 0
            or float(fila_completa.get("valor_medicina_prepagada") or 0) > 0
            or len(deps_previos) > 0 or len(rex_previos) > 0
        )
        st.session_state["trib_registra_deducibles"] = "Sí" if tiene_deducibles_prev else "No"
        for i in range(min(4, len(deps_previos))):
            dp = deps_previos.iloc[i]
            st.session_state[f"trib_dep_tipo_{i}"] = dp.get("tipo_dependiente") or ""
            st.session_state[f"trib_dep_tipodoc_{i}"] = dp.get("tipo_documento") or ""
            st.session_state[f"trib_dep_numdoc_{i}"] = dp.get("numero_documento") or ""
            st.session_state[f"trib_dep_nombre_{i}"] = dp.get("nombre") or ""
        for i in range(min(4, len(rex_previos))):
            rp = rex_previos.iloc[i]
            st.session_state[f"rex_tipo_{i}"] = rp.get("tipo_renta_exenta") or ""
            st.session_state[f"rex_entidad_{i}"] = rp.get("entidad") or ""
            st.session_state[f"rex_cuenta_{i}"] = rp.get("numero_cuenta") or ""
            st.session_state[f"rex_valor_{i}"] = float(rp.get("valor_mensual") or 0)
            st.session_state[f"rex_cuotas_{i}"] = int(rp.get("cuotas") or 0)
            st.session_state[f"rex_fecha_inicio_{i}"] = pd.to_datetime(rp["fecha_inicio"]).date() if rp.get("fecha_inicio") else None
            st.session_state[f"rex_fecha_final_{i}"] = pd.to_datetime(rp["fecha_final"]).date() if rp.get("fecha_final") else None
            st.session_state[f"rex_num_radicado_{i}"] = rp.get("numero_radicado") or ""
            st.session_state[f"rex_fecha_radicado_{i}"] = pd.to_datetime(rp["fecha_radicado"]).date() if rp.get("fecha_radicado") else None
        st.session_state["editando_tributaria_id"] = int(reg_id)
        st.session_state["vista_tributaria"] = "form"
        st.rerun()

    seleccion_trib = st.selectbox("Selecciona el Servidor Público", [""] + list(servidores_df["etiqueta"]), key="sel_tributaria")

    if not seleccion_trib:
        st.info("👆 Selecciona un servidor público para registrar su información tributaria.")
    else:
        def _volver_busq_trib():
            limpiar_campos_tributaria()
            st.session_state["vista_tributaria"] = "lista"
            st.session_state["editando_tributaria_id"] = None
            st.session_state["sel_tributaria"] = ""

        st.button("⬅️ Volver a la búsqueda", on_click=_volver_busq_trib, key="volver_tributaria")
        cedula_trib = seleccion_trib.split(" - ")[0]

        if st.session_state.get("mensaje_exito_tributaria"):
            st.success(st.session_state.pop("mensaje_exito_tributaria"))

        # -------- VISTA LISTA --------
        if st.session_state["vista_tributaria"] == "lista":
            if st.button("➕ Nuevo Registro Tributario"):
                st.session_state["editando_tributaria_id"] = None
                limpiar_campos_tributaria()
                conexion = conectar()
                ultimo_trib = pd.read_sql_query(
                    "SELECT procedimiento, porcentaje_retencion FROM tributaria_registros WHERE cedula=? ORDER BY id DESC LIMIT 1",
                    conexion, params=(cedula_trib,))
                conexion.close()
                if not ultimo_trib.empty:
                    st.session_state["trib_procedimiento"] = ultimo_trib.iloc[0]["procedimiento"] or ""
                    st.session_state["trib_porcentaje"] = float(ultimo_trib.iloc[0]["porcentaje_retencion"] or 0)
                st.session_state["vista_tributaria"] = "form"
                st.rerun()

            if st.session_state.get("confirmar_eliminar_tributaria"):
                datos_conf = st.session_state["confirmar_eliminar_tributaria"]
                st.warning(f"¿Estás segura de eliminar el registro tributario del {datos_conf['fecha_inicio']} a {datos_conf['fecha_final']}?")
                cc1, cc2 = st.columns(2)
                with cc1:
                    if st.button("✅ Sí, eliminar", key="conf_del_trib"):
                        conexion = conectar()
                        cursor = conexion.cursor()
                        cursor.execute("DELETE FROM tributaria_dependientes WHERE tributaria_id=?", (datos_conf["id"],))
                        cursor.execute("DELETE FROM tributaria_registros WHERE id=?", (datos_conf["id"],)); cursor.execute("DELETE FROM tributaria_rentas_exentas WHERE cedula=? AND NOT EXISTS (SELECT 1 FROM tributaria_registros WHERE cedula=?)", (cedula_trib, cedula_trib))
                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_tributaria"] = "🗑️ Registro tributario eliminado con éxito."
                        del st.session_state["confirmar_eliminar_tributaria"]
                        st.rerun()
                with cc2:
                    if st.button("✖️ Cancelar", key="cancel_del_trib"):
                        del st.session_state["confirmar_eliminar_tributaria"]
                        st.rerun()
            
            st.markdown("#### 📋 Registros Tributarios de este Empleado")
            conexion = conectar()
            hist_trib_df = pd.read_sql_query("""
                SELECT id, fecha_inicio, fecha_final, numero_radicado, fecha_radicado, procedimiento,
                       porcentaje_retencion, valor_intereses_hipotecarios, valor_medicina_prepagada
                FROM tributaria_registros WHERE cedula=? ORDER BY id DESC
            """, conexion, params=(cedula_trib,))
            deps_count_df = pd.read_sql_query("""
                SELECT tributaria_id, COUNT(*) as cantidad FROM tributaria_dependientes GROUP BY tributaria_id
            """, conexion)
            rex_totales_df = pd.read_sql_query("""
                SELECT tipo_renta_exenta, SUM(valor_mensual) as total FROM tributaria_rentas_exentas
                WHERE cedula=? GROUP BY tipo_renta_exenta
            """, conexion, params=(cedula_trib,))
            conexion.close()

            valor_afc_total = 0.0
            valor_avfp_total = 0.0
            for _, r in rex_totales_df.iterrows():
                if r["tipo_renta_exenta"] == "AFC":
                    valor_afc_total = float(r["total"] or 0)
                elif r["tipo_renta_exenta"] == "AVFP":
                    valor_avfp_total = float(r["total"] or 0)

            if hist_trib_df.empty:
                st.info("Este empleado aún no tiene registros tributarios.")
            else:
                conexion = conectar()
                hist_trib_export = pd.read_sql_query("SELECT * FROM tributaria_registros WHERE cedula=? ORDER BY id DESC", conexion, params=(cedula_trib,))
                conexion.close()
                descargar_excel(hist_trib_export.drop(columns=["documento_intereses", "documento_medicina"], errors="ignore"), f"tributaria_{cedula_trib}")

                _vacio = lambda v: pd.isna(v) or str(v).strip() == ""
                _txt = lambda v: "—" if _vacio(v) else str(v)
                _num = lambda v: 0.0 if pd.isna(v) else float(v)
                st.markdown("""<style>
.st-key-lista_trib_ded, .st-key-lista_trib_dep, .st-key-lista_trib_rex { overflow-x: auto; width: 100%; }
.st-key-lista_trib_ded [data-testid="stHorizontalBlock"], .st-key-lista_trib_dep [data-testid="stHorizontalBlock"] { min-width: 950px; flex-wrap: nowrap !important; align-items: center; }
.st-key-lista_trib_rex [data-testid="stHorizontalBlock"] { min-width: 1400px; flex-wrap: nowrap !important; align-items: center; }
.st-key-lista_trib_ded [data-testid="stColumn"] [data-testid="stHorizontalBlock"], .st-key-lista_trib_dep [data-testid="stColumn"] [data-testid="stHorizontalBlock"], .st-key-lista_trib_rex [data-testid="stColumn"] [data-testid="stHorizontalBlock"] { min-width: 0 !important; }
</style>""", unsafe_allow_html=True)

                reg_proc = hist_trib_df.iloc[0]
                txt_proc = _txt(reg_proc["procedimiento"])
                if reg_proc["procedimiento"] == "Procedimiento 2":
                    txt_proc += f" — {reg_proc['porcentaje_retencion']}%"
                cp1, cpv, cp2, cp3 = st.columns([3, 1.2, 1.2, 1.2], vertical_alignment="center")
                cp1.markdown(f"**Procedimiento de Retención:** {txt_proc}")
                with cpv:
                    if st.button("👁️ Ver", key="ver_proc_trib", use_container_width=True):
                        st.session_state["ver_tributaria_id"] = int(reg_proc["id"])
                        st.rerun()
                with cp2:
                    if st.button("✏️ Editar", key="edit_proc_trib", use_container_width=True):
                        editar_tributaria(int(reg_proc["id"]))
                with cp3:
                    if st.button("🗑️ Eliminar", key="del_proc_trib", use_container_width=True):
                        st.session_state["confirmar_eliminar_tributaria"] = {"id": int(reg_proc["id"]), "fecha_inicio": reg_proc["fecha_inicio"], "fecha_final": reg_proc["fecha_final"]}
                        st.rerun()

                if st.session_state.get("confirmar_eliminar_trib_item"):
                    ci = st.session_state["confirmar_eliminar_trib_item"]
                    st.warning(f"¿Estás segura de eliminar {ci['desc']}?")
                    ci1, ci2 = st.columns(2)
                    with ci1:
                        if st.button("✅ Sí, eliminar", key="conf_del_trib_item"):
                            conexion = conectar()
                            conexion.execute(f"DELETE FROM {ci['tabla']} WHERE rowid=?", (ci["rid"],))
                            conexion.commit()
                            conexion.close()
                            st.session_state["mensaje_exito_tributaria"] = "🗑️ Registro eliminado con éxito."
                            del st.session_state["confirmar_eliminar_trib_item"]
                            st.rerun()
                    with ci2:
                        if st.button("✖️ Cancelar", key="cancel_del_trib_item"):
                            del st.session_state["confirmar_eliminar_trib_item"]
                            st.rerun()

                regs_ded = [r for _, r in hist_trib_df.iterrows() if not (
                    _vacio(r["fecha_inicio"]) and _vacio(r["fecha_final"]) and _vacio(r["numero_radicado"]) and _vacio(r["fecha_radicado"])
                    and _num(r["valor_intereses_hipotecarios"]) == 0 and _num(r["valor_medicina_prepagada"]) == 0)]
                if regs_ded:
                    st.markdown("###### Deducibles registrados")
                    anc_ded = [1.1, 1.1, 1.2, 1.1, 1.3, 1.3, 1.8]
                    with st.container(key="lista_trib_ded"):
                        enc = st.columns(anc_ded)
                        for c, t in zip(enc, ["F. Inicio", "F. Final", "Radicado", "F. Radicado", "Intereses", "Medicina", "Acciones"]):
                            c.markdown(f"**{t}**")
                        st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                        for ht in regs_ded:
                            fc = st.columns(anc_ded, vertical_alignment="center")
                            fc[0].write(_txt(ht["fecha_inicio"]))
                            fc[1].write(_txt(ht["fecha_final"]))
                            fc[2].write(_txt(ht["numero_radicado"]))
                            fc[3].write(_txt(ht["fecha_radicado"]))
                            fc[4].write(f"${formatear_valor(_num(ht['valor_intereses_hipotecarios']))}")
                            fc[5].write(f"${formatear_valor(_num(ht['valor_medicina_prepagada']))}")
                            with fc[6]:
                                b1, b2, b3 = st.columns(3)
                                with b1:
                                    if st.button("👁️", help="Ver", key=f"ver_trib_{ht['id']}", use_container_width=True):
                                        st.session_state["ver_tributaria_id"] = int(ht["id"])
                                        st.rerun()
                                with b2:
                                    if st.button("✏️", help="Editar", key=f"edit_trib_{ht['id']}", use_container_width=True):
                                        editar_tributaria(int(ht["id"]))
                                with b3:
                                    if st.button("🗑️", help="Eliminar", key=f"del_trib_{ht['id']}", use_container_width=True):
                                        st.session_state["confirmar_eliminar_tributaria"] = {"id": int(ht["id"]), "fecha_inicio": ht["fecha_inicio"], "fecha_final": ht["fecha_final"]}
                                        st.rerun()

                conexion = conectar()
                deps_df = pd.read_sql_query("SELECT rowid AS rid, * FROM tributaria_dependientes WHERE tributaria_id IN (SELECT id FROM tributaria_registros WHERE cedula=?)", conexion, params=(cedula_trib,))
                rex_df = pd.read_sql_query("SELECT rowid AS rid, * FROM tributaria_rentas_exentas WHERE cedula=?", conexion, params=(cedula_trib,))
                conexion.close()

                if not deps_df.empty:
                    st.markdown("###### Dependientes registrados")
                    anc_dep = [2.4, 1.6, 1.4, 1.8, 1.5, 1.9]
                    with st.container(key="lista_trib_dep"):
                        enc = st.columns(anc_dep)
                        for c, t in zip(enc, ["Tipo de Dependiente", "Tipo de Documento", "Número de Documento", "Nombre", "Soporte", "Acciones"]):
                            c.markdown(f"**{t}**")
                        st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                        for _, d in deps_df.iterrows():
                            fc = st.columns(anc_dep, vertical_alignment="center")
                            fc[0].write(_txt(d["tipo_dependiente"]))
                            fc[1].write(_txt(d["tipo_documento"]))
                            fc[2].write(_txt(d["numero_documento"]))
                            fc[3].write(_txt(d["nombre"]))
                            fc[4].write(_txt(d["documento_soporte_nombre"]))
                            with fc[5]:
                                bv, b1, b2 = st.columns(3)
                                with bv:
                                    if st.button("👁️", help="Ver", key=f"ver_dep_{d['rid']}", use_container_width=True):
                                        st.session_state["ver_tributaria_id"] = int(d["tributaria_id"])
                                        st.rerun()
                                with b1:
                                    if st.button("✏️", help="Editar", key=f"edit_dep_{d['rid']}", use_container_width=True):
                                        editar_tributaria(int(d["tributaria_id"]))
                                with b2:
                                    if st.button("🗑️", help="Eliminar", key=f"del_dep_{d['rid']}", use_container_width=True):
                                        st.session_state["confirmar_eliminar_trib_item"] = {"tabla": "tributaria_dependientes", "rid": int(d["rid"]), "desc": f"el dependiente {_txt(d['nombre'])}"}
                                        st.rerun()

                if not rex_df.empty:
                    st.markdown("###### Rentas Exentas (AFC / AVFP) registradas")
                    anc_rex = [0.8, 1.7, 1.3, 1.2, 1.1, 1.1, 0.7, 1.1, 1.1, 1.3, 1.9]
                    with st.container(key="lista_trib_rex"):
                        enc = st.columns(anc_rex)
                        for c, t in zip(enc, ["Tipo", "Banco / Fondo", "N° Cuenta", "Valor Mensual", "F. Inicio", "F. Final", "Cuotas", "Radicado", "F. Radicado", "Soporte", "Acciones"]):
                            c.markdown(f"**{t}**")
                        st.markdown("<hr style='margin:2px 0 8px 0;'>", unsafe_allow_html=True)
                        for _, rx in rex_df.iterrows():
                            fc = st.columns(anc_rex, vertical_alignment="center")
                            fc[0].write(_txt(rx["tipo_renta_exenta"]))
                            fc[1].write(_txt(rx["entidad"]))
                            fc[2].write(_txt(rx["numero_cuenta"]))
                            fc[3].write(f"${formatear_valor(_num(rx['valor_mensual']))}")
                            fc[4].write(_txt(rx["fecha_inicio"]))
                            fc[5].write(_txt(rx["fecha_final"]))
                            fc[6].write(str(int(_num(rx["cuotas"]))))
                            fc[7].write(_txt(rx["numero_radicado"]))
                            fc[8].write(_txt(rx["fecha_radicado"]))
                            fc[9].write(_txt(rx["documento_soporte_nombre"]))
                            with fc[10]:
                                bv, b1, b2 = st.columns(3)
                                with bv:
                                    if st.button("👁️", help="Ver", key=f"ver_rex_{rx['rid']}", use_container_width=True):
                                        st.session_state["ver_tributaria_id"] = int(hist_trib_df.iloc[0]["id"])
                                        st.rerun()
                                with b1:
                                    if st.button("✏️", help="Editar", key=f"edit_rex_{rx['rid']}", use_container_width=True):
                                        editar_tributaria(int(hist_trib_df.iloc[0]["id"]))
                                with b2:
                                    if st.button("🗑️", help="Eliminar", key=f"del_rex_{rx['rid']}", use_container_width=True):
                                        st.session_state["confirmar_eliminar_trib_item"] = {"tabla": "tributaria_rentas_exentas", "rid": int(rx["rid"]), "desc": f"la renta exenta {_txt(rx['tipo_renta_exenta'])} de {_txt(rx['entidad'])}"}
                                        st.rerun()

            if st.session_state.get("ver_tributaria_id"):
                    conexion = conectar()
                    fila_ver_t = pd.read_sql_query("SELECT * FROM tributaria_registros WHERE id=?", conexion, params=(st.session_state["ver_tributaria_id"],))
                    deps_ver = pd.read_sql_query("SELECT * FROM tributaria_dependientes WHERE tributaria_id=?", conexion, params=(st.session_state["ver_tributaria_id"],))
                    rex_ver = pd.read_sql_query("SELECT * FROM tributaria_rentas_exentas WHERE cedula=?", conexion, params=(cedula_trib,))
                    conexion.close()
                    if not fila_ver_t.empty:
                        vt = fila_ver_t.iloc[0]
                        with st.container(border=True):
                            st.markdown("#### 👁️ Detalle del Registro Tributario")
                            c1, c2, c3 = st.columns(3)
                            c1.markdown(f"**Procedimiento**  \n{vt['procedimiento'] or '—'}")
                            c2.markdown(f"**% Retención**  \n{vt['porcentaje_retencion']}%")
                            c3.markdown(f"**Radicado**  \n{vt['numero_radicado'] or '—'}")

                            c4, c5 = st.columns(2)
                            c4.markdown(f"**Intereses de Vivienda**  \n${formatear_valor(vt['valor_intereses_hipotecarios'])}")
                            c5.markdown(f"**Medicina Prepagada**  \n${formatear_valor(vt['valor_medicina_prepagada'])}")

                            if not deps_ver.empty:
                                st.markdown("**Dependientes:**")
                                st.dataframe(deps_ver[["tipo_dependiente", "nombre", "numero_documento"]], use_container_width=True, hide_index=True)
                            if not rex_ver.empty:
                                st.markdown("**Rentas Exentas (AFC/AVFP):**")
                                rex_ver_fmt = rex_ver[["tipo_renta_exenta", "entidad", "numero_cuenta", "valor_mensual", "numero_radicado", "fecha_radicado"]].copy()
                                rex_ver_fmt["valor_mensual"] = rex_ver_fmt["valor_mensual"].apply(lambda v: f"${formatear_valor(v)}")
                                st.dataframe(rex_ver_fmt, use_container_width=True, hide_index=True)

                            if st.button("✖️ Cerrar Detalle", key="cerrar_ver_trib"):
                                del st.session_state["ver_tributaria_id"]
                                st.rerun()

        # -------- VISTA FORM --------
        else:
            st.markdown(f"##### {'✏️ Editar Registro Tributario' if st.session_state['editando_tributaria_id'] else '➕ Nuevo Registro Tributario'}")

            col_p5, col_p6, col_p7 = st.columns(3)
            with col_p5:
                procedimiento_trib = st.selectbox("Procedimiento de Retención", lista_procedimiento, key="trib_procedimiento")
            with col_p6:
                if procedimiento_trib == "Procedimiento 2":
                    porcentaje_trib = st.number_input("Porcentaje de Retención (%)", min_value=0.0, max_value=100.0, step=0.1, key="trib_porcentaje")
                else:
                    porcentaje_trib = 0.0
                    st.text_input("Porcentaje de Retención (%)", value="No aplica (solo Procedimiento 2)", disabled=True)
            with col_p7:
                registra_deducibles_trib = st.selectbox("¿Va a registrar deducibles?", ["", "Sí", "No"], key="trib_registra_deducibles")

            fecha_inicio_trib = None
            fecha_final_trib = None
            fecha_radicado = None
            numero_radicado = ""
            valor_intereses_trib = 0.0
            valor_medicina_trib = 0.0
            doc_intereses = None
            doc_medicina = None
            filas_rentas_exentas = []
            filas_dependientes_trib = []

            if registra_deducibles_trib == "Sí":
                st.markdown("###### Deducibles para efectos de la Retención")
                col_p1, col_p2, col_p3, col_p4 = st.columns(4)
                with col_p1:
                    fecha_inicio_trib = st.date_input("Fecha de Inicio", value=None, key="trib_fecha_inicio")
                with col_p2:
                    fecha_final_trib = st.date_input("Fecha Final", value=None, key="trib_fecha_final")
                with col_p3:
                    numero_radicado = st.text_input("Número de Radicado", key="trib_num_radicado")
                with col_p4:
                    fecha_radicado = st.date_input("Fecha de Radicado", value=None, key="trib_fecha_radicado")

                col_d1, col_d2 = st.columns(2)
                with col_d1:
                    valor_intereses_trib = campo_valor_miles("Intereses o corrección monetaria por préstamo de vivienda", "trib_intereses")
                    doc_intereses = st.file_uploader("Documento soporte (intereses)", type=["pdf", "jpg", "jpeg", "png"], key="trib_doc_intereses")
                with col_d2:
                    valor_medicina_trib = campo_valor_miles("Pagos por medicina prepagada o seguros de salud", "trib_medicina")
                    doc_medicina = st.file_uploader("Documento soporte (medicina)", type=["pdf", "jpg", "jpeg", "png"], key="trib_doc_medicina")

                st.markdown("###### Dependientes (hasta 4)")
                filas_dependientes_trib = []
                for i in range(4):
                    with st.expander(f"Dependiente {i+1}", expanded=bool(st.session_state.get(f"trib_dep_nombre_{i}"))):
                        cd1, cd2, cd3, cd4, cd5 = st.columns(5)
                        with cd1:
                            tipo_dep_trib = st.selectbox("Tipo de Dependiente", [""] + lista_categorias_dependientes, key=f"trib_dep_tipo_{i}")
                        with cd2:
                            tipo_doc_dep_trib = st.selectbox("Tipo de Documento", lista_tipo_doc_dependiente, key=f"trib_dep_tipodoc_{i}")
                        with cd3:
                            numero_doc_dep_trib = st.text_input("Número de Documento", key=f"trib_dep_numdoc_{i}")
                        with cd4:
                            nombre_dep_trib = st.text_input("Nombre del Dependiente", key=f"trib_dep_nombre_{i}")
                        with cd5:
                            doc_dependiente = st.file_uploader("Documento soporte", type=["pdf", "jpg", "jpeg", "png"], key=f"trib_dep_doc_{i}")
                        if tipo_dep_trib and nombre_dep_trib:
                            filas_dependientes_trib.append((
                                tipo_dep_trib, tipo_doc_dep_trib, numero_doc_dep_trib, nombre_dep_trib,
                                doc_dependiente.read() if doc_dependiente else None,
                                doc_dependiente.name if doc_dependiente else ""
                            ))

                st.markdown("###### Rentas Exentas (AFC / AVFP) — hasta 4")
                filas_rentas_exentas = []
                for i in range(4):
                    with st.expander(f"Renta Exenta {i+1}", expanded=bool(st.session_state.get(f"rex_valor_{i}"))):
                        cr1, cr2, cr3 = st.columns(3)
                        with cr1:
                            tipo_rex = st.selectbox("Tipo", ["", "AFC", "AVFP"], key=f"rex_tipo_{i}")
                        with cr2:
                            if tipo_rex == "AFC":
                                entidad_rex = st.selectbox("Banco (AFC)", [""] + lista_bancos_cooperativas, key=f"rex_entidad_{i}")
                            elif tipo_rex == "AVFP":
                                entidad_rex = st.selectbox("Fondo de Pensiones (AVFP)", [""] + fondos_avfp_df["nombre"].tolist(), key=f"rex_entidad_{i}")
                            else:
                                entidad_rex = ""
                                st.text_input("Entidad", value="Elige primero el Tipo", disabled=True, key=f"rex_entidad_disp_{i}")
                        with cr3:
                            numero_cuenta_rex = st.text_input("Número de Cuenta", key=f"rex_cuenta_{i}")

                        cr4, cr5, cr6, cr6b = st.columns(4)
                        with cr4:
                            valor_mensual_rex = campo_valor_miles("Valor Mensual del Aporte", f"rex_valor_{i}")
                        with cr5:
                            fecha_inicio_rex = st.date_input("Fecha de Inicio", value=None, key=f"rex_fecha_inicio_{i}")
                        with cr6:
                            cuotas_rex = st.number_input("Número de Cuotas", min_value=0, value=0, key=f"rex_cuotas_{i}")

                        combo_actual_rex = (fecha_inicio_rex, cuotas_rex)
                        if fecha_inicio_rex and cuotas_rex and st.session_state.get(f"combo_ant_rex_{i}") != combo_actual_rex:
                            st.session_state[f"combo_ant_rex_{i}"] = combo_actual_rex
                            fc_rex = (pd.Timestamp(fecha_inicio_rex) + pd.DateOffset(months=int(cuotas_rex))) - pd.Timedelta(days=1)
                            st.session_state[f"rex_fecha_final_{i}"] = fc_rex.date()
                        with cr6b:
                            fecha_final_rex = st.date_input("Fecha Final", value=None, key=f"rex_fecha_final_{i}")

                        cr7, cr8, cr9 = st.columns(3)
                        with cr7:
                            num_radicado_rex = st.text_input("Número de Radicado", key=f"rex_num_radicado_{i}")
                        with cr8:
                            fecha_radicado_rex = st.date_input("Fecha de Radicado", value=None, key=f"rex_fecha_radicado_{i}")
                        with cr9:
                            doc_rex = st.file_uploader("Documento soporte", type=["pdf", "jpg", "jpeg", "png"], key=f"rex_doc_{i}")

                        if tipo_rex and valor_mensual_rex:
                            filas_rentas_exentas.append({
                                "tipo": tipo_rex, "entidad": entidad_rex, "numero_cuenta": numero_cuenta_rex,
                                "valor_mensual": valor_mensual_rex, "fecha_inicio": fecha_inicio_rex, "cuotas": cuotas_rex,
                                "fecha_final": fecha_final_rex, "numero_radicado": num_radicado_rex,
                                "fecha_radicado": fecha_radicado_rex,
                                "doc_bytes": doc_rex.read() if doc_rex else None,
                                "doc_nombre": doc_rex.name if doc_rex else "",
                            })


            st.markdown("---")
            col_c1, col_c2 = st.columns(2)
            with col_c1:
                if st.button("✖️ Cancelar", use_container_width=True, key="cancelar_trib"):
                    st.session_state["editando_tributaria_id"] = None
                    limpiar_campos_tributaria()
                    st.session_state["vista_tributaria"] = "lista"
                    st.rerun()
            with col_c2:
                boton_texto_trib = "✏️ Actualizar Registro" if st.session_state["editando_tributaria_id"] else "💾 Guardar Registro Tributario"
                if st.button(boton_texto_trib, type="primary", use_container_width=True, key="guardar_trib"):
                    if not procedimiento_trib or registra_deducibles_trib not in ("Sí", "No"):
                        st.warning("⚠️ Debes indicar el Procedimiento de Retención y si va a registrar deducibles.")
                        st.stop()
                    conexion = conectar()
                    cursor = conexion.cursor()

                    if st.session_state["editando_tributaria_id"]:
                        tid = st.session_state["editando_tributaria_id"]
                        cursor.execute("SELECT documento_intereses, documento_intereses_nombre, documento_medicina, documento_medicina_nombre FROM tributaria_registros WHERE id=?", (tid,))
                        doc_actual = cursor.fetchone()
                        doc_int_bytes = doc_intereses.read() if doc_intereses else (doc_actual[0] if doc_actual else None)
                        doc_int_nombre = doc_intereses.name if doc_intereses else (doc_actual[1] if doc_actual else "")
                        doc_med_bytes = doc_medicina.read() if doc_medicina else (doc_actual[2] if doc_actual else None)
                        doc_med_nombre = doc_medicina.name if doc_medicina else (doc_actual[3] if doc_actual else "")

                        cursor.execute("""
                            UPDATE tributaria_registros SET fecha_inicio=?, fecha_final=?, numero_radicado=?, fecha_radicado=?,
                            procedimiento=?, porcentaje_retencion=?, valor_intereses_hipotecarios=?, documento_intereses=?, documento_intereses_nombre=?,
                            valor_medicina_prepagada=?, documento_medicina=?, documento_medicina_nombre=? WHERE id=?
                        """, (str(fecha_inicio_trib) if fecha_inicio_trib else "", str(fecha_final_trib) if fecha_final_trib else "",
                              numero_radicado, str(fecha_radicado) if fecha_radicado else "", procedimiento_trib, porcentaje_trib,
                              valor_intereses_trib, doc_int_bytes, doc_int_nombre, valor_medicina_trib, doc_med_bytes, doc_med_nombre, tid))

                        cursor.execute("DELETE FROM tributaria_dependientes WHERE tributaria_id=?", (tid,))
                        for tipo_dep, tipo_doc_dep, num_doc_dep, nom_dep, doc_bytes_dep, doc_nombre_dep in filas_dependientes_trib:
                            cursor.execute("""
                                INSERT INTO tributaria_dependientes (tributaria_id, tipo_dependiente, tipo_documento, numero_documento, nombre, documento_soporte, documento_soporte_nombre)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                            """, (tid, tipo_dep, tipo_doc_dep, num_doc_dep, nom_dep, doc_bytes_dep, doc_nombre_dep))

                        cursor.execute("DELETE FROM tributaria_rentas_exentas WHERE cedula=?", (cedula_trib,))
                        for rex in filas_rentas_exentas:
                            cursor.execute("""
                                INSERT INTO tributaria_rentas_exentas (cedula, tipo_renta_exenta, entidad, numero_cuenta,
                                valor_mensual, fecha_inicio, cuotas, fecha_final, numero_radicado, fecha_radicado,
                                documento_soporte, documento_soporte_nombre)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (cedula_trib, rex["tipo"], rex["entidad"], rex["numero_cuenta"], rex["valor_mensual"],
                                  str(rex["fecha_inicio"]) if rex["fecha_inicio"] else "", int(rex.get("cuotas") or 0),
                                  str(rex["fecha_final"]) if rex["fecha_final"] else "", rex["numero_radicado"],
                                  str(rex["fecha_radicado"]) if rex["fecha_radicado"] else "",
                                  rex["doc_bytes"], rex["doc_nombre"]))

                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_tributaria"] = "✅ Los datos fueron actualizados con éxito."
                    else:
                        cursor.execute("""
                            INSERT INTO tributaria_registros (cedula, fecha_inicio, fecha_final, numero_radicado, fecha_radicado,
                            procedimiento, porcentaje_retencion, valor_intereses_hipotecarios, documento_intereses, documento_intereses_nombre,
                            valor_medicina_prepagada, documento_medicina, documento_medicina_nombre, fecha_registro)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                        """, (cedula_trib, str(fecha_inicio_trib) if fecha_inicio_trib else "", str(fecha_final_trib) if fecha_final_trib else "",
                              numero_radicado, str(fecha_radicado) if fecha_radicado else "", procedimiento_trib, porcentaje_trib,
                              valor_intereses_trib, doc_intereses.read() if doc_intereses else None, doc_intereses.name if doc_intereses else "",
                              valor_medicina_trib, doc_medicina.read() if doc_medicina else None, doc_medicina.name if doc_medicina else ""))
                        tributaria_id = cursor.lastrowid; cursor.execute("DELETE FROM tributaria_rentas_exentas WHERE cedula=?", (cedula_trib,))

                        for tipo_dep, tipo_doc_dep, num_doc_dep, nom_dep, doc_bytes_dep, doc_nombre_dep in filas_dependientes_trib:
                            cursor.execute("""
                                INSERT INTO tributaria_dependientes (tributaria_id, tipo_dependiente, tipo_documento, numero_documento, nombre, documento_soporte, documento_soporte_nombre)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                            """, (tributaria_id, tipo_dep, tipo_doc_dep, num_doc_dep, nom_dep, doc_bytes_dep, doc_nombre_dep))

                        for rex in filas_rentas_exentas:
                            cursor.execute("""
                                INSERT INTO tributaria_rentas_exentas (cedula, tipo_renta_exenta, entidad, numero_cuenta,
                                valor_mensual, fecha_inicio, cuotas, fecha_final, numero_radicado, fecha_radicado,
                                documento_soporte, documento_soporte_nombre)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (cedula_trib, rex["tipo"], rex["entidad"], rex["numero_cuenta"], rex["valor_mensual"],
                                  str(rex["fecha_inicio"]) if rex["fecha_inicio"] else "", int(rex.get("cuotas") or 0),
                                  str(rex["fecha_final"]) if rex["fecha_final"] else "", rex["numero_radicado"],
                                  str(rex["fecha_radicado"]) if rex["fecha_radicado"] else "",
                                  rex["doc_bytes"], rex["doc_nombre"]))

                        conexion.commit()
                        conexion.close()
                        st.session_state["mensaje_exito_tributaria"] = "✅ Registro tributario guardado con éxito."

                    st.session_state["editando_tributaria_id"] = None
                    limpiar_campos_tributaria()
                    st.session_state["vista_tributaria"] = "lista"
                    st.rerun()