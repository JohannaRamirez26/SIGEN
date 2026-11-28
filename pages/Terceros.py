import streamlit as st
import pandas as pd
import sqlite3


def _t(x):
    return "" if x is None or (isinstance(x, float) and x != x) else str(x)


def conectar():
    return sqlite3.connect("sigen.db")


def _preparar():
    con = conectar()
    con.execute("CREATE TABLE IF NOT EXISTS terceros (id INTEGER PRIMARY KEY AUTOINCREMENT, nit TEXT, nombre TEXT, tipo_cuenta TEXT, numero_cuenta TEXT, banco TEXT, codigo_banco TEXT, fecha_registro TEXT)")
    if "nit_pago" not in [r[1] for r in con.execute("PRAGMA table_info(terceros)")]:
        con.execute("ALTER TABLE terceros ADD COLUMN nit_pago TEXT")
    for _col in ("dv", "dv_pago"):
        if _col not in [r[1] for r in con.execute("PRAGMA table_info(terceros)")]:
            con.execute("ALTER TABLE terceros ADD COLUMN " + _col + " TEXT")
    for _id, _nit, _dv, _np, _dvp in con.execute("SELECT id, nit, dv, nit_pago, dv_pago FROM terceros").fetchall():
        _n, _d, _p, _dp = str(_nit or ""), str(_dv or ""), str(_np or ""), str(_dvp or "")
        if "-" in _n and not _d:
            _n, _d = _n.rsplit("-", 1)
        if "-" in _p and not _dp:
            _p, _dp = _p.rsplit("-", 1)
        if (_n, _d, _p, _dp) != (str(_nit or ""), str(_dv or ""), str(_np or ""), str(_dvp or "")):
            con.execute("UPDATE terceros SET nit=?, dv=?, nit_pago=?, dv_pago=? WHERE id=?", (_n.strip(), _d.strip(), _p.strip(), _dp.strip(), _id))
    con.commit()
    con.close()


def _movimientos(nombre):
    """Cantidad de novedades (libranzas, aportes, etc.) que usan este tercero (por nombre)."""
    n = str(nombre or "").strip().lower()
    if not n:
        return 0
    con = conectar()
    try:
        total = con.execute(
            "SELECT COUNT(*) FROM novedades_periodicas WHERE LOWER(TRIM(COALESCE(banco_libranza,'')))=? OR LOWER(TRIM(COALESCE(entidad,'')))=?",
            (n, n)).fetchone()[0]
    except Exception:
        total = 0
    con.close()
    return total


def _cerrar_formulario():
    st.session_state.pop("ter_modo", None)
    st.session_state.pop("ter_id", None)


