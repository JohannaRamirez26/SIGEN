import streamlit as st
import sqlite3
from datetime import date

def conectar():
    return sqlite3.connect("sigen.db")


def _leer_admin():
    campos = ["arl", "caja_compensacion", "fondo_cesantias", "arl_nit", "caja_compensacion_nit",
              "fondo_cesantias_nit", "icbf_nombre", "icbf_nit", "sena_nombre", "sena_nit"]
    try:
        con = conectar()
        fila = con.execute("SELECT " + ", ".join(campos) + " FROM entidad_config WHERE id=1").fetchone()
        con.close()
        return dict(zip(campos, fila)) if fila else {}
    except Exception:
        return {}


def _nit_sugerido(nombre, tipo):
    if not nombre:
        return ""
    base = nombre.split("(")[0].strip().upper()
    intentos = [base]
    primera = base.split(" ")[0] if base else ""
    if len(primera) >= 5:
        intentos.append(primera)
    try:
        con = conectar()
        for texto in intentos:
            filas = con.execute("SELECT DISTINCT nit FROM catalogos_prestadores WHERE tipo=? AND UPPER(nombre) LIKE ?",
                                (tipo, "%" + texto + "%")).fetchall()
            if len(filas) == 1:
                con.close()
                return str(filas[0][0] or "")
        con.close()
    except Exception:
        pass
    return ""

lista_arl = ["", "ARL Sura", "Positiva Compañía de Seguros", "Colmena Seguros", "Seguros Bolívar ARL",
             "Colpatria ARL", "Equidad Seguros ARL", "Liberty Seguros ARL", "Mapfre Seguros ARL"]
def _cajas_del_catalogo():
    try:
        con = conectar()
        filas = con.execute("SELECT DISTINCT nombre FROM catalogos_prestadores WHERE tipo='CCF'").fetchall()
        con.close()
    except Exception:
        filas = []
    return [""] + sorted({str(f[0]) for f in filas if f[0]})


lista_cajas = _cajas_del_catalogo()
lista_fondos_cesantias = ["", "Fondo Nacional del Ahorro (FNA)", "Porvenir", "Protección", "Colfondos", "Skandia (Old Mutual)"]
lista_bancos = ["", "Bancolombia", "Banco de Bogotá", "Davivienda", "BBVA Colombia", "Banco de Occidente",
                "Banco Popular", "Banco AV Villas", "Banco Caja Social", "Banco Agrario de Colombia"]
lista_tipo_entidad = ["", "Entidad Pública del Orden Nacional", "Entidad Pública del Orden Territorial",
                       "Entidad Descentralizada", "Empresa Social del Estado"]
lista_tipo_cuenta = ["", "Ahorros", "Corriente"]
lista_departamentos = ["", "Amazonas", "Antioquia", "Arauca", "Atlántico", "Bogotá D.C.", "Bolívar", "Boyacá",
    "Caldas", "Caquetá", "Casanare", "Cauca", "Cesar", "Chocó", "Córdoba", "Cundinamarca",
    "Guainía", "Guaviare", "Huila", "La Guajira", "Magdalena", "Meta", "Nariño",
    "Norte de Santander", "Putumayo", "Quindío", "Risaralda", "San Andrés y Providencia",
    "Santander", "Sucre", "Tolima", "Valle del Cauca", "Vaupés", "Vichada"]

st.markdown("""
<style>
.tarjeta { background:#f8f9fc; border:1px solid #e6e6ef; border-radius:12px; padding:16px 18px; }
/* TEXTO NEGRO EN CAMPOS BLOQUEADOS */
input:disabled, textarea:disabled { -webkit-text-fill-color:#000 !important; color:#000 !important; opacity:1 !important; }
[data-baseweb="select"] * { -webkit-text-fill-color:#000 !important; color:#000 !important; opacity:1 !important; }
[data-baseweb="input"], [data-baseweb="select"] > div { opacity:1 !important; }
[data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] * { opacity:1 !important; color:#000 !important; }
</style>
""", unsafe_allow_html=True)

st.title("🏛️ Datos de la Entidad")
st.caption("Administra la información institucional utilizada en todo el proceso de liquidación de nómina.")

