# -*- coding: utf-8 -*-
"""Permisos por modulo (menu) y modo de solo lectura para el rol Consulta."""
import sqlite3
import streamlit as st

ACTIVO = True
# False = el Digitador y el Consulta ven todos los módulos; solo Usuarios queda para el Administrador.
# True = se ocultan los módulos que no estén marcados en Usuarios.
FILTRAR_POR_MODULOS = False
_connect_original = sqlite3.connect

_PARAM = "Parametrización"
MODULO_POR_TITULO = {
    "Usuarios": "__admin__",
    "Copias de seguridad": "__admin__",
    "Planta de Personal": _PARAM, "Salarios": _PARAM, "Mes a Liquidar": _PARAM,
    "Dependencias": _PARAM, "Info. de la Entidad": _PARAM, "Grupos de Trabajo": _PARAM,
    "Parámetros de Nómina": _PARAM, "Terceros": _PARAM, "Parámetros PILA": _PARAM,
    "Conceptos de Novedades": _PARAM, "Conceptos de Nómina": _PARAM,
    "Parámetros Integración ERP": _PARAM, "Festivos": _PARAM,
    "Empleados": "Datos Básicos", "Movimiento del Personal": "Datos Básicos",
    "Novedades de Nómina": "Novedades",
    "Liquidación": "Liquidación", "Borrar Liquidación": "Liquidación",
    "Cerrar Liquidación": "Cierre",
    "Reportes Nómina": "Reportes", "Control de CDP": "Reportes",
    "Reportes Integración": "Integración", "Lotes aprobados": "Integración",
    "Financiera (simulado)": "Integración",
}


def _usuario():
    try:
        return st.session_state.get("usuario_autenticado")
    except Exception:
        return None


def _rol(u):
    return str((u or {}).get("rol") or "").strip().lower()


def _modulos_de(correo):
    try:
        con = _connect_original("sigen.db")
        f = con.execute("SELECT permisos FROM usuarios WHERE correo=?", (correo,)).fetchone()
        con.close()
        if not f:
            return None
        return {p.strip() for p in str(f[0] or "").split(",") if p.strip()}
    except Exception:
        return None


def _visible(titulo, rol, modulos):
    if rol == "administrador":
        return True
    m = MODULO_POR_TITULO.get(titulo)
    if m is None:
        return True
    if m == "__admin__":
        return False
    return (not FILTRAR_POR_MODULOS) or modulos is None or m in modulos


def filtrar_paginas(pages, u):
    rol = _rol(u)
    if rol == "administrador":
        return pages
    modulos = _modulos_de(u.get("correo"))

    def ok(p):
        return _visible(getattr(p, "title", ""), rol, modulos)

    if isinstance(pages, dict):
        nuevo = {}
        for g, lista in pages.items():
            l = [p for p in lista if ok(p)]
            if l:
                nuevo[g] = l
        return nuevo
    return [p for p in pages if ok(p)]


_nav_original = st.navigation


def _nav(pages, *a, **k):
    u = _usuario()
    if ACTIVO and u:
        try:
            pages = filtrar_paginas(pages, u)
        except Exception:
            pass
        if _rol(u) == "consulta":
            try:
                st.sidebar.caption("🔎 Modo consulta: solo lectura")
                st.sidebar.markdown(CSS_AVISO, unsafe_allow_html=True)
            except Exception:
                pass
    return _nav_original(pages, *a, **k)


st.navigation = _nav


def _seguro(f):
    def g(*a, **k):
        try:
            return f(*a, **k)
        except Exception as e:
            if "PageNotFound" in type(e).__name__:
                return None
            raise
    return g


for _n in ("page_link", "switch_page"):
    if hasattr(st, _n):
        setattr(st, _n, _seguro(getattr(st, _n)))

# ---------- solo lectura para el rol Consulta ----------
_ESCRITURA = ("INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE", "DROP", "ALTER")


def _bloquea(sql):
    if not ACTIVO or _rol(_usuario()) != "consulta":
        return False
    s = str(sql).lstrip().upper()
    if not s.startswith(_ESCRITURA):
        return False
    return "SESIONES" not in s


def _aviso():
    try:
        pass  # sin aviso: el usuario de consulta solo ve el mensaje cuando pulsa un botón de acción
    except Exception:
        pass


