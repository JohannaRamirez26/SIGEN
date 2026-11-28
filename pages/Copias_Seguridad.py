import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime

import pandas as pd
import streamlit as st

CARPETA = "respaldos"
BASES = ["sigen.db", "financiera_sim.db"]


def conectar():
    return sqlite3.connect("sigen.db")


u = st.session_state.get("usuario_autenticado") or {}
if str(u.get("rol", "")).strip().lower() != "administrador":
    st.title("💾 Copias de seguridad")
    st.error("Solo el usuario Administrador puede generar y descargar copias de seguridad.")
    st.stop()

con = conectar()
con.execute("CREATE TABLE IF NOT EXISTS copias_seguridad (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, usuario TEXT, archivo TEXT, tamano_kb INTEGER, nota TEXT)")
con.commit()
con.close()

st.title("💾 Copias de seguridad")
st.caption("Guarda una copia de la información de SIGEN (nómina, empleados, parametrización, usuarios e integración con Financiera) tal como está en este momento.")

nota = st.text_input("Nota de la copia (opcional)", placeholder="Ejemplo: Cierre de la nómina de diciembre de 2026")

if st.button("Generar copia de seguridad", type="primary"):
    os.makedirs(CARPETA, exist_ok=True)
    ahora = datetime.now()
    archivo = "respaldo_" + ahora.strftime("%Y-%m-%d_%H%M%S") + ".zip"
    ruta = os.path.join(CARPETA, archivo)
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
            for b in BASES:
                if os.path.exists(b):
                    destino = os.path.join(tmp, b)
                    origen_con = sqlite3.connect(b)
                    destino_con = sqlite3.connect(destino)
                    origen_con.backup(destino_con)
                    destino_con.close()
                    origen_con.close()
                    z.write(destino, b)
    kb = max(1, os.path.getsize(ruta) // 1024)
    con = conectar()
    con.execute("INSERT INTO copias_seguridad (fecha, usuario, archivo, tamano_kb, nota) VALUES (?,?,?,?,?)",
                (ahora.strftime("%Y-%m-%d %H:%M:%S"), u.get("correo", ""), archivo, kb, nota.strip()))
    con.commit()
    con.close()
    st.success("Copia generada: " + archivo + " (" + str(kb) + " KB). Quedó guardada en la carpeta «respaldos» de SIGEN.")

st.markdown("### Copias guardadas")
con = conectar()
df = pd.read_sql_query("SELECT id, fecha, usuario, archivo, tamano_kb, nota FROM copias_seguridad ORDER BY id DESC", con)
con.close()

if df.empty:
    st.info("Aún no se han generado copias de seguridad.")
else:
    encabezado = st.columns([2.2, 2.6, 3.2, 1.2, 1.6])
    for c, t in zip(encabezado, ["Fecha y hora", "Generada por", "Nota", "Tamaño", "Descarga"]):
        c.markdown("**" + t + "**")
    for _, f in df.iterrows():
        ruta = os.path.join(CARPETA, str(f["archivo"]))
        cols = st.columns([2.2, 2.6, 3.2, 1.2, 1.6])
        cols[0].write(f["fecha"])
        cols[1].write(f["usuario"])
        cols[2].write(f["nota"] if isinstance(f["nota"], str) and f["nota"] else "—")
        cols[3].write(str(f["tamano_kb"]) + " KB")
        if os.path.exists(ruta):
            with open(ruta, "rb") as fh:
                cols[4].download_button("📥 Descargar", data=fh.read(), file_name=str(f["archivo"]),
                                        mime="application/zip", key="desc_" + str(f["id"]))
        else:
            cols[4].write("No encontrada")

st.caption("Para restaurar una copia: cierre SIGEN, descomprima el ZIP y reemplace sigen.db y financiera_sim.db en la carpeta de SIGEN por los del ZIP.")
