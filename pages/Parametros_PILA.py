import streamlit as st
import core_liquidacion as cl
from pila import cargar_parametros, guardar_parametros, PARAMS_ETIQUETAS

st.title("🧾 Parámetros del plano PILA")
st.caption("Valores fijos que usa el archivo plano de seguridad social (PILA). Se aplican a todos los servidores.")

st.markdown(
    """
    <style>
    input:disabled { -webkit-text-fill-color: #000000 !important; color: #000000 !important; opacity: 1 !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

if "pila_editando" not in st.session_state:
    st.session_state["pila_editando"] = False
if "pila_msg" not in st.session_state:
    st.session_state["pila_msg"] = ""

con = cl.conectar()
try:
    actuales = cargar_parametros(con)
finally:
    con.close()

editando = st.session_state["pila_editando"]

if st.session_state["pila_msg"] and not editando:
    st.success(st.session_state["pila_msg"])

nuevos = {}
cols = st.columns(2)
for i, (k, etq) in enumerate(PARAMS_ETIQUETAS.items()):
    kk = "pp_" + k
    if kk not in st.session_state:
        st.session_state[kk] = actuales.get(k, "")
    nuevos[k] = cols[i % 2].text_input(etq, key=kk, disabled=not editando)

st.write("")
if not editando:
    if st.button("✏️ Editar", key="pila_btn_editar"):
        st.session_state["pila_msg"] = ""
        st.session_state["pila_editando"] = True
        st.rerun()
else:
    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("💾 Guardar", type="primary", key="pila_btn_guardar"):
        con2 = cl.conectar()
        try:
            guardar_parametros(con2, {k: (v or "").strip() for k, v in nuevos.items()})
        finally:
            con2.close()
        st.session_state["pila_msg"] = "Parámetros guardados."
        st.session_state["pila_editando"] = False
        st.rerun()
    if b2.button("Cancelar", key="pila_btn_cancelar"):
        for k in PARAMS_ETIQUETAS:
            st.session_state.pop("pp_" + k, None)
        st.session_state["pila_msg"] = ""
        st.session_state["pila_editando"] = False
        st.rerun()
