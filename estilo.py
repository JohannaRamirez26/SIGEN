# -*- coding: utf-8 -*-
# Estilo visual de SIGEN (colores, menú lateral, tarjetas y encabezado).
import base64
import os
from datetime import datetime

import streamlit as st

AZUL = "#1E6FD9"
AZUL_OSC = "#0F2A55"
VERDE = "#1F9D6B"
MORADO = "#7C4DCC"
NARANJA = "#F26B3A"

CSS = '''
:root { --sg-azul:#1E6FD9; --sg-navy:#0F2A55; --sg-verde:#1F9D6B; --sg-borde:#E3EAF3; --sg-fondo:#F4F7FB; }
.stApp { background: var(--sg-fondo); color: var(--sg-navy); }
header[data-testid="stHeader"] { background: transparent; }
.stAppDeployButton, [data-testid="stAppDeployButton"] { display: none; }
.block-container { padding-top: 1.1rem; padding-bottom: 2rem; max-width: 100%; }
h1, h2, h3, h4 { color: var(--sg-navy); letter-spacing: -0.01em; }
h1 { font-size: 2.2rem !important; }
h2 { font-size: 1.85rem !important; }
h3 { font-size: 1.5rem !important; }

/* ---------- menú lateral ---------- */
section[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #11386A 0%, #0C2D58 55%, #08213F 100%);
  border-right: none;
}
section[data-testid="stSidebar"] * { color: #E6EEF9; }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {
  border-radius: 10px; margin: 2px 8px; padding: 0.45rem 0.7rem; transition: background .15s;
}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover { background: rgba(255,255,255,.09); }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] {
  background: linear-gradient(90deg, #1F9D6B, #2BB07D); box-shadow: 0 2px 8px rgba(31,157,107,.35);
}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] * { color: #fff; font-weight: 600; }
section[data-testid="stSidebar"] [data-testid="stNavSectionHeader"] {
  color: #8FB3E0; text-transform: uppercase; font-size: .68rem; letter-spacing: .09em; margin-top: .8rem;
}
section[data-testid="stSidebar"] [data-testid="stNavSectionHeader"] * { color: #8FB3E0; }
.sg-lema { margin: 1.5rem 1rem 1rem; font-size: 1.05rem; line-height: 1.3; color: #E6EEF9; }
.sg-lema b { color: #4CC38A; }
.sg-lema .raya { width: 70px; height: 4px; border-radius: 4px; background: #4CC38A; margin-top: .6rem; }

/* ---------- botones, campos ---------- */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  border-radius: 10px; border: 1px solid #CFDAEA; font-weight: 600;
}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
  background: var(--sg-azul); border-color: var(--sg-azul); color: #fff;
}
.stButton > button:hover, .stDownloadButton > button:hover { border-color: var(--sg-azul); color: var(--sg-azul); }
.stButton > button[kind="primary"]:hover { background: #1859B0; color: #fff; }
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="textarea"] { border-radius: 8px; }
div[data-testid="stExpander"] { border-radius: 12px; border-color: var(--sg-borde); background: #fff; }
div[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }

/* ---------- encabezado ---------- */
.sg-top { display:flex; align-items:center; gap:18px; }
.sg-logo { font-weight: 900; font-size: 2.1rem; color: #1B3F8F; letter-spacing: .02em; line-height:1; }
.sg-logo span.e { background: linear-gradient(180deg,#1B3F8F 0 45%,#3BAA35 45% 100%); -webkit-background-clip:text; background-clip:text; color: transparent; }
.sg-sep { width:2px; height:54px; background:#D5DEEA; }
.sg-tit { font-weight: 800; font-size: 1.95rem; color: var(--sg-navy); line-height: 1.05; }
.sg-sub { font-size: 1.05rem; color: #31507F; font-weight: 600; }
.sg-user { display:flex; align-items:center; gap:12px; justify-content:flex-end; }
.sg-avatar { width:44px; height:44px; border-radius:50%; background: linear-gradient(135deg,#1E6FD9,#0F2A55); color:#fff;
  display:flex; align-items:center; justify-content:center; font-weight:700; font-size:1.05rem; }
.sg-user .n { font-weight:700; color: var(--sg-navy); line-height:1.15; }
.sg-user .r { font-size:.8rem; color:#5B7298; }
.sg-user .f { font-size:.8rem; color:#31507F; margin-top:2px; }

/* ---------- barra de desplazamiento del menú (blanca) ---------- */
[data-testid="stSidebar"], [data-testid="stSidebar"] * { scrollbar-width: thin; scrollbar-color: #FFFFFF rgba(255,255,255,.15); }
[data-testid="stSidebar"] ::-webkit-scrollbar { width: 8px; }
[data-testid="stSidebar"] ::-webkit-scrollbar-thumb { background: #FFFFFF; border-radius: 8px; }
[data-testid="stSidebar"] ::-webkit-scrollbar-track { background: rgba(255,255,255,.15); }

/* ---------- tarjetas ---------- */
[class*="st-key-card_"] {
  background:#fff; border:1px solid var(--sg-borde); border-radius:14px; padding:14px 18px 10px;
  box-shadow: 0 1px 3px rgba(15,42,85,.05);
}
.sg-banner {
  border-radius:14px; padding:26px 30px; min-height:120px; display:flex; align-items:center; justify-content:space-between;
  background: linear-gradient(100deg,#E4F0FB 0%,#EAF3FC 55%,#D5E7F8 100%); border:1px solid #D8E6F5; margin-bottom:6px;
}
.sg-banner h2 { margin:0 0 6px; font-size:1.8rem; }
.sg-banner .foto { flex:1; display:flex; justify-content:center; min-width:0; }
.sg-banner .foto svg { height:130px; width:auto; max-width:100%; border-radius:10px; }
.sg-banner .foto img { height:127px; width:auto; max-width:100%; object-fit:cover;
  -webkit-mask-image:linear-gradient(to right,transparent 0,#000 14%,#000 86%,transparent 100%);
  mask-image:linear-gradient(to right,transparent 0,#000 14%,#000 86%,transparent 100%); }
.sg-banner p { margin:0; color:#31507F; font-size:1.02rem; }
.sg-banner .lema { font-family: "Segoe Script","Brush Script MT",cursive; font-size:1.05rem; font-weight:800; color:#1B3F8F; text-align:center; line-height:1.2; flex:none; }
.sg-banner .lema i { display:block; width:120px; height:3px; background:#3BAA35; border-radius:4px; margin:6px auto 0; }
.sg-kpi { display:flex; align-items:center; gap:14px; }
.sg-ico { width:42px; height:42px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:1.2rem; flex:none; }
.sg-kpi .t { font-weight:700; color:var(--sg-navy); font-size:.86rem; line-height:1.2; }
.sg-kpi .v { font-weight:800; color:var(--sg-navy); font-size:1.9rem; line-height:1.1; }
.sg-kpi .s { color:#5B7298; font-size:.78rem; line-height:1.2; }
.sg-bar { height:6px; border-radius:6px; background:#E6EDF7; margin:10px 0 2px; overflow:hidden; }
.sg-bar > div { height:100%; border-radius:6px; }
.sg-card-t { font-weight:800; color:var(--sg-navy); font-size:1.05rem; margin-bottom:10px; }
.sg-steps { display:flex; justify-content:space-between; align-items:flex-start; position:relative; margin:6px 4px 14px; }
.sg-steps:before { content:""; position:absolute; left:8%; right:8%; top:20px; height:3px; background:#D9E3F0; }
.sg-step { text-align:center; flex:1; position:relative; z-index:1; font-size:.85rem; color:#31507F; }
.sg-step .c { width:40px; height:40px; border-radius:50%; margin:0 auto 6px; display:flex; align-items:center; justify-content:center;
  font-weight:800; color:#fff; background:#A9B8CC; }
.sg-step.ok .c { background:#1F9D6B; } .sg-step.ac .c { background:#1E6FD9; box-shadow:0 0 0 5px rgba(30,111,217,.18); }
.sg-aviso { background:#E9F6EF; border-radius:10px; padding:10px 14px; color:#14694A; font-size:.9rem; display:flex; gap:10px; align-items:center; }
.sg-aviso.az { background:#E8F1FD; color:#1859B0; }
.sg-donut-wrap { display:flex; align-items:center; gap:16px; flex-wrap:nowrap; }
.sg-donut { width:150px; height:150px; border-radius:50%; position:relative; flex:none; }
.sg-donut:after { content:""; position:absolute; inset:22px; background:#fff; border-radius:50%; }
.sg-donut .c { position:absolute; inset:0; z-index:2; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; font-size:.66rem; color:#5B7298; line-height:1.15; z-index:2; }
.sg-donut .c b { font-size:.8rem; color:var(--sg-navy); }
.sg-leyenda { flex:1; min-width:0; }
.sg-leyenda div.f { display:flex; align-items:center; justify-content:space-between; gap:8px; padding:4px 0; font-size:.8rem; color:#31507F; white-space:nowrap; }
.sg-leyenda div.f > span { overflow:hidden; text-overflow:ellipsis; min-width:0; }
.sg-leyenda div.f > b { flex:none; }
.sg-leyenda i { width:11px; height:11px; border-radius:50%; display:inline-block; margin-right:9px; }
.sg-leyenda b { color:var(--sg-navy); }
.sg-info { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; }
.sg-info > div { min-width:0; padding:10px 8px; background:#F4F7FB; border-radius:12px; display:flex; flex-direction:column; gap:4px; align-items:flex-start; }
.sg-info .l { font-size:.72rem; color:#5B7298; } .sg-info .n { font-size:1.35rem; font-weight:800; color:var(--sg-navy); line-height:1.1; }
.sg-info .u { font-size:.8rem; color:#5B7298; }
.sg-lista .f { display:flex; gap:12px; align-items:center; padding:7px 0; border-bottom:1px solid #EEF2F8; font-size:.88rem; color:#31507F; }
.sg-lista .f:last-child { border-bottom:none; }
.sg-lista .d { width:9px; height:9px; border-radius:50%; flex:none; }
.sg-lista .a { color:#5B7298; min-width:92px; font-weight:600; }
.sg-cdp { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-bottom:10px; }
.sg-cdp > div { background:#F4F7FB; border-radius:12px; padding:10px 14px; min-width:0; }
.sg-cdp .l { font-size:.78rem; color:#5B7298; }
.sg-cdp .n { font-size:1.25rem; font-weight:800; color:var(--sg-navy); white-space:nowrap; }
.sg-cdp .u { font-size:.72rem; color:#5B7298; }
.sg-cdpp { font-size:.78rem; color:#5B7298; margin:4px 0 8px; }
.sg-tabla { overflow-x:auto; padding-bottom:12px; }
.sg-tabla table { width:100%; border-collapse:collapse; font-size:.8rem; color:#31507F; }
.sg-tabla th { text-align:left; font-weight:700; color:var(--sg-navy); padding:6px 8px; border-bottom:2px solid #D9E3F0; white-space:nowrap; }
.sg-tabla td { padding:6px 8px; border-bottom:1px solid #EEF2F8; white-space:nowrap; }
.sg-tabla .v { text-align:right; }
.sg-tabla td.d { max-width:230px; overflow:hidden; text-overflow:ellipsis; }
.sg-tabla tr.t td { font-weight:800; color:var(--sg-navy); border-top:2px solid #D9E3F0; border-bottom:none; }
.sg-donut-wrap, .sg-info, .sg-notif { padding-bottom:14px; }
.sg-notif .f { display:flex; gap:10px; padding:8px 0; border-bottom:1px solid #EEF2F8; }
.sg-notif .f:last-child { border-bottom:none; }
.sg-notif .t { font-weight:700; color:var(--sg-navy); font-size:.9rem; } .sg-notif .s { font-size:.8rem; color:#5B7298; }
/* accesos y "ver detalle" */
[class*="st-key-card_"] [data-testid="stPageLink"] a { border-radius:10px; padding:.55rem .75rem; border:1px solid var(--sg-borde); background:#fff; margin-bottom:6px; width:100%; }
[class*="st-key-card_"] [data-testid="stPageLink"] a:hover { background:#EEF4FC; border-color:#C3D6F2; }
[class*="st-key-card_"] [data-testid="stPageLink"] p { color:var(--sg-navy); font-weight:600; }
.st-key-card_k1 [data-testid="stPageLink"] a, .st-key-card_k2 [data-testid="stPageLink"] a,
.st-key-card_k3 [data-testid="stPageLink"] a, .st-key-card_k4 [data-testid="stPageLink"] a {
  border:none; background:transparent; padding:0; margin:0; justify-content:flex-end; }
.st-key-card_k1 [data-testid="stPageLink"] p, .st-key-card_k2 [data-testid="stPageLink"] p,
.st-key-card_k3 [data-testid="stPageLink"] p, .st-key-card_k4 [data-testid="stPageLink"] p { color:#1E6FD9; font-size:.82rem; }
'''


