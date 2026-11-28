import io
import re

import pandas as pd
import streamlit as st

import core_liquidacion as _cl

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

PARAMS = [
    ("RP_COORD_NOMBRE", "Coordinación financiera - nombre", "rp_coord_nombre"),
    ("RP_COORD_CARGO", "Coordinación financiera - cargo", "rp_coord_cargo"),
    ("RP_DIRECTOR_NOMBRE", "Director administrativo - nombre", "rp_director_nombre"),
    ("RP_DIRECTOR_CARGO", "Director administrativo - cargo", "rp_director_cargo"),
    ("RP_REVISO_NOMBRE", "Coordinador(a) Talento Humano - nombre", "rp_th_nombre"),
    ("RP_REVISO_CARGO", "Coordinador(a) Talento Humano - cargo", "rp_th_cargo"),
    ("RP_PROYECTO_CARGO", "Proyectó - cargo", "rp_proyecto_cargo"),
]

DEV_ORDEN = [("SUELDOS", "Sueldos de nómina"), ("PTS", "Prima técnica salarial"), ("PV", "Prima de vacaciones"),
             ("VAC", "Sueldo de vacaciones"), ("BSP", "Bonificación por servicios prestados"),
             ("BR", "Bonificación de recreación"), ("RPC", "Prima de coordinación"), ("PTN", "Prima técnica no salarial"),
             ("BD", "Bonificación de dirección"), ("PS", "Prima de servicios"), ("PN", "Prima de navidad")]
DED_ORDEN = [("SALUD", "Aporte salud empleado"), ("PENSION", "Aporte pensión empleado"), ("FSP", "Aporte solidaridad empleado"),
             ("RETENCION", "Aporte retención empleado"), ("RETV", "Aporte retención voluntaria empleado"), ("EMBARGO", "Embargos"),
             ("AFC", "Aporte cuentas AFC y pensiones voluntarias"),
             ("LIBR", "Aporte libranzas, cooperativas, sindicatos y otros")]
SUELDOS_BASE = {"AB", "INC.ASUM.ENT", "INC.ASUM.EPS", "INC.ASUM.ARL", "LM", "LP", "LPL", "PR_NOMINA"}
RE_ANT = re.compile(r"^ANTICIPO_(.+)_(\d{4})-(\d{2})$")

UN = ["", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE",
      "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIUNO", "VEINTIDÓS", "VEINTITRÉS",
      "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO", "VEINTINUEVE"]
DEC = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
CEN = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS"]


def _num(x):
    try:
        v = float(x)
        return 0.0 if v != v else v
    except Exception:
        return 0.0


def _s(x):
    v = "" if x is None else str(x).strip()
    return "" if v.lower() in ("none", "nan", "nat") else v


def _menos_mil(n, apocope=False):
    if n == 0:
        return ""
    if n == 100:
        return "CIEN"
    c, r = divmod(n, 100)
    partes = []
    if c:
        partes.append(CEN[c])
    if r:
        if r < 30:
            w = UN[r]
            if apocope and r == 1:
                w = "UN"
            elif apocope and r == 21:
                w = "VEINTIÚN"
            partes.append(w)
        else:
            d, u = divmod(r, 10)
            if u:
                w = UN[u]
                if apocope and u == 1:
                    w = "UN"
                partes.append(DEC[d] + " Y " + w)
            else:
                partes.append(DEC[d])
    return " ".join(partes)


def _miles(x, apocope=True):
    k, u = divmod(x, 1000)
    partes = []
    if k:
        partes.append("MIL" if k == 1 else _menos_mil(k, True) + " MIL")
    if u:
        partes.append(_menos_mil(u, apocope))
    return " ".join(partes)


def a_letras(n):
    n = int(round(n))
    if n == 0:
        return "CERO"
    mill, resto = divmod(n, 10 ** 6)
    partes = []
    if mill:
        partes.append("UN MILLÓN" if mill == 1 else _miles(mill, True) + " MILLONES")
    if resto:
        partes.append(_miles(resto, False))
    txt = " ".join(partes)
    return txt + (" DE" if (resto == 0 and mill) else "")


def fmt(v):
    return "{:,.2f}".format(v).replace(",", "X").replace(".", ",").replace("X", ".")


