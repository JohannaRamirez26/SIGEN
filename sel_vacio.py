# -*- coding: utf-8 -*-
"""Todas las listas desplegables (selectbox) arrancan vacías hasta que el usuario escoja.
Se activa con `import sel_vacio` al inicio de app.py. Para apagarlo: ACTIVO = False."""
import streamlit as st
from streamlit.delta_generator import DeltaGenerator

ACTIVO = True
PLACEHOLDER = "Seleccione..."

ETIQUETAS_EXENTAS = ("año", "mes", "reporte", "trimestre", "vigencia (año)")
CLAVES_EXENTAS = (
    "fin_sel", "fin_rep_sel", "sig_inc_sel", "liq_vp_prest_srv", "comp_servidor",
    "comp_dependencia", "comp_grupo", "rep_afc_cuenta", "rep_lib_tercero",
    "rep_ss_tercero_", "sel_id_pausa", "ter_buscar_sel", "pc_s_", "cdp_q_", "la_",
)
_INICIOS_VACIOS = ("seleccion", "-- ", "— ", "todos", "todas", "ninguno", "escoja")


def _debe_quedar_vacia(args, kw):
    if not ACTIVO:
        return None
    if "index" in kw or len(args) > 2:
        return None
    if kw.get("disabled"):
        return None
    label = args[0] if args else kw.get("label", "")
    options = args[1] if len(args) > 1 else kw.get("options")
    if options is None or not hasattr(options, "__len__"):
        return None
    try:
        opts = list(options)
    except Exception:
        return None
    if len(opts) <= 1:
        return None
    lbl = str(label).strip().lower().replace("*", "").strip()
    if lbl in ETIQUETAS_EXENTAS or "vigencia" in lbl:
        return None
    key = kw.get("key")
    if isinstance(key, str) and key.startswith(CLAVES_EXENTAS):
        return None
    o0 = opts[0]
    if o0 is None:
        return None
    if isinstance(o0, str):
        s = o0.strip().lower()
        if s == "" or s.startswith(_INICIOS_VACIOS):
            return None
    return opts


def _llamar(orig, args, kw):
    opts = _debe_quedar_vacia(args, kw)
    if opts is None:
        return orig(*args, **kw)
    kw = dict(kw)
    if len(args) > 1:
        args = (args[0], opts) + tuple(args[2:])
    else:
        kw["options"] = opts
    kw["index"] = None
    kw.setdefault("placeholder", PLACEHOLDER)
    val = orig(*args, **kw)
    if val is None and isinstance(opts[0], str):
        return ""
    return val


if not getattr(DeltaGenerator, "_sel_vacio", False):
    _o_dg = DeltaGenerator.selectbox
    _o_st = st.selectbox

    def _dg_selectbox(self, *a, **k):
        return _llamar(lambda *x, **y: _o_dg(self, *x, **y), a, k)

    DeltaGenerator.selectbox = _dg_selectbox
    st.selectbox = lambda *a, **k: _llamar(_o_st, a, k)
    DeltaGenerator._sel_vacio = True
