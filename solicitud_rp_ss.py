import io

import pandas as pd
import streamlit as st

import core_liquidacion as _cl
import solicitud_rp as rp

SS = [("PENSION_PAT", "Pensión Patrono"), ("SALUD_PAT", "Salud Patrono"), ("CCF", "CCF Patrono"),
      ("ICBF", "ICBF Patrono"), ("SENA", "SENA Patrono"), ("ARL", "ARL Patrono")]
SS_COD = {k for k, _ in SS}


def calcular(periodo):
    pid = int(periodo["id"])
    ff = pd.to_datetime(periodo["fecha_final"]).date()
    con = _cl.conectar()
    rows = con.execute("SELECT codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=?", (pid,)).fetchall()
    con.close()
    ss, fna_cods = {}, {}
    for cod, val in rows:
        v = rp._num(val)
        cod = str(cod)
        if v == 0:
            continue
        if cod in SS_COD:
            ss[cod] = ss.get(cod, 0.0) + v
        elif cod.startswith(("CESAN", "AJUSCESAN", "AJCESAN")):
            fna_cods[cod] = fna_cods.get(cod, 0.0) + v
    filas = [(lab, ss[k]) for k, lab in SS if k in ss]
    mes = rp.MESES[ff.month - 1]
    anio = str(ff.year)
    nombre = rp._s(periodo.get("nombre_proceso"))
    if rp._s(periodo.get("tipo_proceso")) == "Nómina Global":
        nom_txt = "nómina del mes de " + mes + " de " + anio
    else:
        nom_txt = nombre if anio in nombre else nombre + " de " + anio
    return {"ss": filas, "total_ss": sum(v for _, v in filas), "fna": sum(fna_cods.values()),
            "fna_cods": fna_cods, "mes_txt": mes + " de " + anio, "nom_txt": nom_txt}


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

    def tabla(encabezados, filas, total_label, total_valor):
        t = doc.add_table(rows=1, cols=3)
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(encabezados):
            celda(t.rows[0].cells[i], h, True, WD_ALIGN_PARAGRAPH.CENTER)
        for lab, v in filas:
            c = t.add_row().cells
            celda(c[0], lab)
            celda(c[1], rp.fmt(v), False, WD_ALIGN_PARAGRAPH.RIGHT)
        c = t.add_row().cells
        celda(c[0], total_label, True)
        celda(c[1], rp.fmt(total_valor), True, WD_ALIGN_PARAGRAPH.RIGHT)
        if filas:
            m = t.cell(1, 2).merge(t.cell(len(filas), 2))
            celda(m, cdp)
        for row in t.rows:
            for i, w in enumerate((3.3, 1.7, 1.5)):
                row.cells[i].width = Inches(w)
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    mes_up = d["mes_txt"].upper()
    nom_up = d["nom_txt"].upper()
    para([("COMUNICACIÓN INTERNA", True, False)], WD_ALIGN_PARAGRAPH.CENTER, 12)
    para([("PARA: ", True, False), (p["RP_COORD_NOMBRE"], True, False)], None, 0)
    para([(p["RP_COORD_CARGO"], False, False)], None, 10)
    para([("DE: ", True, False), (p["RP_DIRECTOR_NOMBRE"], True, False)], None, 0)
    para([(p["RP_DIRECTOR_CARGO"], False, False)], None, 10)
    para([("Asunto: ", True, False), ("Solicitud RP pago seguridad social, parafiscales y cesantías de la " + d["nom_txt"] + ".", False, False)], None, 10)
    para([("En atención al asunto de la referencia me permito solicitar los siguientes registros presupuestales, para el pago de la planilla de seguridad social y parafiscales (salud, pensión, CCF, ICBF, SENA, ARL), correspondiente a la " + d["nom_txt"] + ".", False, False)],
         WD_ALIGN_PARAGRAPH.JUSTIFY, 8)
    if d["ss"]:
        para([("Un RP por valor de ", False, False),
              (rp.a_letras(d["total_ss"]) + " PESOS M/CTE ($" + rp.fmt(d["total_ss"]) + ")", True, False),
              (", así:", False, False)], WD_ALIGN_PARAGRAPH.JUSTIFY, 6)
        tabla(("CONCEPTO", "APORTE " + mes_up, "CDP"), d["ss"],
              "TOTAL APORTE PATRONO SEGURIDAD SOCIAL " + nom_up, d["total_ss"])
    if d["fna"]:
        para([("Se solicita también, un RP por valor de ", False, False),
              (rp.a_letras(d["fna"]) + " PESOS M/CTE ($" + rp.fmt(d["fna"]) + ")", True, False),
              (", correspondiente al aporte del patrón para el pago de las cesantías al Fondo Nacional del Ahorro - FNA de la " + d["nom_txt"] + ", así:", False, False)],
             WD_ALIGN_PARAGRAPH.JUSTIFY, 6)
        tabla(("APORTE", "TOTAL", "CDP"), [("FNA Patrono", d["fna"])],
              "TOTAL APORTE PATRONO CESANTÍAS " + nom_up, d["fna"])
    para([("Cordialmente,", False, False)], None, 30)
    para([(p["RP_DIRECTOR_NOMBRE"].upper(), True, False)], None, 0)
    para([(p["RP_DIRECTOR_CARGO"], False, False)], None, 14)
    para([("Proyectó: " + p["RP_PROYECTO_NOMBRE"] + " – " + p["RP_PROYECTO_CARGO"], False, False)], None, 0)
    para([("Revisó: " + p["RP_REVISO_NOMBRE"] + " – " + p["RP_REVISO_CARGO"], False, False)], None, 0)
    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue()


def mostrar(periodo):
    st.subheader("Solicitud de RP (seguridad social y cesantías)")
    st.caption("Solo aportes patronales. Genera el Word para copiarlo en la plantilla de la ADRES.")
    vals = rp.leer_params()
    try:
        usuario = str(st.session_state.usuario_autenticado["nombre"])
    except Exception:
        usuario = ""
    vals["RP_PROYECTO_NOMBRE"] = usuario
    faltan = [desc for k, desc, _ in rp.PARAMS if not vals.get(k, "").strip()]
    if not usuario:
        faltan.append("Proyectó - nombre del usuario (no se pudo leer la sesión)")
    if faltan:
        st.warning("Falta diligenciar en Datos de la Entidad → «Firmantes de solicitudes de RP»: " + "; ".join(faltan))
    pw = {k: (v.strip() or "________") for k, v in vals.items()}
    d = calcular(periodo)
    if not d["ss"] and not d["fna"]:
        st.info("Este periodo no tiene aportes patronales liquidados.")
        return
    cdp = rp.cdp_texto()
    if d["ss"]:
        st.markdown("**Seguridad social y parafiscales:** $ " + rp.fmt(d["total_ss"]))
        st.dataframe(pd.DataFrame([(a, rp.fmt(b)) for a, b in d["ss"]], columns=["Concepto", "Valor"]), use_container_width=True, hide_index=True)
    if d["fna"]:
        st.markdown("**Cesantías FNA Patrono:** $ " + rp.fmt(d["fna"]))
        st.caption("Códigos sumados: " + ", ".join(k + " = " + rp.fmt(v) for k, v in d["fna_cods"].items()))
    st.download_button("📥 Descargar Word", data=generar_docx(d, pw, cdp),
                       file_name="Solicitud_RP_SS_Cesantias_" + d["mes_txt"].replace(" de ", "_") + ".docx",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key="rp_ss_word")