def aplicar_estilo():
    st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)


def _logo_html():
    # Usa el logo cargado en Información de la entidad (el mismo de los reportes); si no hay, un archivo logo_adres.png; si no, texto.
    datos = None
    try:
        import sqlite3
        con = sqlite3.connect("sigen.db")
        try:
            fila = con.execute("SELECT logo FROM entidad_config LIMIT 1").fetchone()
        finally:
            con.close()
        logo = fila[0] if fila else None
        if isinstance(logo, (bytes, bytearray)) and len(logo) > 0:
            datos = bytes(logo)
        elif isinstance(logo, str) and logo.strip() and os.path.exists(logo.strip()):
            with open(logo.strip(), "rb") as f:
                datos = f.read()
    except Exception:
        datos = None
    if datos is None:
        carpeta = os.path.dirname(os.path.abspath(__file__))
        for nombre in ("logo_adres.png", "logo_adres.jpg", "logo.png"):
            ruta = os.path.join(carpeta, nombre)
            if os.path.exists(ruta):
                with open(ruta, "rb") as f:
                    datos = f.read()
                break
    if datos:
        ext = "png" if datos[:4] == b"\x89PNG" else "jpeg"
        return '<img src="data:image/%s;base64,%s" style="height:48px;max-width:190px;object-fit:contain">' % (
            ext, base64.b64encode(datos).decode())
    return '<div class="sg-logo">ADR<span class="e">E</span>S</div>'


_DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]


def fecha_larga(d=None):
    d = d or datetime.now()
    return "%s, %d de %s de %d" % (_DIAS[d.weekday()], d.day, _MESES[d.month - 1], d.year)


def encabezado(usuario):
    # Barra superior: logo + nombre del sistema.
    nombre = str(usuario.get("nombre", "") or "")
    ini = "".join(p[0] for p in nombre.split()[:2]).upper() or "U"
    st.markdown(
        '<div class="sg-top">%s<div class="sg-sep"></div><div><div class="sg-tit">SIGEN</div>'
        '<div class="sg-sub">Sistema de Gestión de Nómina</div></div></div>' % _logo_html(), unsafe_allow_html=True)
    return ini, nombre


def usuario_html(usuario):
    nombre = str(usuario.get("nombre", "") or "")
    ini = "".join(p[0] for p in nombre.split()[:2]).upper() or "U"
    return ('<div class="sg-user"><div><div class="n">%s</div><div class="r">%s</div><div class="f">📅 %s</div></div>'
            '<div class="sg-avatar">%s</div></div>' % (nombre, str(usuario.get("rol", "") or ""), fecha_larga(), ini))


def lema_lateral():
    st.sidebar.markdown(
        '<div class="sg-lema">Juntos hacemos una<br><b>ADRES</b> más<br>eficiente<div class="raya"></div></div>',
        unsafe_allow_html=True)
