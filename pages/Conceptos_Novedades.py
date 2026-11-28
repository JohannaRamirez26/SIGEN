import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime

# Conceptos base del sistema (su liquidacion esta ligada al nombre en el codigo)
BASE = {
    "Libranza": "Libranza", "Prima Técnica Salarial": "Prima", "Prima Técnica No Salarial": "Prima",
    "Prima de Coordinación": "Prima", "Aporte Adicional": "Aporte a cooperativa",
    "Aporte Estatutario": "Aporte a cooperativa", "Aporte": "Aporte a cooperativa",
    "Cuota Sindical": "Cuota sindical", "Embargo": "Embargo",
    "Póliza Exequial": "Póliza exequial", "Plan de Salud": "Plan de salud",
}
GENERALES = [
    "Plan Funerario Vital Coopminprosoc", "Plan Funerario Prever Coopminprosoc",
    "Plan Funerario EMI Coopminprosoc", "Plan Funerario Recordar Coopminprosoc", "Plan Funerario Olivos Coopminprosoc",
    "Ahorro Programado FAVI", "Aportes FAVI", "Cuota Solidaridad FAVI", "Bingo Solidario FAVI",
    "Aportes Cosalud", "Proexequial Family", "Proexequial Manager",
    "Proexequial Premium + Mascota", "Proexequial VIP",
    "Plan Colectivo Emermedica", "Plan Colectivo Inclusión Emermedica",
]
GRUPOS = ["Libranza", "Prima", "Aporte a cooperativa", "Cuota sindical", "Embargo", "Póliza exequial", "Plan de salud",
          "Descuento a tercero", "Descuento general", "Retención voluntaria"]
PREFIJOS = {"Libranza": "LIB", "Prima": "PRI", "Aporte a cooperativa": "COOP", "Cuota sindical": "SIND", "Embargo": "EMB",
            "Póliza exequial": "POL", "Plan de salud": "SAL", "Descuento a tercero": "DET", "Descuento general": "OTR", "Retención voluntaria": "RETV"}
PREFIJOS_NOMBRE = {"Prima Técnica Salarial": "PTS", "Prima Técnica No Salarial": "PTN", "Prima de Coordinación": "PDC"}


def _prefijo(nombre, grupo):
    return PREFIJOS_NOMBRE.get(nombre) or PREFIJOS.get(grupo, "CON")


def _siguiente_codigo(con, prefijo, excluir_id=None):
    mayor = 0
    for (i, c) in con.execute("SELECT id, codigo FROM conceptos_novedades WHERE codigo LIKE ?", (prefijo + "-%",)).fetchall():
        if excluir_id is not None and i == excluir_id:
            continue
        try:
            mayor = max(mayor, int(str(c).split("-", 1)[1]))
        except Exception:
            pass
    return prefijo + "-" + str(mayor + 1).zfill(2)


def conectar():
    return sqlite3.connect("sigen.db")


def _preparar():
    con = conectar()
    con.execute("CREATE TABLE IF NOT EXISTS conceptos_novedades "
                "(id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT UNIQUE NOT NULL, grupo TEXT, tercero TEXT, "
                "estado TEXT DEFAULT 'Activo', fecha_creacion TEXT)")
    if "codigo" not in [r[1] for r in con.execute("PRAGMA table_info(conceptos_novedades)")]:
        con.execute("ALTER TABLE conceptos_novedades ADD COLUMN codigo TEXT")
    if con.execute("SELECT COUNT(*) FROM conceptos_novedades").fetchone()[0] == 0:
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for n, g in BASE.items():
            con.execute("INSERT OR IGNORE INTO conceptos_novedades (nombre, grupo, estado, fecha_creacion) VALUES (?, ?, 'Activo', ?)", (n, g, ahora))
        for n in GENERALES:
            con.execute("INSERT OR IGNORE INTO conceptos_novedades (nombre, grupo, estado, fecha_creacion) VALUES (?, 'Descuento general', 'Activo', ?)", (n, ahora))
    for _id, _n, _g in con.execute("SELECT id, nombre, grupo FROM conceptos_novedades WHERE codigo IS NULL OR codigo = '' ORDER BY id").fetchall():
        con.execute("UPDATE conceptos_novedades SET codigo = ? WHERE id = ?", (_siguiente_codigo(con, _prefijo(_n, _g)), _id))
    con.commit()
    con.close()


def _movimientos(nombre):
    try:
        con = conectar()
        n = con.execute("SELECT COUNT(*) FROM novedades_periodicas WHERE concepto = ?", (nombre,)).fetchone()[0]
        con.close()
        return int(n)
    except Exception:
        return 0