def _fecha(x):
    try:
        d = pd.to_datetime(x).date()
        return d.strftime("%d/%m/%Y")
    except Exception:
        return ""


def leer_params():
    res = {k: "" for k, _, _ in PARAMS}
    try:
        con = _cl.conectar()
        fila = con.execute("SELECT " + ", ".join(c for _, _, c in PARAMS) + " FROM entidad_config WHERE id=1").fetchone()
        con.close()
        if fila:
            for (k, _, _), v in zip(PARAMS, fila):
                res[k] = "" if v is None else str(v)
    except Exception:
        pass
    return res


def cdp_texto():
    try:
        con = _cl.conectar()
        fechas = {r[0]: r[1] for r in con.execute("SELECT rubro, fecha FROM cdp_fechas").fetchall()}
        filas = con.execute("SELECT rubro, cdp FROM integracion_rubros WHERE cdp IS NOT NULL AND TRIM(CAST(cdp AS TEXT)) <> ''").fetchall()
        con.close()
    except Exception:
        return ""
    vistos = []
    for rubro, cdp in filas:
        f = _fecha(fechas.get(rubro)) if fechas.get(rubro) else ""
        txt = "No. " + str(cdp).strip() + ((" del " + f) if f else "")
        if txt not in vistos:
            vistos.append(txt)
    return " / ".join(vistos)


def calcular(periodo):
    pid = int(periodo["id"])
    fi = pd.to_datetime(periodo["fecha_inicial"]).date()
    ff = pd.to_datetime(periodo["fecha_final"]).date()
    con = _cl.conectar()
    rows = con.execute("SELECT codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", (pid,)).fetchall()
    con.close()
    dev, ded, ant = {}, {}, {}
    for cod, val in rows:
        v = _num(val)
        cod = str(cod)
        if v == 0:
            continue
        m = RE_ANT.match(cod)
        if m:
            x = m.group(1)
            if x == "SALUD_VAC":
                k = "SALUD"
            elif x == "PENSION_VAC":
                k = "PENSION"
            elif x == "FSP_VAC":
                k = "FSP"
            elif x.startswith("RENTAEXENTA_"):
                k = "AFC"
            elif x.startswith(("LIBRANZA_", "COOP_", "SINDICAL_", "OTRANOV_")):
                k = "LIBR"
            else:
                continue
            clave = (int(m.group(2)), int(m.group(3)))
            ant.setdefault(clave, {})
            ant[clave][k] = ant[clave].get(k, 0.0) + v
            continue
        base = "PR_NOMINA" if cod.startswith("PR_NOMINA") else cod.split("_")[0]
        if base in SUELDOS_BASE:
            dev["SUELDOS"] = dev.get("SUELDOS", 0.0) + v
        elif base in ("PTS", "PV", "BSP", "BR", "RPC", "PTN", "BD", "PS", "PN"):
            dev[base] = dev.get(base, 0.0) + v
        elif base in ("VAC", "VACRET"):
            dev["VAC"] = dev.get("VAC", 0.0) + v
        elif cod == "SALUD_EMP":
            ded["SALUD"] = ded.get("SALUD", 0.0) + v
        elif cod == "PENSION_EMP":
            ded["PENSION"] = ded.get("PENSION", 0.0) + v
        elif cod == "FSP":
            ded["FSP"] = ded.get("FSP", 0.0) + v
        elif cod in ("RETENCION", "RETENCION_PN"):
            ded["RETENCION"] = ded.get("RETENCION", 0.0) + v
        elif cod.startswith("OTRANOV_RETV"):
            ded["RETV"] = ded.get("RETV", 0.0) + v
        elif cod.startswith("EMBARGO_"):
            ded["EMBARGO"] = ded.get("EMBARGO", 0.0) + v
        elif cod.startswith("RENTAEXENTA_"):
            ded["AFC"] = ded.get("AFC", 0.0) + v
        elif cod.startswith(("LIBRANZA_", "COOP_", "SINDICAL_", "OTRANOV_")):
            ded["LIBR"] = ded.get("LIBR", 0.0) + v
    dev_f = [(lab, dev[k]) for k, lab in DEV_ORDEN if k in dev]
    ded_f = [(lab, ded[k]) for k, lab in DED_ORDEN if k in ded]
    ants = []
    for (y, m) in sorted(ant.keys()):
        txt = MESES[m - 1] + " de " + str(y)
        filas = []
        for k, lab in DED_ORDEN:
            if k in ant[(y, m)]:
                filas.append((lab + " " + txt, ant[(y, m)][k]))
        ants.append({"mes": txt, "filas": filas, "total": sum(v for _, v in filas)})
    total_dev = sum(v for _, v in dev_f)
    total_ded = sum(v for _, v in ded_f)
    total_ant = sum(a["total"] for a in ants)
    neto = []
    for k, lab in DEV_ORDEN:
        if k in dev:
            v = dev[k] - (total_ded + total_ant if k == "SUELDOS" else 0.0)
            neto.append(("Neto a girar " + lab[0].lower() + lab[1:], v))
    nombre = _s(periodo.get("nombre_proceso")) if hasattr(periodo, "get") else ""
    anio = str(ff.year)
    titulo = (nombre.upper() if anio in nombre else (nombre.upper() + " DE " + anio))
    if _s(periodo.get("tipo_proceso")) == "Nómina Global":
        nom_txt = "la nómina del mes de " + MESES[ff.month - 1] + " de " + anio
        asunto = "Solicitud RP pago nómina del mes de " + MESES[ff.month - 1] + " de " + anio + "."
    else:
        nom_txt = "la " + (nombre if anio in nombre else nombre + " de " + anio)
        asunto = "Solicitud RP pago " + (nombre if anio in nombre else nombre + " de " + anio) + "."
    return {"titulo": titulo, "nom_txt": nom_txt, "asunto": asunto, "dev": dev_f, "total_dev": total_dev, "ded": ded_f,
            "total_ded": total_ded, "ants": ants, "neto": neto, "total_neto": total_dev - total_ded - total_ant,
            "mes_txt": MESES[ff.month - 1] + " de " + anio}


