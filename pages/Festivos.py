import calendar
import hashlib
import sqlite3
from datetime import date

import pandas as pd
import streamlit as st

try:
    import holidays as _hol
except Exception:
    _hol = None

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre"]
DIAS = ["L", "M", "M", "J", "V", "S", "D"]


def conectar():
    return sqlite3.connect("sigen.db")


def cargar(anio):
    con = conectar()
    con.execute("CREATE TABLE IF NOT EXISTS festivos (fecha TEXT PRIMARY KEY, nombre TEXT)")
    con.commit()
    filas = con.execute("SELECT fecha, nombre FROM festivos WHERE fecha LIKE ? ORDER BY fecha",
                        (str(anio) + "-%",)).fetchall()
    con.close()
    return {f: (n or "Festivo") for f, n in filas}


def automaticos(anio):
    if _hol is None:
        return {}
    try:
        return {d.strftime("%Y-%m-%d"): str(n) for d, n in _hol.CO(years=anio).items()}
    except Exception:
        return {}


def alternar(anio, k):
    d = st.session_state["fes_nom_" + str(anio)]
    if k in d:
        del d[k]
    else:
        d[k] = automaticos(anio).get(k, "Festivo")


def usar_automatico(anio):
    auto = automaticos(anio)
    if auto:
        st.session_state["fes_nom_" + str(anio)] = auto


st.title("📆 Festivos")
st.caption("Haga clic en los días que son festivos (quedan en color). Se usan para contar los días hábiles "
           "de vacaciones y ausencias. Si un año no está guardado, se usa el calendario automático.")

if "fes_ver" not in st.session_state:
    st.session_state["fes_ver"] = 0
if st.session_state.get("fes_ok"):
    st.toast(st.session_state.pop("fes_ok"), icon="✅")

hoy = date.today()
con = conectar()
con.execute("CREATE TABLE IF NOT EXISTS festivos (fecha TEXT PRIMARY KEY, nombre TEXT)")
con.commit()
guardados = {int(r[0][:4]) for r in con.execute("SELECT fecha FROM festivos") if str(r[0])[:4].isdigit()}
con.close()
anios = sorted(guardados | {hoy.year, hoy.year + 1, hoy.year + 2})
anio = st.selectbox("Año", anios, index=anios.index(hoy.year), key="fes_anio")

clave = "fes_nom_" + str(anio)
if clave not in st.session_state:
    st.session_state[clave] = cargar(anio)
sel = st.session_state[clave]

for fila in range(4):
    cols = st.columns(3)
    for j in range(3):
        mes = fila * 3 + j + 1
        with cols[j]:
            with st.container(border=True):
                n_mes = sum(1 for k in sel if k[5:7] == str(mes).zfill(2))
                resumen = "" if n_mes == 0 else " <span style='font-size:13px;opacity:.65'>· " + str(n_mes) + (" festivo" if n_mes == 1 else " festivos") + "</span>"
                st.markdown("<div style='text-align:center;font-weight:700;font-size:17px;padding-bottom:4px;"
                            "border-bottom:2px solid rgba(128,128,128,.35);margin-bottom:6px'>"
                            + MESES[mes - 1] + resumen + "</div>", unsafe_allow_html=True)
                cab = st.columns(7)
                for i, letra in enumerate(DIAS):
                    color = "#c0392b" if i == 6 else "inherit"
                    cab[i].markdown("<div style='text-align:center;font-size:12px;font-weight:600;opacity:.7;color:"
                                    + color + "'>" + letra + "</div>", unsafe_allow_html=True)
                for semana in calendar.monthcalendar(anio, mes):
                    cs = st.columns(7)
                    for i, dia in enumerate(semana):
                        if dia == 0:
                            continue
                        k = str(anio) + "-" + str(mes).zfill(2) + "-" + str(dia).zfill(2)
                        cs[i].button(str(dia), key="fes_b_" + k, type="primary" if k in sel else "secondary",
                                     use_container_width=True, on_click=alternar, args=(anio, k))

st.divider()
st.markdown("**Festivos de " + str(anio) + ": " + str(len(sel)) + "**  (puede cambiar el nombre en la tabla)")
filas = [{"iso": k, "Fecha": k[8:10] + "/" + k[5:7] + "/" + k[:4], "Festivo": sel[k]} for k in sorted(sel)]
df = pd.DataFrame(filas, columns=["iso", "Fecha", "Festivo"])
firma = hashlib.md5(",".join(sorted(sel)).encode()).hexdigest()[:8]
ed = st.data_editor(df, hide_index=True, width="stretch", disabled=["iso", "Fecha"],
                    column_order=["Fecha", "Festivo"],
                    key="fes_ed_" + str(anio) + "_" + str(st.session_state["fes_ver"]) + "_" + firma)
for _, r in ed.iterrows():
    if r["iso"] in sel:
        sel[r["iso"]] = str(r["Festivo"] or "").strip() or "Festivo"

if sel != cargar(anio):
    st.warning("Hay cambios sin guardar.")

c1, c2, c3, _ = st.columns([1, 1, 2, 3])
if c1.button("💾 Guardar", type="primary", key="fes_guardar"):
    con = conectar()
    con.execute("DELETE FROM festivos WHERE fecha LIKE ?", (str(anio) + "-%",))
    con.executemany("INSERT OR REPLACE INTO festivos (fecha, nombre) VALUES (?,?)", sorted(sel.items()))
    con.commit()
    con.close()
    st.session_state["fes_ok"] = "Festivos de " + str(anio) + " guardados correctamente"
    st.session_state["fes_ver"] += 1
    st.rerun()
if c2.button("Cancelar", key="fes_cancelar"):
    st.session_state.pop(clave, None)
    st.session_state["fes_ver"] += 1
    st.rerun()
if _hol is not None:
    c3.button("Cargar calendario automático", key="fes_auto", on_click=usar_automatico, args=(anio,))