class _CurC(sqlite3.Cursor):
    def execute(self, sql, *a, **k):
        if _bloquea(sql):
            _aviso()
            return super().execute("SELECT 1 WHERE 0")
        return super().execute(sql, *a, **k)

    def executemany(self, sql, *a, **k):
        if _bloquea(sql):
            _aviso()
            return super().execute("SELECT 1 WHERE 0")
        return super().executemany(sql, *a, **k)

    def executescript(self, script):
        if ACTIVO and _rol(_usuario()) == "consulta" and "SESIONES" not in str(script).upper():
            _aviso()
            return super().execute("SELECT 1 WHERE 0")
        return super().executescript(script)


class _ConC(sqlite3.Connection):
    def cursor(self, factory=_CurC):
        return super().cursor(factory)

    def execute(self, sql, *a, **k):
        return self.cursor().execute(sql, *a, **k)

    def executemany(self, sql, *a, **k):
        return self.cursor().executemany(sql, *a, **k)

    def executescript(self, script):
        return self.cursor().executescript(script)


def _connect(*a, **k):
    if ACTIVO and _rol(_usuario()) == "consulta" and "factory" not in k:
        k["factory"] = _ConC
    return _connect_original(*a, **k)


sqlite3.connect = _connect


# ---------- BLOQUEO_BOTONES: el rol Consulta no puede iniciar acciones de escritura ----------
from streamlit.delta_generator import DeltaGenerator

MENSAJE_CONSULTA = "🔎 Usuario de consulta: no tiene permiso para realizar esta acción."
_PALABRAS_ESCRITURA = (
    "nuevo", "nueva", "crear", "agregar", "añadir", "adicionar", "registrar", "editar", "modificar",
    "eliminar", "borrar", "guardar", "liquidar", "ejecutar", "integrar", "aprobar", "rechazar",
    "devolver", "enviar", "cerrar", "reabrir", "reiniciar", "importar", "interrumpir", "aplazar",
    "anular", "reversar", "retirar", "aplicar", "confirmar", "activar", "desactivar", "duplicar",
    "asignar", "quitar", "procesar", "reprocesar", "✏", "🗑", "💾", "➕", "🚀",  # AJUSTE_BOTONES_2
)


def _es_escritura(label):
    t = str(label or "").lower()
    if "sesi" in t:  # "Cerrar sesión" sí se permite
        return False
    return any(p in t for p in _PALABRAS_ESCRITURA)


CSS_AVISO = '<style>[data-testid="stToast"]{background:#FDECEA !important;border:1px solid #F3C5C0 !important;border-left:5px solid #D93025 !important;border-radius:10px !important;box-shadow:0 2px 10px rgba(217,48,37,.18) !important;}[data-testid="stToast"] *{color:#D32F2F !important;font-weight:600 !important;}</style>'


def _negar(destino):  # AVISO_ROJO_RAPIDO
    for kw in ({"duration": 2}, {"duration": "short"}, {}):
        try:
            st.toast(MENSAJE_CONSULTA, **kw)
            return
        except Exception:
            continue

def _bloquea_boton(label, ayuda=None):
    return ACTIVO and _rol(_usuario()) == "consulta" and (_es_escritura(label) or _es_escritura(ayuda))


_button_original = DeltaGenerator.button
_form_submit_original = DeltaGenerator.form_submit_button


def _button(self, label, *a, **k):
    if _bloquea_boton(label, k.get("help")):
        k["on_click"] = None  # el botón de escritura no ejecuta su acción
    r = _button_original(self, label, *a, **k)
    if r and _bloquea_boton(label, k.get("help")):
        _negar(self)
        return False
    return r


def _form_submit_button(self, label="Submit", *a, **k):
    if _bloquea_boton(label, k.get("help")):
        k["on_click"] = None
    r = _form_submit_original(self, label, *a, **k)
    if r and _bloquea_boton(label, k.get("help")):
        _negar(self)
        return False
    return r


DeltaGenerator.button = _button
DeltaGenerator.form_submit_button = _form_submit_button
st.button = lambda *a, **k: DeltaGenerator.button(st._main, *a, **k)
st.form_submit_button = lambda *a, **k: DeltaGenerator.form_submit_button(st._main, *a, **k)

_data_editor_original = DeltaGenerator.data_editor


def _data_editor(self, *a, **k):
    if ACTIVO and _rol(_usuario()) == "consulta":
        k["disabled"] = True
    return _data_editor_original(self, *a, **k)


DeltaGenerator.data_editor = _data_editor
st.data_editor = lambda *a, **k: DeltaGenerator.data_editor(st._main, *a, **k)