conexion = conectar()
cursor = conexion.cursor()
cursor.execute("SELECT * FROM entidad_config WHERE id=1")
columnas = [d[0] for d in cursor.description]
fila_raw = cursor.fetchone()
conexion.close()
d = dict(zip(columnas, fila_raw)) if fila_raw else {}

def val(campo):
    v = d.get(campo)
    return v if v else ""

def val_sel(campo, lista):
    v = d.get(campo)
    return v if v in lista else ""

def _bloq(f):
    def g(*a, **k):
        k["disabled"] = not st.session_state.get("ent_editando", False)
        if a and "key" not in k:
            k["key"] = "ent_" + str(st.session_state.get("ent_ver", 0)) + "_" + str(a[0]) + "_" + (str(k.get("value", ""))[:40] if f is st.text_input else "")
        return f(*a, **k)
    return g


_ti = _bloq(st.text_input)
_sb = _bloq(st.selectbox)
_ni = _bloq(st.number_input)
_fu = _bloq(st.file_uploader)
_cp = _bloq(st.color_picker)

col_form, col_resumen = st.columns([3, 1])

with col_form:
    st.markdown("##### 1️⃣ Información General")
    nombre_entidad = _ti("Nombre de la Entidad *", value=val("nombre_entidad"))

    c1, c2, c3 = st.columns(3)
    with c1:
        sigla = _ti("Sigla", value=val("sigla"))
    with c2:
        nit = _ti("NIT *", value=val("nit"))
    with c3:
        tipo_entidad = _sb("Tipo de Entidad *", lista_tipo_entidad, index=lista_tipo_entidad.index(val_sel("tipo_entidad", lista_tipo_entidad)))

    c5, c6, c7 = st.columns(3)
    with c5:
        representante_legal = _ti("Representante Legal *", value=val("representante_legal"))
    with c6:
        ordenador_gasto = _ti("Ordenador del Gasto", value=val("ordenador_gasto"))
    with c7:
        telefono_conmutador = _ti("Teléfono Conmutador", value=val("telefono_conmutador"))

    correo_institucional = _ti("Correo Institucional *", value=val("correo_institucional"))

    st.markdown("---")
    st.markdown("##### 2️⃣ Ubicación y Contacto")
    direccion = _ti("Dirección *", value=val("direccion"))

    c9, c10, c11 = st.columns(3)
    with c9:
        departamento = _sb("Departamento *", lista_departamentos, index=lista_departamentos.index(val_sel("departamento", lista_departamentos)))
    with c10:
        ciudad = _ti("Ciudad *", value=val("ciudad"))
    with c11:
        codigo_postal = _ti("Código Postal", value=val("codigo_postal"))

    c13 = st.columns(1)[0]
    with c13:
        pagina_web = _ti("Página Web", value=val("pagina_web"))

    st.markdown("---")
    st.markdown("##### 3️⃣ Entidades Administradoras")
    # ADMIN ORDENADO
    _adm = _leer_admin()

    def _nit_de(sel, campo_nombre, campo_nit, tipo):
        if sel and sel == (_adm.get(campo_nombre) or "") and (_adm.get(campo_nit) or ""):
            return _adm.get(campo_nit)
        return _nit_sugerido(sel, tipo)

    f1a, f1b, f1c, f1d = st.columns([3, 2, 3, 2])
    with f1a:
        arl = _sb("ARL *", lista_arl, index=lista_arl.index(val_sel("arl", lista_arl)))
    with f1b:
        arl_nit = _ti("NIT ARL", value=_nit_de(arl, "arl", "arl_nit", "ARL"))
    with f1c:
        caja_compensacion = _sb("Caja de Compensación *", lista_cajas, index=lista_cajas.index(val_sel("caja_compensacion", lista_cajas)))
    with f1d:
        caja_compensacion_nit = _ti("NIT Caja de Compensación", value=_nit_de(caja_compensacion, "caja_compensacion", "caja_compensacion_nit", "CCF"))

    f2a, f2b, f2c, f2d = st.columns([3, 2, 3, 2])
    with f2a:
        fondo_cesantias = _sb("Fondo de Cesantías *", lista_fondos_cesantias, index=lista_fondos_cesantias.index(val_sel("fondo_cesantias", lista_fondos_cesantias)))
    with f2b:
        fondo_cesantias_nit = _ti("NIT Fondo de Cesantías", value=_nit_de(fondo_cesantias, "fondo_cesantias", "fondo_cesantias_nit", "AFP"))
    with f2c:
        icbf_nombre = _ti("ICBF", value=_adm.get("icbf_nombre") or "ICBF")
    with f2d:
        icbf_nit = _ti("NIT ICBF", value=_adm.get("icbf_nit") or "899999239")

    f3a, f3b, f3c, f3d = st.columns([3, 2, 3, 2])
    with f3a:
        sena_nombre = _ti("SENA", value=_adm.get("sena_nombre") or "SENA")
    with f3b:
        sena_nit = _ti("NIT SENA", value=_adm.get("sena_nit") or "899999034")
    with f3c:
        operador_pila = _ti("Operador de PILA", value=val("operador_pila"))
    with f3d:
        banco_pagador = _sb("Banco Pagador", lista_bancos, index=lista_bancos.index(val_sel("banco_pagador", lista_bancos)))

    st.markdown("---")
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        st.markdown("##### 4️⃣ Parámetros Institucionales")
        calendario_laboral = _ti("Calendario Laboral", value=val("calendario_laboral") or "Colombia - Oficial")
        dias_laborales_semana = _ti("Días Laborales por Semana", value=val("dias_laborales_semana") or "5")
        moneda = _ti("Moneda", value=val("moneda") or "COP - Peso Colombiano")
        formato_fecha = _ti("Formato de Fecha", value=val("formato_fecha") or "dd/mm/aaaa")
        redondeo_valores = _ti("Redondeo en Valores", value=val("redondeo_valores") or "Al peso más cercano")
        porcentaje_interes_cesantias = _ni("Porcentaje Interés a las Cesantías (%)", min_value=0.0, step=0.1,
            value=float(d.get("porcentaje_interes_cesantias") or 12.0))
        convencion_dias_incapacidad = _ti("Convención Días de Incapacidad", value=val("convencion_dias_incapacidad") or "Según norma legal vigente")

    with col_p2:
        st.markdown("##### 5️⃣ Información Financiera")
        banco_principal = _sb("Banco Principal", lista_bancos, index=lista_bancos.index(val_sel("banco_principal", lista_bancos)))
        tipo_cuenta = _sb("Tipo de Cuenta", lista_tipo_cuenta, index=lista_tipo_cuenta.index(val_sel("tipo_cuenta", lista_tipo_cuenta)))
        numero_cuenta = _ti("Número de Cuenta", value=val("numero_cuenta"))
        codigo_contable_principal = _ti("Código Contable Principal", value=val("codigo_contable_principal"))
        centro_financiero = _ti("Centro Financiero", value=val("centro_financiero"))
        concepto_pago_terceros = _ti("Concepto Pago a Terceros", value=val("concepto_pago_terceros"))

    st.markdown("---")
    st.markdown("##### 6️⃣ Identidad Institucional")
    c19, c20, c21, c22 = st.columns(4)
    with c19:
        logo_file = _fu("Logo Institucional (JPG/PNG)", type=["jpg", "jpeg", "png"])
        if d.get("logo"):
            st.image(d["logo"], width=120, caption="Logo actual")
    with c20:
        color_institucional = _cp("Color Institucional", value=val("color_institucional") or "#1E3A8A")
    with c21:
        firma_file = _fu("Firma Digital (PNG)", type=["png"])
        if d.get("firma"):
            st.image(d["firma"], width=120, caption="Firma actual")
    with c22:
        sello_file = _fu("Sello Institucional (PNG)", type=["png"])
        if d.get("sello"):
            st.image(d["sello"], width=120, caption="Sello actual")

    st.markdown("---")
    st.markdown("##### 7️⃣ Firmantes de solicitudes de RP")
    st.caption("Se usan en el Word de Solicitud de RP. «Proyectó» toma el nombre del usuario que liquida.")
    g1, g2 = st.columns(2)
    with g1:
        rp_coord_nombre = _ti("Coordinación financiera - nombre", value=val("rp_coord_nombre"))
        rp_director_nombre = _ti("Director administrativo - nombre", value=val("rp_director_nombre"))
        rp_th_nombre = _ti("Coordinador(a) Talento Humano (Revisó) - nombre", value=val("rp_th_nombre"))
        rp_proyecto_cargo = _ti("Proyectó (usuario liquidador) - cargo", value=val("rp_proyecto_cargo"))
    with g2:
        rp_coord_cargo = _ti("Coordinación financiera - cargo", value=val("rp_coord_cargo"))
        rp_director_cargo = _ti("Director administrativo - cargo", value=val("rp_director_cargo"))
        rp_th_cargo = _ti("Coordinador(a) Talento Humano (Revisó) - cargo", value=val("rp_th_cargo"))

    st.markdown("---")
    if st.session_state.pop("entidad_guardada_ok", False):
        st.success("✅ Configuración de la Entidad guardada correctamente.")
    guardar = False
    if not st.session_state.get("ent_editando", False):
        if st.button("✏️ Editar información", type="primary", key="ent_btn_editar"):
            st.session_state["ent_editando"] = True
            st.rerun()
    else:
        col_btn1, col_btn3 = st.columns(2)
        with col_btn1:
            cancelar = st.button("✖️ Cancelar", use_container_width=True, key="ent_btn_cancelar")
        with col_btn3:
            guardar = st.button("💾 Guardar Configuración", type="primary", use_container_width=True, key="ent_btn_guardar")
        if cancelar:
            st.session_state["ent_editando"] = False
            st.session_state["ent_ver"] = st.session_state.get("ent_ver", 0) + 1
            st.session_state.pop("confirmar_guardar_entidad", None)
            st.rerun()

    campos_obligatorios = {
        "Nombre de la Entidad": nombre_entidad, "NIT": nit, "Tipo de Entidad": tipo_entidad,
        "Representante Legal": representante_legal, "Correo Institucional": correo_institucional,
        "Dirección": direccion, "Ciudad": ciudad, "Departamento": departamento,
        "ARL": arl, "Caja de Compensación": caja_compensacion, "Fondo de Cesantías": fondo_cesantias,
    }
    faltantes = [nombre for nombre, valor in campos_obligatorios.items() if not valor]

    if guardar:
        if faltantes:
            st.error("⚠️ Faltan campos obligatorios por diligenciar: " + ", ".join(faltantes))
        else:
            st.session_state["confirmar_guardar_entidad"] = True
            st.rerun()

    if st.session_state.get("confirmar_guardar_entidad"):
        st.warning("¿Confirmas que deseas guardar los cambios en la configuración de la Entidad?")
        cc1, cc2 = st.columns(2)
        with cc1:
            if st.button("✅ Sí, guardar", use_container_width=True):
                logo_bytes = logo_file.read() if logo_file else d.get("logo")
                firma_bytes = firma_file.read() if firma_file else d.get("firma")
                sello_bytes = sello_file.read() if sello_file else d.get("sello")

                conexion = conectar()
                cursor = conexion.cursor()
                cursor.execute("""
                    UPDATE entidad_config SET nombre_entidad=?, sigla=?, nit=?, tipo_entidad=?, representante_legal=?,
                    ordenador_gasto=?, correo_institucional=?, telefono_conmutador=?, direccion=?, ciudad=?,
                    departamento=?, codigo_postal=?, pagina_web=?, arl=?, caja_compensacion=?, fondo_cesantias=?,
                    operador_pila=?, banco_pagador=?, calendario_laboral=?, dias_laborales_semana=?, moneda=?,
                    formato_fecha=?, redondeo_valores=?, porcentaje_interes_cesantias=?, convencion_dias_incapacidad=?,
                    banco_principal=?, tipo_cuenta=?, numero_cuenta=?, codigo_contable_principal=?, centro_financiero=?,
                    concepto_pago_terceros=?, color_institucional=?, logo=?, firma=?, sello=? WHERE id=1
                """, (nombre_entidad, sigla, nit, tipo_entidad, representante_legal, ordenador_gasto,
                      correo_institucional, telefono_conmutador, direccion, ciudad, departamento, codigo_postal,
                      pagina_web, arl, caja_compensacion, fondo_cesantias, operador_pila, banco_pagador,
                      calendario_laboral, dias_laborales_semana, moneda, formato_fecha, redondeo_valores,
                      porcentaje_interes_cesantias, convencion_dias_incapacidad, banco_principal, tipo_cuenta,
                      numero_cuenta, codigo_contable_principal, centro_financiero, concepto_pago_terceros,
                      color_institucional, logo_bytes, firma_bytes, sello_bytes))

                cursor.execute("UPDATE entidad_config SET arl_nit=?, caja_compensacion_nit=?, fondo_cesantias_nit=?, icbf_nombre=?, icbf_nit=?, sena_nombre=?, sena_nit=? WHERE id=1",
                               (arl_nit, caja_compensacion_nit, fondo_cesantias_nit, icbf_nombre, icbf_nit, sena_nombre, sena_nit))

                cursor.execute("UPDATE entidad_config SET rp_coord_nombre=?, rp_coord_cargo=?, rp_director_nombre=?, rp_director_cargo=?, rp_th_nombre=?, rp_th_cargo=?, rp_proyecto_cargo=? WHERE id=1",
                               (rp_coord_nombre, rp_coord_cargo, rp_director_nombre, rp_director_cargo, rp_th_nombre, rp_th_cargo, rp_proyecto_cargo))

                anio_actual = str(date.today().year)
                cursor.execute("""
                    INSERT INTO entidad_historial (anio, arl, caja_compensacion, fondo_cesantias, fecha_registro)
                    VALUES (?, ?, ?, ?, datetime('now'))
                    ON CONFLICT(anio) DO UPDATE SET arl=excluded.arl, caja_compensacion=excluded.caja_compensacion,
                    fondo_cesantias=excluded.fondo_cesantias, fecha_registro=excluded.fecha_registro
                """, (anio_actual, arl, caja_compensacion, fondo_cesantias))

                conexion.commit()
                conexion.close()
                del st.session_state["confirmar_guardar_entidad"]
                st.session_state["entidad_guardada_ok"] = True
                st.session_state["ent_editando"] = False
                st.session_state["ent_ver"] = st.session_state.get("ent_ver", 0) + 1
                st.rerun()
        with cc2:
            if st.button("✖️ Cancelar", use_container_width=True, key="cancelar_confirmacion"):
                del st.session_state["confirmar_guardar_entidad"]
                st.rerun()