def _t(x):
    return "" if x is None or (isinstance(x, float) and x != x) else str(x)


def _cols(spec):
    try:
        return st.columns(spec, vertical_alignment="center")
    except TypeError:
        return st.columns(spec)


def _cerrar():
    for k in ("cn_modo", "cn_id", "cn_nombre", "cn_grupo", "cn_estado", "cn_codigo"):
        st.session_state.pop(k, None)


def _formulario(conceptos):
    modo = st.session_state.get("cn_modo")
    cid = st.session_state.get("cn_id")
    actual = {"nombre": "", "grupo": "Descuento a tercero", "estado": "Activo", "codigo": ""}
    ver = modo == "ver"
    if modo in ("editar", "ver"):
        fila = conceptos[conceptos["id"] == cid]
        if fila.empty:
            _cerrar()
            st.rerun()
        r = fila.iloc[0]
        actual = {"nombre": _t(r["nombre"]), "grupo": _t(r["grupo"]) or "Descuento general", "estado": _t(r["estado"]) or "Activo", "codigo": _t(r["codigo"])}
    opciones_g = list(GRUPOS)
    if actual["grupo"] not in opciones_g:
        opciones_g.append(actual["grupo"])
    if "cn_nombre" not in st.session_state:
        st.session_state["cn_nombre"] = actual["nombre"]
        st.session_state["cn_grupo"] = actual["grupo"]
        st.session_state["cn_estado"] = actual["estado"]
        st.session_state["cn_codigo"] = actual["codigo"]
    with st.container(border=True):
        st.markdown("##### " + ("👁️ Ver concepto" if ver else "✏️ Editar concepto" if modo == "editar" else "➕ Nuevo concepto"))
        f0, f1 = st.columns([1, 3])
        codigo = f0.text_input("Código", key="cn_codigo", placeholder="Automático", disabled=ver)
        nombre = f1.text_input("Nombre del concepto *", key="cn_nombre", disabled=ver)
        f2, g2 = st.columns(2)
        grupo = f2.selectbox("Grupo (cómo se liquida y qué pide el formulario) *", opciones_g, key="cn_grupo", disabled=ver)
        estado = g2.selectbox("Estado", ["Activo", "Inactivo"], key="cn_estado", disabled=ver)
        if grupo in ("Libranza", "Prima", "Embargo"):
            st.caption("⚠️ Libranza, Prima y Embargo tienen liquidación propia: solo funcionan con los conceptos base del sistema.")
        if actual["nombre"] in BASE:
            st.caption("⚠️ Este es un concepto base: la liquidación lo reconoce por su nombre. Si le cambia el nombre o el grupo, "
                       "revise que la liquidación siga tomándolo.")
        st.caption("El tercero (banco, cooperativa, fondo…) se escoge en cada novedad, no en el concepto. "
                   "Póliza exequial, Plan de salud y Descuento a tercero piden la entidad (de Terceros), fecha inicial, valor fijo o porcentaje y fecha final. "
                   "Descuento general pide fecha inicial y duración (indefinido o por cuotas).")
        b1, b2, b3 = st.columns([1, 1, 4])
        guardar = False
        if ver:
            cancelar = b1.button("✖️ Cerrar", use_container_width=True, key="cn_cancelar")
        else:
            guardar = b1.button("💾 Guardar", type="primary", use_container_width=True, key="cn_guardar")
            cancelar = b2.button("✖️ Cancelar", use_container_width=True, key="cn_cancelar")
        if cancelar:
            _cerrar()
            st.rerun()
        if guardar:
            n = " ".join(str(nombre or "").split())
            if not n:
                st.error("El nombre del concepto es obligatorio.")
                return
            otros = [str(x).lower() for x in conceptos["nombre"].tolist() if str(x) != actual["nombre"]]
            if n.lower() in otros:
                st.error("Ya existe un concepto con ese nombre.")
                return
            con = conectar()
            cod = " ".join(str(codigo or "").split()).upper()
            if not cod:
                cod = _siguiente_codigo(con, _prefijo(n, grupo), int(cid) if modo == "editar" else None)
            if con.execute("SELECT COUNT(*) FROM conceptos_novedades WHERE codigo = ? AND id <> ?", (cod, int(cid) if modo == "editar" else -1)).fetchone()[0] > 0:
                con.close()
                st.error("Ya existe un concepto con el código " + cod + ".")
                return
            if modo == "editar":
                con.execute("UPDATE conceptos_novedades SET codigo=?, nombre=?, grupo=?, estado=? WHERE id=?",
                            (cod, n, grupo, estado, int(cid)))
                if n != actual["nombre"]:
                    con.execute("UPDATE novedades_periodicas SET concepto=? WHERE concepto=?", (n, actual["nombre"]))
            else:
                con.execute("INSERT INTO conceptos_novedades (codigo, nombre, grupo, estado, fecha_creacion) VALUES (?, ?, ?, ?, ?)",
                            (cod, n, grupo, estado, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            con.commit()
            con.close()
            _cerrar()
            st.session_state["cn_msg"] = "Concepto guardado correctamente"
            st.rerun()


def _pagina():
    _preparar()
    msg = st.session_state.pop("cn_msg", None)
    if msg:
        st.toast(msg, icon="✅")

    st.title("🧩 Conceptos de Novedades")
    st.caption("Conceptos disponibles en Novedades de Nómina > Novedades Periódicas. Aquí puede crear conceptos nuevos "
               "y activar o desactivar los que no se usan. El tercero se escoge en cada novedad.")

    con = conectar()
    conceptos = pd.read_sql_query("SELECT id, codigo, nombre, grupo, estado FROM conceptos_novedades ORDER BY id", con)
    con.close()

    c1, c2 = st.columns([4, 1.5])
    with c2:
        if st.button("➕ Nuevo concepto", type="primary", use_container_width=True, key="cn_nuevo"):
            _cerrar()
            st.session_state["cn_modo"] = "nuevo"
            st.rerun()
    if st.session_state.get("cn_modo"):
        _formulario(conceptos)

    st.markdown("---")
    st.markdown("#### 📋 Conceptos (" + str(len(conceptos)) + ")")
    err = st.session_state.pop("cn_err", None)
    if err:
        st.error(err)

    anchos = [1.3, 4.0, 2.4, 1.4, 2.0]
    with st.container(border=True):
        h = _cols(anchos)
        for c, t in zip(h, ["Código", "Concepto", "Grupo", "Estado", "Acciones"]):
            c.markdown("**" + t + "**")
    try:
        lista = st.container(height=min(56 * len(conceptos) + 20, 460), border=True)
    except TypeError:
        lista = st.container()
    for _, f in conceptos.iterrows():
        fid = int(f["id"])
        nombre = _t(f["nombre"])
        with lista:
            fc = _cols(anchos)
            fc[0].write(_t(f["codigo"]))
            fc[1].write(nombre)
            fc[2].write(_t(f["grupo"]))
            fc[3].write(_t(f["estado"]))
            with fc[4]:
                a0, a1, a2 = _cols(3)
                with a0:
                    if st.button("👁️", key="cn_ver_" + str(fid), help="Ver"):
                        _cerrar()
                        st.session_state["cn_modo"] = "ver"
                        st.session_state["cn_id"] = fid
                        st.rerun()
                with a1:
                    if st.button("✏️", key="cn_edit_" + str(fid), help="Editar"):
                        _cerrar()
                        st.session_state["cn_modo"] = "editar"
                        st.session_state["cn_id"] = fid
                        st.rerun()
                with a2:
                    if st.button("🗑️", key="cn_del_" + str(fid), help="Eliminar"):
                        n_mov = _movimientos(nombre)
                        if n_mov > 0:
                            st.session_state["cn_err"] = ("⚠️ No se puede eliminar «" + nombre + "»: tiene " + str(n_mov)
                                                          + " novedad(es) registrada(s). Puede dejarlo en estado Inactivo.")
                            st.session_state.pop("cn_confirmar", None)
                        else:
                            st.session_state["cn_confirmar"] = fid
                        st.rerun()

    elim = st.session_state.get("cn_confirmar")
    if elim is not None:
        fila = conceptos[conceptos["id"] == elim]
        if fila.empty:
            st.session_state.pop("cn_confirmar", None)
        else:
            st.warning("¿Confirmas que deseas eliminar el concepto " + str(fila.iloc[0]["nombre"]) + "?")
            d1, d2, d3 = st.columns([1, 1, 4])
            if d1.button("✅ Sí, eliminar", use_container_width=True, key="cn_si"):
                con = conectar()
                con.execute("DELETE FROM conceptos_novedades WHERE id=?", (int(elim),))
                con.commit()
                con.close()
                st.session_state.pop("cn_confirmar", None)
                st.session_state["cn_msg"] = "Concepto eliminado"
                st.rerun()
            if d2.button("✖️ Cancelar", use_container_width=True, key="cn_no"):
                st.session_state.pop("cn_confirmar", None)
                st.rerun()


_pagina()