def generar_docx(d, p, cdp):
    from docx import Document
    from docx.shared import Pt, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT

    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Inches(1.0)
    sec.top_margin = sec.bottom_margin = Inches(0.9)
    est = doc.styles["Normal"]
    est.font.name = "Arial"
    est.font.size = Pt(11)

    def para(partes, align=None, despues=6):
        pr = doc.add_paragraph()
        for txt, neg, sub in partes:
            r = pr.add_run(txt)
            r.bold = neg
            r.underline = sub
        pr.paragraph_format.space_after = Pt(despues)
        if align:
            pr.alignment = align
        return pr

    def celda(c, txt, neg=False, align=None):
        c.text = ""
        pr = c.paragraphs[0]
        r = pr.add_run(txt)
        r.bold = neg
        r.font.size = Pt(10)
        if align:
            pr.alignment = align

    def tabla(filas, total_label, total_valor):
        t = doc.add_table(rows=1, cols=3)
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(("CONCEPTO", "VALOR", "CDP")):
            celda(t.rows[0].cells[i], h, True, WD_ALIGN_PARAGRAPH.CENTER)
        for lab, v in filas:
            c = t.add_row().cells
            celda(c[0], lab)
            celda(c[1], fmt(v), False, WD_ALIGN_PARAGRAPH.RIGHT)
        c = t.add_row().cells
        celda(c[0], total_label, True)
        celda(c[1], fmt(total_valor), True, WD_ALIGN_PARAGRAPH.RIGHT)
        if filas:
            m = t.cell(1, 2).merge(t.cell(len(filas), 2))
            celda(m, cdp)
        for row in t.rows:
            for i, w in enumerate((3.3, 1.7, 1.5)):
                row.cells[i].width = Inches(w)
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    para([("COMUNICACIÓN INTERNA", True, False)], WD_ALIGN_PARAGRAPH.CENTER, 12)
    para([("PARA: ", True, False), (p["RP_COORD_NOMBRE"], True, False)], None, 0)
    para([(p["RP_COORD_CARGO"], False, False)], None, 10)
    para([("DE: ", True, False), (p["RP_DIRECTOR_NOMBRE"], True, False)], None, 0)
    para([(p["RP_DIRECTOR_CARGO"], False, False)], None, 10)
    para([("Asunto: ", True, False), (d["asunto"], False, False)], None, 10)
    letras = a_letras(d["total_dev"]) + " PESOS M/CTE ($ " + fmt(d["total_dev"]) + ")"
    para([("En atención al asunto de la referencia me permito solicitar el registro presupuestal para el pago de " + d["nom_txt"] + ", por valor de ", False, False),
          (letras, True, False), (", discriminados de la siguiente manera:", False, False)], WD_ALIGN_PARAGRAPH.JUSTIFY, 8)
    para([(d["titulo"] + ":", True, True)], None, 4)
    tabla(d["dev"], "TOTAL DEVENGADO " + d["titulo"], d["total_dev"])
    if d["ded"]:
        para([("Menos las siguientes deducciones mes de " + d["mes_txt"] + ":", False, False)], None, 4)
        tabla(d["ded"], "TOTAL DESCUENTOS MES " + d["mes_txt"].upper(), d["total_ded"])
    for a in d["ants"]:
        para([("Deducciones anticipadas del mes ", False, False), (a["mes"].split(" de ")[0], True, False),
              (" de " + a["mes"].split(" de ")[1] + ":", False, False)], None, 4)
        tabla(a["filas"], "TOTAL DEDUCCIONES " + a["mes"].upper(), a["total"])
    para([("Neto por girar al empleado " + d["nom_txt"].replace("la ", "", 1) + ":", False, False)], None, 4)
    tabla(d["neto"], "NETO POR GIRAR " + d["titulo"], d["total_neto"])
    para([("Cordialmente,", False, False)], None, 30)
    para([(p["RP_DIRECTOR_NOMBRE"].upper(), True, False)], None, 0)
    para([(p["RP_DIRECTOR_CARGO"], False, False)], None, 14)
    para([("Proyectó: " + p["RP_PROYECTO_NOMBRE"] + " – " + p["RP_PROYECTO_CARGO"], False, False)], None, 0)
    para([("Revisó: " + p["RP_REVISO_NOMBRE"] + " – " + p["RP_REVISO_CARGO"], False, False)], None, 0)
    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue()