def _formulario(ter, cod_de):
    modo = st.session_state.get("ter_modo")
    tid = st.session_state.get("ter_id")
    actual = None
    if tid is not None:
        filas = ter[ter["id"] == tid]
        if filas.empty:
            _cerrar_formulario()
            st.rerun()
        actual = filas.iloc[0]
    solo_ver = modo == "ver"
    k = str(modo) + "_" + str(tid)

    def v(campo):
        return str(actual[campo] or "") if actual is not None else ""

    titulo = {"nuevo": "➕ Nuevo tercero", "editar": "✏️ Editar tercero", "ver": "👁️ Ver tercero"}[modo]
    with st.container(border=True):
        st.markdown("##### " + titulo)
        c1, c1v, c1b, c1bv = st.columns([3, 1, 3, 1])
        with c1:
            nit = st.text_input("NIT *", value=v("nit"), key="ter_nit_" + k, disabled=solo_ver)
        with c1v:
            dv = st.text_input("DV *", value=v("dv"), max_chars=1, key="ter_dv_" + k, disabled=solo_ver, help="Dígito de verificación")
        with c1b:
            nit_pago = st.text_input("NIT de pago", value=v("nit_pago"), key="ter_nitpago_" + k, disabled=solo_ver,
                                     help="Si el pago se hace a un NIT distinto al del tercero (por ejemplo el NIT de recaudo del banco). Si lo dejas vacío se usa el NIT.")
        with c1bv:
            dv_pago = st.text_input("DV", value=v("dv_pago"), max_chars=1, key="ter_dvpago_" + k, disabled=solo_ver, help="Dígito de verificación del NIT de pago")
        nombre = st.text_input("Nombre *", value=v("nombre"), key="ter_nombre_" + k, disabled=solo_ver)
        c3, c4 = st.columns(2)
        with c3:
            tipos = ["", "Ahorros", "Corriente"]
            tipo_cuenta = st.selectbox("Tipo de cuenta *", tipos, index=tipos.index(v("tipo_cuenta")) if v("tipo_cuenta") in tipos else 0,
                                       key="ter_tipo_" + k, disabled=solo_ver)
        with c4:
            numero_cuenta = st.text_input("Número de cuenta *", value=v("numero_cuenta"), key="ter_cuenta_" + k, disabled=solo_ver)
        c5, c6 = st.columns(2)
        with c5:
            lista_b = [""] + list(cod_de.keys())
            if v("banco") and v("banco") not in lista_b:
                lista_b.append(v("banco"))
            banco = st.selectbox("Banco *", lista_b, index=lista_b.index(v("banco")) if v("banco") in lista_b else 0,
                                 key="ter_banco_" + k, disabled=solo_ver)
        with c6:
            st.text_input("Código del banco", value=cod_de.get(banco, v("codigo_banco") if banco == v("banco") else ""),
                          disabled=True, key="ter_codigo_" + k + "_" + banco)

        if solo_ver:
            b1, b2 = st.columns([1, 5])
            with b1:
                if st.button("Cerrar", use_container_width=True, key="ter_cerrar_" + k):
                    _cerrar_formulario()
                    st.rerun()
            return

        b1, b2, b3 = st.columns([1, 1, 4])
        with b1:
            guardar = st.button("💾 Guardar", type="primary", use_container_width=True, key="ter_guardar_" + k)
        with b2:
            cancelar = st.button("✖️ Cancelar", use_container_width=True, key="ter_cancelar_" + k)

    if cancelar:
        _cerrar_formulario()
        st.rerun()

    if guardar:
        faltan = [n for n, val in (("NIT", nit), ("DV", dv), ("Nombre", nombre), ("Tipo de cuenta", tipo_cuenta),
                                   ("Número de cuenta", numero_cuenta), ("Banco", banco)) if not str(val).strip()]
        if faltan:
            st.error("⚠️ Faltan campos obligatorios por diligenciar: " + ", ".join(faltan))
            return
        if not dv.strip().isdigit():
            st.error("⚠️ El dígito de verificación (DV) debe ser un número de un solo dígito.")
            return
        if nit_pago.strip() and not dv_pago.strip().isdigit():
            st.error("⚠️ Si diligencias el NIT de pago, el DV del NIT de pago debe ser un número de un solo dígito.")
            return
        con = conectar()
        _solo = lambda s: "".join(ch for ch in str(s or "") if ch.isdigit())
        repetido = sum(1 for _i, _n in con.execute("SELECT id, nit FROM terceros").fetchall()
                       if _solo(_n) == _solo(nit) and _i != (int(actual["id"]) if actual is not None else -1))
        con.close()
        if repetido:
            st.error("⚠️ Ya existe un tercero con ese NIT.")
            return
        if actual is not None and nombre.strip().lower() != v("nombre").strip().lower() and _movimientos(v("nombre")) > 0:
            st.error("⚠️ No se puede cambiar el nombre: este tercero ya tiene novedades asociadas.")
            return
        codigo = cod_de.get(banco, "")
        con = conectar()
        if actual is None:
            con.execute("INSERT INTO terceros (nit, dv, nit_pago, dv_pago, nombre, tipo_cuenta, numero_cuenta, banco, codigo_banco, fecha_registro) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))",
                        (nit.strip(), dv.strip(), nit_pago.strip(), dv_pago.strip() if nit_pago.strip() else "", nombre.strip(), tipo_cuenta, numero_cuenta.strip(), banco, codigo))
        else:
            con.execute("UPDATE terceros SET nit=?, dv=?, nit_pago=?, dv_pago=?, nombre=?, tipo_cuenta=?, numero_cuenta=?, banco=?, codigo_banco=? WHERE id=?",
                        (nit.strip(), dv.strip(), nit_pago.strip(), dv_pago.strip() if nit_pago.strip() else "", nombre.strip(), tipo_cuenta, numero_cuenta.strip(), banco, codigo, int(actual["id"])))
        con.commit()
        con.close()
        _cerrar_formulario()
        st.session_state["ter_msg"] = "Tercero guardado correctamente"
        st.rerun()


