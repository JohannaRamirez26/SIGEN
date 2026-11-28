# -*- coding: utf-8 -*-
# Regla de longitud de Factura y NUMERODOCUMENTO (Construcción de Facturas):
# si superan el límite de caracteres (27) se omite la vigencia (el año, AA) en ambos campos; el mes (MM) se conserva.
import re

import integracion_erp as ie


def _limite():
    try:
        con = ie.conectar()
        fila = con.execute("SELECT valor FROM integracion_parametros WHERE clave='limite_caracteres'").fetchone()
        con.close()
        return ie._num(fila[0], 27) if fila else 27
    except Exception:
        return 27


def aplicar_regla_vigencia(df, avisos, res, limite=None):
    # Devuelve (df, avisos, res). Funciona con los reportes de nómina, patronales (Invoice / Numero_doc)
    # y provisiones (FACTURA / NUMERODOCUMENTO).
    limite = limite or _limite()
    if df is None or df.empty:
        return df, avisos, res
    c_inv, c_doc = ("Invoice", "Numero_doc") if "Invoice" in df.columns else ("FACTURA", "NUMERODOCUMENTO")
    m = re.search(r"(\d{4})(?:\.\d+)?$", str(res.get("proceso", "")))
    if not m:
        return df, avisos, res
    mmaa = m.group(1)
    mm = mmaa[:2]
    df = df.copy()

    def cedula(txt):
        r = re.search(r"-(\d{5,})(?=-|$)", str(txt))
        return r.group(1) if r else ""

    def sin_vigencia(txt):
        t = str(txt)
        if re.search(r"-" + mmaa + r"(?=-|$)", t):
            return re.sub(r"-" + mmaa + r"(?=-|$)", "-" + mm, t, count=1)
        if t.endswith(mmaa) and len(t) > 4:          # NUMERODOCUMENTO de provisiones: cédula + MMAA
            return t[:-2]
        return t

    ceds = df[c_inv].map(cedula)
    largos = (df[c_inv].astype(str).str.len() > limite) | (df[c_doc].astype(str).str.len() > limite)
    afectadas = set(ceds[largos]) - {""}
    if afectadas:
        marca = ceds.isin(afectadas)
        df.loc[marca, c_inv] = df.loc[marca, c_inv].map(sin_vigencia)
        df.loc[marca, c_doc] = df.loc[marca, c_doc].map(sin_vigencia)
    # se descartan los avisos de longitud anteriores y se vuelven a calcular con los valores finales
    avisos = [a for a in avisos if not ("caracteres" in a and ("supera" in a or "Codigo" in a or "acortó" in a))]
    if afectadas:
        avisos.append("Se omitió la vigencia (año " + mmaa[2:] + ") en " + c_inv + " y " + c_doc + " de " + str(len(afectadas)) +
                      " servidor(es) porque superaban " + str(limite) + " caracteres: " + ", ".join(sorted(afectadas)))
    quedan = 0
    for campo in (c_inv, c_doc):
        for v in df[campo].astype(str):
            if len(v) > limite:
                quedan += 1
                avisos.append(campo + " sigue superando " + str(limite) + " caracteres: " + v)
    res["excede"] = quedan
    res["vigencia_omitida"] = len(afectadas)
    return df, avisos, res