with col_resumen:
    secciones = {
        "Información General": [nombre_entidad, nit, tipo_entidad, representante_legal, correo_institucional],
        "Ubicación y Contacto": [direccion, ciudad, departamento],
        "Entidades Administradoras": [arl, caja_compensacion, fondo_cesantias],
        "Parámetros Institucionales": [calendario_laboral, moneda],
        "Información Financiera": [banco_principal, numero_cuenta],
        "Identidad Institucional": [d.get("logo"), color_institucional],
    }
    total_campos = sum(len(v) for v in secciones.values())
    campos_llenos = sum(1 for v in secciones.values() for campo in v if campo)
    porcentaje = int((campos_llenos / total_campos) * 100) if total_campos else 0

    st.markdown(f"<div class='tarjeta'><p>Configuración completada</p><h2>{porcentaje}%</h2></div>", unsafe_allow_html=True)
    st.progress(porcentaje / 100)

    st.markdown("###### Estado por Sección")
    for nombre_sec, campos in secciones.items():
        completo = all(campos)
        icono = "✅ Completo" if completo else "🟠 Pendiente"
        st.write(f"**{nombre_sec}**: {icono}")

    if faltantes:
        st.markdown("###### ⚠️ Alertas")
        for f in faltantes:
            st.warning(f"Falta configurar: {f}")

    st.markdown("---")
    st.markdown("###### 📜 Histórico de Vigencias")
    conexion = conectar()
    hist_df_cursor = conexion.cursor()
    hist_df_cursor.execute("SELECT anio, arl, caja_compensacion, fondo_cesantias FROM entidad_historial ORDER BY anio DESC")
    historial = hist_df_cursor.fetchall()
    conexion.close()
    if historial:
        for h in historial:
            st.caption(f"**{h[0]}** — ARL: {h[1] or '-'} | Caja: {h[2] or '-'} | Cesantías: {h[3] or '-'}")
    else:
        st.caption("Aún no hay vigencias registradas.")