def _pagina():
    _preparar()
    con = conectar()
    ter = pd.read_sql_query("SELECT id, nit, dv, nit_pago, dv_pago, nombre, tipo_cuenta, numero_cuenta, banco, codigo_banco FROM terceros ORDER BY nombre", con)
    ter["nit_txt"] = ter.apply(lambda r: _t(r["nit"]) + ("-" + _t(r["dv"]) if _t(r["dv"]) else ""), axis=1)
    ter["nit_pago_txt"] = ter.apply(lambda r: (_t(r["nit_pago"]) + ("-" + _t(r["dv_pago"]) if _t(r["dv_pago"]) else "")) if _t(r["nit_pago"]) else "", axis=1)
    bancos = pd.read_sql_query("SELECT nombre, codigo FROM bancos_catalogo ORDER BY nombre", con)
    con.close()
    cod_de = {str(r["nombre"]): str(r["codigo"]) for _, r in bancos.iterrows()}

    msg = st.session_state.pop("ter_msg", None)
    if msg:
        st.toast(msg, icon="✅")

    st.title("🏦 Terceros")
    st.caption("Entidades a las que se les gira o consigna (cooperativas, bancos, fondos, etc.). Se usan en los reportes de libranzas y otros descuentos.")

    opciones_b = ["Todos los terceros"] + [_t(r["nombre"]) + " — " + r["nit_txt"] for _, r in ter.iterrows()]
    fcol1, fcol2, fcol3 = st.columns([3, 1, 1.5])
    with fcol1:
        sel_buscar = st.selectbox("Buscar", opciones_b, label_visibility="collapsed", key="ter_buscar_sel",
                                  help="Escribe para buscar por nombre o NIT y elige una opción.")
    with fcol3:
        if st.button("➕ Nuevo tercero", use_container_width=True, type="primary"):
            st.session_state["ter_modo"] = "nuevo"
            st.session_state["ter_id"] = None
            st.session_state.pop("ter_confirmar_eliminar", None)
            st.rerun()

    if st.session_state.get("ter_modo"):
        _formulario(ter, cod_de)

    st.markdown("---")
    df = ter.copy()
    if sel_buscar != "Todos los terceros":
        df = df[(df["nombre"].astype(str) + " — " + df["nit_txt"].astype(str)) == sel_buscar]
    st.markdown("#### 📋 Terceros creados (" + str(len(df)) + " encontrados)")
    err = st.session_state.pop("ter_err", None)
    if err:
        st.error(err)
    if df.empty:
        st.info("No se encontraron terceros.")
    else:
        anchos = [1.3, 0.6, 1.3, 0.7, 4.0, 1.3, 1.5, 2.0, 1.0, 2.0]

        def _cols(spec):
            try:
                return st.columns(spec, vertical_alignment="center")
            except TypeError:
                return st.columns(spec)
        st.markdown(
            "<style>.st-key-ter_lista [data-testid='stVerticalBlock']{gap:0.35rem;}"
            ".st-key-ter_lista p{font-size:0.88rem;margin:0;white-space:nowrap;}"
            ".st-key-ter_lista [data-testid='stHorizontalBlock']{min-width:1750px;flex-wrap:nowrap;}"
            ".st-key-ter_lista [data-testid='stHorizontalBlock'] [data-testid='stHorizontalBlock']{min-width:0;}"
            ".st-key-ter_lista [data-testid='stColumn']{min-width:0;}"
            ".st-key-ter_lista{overflow-x:auto;}</style>",
            unsafe_allow_html=True)
        _alto = min(60 * len(df) + 70, 360)
        try:
            lista = st.container(height=_alto, border=True, key="ter_lista")
        except TypeError:
            try:
                lista = st.container(height=_alto, border=True)
            except TypeError:
                lista = st.container()
        with lista:
            encabezado = _cols(anchos)
            for c, titulo_col in zip(encabezado, ["NIT", "DV", "NIT de pago", "DV pago", "Nombre", "Tipo de cuenta", "No. de cuenta", "Banco", "Cód. banco", "Acciones"]):
                c.markdown("**" + titulo_col + "**")
            st.markdown("<hr style='margin:0;border:0;border-top:2px solid #c9c9c9;width:1750px'>", unsafe_allow_html=True)
        for _, r in df.iterrows():
            with lista:
                fc = _cols(anchos)
                fc[0].write(_t(r["nit"]))
                fc[1].write(_t(r["dv"]) or "—")
                fc[2].write(_t(r["nit_pago"]) or "—")
                fc[3].write(_t(r["dv_pago"]) or "—")
                fc[4].write(_t(r["nombre"]))
                fc[5].write(_t(r["tipo_cuenta"]))
                fc[6].write(_t(r["numero_cuenta"]))
                fc[7].write(_t(r["banco"]))
                fc[8].write(_t(r["codigo_banco"]))
                tid = int(r["id"])
                with fc[9]:
                    ac1, ac2, ac3 = _cols(3)
                    with ac1:
                        if st.button("👁️", key="ter_ver_" + str(tid), help="Ver"):
                            st.session_state["ter_modo"] = "ver"
                            st.session_state["ter_id"] = tid
                            st.session_state.pop("ter_confirmar_eliminar", None)
                            st.rerun()
                    with ac2:
                        if st.button("✏️", key="ter_edit_" + str(tid), help="Editar"):
                            st.session_state["ter_modo"] = "editar"
                            st.session_state["ter_id"] = tid
                            st.session_state.pop("ter_confirmar_eliminar", None)
                            st.rerun()
                    with ac3:
                        if st.button("🗑️", key="ter_del_" + str(tid), help="Eliminar"):
                            n = _movimientos(r["nombre"])
                            if n > 0:
                                st.session_state["ter_err"] = ("⚠️ No se puede eliminar «" + str(r["nombre"]) + "»: tiene " + str(n)
                                                               + " novedad(es) asociada(s) (libranzas u otros descuentos).")
                                st.session_state.pop("ter_confirmar_eliminar", None)
                            else:
                                st.session_state["ter_confirmar_eliminar"] = tid
                            st.rerun()
                st.markdown("<hr style='margin:0;border:0;border-top:1px solid #e3e3e3;width:1750px'>", unsafe_allow_html=True)

    elim = st.session_state.get("ter_confirmar_eliminar")
    if elim is not None:
        fila = ter[ter["id"] == elim]
        if fila.empty:
            st.session_state.pop("ter_confirmar_eliminar", None)
        else:
            st.warning("¿Confirmas que deseas eliminar el tercero " + str(fila.iloc[0]["nombre"]) + "?")
            d1, d2, d3 = st.columns([1, 1, 4])
            with d1:
                if st.button("✅ Sí, eliminar", use_container_width=True, key="ter_si_eliminar"):
                    con = conectar()
                    con.execute("DELETE FROM terceros WHERE id=?", (int(elim),))
                    con.commit()
                    con.close()
                    st.session_state.pop("ter_confirmar_eliminar", None)
                    st.session_state["ter_msg"] = "Tercero eliminado"
                    st.rerun()
            with d2:
                if st.button("✖️ Cancelar", use_container_width=True, key="ter_no_eliminar"):
                    st.session_state.pop("ter_confirmar_eliminar", None)
                    st.rerun()


_pagina()