def mostrar(periodo):
    st.subheader("Solicitud de RP (nómina)")
    st.caption("Genera el Word con los valores de la nómina liquidada para copiarlo en la plantilla de la ADRES.")
    vals = leer_params()
    try:
        usuario = str(st.session_state.usuario_autenticado["nombre"])
    except Exception:
        usuario = ""
    vals["RP_PROYECTO_NOMBRE"] = usuario
    faltan = [desc for k, desc, _ in PARAMS if not vals.get(k, "").strip()]
    if not usuario:
        faltan.append("Proyectó - nombre del usuario (no se pudo leer la sesión)")
    if faltan:
        st.warning("Falta diligenciar en Datos de la Entidad → «Firmantes de solicitudes de RP»: " + "; ".join(faltan))
    pw = {k: (v.strip() or "________") for k, v in vals.items()}
    d = calcular(periodo)
    if not d["dev"]:
        st.info("Este periodo no tiene devengos liquidados.")
        return
    cdp = cdp_texto()
    st.markdown("**Total devengado:** $ " + fmt(d["total_dev"]))
    st.caption(a_letras(d["total_dev"]) + " PESOS M/CTE")
    st.markdown("**Devengos**")
    st.dataframe(pd.DataFrame([(a, fmt(b)) for a, b in d["dev"]], columns=["Concepto", "Valor"]), use_container_width=True, hide_index=True)
    if d["ded"]:
        st.markdown("**Deducciones del mes**")
        st.dataframe(pd.DataFrame([(a, fmt(b)) for a, b in d["ded"]], columns=["Concepto", "Valor"]), use_container_width=True, hide_index=True)
    for a in d["ants"]:
        st.markdown("**Deducciones anticipadas de " + a["mes"] + "**")
        st.dataframe(pd.DataFrame([(x, fmt(y)) for x, y in a["filas"]], columns=["Concepto", "Valor"]), use_container_width=True, hide_index=True)
    st.markdown("**Neto por girar:** $ " + fmt(d["total_neto"]))
    st.download_button("📥 Descargar Word", data=generar_docx(d, pw, cdp),
                       file_name="Solicitud_RP_" + d["mes_txt"].replace(" de ", "_") + ".docx",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="rp_word")
