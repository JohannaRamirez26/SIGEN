# -*- coding: utf-8 -*-
"""Archivo plano de cesantias para el Fondo Nacional del Ahorro (FNA): una linea por servidor, todos los meses."""
import io
import re
import unicodedata
from calendar import monthrange
from datetime import date

import pandas as pd

MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
         "NOVIEMBRE", "DICIEMBRE"]


def _txt(s):
    """Mayusculas, sin tildes y con la Ñ como N (el FNA no recibe tildes ni Ñ)."""
    s = str(s or "").upper()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return " ".join(s.split())


def _n(v, ancho=12):
    try:
        x = int(round(float(v or 0)))
    except Exception:
        x = 0
    return str(max(x, 0)).rjust(ancho, "0")[-ancho:]


def _f(d):
    return d.strftime("%m/%d/%Y") if d else " " * 10


def construir_plano_fna(cl, periodo):
    import pila
    res = {"errores": [], "avisos": [], "texto": None, "filas": [], "nombre_archivo": "PLANO_CESANTIAS.txt"}
    con = cl.conectar()
    try:
        pid = pila._periodo_id(periodo)
        per = con.execute("SELECT id, fecha_inicial, fecha_final FROM mes_liquidar WHERE id=?", (pid,)).fetchone()
        if not per:
            res["errores"].append(("General", "No encontré el periodo seleccionado."))
            return res
        ini = pila._d(per[1])
        fin_mes = date(ini.year, ini.month, monthrange(ini.year, ini.month)[1])
        try:
            tipo_p = str(con.execute("SELECT tipo_proceso FROM mes_liquidar WHERE id=?", (pid,)).fetchone()[0] or "")
        except Exception:
            tipo_p = ""
        if tipo_p in ("Nómina Prima de Navidad", "Nómina Prima de Servicios", "Nómina de Prestaciones Sociales",
                      "Nómina de Retroactivo"):
            res["errores"].append(("General", "Este periodo es «%s». Para el plano de cesantías use la nómina "
                                   "global (o adicional) del mes; las primas ya se suman en la base." % tipo_p))
            return res
        ced_nom = [str(r[0]).strip() for r in con.execute(
            "SELECT DISTINCT cedula FROM nomina_liquidada WHERE periodo_id=?", (pid,))]
        if not ced_nom:
            res["errores"].append(("General", "El periodo no está liquidado: no hay nómina para generar el plano."))
            return res
        ent = con.execute("SELECT nit FROM entidad_config LIMIT 1").fetchone()
        nit = re.sub(r"\D", "", str(ent[0] if ent else ""))
        if not nit:
            res["errores"].append(("General", "Falta el NIT de la entidad en Información de la entidad."))
            return res
        nit_dv = nit + pila.dv_nit(nit)
        params = pila.cargar_parametros(con)
        lugar = re.sub(r"\D", "", str(params.get("codigo_municipio_trabajo", "")))
        if len(lugar) != 5:
            res["errores"].append(("General", "El código del lugar de trabajo debe tener 5 dígitos (Parametrización > Parámetros PILA)."))
            return res
        dep, mun = lugar[:2], lugar[2:]

        sdf = pd.read_sql_query("SELECT * FROM servidores", con)
        sdf["_ced"] = sdf["cedula"].astype(str).str.strip()
        sdf = sdf.drop_duplicates("_ced", keep="last").set_index("_ced")
        sdf = sdf.astype(object).where(sdf.notna(), "")

        det = {}
        for ced, sal, pts, bsp, ps, pv, pn, val in con.execute(
                "SELECT cedula, salario_mes, pts, bsp, ps, pv, pn, valor FROM cesantias_detalle WHERE periodo_id=?",
                (pid,)):
            d = det.setdefault(str(ced).strip(), [0.0, 0.0])
            d[0] += sum(float(x or 0) for x in (sal, pts, bsp, ps, pv, pn))
            d[1] += float(val or 0)

        if not det:
            res["errores"].append(("General", "Este periodo no tiene cesantías liquidadas. Seleccione la nómina global "
                                   "del mes; si ya lo hizo, vuelva a ejecutar la liquidación del periodo."))
            return res

        ingresos, retiros = {}, {}
        for ced, tipo, fecha in con.execute(
                "SELECT cedula, tipo_movimiento, fecha_posesion FROM vinculaciones "
                "WHERE tipo_movimiento IN ('Ingreso','Reingreso','Retiro') ORDER BY fecha_posesion, id"):
            f = pila._d(fecha)
            if not f or not (ini <= f <= fin_mes):
                continue
            (retiros if tipo == "Retiro" else ingresos)[str(ced).strip()] = f

        filas = []
        for ced in ced_nom:
            if ced not in sdf.index:
                res["errores"].append((ced, "La cédula tiene nómina pero no está en Servidores."))
                continue
            s = sdf.loc[ced]
            ap1, ap2 = _txt(s.get("primer_apellido")), _txt(s.get("segundo_apellido"))
            nom = _txt(" ".join(str(s.get(k) or "") for k in ("primer_nombre", "segundo_nombre")))
            etq = ced + " " + " ".join(x for x in (ap1, ap2, nom) if x)
            tdoc = str(s.get("tipo_documento") or "").split(" - ")[0].strip().upper()
            errs = []
            if not ap1 or not nom:
                errs.append("Falta el primer apellido o el nombre.")
            if not tdoc:
                errs.append("Falta el tipo de documento.")
            sueldo = int(round(float(s.get("asignacion_basica") or 0)))
            if sueldo <= 0:
                errs.append("Falta la asignación básica.")
            for e in errs:
                res["errores"].append((etq, e))
            if errs:
                continue
            if ced in det:
                base, aporte = det[ced]
                if abs(round(base / 12.0) - round(aporte)) > 1:
                    res["avisos"].append((etq, "La base (%s) dividida en 12 no coincide con el aporte (%s)."
                                          % (f"{round(base):,}", f"{round(aporte):,}")))
            else:
                otros = con.execute(
                    "SELECT COALESCE(SUM(n.valor),0) FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id "
                    "WHERE n.cedula=? AND m.fecha_inicial>=? AND m.fecha_inicial<=? "
                    "AND n.codigo_concepto IN ('PTS','BSP','PS','PV','PN')",
                    (ced, str(ini), str(fin_mes))).fetchone()[0] or 0
                base, aporte = float(sueldo) + float(otros), 0.0
                res["avisos"].append((etq, "No tiene cesantías en el periodo (por ejemplo, licencia no remunerada); "
                                      "se reporta el salario completo y aporte 0."))
            f_ing, f_ret = ingresos.get(ced), retiros.get(ced)
            consol = 0.0
            if f_ret:
                consol = con.execute(
                    "SELECT COALESCE(SUM(n.valor),0) FROM nomina_liquidada n JOIN mes_liquidar m ON m.id=n.periodo_id "
                    "WHERE n.cedula=? AND n.codigo_concepto='CESAN' AND m.fecha_inicial>=? AND m.fecha_inicial<=?",
                    (ced, "%04d-01-01" % ini.year, str(fin_mes))).fetchone()[0] or 0
                if consol <= 0:
                    res["avisos"].append((etq, "Es un retiro del mes y no encontré cesantías acumuladas del año."))
            linea = ",".join([
                nit_dv.rjust(15, "0"), re.sub(r"\D", "", ced).rjust(15, "0"), tdoc,
                ap1[:25].ljust(25), ap2[:25].ljust(25), nom[:64].ljust(64), dep, mun,
                _n(sueldo), _n(base), _n(aporte), "%04d" % ini.year, "%02d" % ini.month,
                _f(f_ing), _f(f_ret), "2" if f_ret else "1", _n(consol), _n(0), _n(0)]) + ","
            filas.append(((ap1, ap2, nom), linea, {
                "Cédula": ced, "Apellidos y nombres": " ".join(x for x in (ap1, ap2, nom) if x), "Sueldo": sueldo,
                "Base cesantías": int(round(base)), "Aporte": int(round(aporte)), "Estado": 2 if f_ret else 1,
                "Ingreso": _f(f_ing).strip(), "Retiro": _f(f_ret).strip(), "Consolidado": int(round(consol))}))
        if res["errores"]:
            return res
        filas.sort(key=lambda x: x[0])
        res["texto"] = "\r\n".join(x[1] for x in filas) + "\r\n"
        res["filas"] = [x[2] for x in filas]
        res["nombre_archivo"] = "PLANO_CESANTIAS_%s_%d.txt" % (MESES[ini.month - 1], ini.year)
        return res
    finally:
        con.close()


def mostrar_plano_cesantias(cl, periodo):
    import streamlit as st

    st.subheader("Archivo plano - Cesantías (FNA)")
    res = construir_plano_fna(cl, periodo)
    if res["errores"]:
        st.error("No se generó el plano: hay %d dato(s) por corregir." % len(res["errores"]))
        edf = pd.DataFrame(res["errores"], columns=["Servidor", "Problema"])
        st.dataframe(edf, use_container_width=True, hide_index=True)
        bio = io.BytesIO()
        edf.to_excel(bio, index=False, sheet_name="Errores")
        st.download_button("Descargar errores en Excel", bio.getvalue(), file_name="Errores_plano_cesantias.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return
    st.success("Plano listo: %d servidores." % len(res["filas"]))
    if res["avisos"]:
        with st.expander("Avisos (%d) - no impiden generar el plano" % len(res["avisos"])):
            st.dataframe(pd.DataFrame(res["avisos"], columns=["Servidor", "Aviso"]), use_container_width=True,
                         hide_index=True)
    st.download_button("Descargar plano (.txt)", res["texto"].encode("ascii", errors="replace"),
                       file_name=res["nombre_archivo"], mime="text/plain")
    st.dataframe(pd.DataFrame(res["filas"]), use_container_width=True, hide_index=True)
