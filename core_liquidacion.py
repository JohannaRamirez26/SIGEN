import sqlite3
import pandas as pd
import math
from datetime import date

def _redondeo_peso(valor):
    try:
        return float(int(float(valor) + 0.5))
    except Exception:
        return valor


def redondear(valor):
    return math.floor(valor + 0.5 + 1e-6)

def redondear_arriba_peso(valor):
    return math.ceil(valor - 1e-6)

def redondear_arriba_centena(valor):
    return math.ceil((valor / 100) - 1e-6) * 100

def conectar():
    return sqlite3.connect("sigen.db")


_IBC_EXTRA = {}
_CTX_PRESTACIONES = {}

def obtener_periodo_activo():
    conexion = conectar()
    periodo = pd.read_sql_query("SELECT * FROM mes_liquidar WHERE estado='Abierto' ORDER BY fecha_inicial DESC LIMIT 1", conexion)
    conexion.close()
    if periodo.empty:
        return None
    return periodo.iloc[0]

def dias_solapados(fecha_ini_a, fecha_fin_a, fecha_ini_b, fecha_fin_b):
    inicio = max(fecha_ini_a, fecha_ini_b)
    fin = min(fecha_fin_a, fecha_fin_b)
    if fin < inicio:
        return 0
    return (fin - inicio).days + 1

def calcular_dias_trabajados_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo, tipos_ausencia_excluir, excluir_vacaciones=True):
    conexion = conectar()
    vinculaciones_df = pd.read_sql_query(
        "SELECT * FROM vinculaciones WHERE cedula=? ORDER BY fecha_posesion", conexion, params=(cedula,))
    ausencias_df = pd.read_sql_query(
        "SELECT * FROM ausencias_laborales WHERE cedula=?", conexion, params=(cedula,))
    vacaciones_df = pd.read_sql_query(
        "SELECT * FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones','Reanudar Vacaciones')", conexion, params=(cedula,))
    conexion.close()

    dias_totales = 30

    ingreso_en_periodo = vinculaciones_df[
        (vinculaciones_df["tipo_movimiento"].isin(["Ingreso", "Reingreso"])) &
        (pd.to_datetime(vinculaciones_df["fecha_posesion"], errors="coerce") >= pd.Timestamp(fecha_inicio_periodo)) &
        (pd.to_datetime(vinculaciones_df["fecha_posesion"], errors="coerce") <= pd.Timestamp(fecha_fin_periodo))
    ]
    if not ingreso_en_periodo.empty:
        fecha_ingreso = pd.to_datetime(ingreso_en_periodo.iloc[-1]["fecha_posesion"]).date()
        dias_totales = min(dias_totales, 30 - fecha_ingreso.day + 1)

    retiro_en_periodo = vinculaciones_df[
        (vinculaciones_df["tipo_movimiento"] == "Retiro") &
        (pd.to_datetime(vinculaciones_df["fecha_posesion"], errors="coerce") >= pd.Timestamp(fecha_inicio_periodo)) &
        (pd.to_datetime(vinculaciones_df["fecha_posesion"], errors="coerce") <= pd.Timestamp(fecha_fin_periodo))
    ]
    if not retiro_en_periodo.empty:
        fecha_retiro = pd.to_datetime(retiro_en_periodo.iloc[-1]["fecha_posesion"]).date()
        dias_totales = min(dias_totales, fecha_retiro.day)

    dias_a_descontar = 0

    for _, aus in ausencias_df.iterrows():
        tipo_para_comparar = aus["ausencia_subtipo"] if aus["ausencia_subtipo"] in ("Permiso Remunerado", "Licencia de Luto") else ("Permiso Remunerado" if aus["ausencia_subtipo"] == "Calamidad Doméstica" else aus["ausencia_tipo"])
        if tipo_para_comparar not in tipos_ausencia_excluir:
            continue
        fecha_ini_liq = aus.get("fecha_liquidacion_inicial")
        fecha_fin_liq = aus.get("fecha_liquidacion_final")
        if aus["ausencia_subtipo"] in ("Licencia de Luto", "Calamidad Doméstica") and (pd.isna(fecha_ini_liq) or pd.isna(fecha_fin_liq) or not fecha_ini_liq or not fecha_fin_liq):
            fecha_ini_liq, fecha_fin_liq = aus.get("fecha_inicial"), aus.get("fecha_final")
        if not fecha_ini_liq or not fecha_fin_liq:
            continue
        try:
            fi = pd.to_datetime(fecha_ini_liq).date()
            ff = pd.to_datetime(fecha_fin_liq).date()
        except Exception:
            continue
        dias_a_descontar += dias_solapados(fi, ff, fecha_inicio_periodo, fecha_fin_periodo)

    if excluir_vacaciones:
        for _, vac in vacaciones_df.iterrows():
            if not vac["fecha_inicial"] or not vac["fecha_final"]:
                continue
            try:
                fi = pd.to_datetime(vac["fecha_inicial"]).date()
                ff = pd.to_datetime(vac["fecha_final"]).date()
            except Exception:
                continue
            dias_a_descontar += dias_solapados(fi, ff, fecha_inicio_periodo, fecha_fin_periodo)

    dias_trabajados = max(0, dias_totales - dias_a_descontar)
    return min(dias_trabajados, 30)

def calcular_prima_tecnica(cedula, salario, concepto_novedad, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    novedad = pd.read_sql_query("""
        SELECT * FROM novedades_periodicas WHERE cedula=? AND concepto=?
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, concepto_novedad, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    conexion.close()

    if novedad.empty:
        return {"tiene_novedad": False, "porcentaje": 0.0, "dias_trabajados": 0, "valor": 0.0}

    porcentaje = float(novedad.iloc[0]["porcentaje"] or 0)
    dias_trabajados = calcular_dias_trabajados_mes(
        cedula, fecha_inicio_periodo, fecha_fin_periodo,
        tipos_ausencia_excluir=["Incapacidad", "Licencia No Remunerada", "Permiso Remunerado"] + ([] if concepto_novedad == "Prima Técnica Salarial" else ["Licencia de Luto"]),
        excluir_vacaciones=True
    )

    fecha_inicio_novedad = pd.to_datetime(novedad.iloc[0]["fecha_inicial"]).date()
    fecha_final_novedad_raw = novedad.iloc[0]["fecha_final"]
    fecha_final_novedad = pd.to_datetime(fecha_final_novedad_raw).date() if fecha_final_novedad_raw else None

    if fecha_inicio_novedad > fecha_inicio_periodo:
        dias_trabajados = min(dias_trabajados, 30 - fecha_inicio_novedad.day + 1)
    if fecha_final_novedad and fecha_final_novedad < fecha_fin_periodo:
        dias_trabajados = min(dias_trabajados, fecha_final_novedad.day)

    dias_trabajados = max(0, dias_trabajados)
    valor = redondear((salario * porcentaje / 100) / 30 * dias_trabajados)
    return {"tiene_novedad": True, "porcentaje": porcentaje, "dias_trabajados": dias_trabajados, "valor": valor}

def calcular_valor_bsp_en_fecha(cedula, fecha_causacion):
    conexion = conectar()
    concepto_bsp = pd.read_sql_query("SELECT * FROM conceptos_nomina WHERE codigo='BSP'", conexion)
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))

    if empleado.empty:
        conexion.close()
        return {"valor": 0.0, "error": None}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    novedad_pts = pd.read_sql_query("""
        SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_causacion), str(fecha_causacion)))
    valor_pts = 0.0
    if not novedad_pts.empty:
        porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
        valor_pts = salario * porcentaje_pts / 100

    smmlv_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_causacion.year,))
    conexion.close()

    if concepto_bsp.empty or smmlv_df.empty:
        return {"valor": 0.0, "error": f"Falta el concepto BSP o el SMMLV del año {fecha_causacion.year}."}

    porcentaje_alto = float(concepto_bsp.iloc[0]["porcentaje_alto"] or 53)
    porcentaje_bajo = float(concepto_bsp.iloc[0]["porcentaje_bajo"] or 38)
    tope_en_smmlv = float(concepto_bsp.iloc[0]["tope_smmlv"] or 2)
    smmlv = float(smmlv_df.iloc[0]["valor"])

    base = salario + valor_pts
    porcentaje_bsp = porcentaje_alto if base < (tope_en_smmlv * smmlv) else porcentaje_bajo
    valor = redondear(base * porcentaje_bsp / 100)
    return {"valor": valor, "error": None, "base": base, "porcentaje": porcentaje_bsp}


def obtener_aniversario_bsp(fecha_ingreso, fecha_inicio_periodo, fecha_fin_periodo):
    for anio_test in {fecha_inicio_periodo.year, fecha_fin_periodo.year}:
        try:
            candidato = fecha_ingreso.replace(year=anio_test)
        except ValueError:
            candidato = fecha_ingreso.replace(year=anio_test, day=28)
        if fecha_inicio_periodo <= candidato <= fecha_fin_periodo and candidato > fecha_ingreso:
            return candidato
    return None


def calcular_bsp(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT fecha_ingreso FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if empleado.empty or not empleado.iloc[0]["fecha_ingreso"]:
        return {"aplica": False, "valor": 0.0}

    fecha_ingreso = pd.to_datetime(empleado.iloc[0]["fecha_ingreso"]).date()
    aniversario = obtener_aniversario_bsp(fecha_ingreso, fecha_inicio_periodo, fecha_fin_periodo)

    if aniversario is None:
        return {"aplica": False, "valor": 0.0}

    resultado = calcular_valor_bsp_en_fecha(cedula, aniversario)
    if resultado["error"]:
        return {"aplica": True, "error": resultado["error"], "fecha_causacion": aniversario, "valor": 0.0}

    return {
        "aplica": True, "error": None, "fecha_causacion": aniversario,
        "base": resultado["base"], "porcentaje": resultado["porcentaje"], "valor": resultado["valor"],
        "dias": 360,
    }

def obtener_ultima_bsp_pagada(cedula, fecha_limite):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT fecha_ingreso FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if empleado.empty or not empleado.iloc[0]["fecha_ingreso"]:
        return 0.0

    fecha_ingreso = pd.to_datetime(empleado.iloc[0]["fecha_ingreso"]).date()

    ultimo_aniversario = None
    for anio_test in range(fecha_ingreso.year, fecha_limite.year + 1):
        try:
            candidato = fecha_ingreso.replace(year=anio_test)
        except ValueError:
            candidato = fecha_ingreso.replace(year=anio_test, day=28)
        if fecha_ingreso < candidato <= fecha_limite:
            ultimo_aniversario = candidato

    if ultimo_aniversario is None:
        return 0.0

    cerrado, _ = esta_periodo_cerrado(ultimo_aniversario)
    if cerrado:
        valor_historico = obtener_valor_historico(cedula, "BSP", ultimo_aniversario)
        return valor_historico if valor_historico is not None else 0.0

    resultado = calcular_valor_bsp_en_fecha(cedula, ultimo_aniversario)
    return resultado["valor"] if not resultado["error"] else 0.0


def dias_fiscales_360(fecha_desde, fecha_hasta):
    dia_desde = min(fecha_desde.day, 30)
    dia_hasta = min(fecha_hasta.day, 30)
    dias = (fecha_hasta.year - fecha_desde.year) * 360 + (fecha_hasta.month - fecha_desde.month) * 30 + (dia_hasta - dia_desde) + 1
    return max(0, min(360, dias))


def calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    if fecha_inicio_periodo.month != 7:
        return {"aplica": False, "valor": 0.0}

    conexion = conectar()
    empleado = pd.read_sql_query("SELECT fecha_ingreso, asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if empleado.empty or not empleado.iloc[0]["fecha_ingreso"]:
        return {"aplica": False, "valor": 0.0}

    fecha_ingreso = pd.to_datetime(empleado.iloc[0]["fecha_ingreso"]).date()
    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    anio_actual = fecha_inicio_periodo.year
    inicio_causacion = date(anio_actual - 1, 7, 1)
    fin_causacion = date(anio_actual, 6, 30)

    if fecha_ingreso > fin_causacion:
        return {"aplica": False, "valor": 0.0}

    inicio_real = max(inicio_causacion, fecha_ingreso)
    dias_causados = dias_fiscales_360(inicio_real, fin_causacion)

    if dias_causados <= 0:
        return {"aplica": False, "valor": 0.0}

    conexion = conectar()
    novedad_pts = pd.read_sql_query("""
        SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, str(fin_causacion), str(fin_causacion)))
    conexion.close()
    valor_pts = 0.0
    if not novedad_pts.empty:
        porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
        valor_pts = salario * porcentaje_pts / 100

    doceava_bsp = redondear(obtener_ultima_bsp_pagada(cedula, fin_causacion) / 12)

    conexion = conectar()
    concepto_ps = pd.read_sql_query("SELECT divisor_base, dias_base FROM conceptos_nomina WHERE codigo='PS'", conexion)
    conexion.close()
    divisor_ps = float(concepto_ps.iloc[0]["divisor_base"]) if not concepto_ps.empty and concepto_ps.iloc[0]["divisor_base"] else 2
    dias_base_ps = float(concepto_ps.iloc[0]["dias_base"]) if not concepto_ps.empty and concepto_ps.iloc[0]["dias_base"] else 360

    base = (salario + valor_pts + doceava_bsp) / divisor_ps
    valor = redondear(base / dias_base_ps * dias_causados)
    return {"aplica": True, "inicio_causacion": inicio_real, "fin_causacion": fin_causacion,
        "dias_causados": dias_causados, "doceava_bsp": redondear(doceava_bsp), "valor": valor,
    }

def calcular_valor_ps_en_fecha(cedula, anio_pago):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT fecha_ingreso, asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()
    if empleado.empty or not empleado.iloc[0]["fecha_ingreso"]:
        return 0.0
    fecha_ingreso = pd.to_datetime(empleado.iloc[0]["fecha_ingreso"]).date()
    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    inicio_causacion = date(anio_pago - 1, 7, 1)
    fin_causacion = date(anio_pago, 6, 30)
    if fecha_ingreso > fin_causacion:
        return 0.0
    inicio_real = max(inicio_causacion, fecha_ingreso)
    dias_causados = dias_fiscales_360(inicio_real, fin_causacion)
    if dias_causados <= 0:
        return 0.0

    conexion = conectar()
    novedad_pts = pd.read_sql_query("""
        SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, str(fin_causacion), str(fin_causacion)))
    conexion.close()
    valor_pts = 0.0
    if not novedad_pts.empty:
        porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
        valor_pts = salario * porcentaje_pts / 100

    doceava_bsp = obtener_ultima_bsp_pagada(cedula, fin_causacion) / 12
    base = (salario + valor_pts + doceava_bsp) / 2
    return redondear(base / 360 * dias_causados)


def obtener_ultima_ps_pagada(cedula, fecha_limite):
    anio_referencia = fecha_limite.year if (fecha_limite.month, fecha_limite.day) >= (7, 1) else fecha_limite.year - 1
    for anio_test in range(anio_referencia, anio_referencia - 5, -1):
        valor = calcular_valor_ps_en_fecha(cedula, anio_test)
        if valor > 0:
            return valor
    return 0.0


def calcular_prima_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    mes_siguiente = (fecha_fin_periodo.replace(day=1) + pd.Timedelta(days=32)).replace(day=1)

    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
    """, conexion, params=(cedula,))
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if vacacion_df.empty or empleado.empty:
        return {"aplica": False, "valor": 0.0}

    fechas_encontradas = []
    for _, v in vacacion_df.iterrows():
        try:
            f_ini_vac = pd.to_datetime(v["fecha_inicial"]).date()
        except Exception:
            continue
        if f_ini_vac.year == mes_siguiente.year and f_ini_vac.month == mes_siguiente.month:
            fechas_encontradas.append(f_ini_vac)

    if not fechas_encontradas:
        return {"aplica": False, "valor": 0.0}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    conexion = conectar()
    concepto_pv = pd.read_sql_query("SELECT divisor_base, dias_base, dias_fijos FROM conceptos_nomina WHERE codigo='PV'", conexion)
    conexion.close()
    divisor_pv = float(concepto_pv.iloc[0]["divisor_base"]) if not concepto_pv.empty and concepto_pv.iloc[0]["divisor_base"] else 1
    dias_base_pv = float(concepto_pv.iloc[0]["dias_base"]) if not concepto_pv.empty and concepto_pv.iloc[0]["dias_base"] else 30
    dias_fijos_pv = float(concepto_pv.iloc[0]["dias_fijos"]) if not concepto_pv.empty and concepto_pv.iloc[0]["dias_fijos"] else 15

    valor_total = 0
    for fecha_vacacion_encontrada in fechas_encontradas:
        conexion = conectar()
        novedad_pts = pd.read_sql_query("""
            SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
            AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
            ORDER BY fecha_inicial DESC LIMIT 1
        """, conexion, params=(cedula, str(fecha_vacacion_encontrada), str(fecha_vacacion_encontrada)))
        conexion.close()
        valor_pts = 0.0
        if not novedad_pts.empty:
            porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
            valor_pts = salario * porcentaje_pts / 100

        doceava_bsp = redondear(obtener_ultima_bsp_pagada(cedula, fecha_vacacion_encontrada) / 12)
        doceava_ps = redondear(obtener_ultima_ps_pagada(cedula, fecha_vacacion_encontrada) / 12)

        base = (salario + valor_pts + doceava_bsp + doceava_ps) / divisor_pv
        valor_total += redondear(base / dias_base_pv * dias_fijos_pv)

    return {
        "aplica": True, "fecha_vacacion": fechas_encontradas[0],
        "cantidad_vacaciones": len(fechas_encontradas), "valor": valor_total,
    }

def calcular_sueldo_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    mes_siguiente = (fecha_fin_periodo.replace(day=1) + pd.Timedelta(days=32)).replace(day=1)

    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial, fecha_final FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
    """, conexion, params=(cedula,))
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if vacacion_df.empty or empleado.empty:
        return {"aplica": False, "valor": 0.0}

    coincidencias = []
    for _, v in vacacion_df.iterrows():
        try:
            f_ini_vac = pd.to_datetime(v["fecha_inicial"]).date()
        except Exception:
            continue
        if f_ini_vac.year == mes_siguiente.year and f_ini_vac.month == mes_siguiente.month:
            try:
                f_fin_vac = pd.to_datetime(v["fecha_final"]).date()
            except Exception:
                f_fin_vac = None
            if f_fin_vac:
                coincidencias.append((f_ini_vac, f_fin_vac))

    if not coincidencias:
        return {"aplica": False, "valor": 0.0}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    conexion = conectar()
    concepto_vac = pd.read_sql_query("SELECT divisor_base, dias_base FROM conceptos_nomina WHERE codigo='VAC'", conexion)
    conexion.close()
    divisor_vac = float(concepto_vac.iloc[0]["divisor_base"]) if not concepto_vac.empty and concepto_vac.iloc[0]["divisor_base"] else 1
    dias_base_vac = float(concepto_vac.iloc[0]["dias_base"]) if not concepto_vac.empty and concepto_vac.iloc[0]["dias_base"] else 30

    valor_total = 0
    dias_calendario_total = 0
    for fecha_vacacion_encontrada, fecha_final_vacacion in coincidencias:
        dias_calendario = (fecha_final_vacacion - fecha_vacacion_encontrada).days + 1
        if dias_calendario <= 0:
            continue
        dias_calendario_total += dias_calendario

        conexion = conectar()
        novedad_pts = pd.read_sql_query("""
            SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
            AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
            ORDER BY fecha_inicial DESC LIMIT 1
        """, conexion, params=(cedula, str(fecha_vacacion_encontrada), str(fecha_vacacion_encontrada)))
        conexion.close()
        valor_pts = 0.0
        if not novedad_pts.empty:
            porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
            valor_pts = salario * porcentaje_pts / 100

        doceava_bsp = redondear(obtener_ultima_bsp_pagada(cedula, fecha_vacacion_encontrada) / 12)
        doceava_ps = redondear(obtener_ultima_ps_pagada(cedula, fecha_vacacion_encontrada) / 12)

        base = (salario + valor_pts + doceava_bsp + doceava_ps) / divisor_vac
        valor_total += redondear(base / dias_base_vac * dias_calendario)

    if dias_calendario_total <= 0:
        return {"aplica": False, "valor": 0.0}

    return {
        "aplica": True, "fecha_vacacion": coincidencias[0][0], "dias_calendario": dias_calendario_total,
        "cantidad_vacaciones": len(coincidencias), "valor": valor_total,
    }

def calcular_bonificacion_recreacion(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    mes_siguiente = (fecha_fin_periodo.replace(day=1) + pd.Timedelta(days=32)).replace(day=1)

    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
    """, conexion, params=(cedula,))
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    concepto_br = pd.read_sql_query("SELECT divisor_base, dias_base, dias_fijos FROM conceptos_nomina WHERE codigo='BR'", conexion)
    conexion.close()

    if vacacion_df.empty or empleado.empty:
        return {"aplica": False, "valor": 0.0}

    fechas_encontradas = []
    for _, v in vacacion_df.iterrows():
        try:
            f_ini_vac = pd.to_datetime(v["fecha_inicial"]).date()
        except Exception:
            continue
        if f_ini_vac.year == mes_siguiente.year and f_ini_vac.month == mes_siguiente.month:
            fechas_encontradas.append(f_ini_vac)

    if not fechas_encontradas:
        return {"aplica": False, "valor": 0.0}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)
    divisor_br = float(concepto_br.iloc[0]["divisor_base"]) if not concepto_br.empty and concepto_br.iloc[0]["divisor_base"] else 1
    dias_base_br = float(concepto_br.iloc[0]["dias_base"]) if not concepto_br.empty and concepto_br.iloc[0]["dias_base"] else 30
    dias_fijos_br = float(concepto_br.iloc[0]["dias_fijos"]) if not concepto_br.empty and concepto_br.iloc[0]["dias_fijos"] else 3

    base = salario / divisor_br
    valor_unitario = redondear(base / dias_base_br * dias_fijos_br)
    valor_total = valor_unitario * len(fechas_encontradas)

    return {"aplica": True, "fecha_vacacion": fechas_encontradas[0], "cantidad_vacaciones": len(fechas_encontradas), "valor": valor_total}

def obtener_dias_vacaciones_por_mes_futuro(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    mes_siguiente = (fecha_fin_periodo.replace(day=1) + pd.Timedelta(days=32)).replace(day=1)

    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial, fecha_final FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
    """, conexion, params=(cedula,))
    conexion.close()

    if vacacion_df.empty:
        return {}

    dias_por_mes = {}
    for _, v in vacacion_df.iterrows():
        try:
            f_ini_vac = pd.to_datetime(v["fecha_inicial"]).date()
            f_fin_vac = pd.to_datetime(v["fecha_final"]).date()
        except Exception:
            continue
        if not (f_ini_vac.year == mes_siguiente.year and f_ini_vac.month == mes_siguiente.month):
            continue

        fecha_actual = f_ini_vac
        while fecha_actual <= f_fin_vac:
            clave = (fecha_actual.year, fecha_actual.month)
            dias_por_mes[clave] = dias_por_mes.get(clave, 0) + 1
            fecha_actual += pd.Timedelta(days=1)

    return dias_por_mes

def calcular_anticipo_seguridad_social_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    dias_por_mes = obtener_dias_vacaciones_por_mes_futuro(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if not dias_por_mes:
        return {"aplica": False, "lineas": []}

    ibc_actual, error = calcular_ibc_periodo(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud")
    if error:
        return {"aplica": True, "error": error, "lineas": []}

    conexion = conectar()
    concepto_salud_emp = pd.read_sql_query("SELECT porcentaje FROM conceptos_nomina WHERE codigo='SALUD_EMP'", conexion)
    concepto_pension_emp = pd.read_sql_query("SELECT porcentaje FROM conceptos_nomina WHERE codigo='PENSION_EMP'", conexion)
    smmlv_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    tramos_df = pd.read_sql_query(
        "SELECT * FROM parametros_fsp WHERE vigencia_anio=? ORDER BY tope_desde_smmlv", conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()

    if concepto_salud_emp.empty or concepto_pension_emp.empty:
        return {"aplica": True, "error": "Faltan los conceptos SALUD_EMP o PENSION_EMP.", "lineas": []}
    if smmlv_df.empty:
        return {"aplica": True, "error": f"Falta registrar el SMMLV del año {fecha_inicio_periodo.year}.", "lineas": []}

    porcentaje_salud_emp = float(concepto_salud_emp.iloc[0]["porcentaje"] or 4.0)
    porcentaje_pension_emp = float(concepto_pension_emp.iloc[0]["porcentaje"] or 4.0)
    smmlv = float(smmlv_df.iloc[0]["valor"])

    lineas = []
    for indice, (clave, dias) in enumerate(sorted(dias_por_mes.items()), start=1):
        anio, mes = clave
        anio_mes = f"{anio}-{mes:02d}"

        valor_prorrateado = redondear(ibc_actual / 30 * dias)
        ve_salud = redondear(valor_prorrateado * porcentaje_salud_emp / 100)
        ve_pension = redondear(valor_prorrateado * porcentaje_pension_emp / 100)

        ve_fsp = 0
        if not tramos_df.empty and smmlv > 0:
            ibc_en_smmlv = valor_prorrateado / smmlv
            if ibc_en_smmlv >= 4:
                tramo_aplicable = None
                for _, t in tramos_df.iterrows():
                    desde = float(t["tope_desde_smmlv"])
                    hasta = t["tope_hasta_smmlv"]
                    if hasta is None or pd.isna(hasta):
                        if ibc_en_smmlv >= desde:
                            tramo_aplicable = t
                    else:
                        if desde <= ibc_en_smmlv < float(hasta):
                            tramo_aplicable = t
                            break
                if tramo_aplicable is not None:
                    porcentaje_solidaridad = float(tramo_aplicable["porcentaje_solidaridad"])
                    porcentaje_subsistencia = float(tramo_aplicable["porcentaje_subsistencia"])
                    valor_solidaridad = redondear_arriba_centena(valor_prorrateado * porcentaje_solidaridad / 100)
                    valor_subsistencia = redondear_arriba_centena(valor_prorrateado * porcentaje_subsistencia / 100)
                    ve_fsp = valor_solidaridad + valor_subsistencia

        lineas.append({
            "indice": indice, "anio_mes": anio_mes, "dias": dias,
            "ibc_prorrateado": valor_prorrateado,
            "salud": ve_salud, "pension": ve_pension, "fsp": ve_fsp,
        })

    return {"aplica": True, "error": None, "ibc_base": ibc_actual, "lineas": lineas}

def calcular_anticipo_deducciones_periodicas_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    mes_siguiente = (fecha_fin_periodo.replace(day=1) + pd.Timedelta(days=32)).replace(day=1)

    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial, fecha_final FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
    """, conexion, params=(cedula,))
    conexion.close()

    if vacacion_df.empty:
        return {"aplica": False, "lineas": []}

    rangos_por_mes = {}
    for _, v in vacacion_df.iterrows():
        try:
            f_ini_vac = pd.to_datetime(v["fecha_inicial"]).date()
            f_fin_vac = pd.to_datetime(v["fecha_final"]).date()
        except Exception:
            continue
        if not (f_ini_vac.year == mes_siguiente.year and f_ini_vac.month == mes_siguiente.month):
            continue

        fecha_actual = f_ini_vac
        while fecha_actual <= f_fin_vac:
            clave = (fecha_actual.year, fecha_actual.month)
            if clave not in rangos_por_mes:
                rangos_por_mes[clave] = {"inicio": fecha_actual, "fin": fecha_actual}
            else:
                rangos_por_mes[clave]["fin"] = fecha_actual
            fecha_actual += pd.Timedelta(days=1)

    if not rangos_por_mes:
        return {"aplica": False, "lineas": []}

    lineas = []
    for indice, (clave, rango) in enumerate(sorted(rangos_por_mes.items()), start=1):
        anio, mes = clave
        anio_mes = f"{anio}-{mes:02d}"
        fecha_ini_mes = rango["inicio"]
        fecha_fin_mes = rango["fin"]

        r_lib = calcular_libranzas(cedula, fecha_ini_mes, fecha_fin_mes, excluir_anticipadas=False)
        for nov in r_lib.get("novedades", []):
            lineas.append({"indice": indice, "anio_mes": anio_mes, "concepto": f"LIBRANZA_{nov['codigo_novedad']}", "valor": _redondeo_peso(nov["valor"]), "descripcion": f"Libranza {nov.get('banco') or ''}".strip(), "codigo": nov["codigo_novedad"]})

        r_coop = calcular_cooperativa(cedula, fecha_ini_mes, fecha_fin_mes)
        for nov in r_coop.get("novedades", []):
            lineas.append({"indice": indice, "anio_mes": anio_mes, "concepto": f"COOP_{nov['codigo_novedad']}", "valor": _redondeo_peso(nov["valor"])})

        r_sind = calcular_sindical(cedula, fecha_ini_mes, fecha_fin_mes)
        for nov in r_sind.get("novedades", []):
            lineas.append({"indice": indice, "anio_mes": anio_mes, "concepto": f"SINDICAL_{nov['codigo_novedad']}", "valor": _redondeo_peso(nov["valor"])})

        r_otras = calcular_otras_novedades_periodicas(cedula, fecha_ini_mes, fecha_fin_mes)
        for nov in r_otras.get("novedades", []):
            lineas.append({"indice": indice, "anio_mes": anio_mes, "concepto": f"OTRANOV_{nov['codigo_novedad']}", "valor": _redondeo_peso(nov["valor"])})

        r_rex = calcular_rentas_exentas_descuento(cedula, fecha_ini_mes, fecha_fin_mes)
        for nov in r_rex.get("novedades", []):
            codigo_rex = f"{nov['tipo']}_{nov.get('numero_cuenta') or nov.get('entidad') or ''}"
            lineas.append({"indice": indice, "anio_mes": anio_mes, "concepto": f"RENTAEXENTA_{codigo_rex}", "valor": nov["valor"], "descripcion": f"{nov['tipo']} {nov.get('entidad') or ''}_{nov.get('numero_cuenta') or ''}".replace(" _", "_")})

    return {"aplica": len(lineas) > 0, "lineas": lineas}

def obtener_ultima_pv_pagada(cedula, fecha_limite):
    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
        AND fecha_inicial <= ? ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_limite)))
    conexion.close()

    if vacacion_df.empty:
        return 0.0

    fecha_vac = pd.to_datetime(vacacion_df.iloc[0]["fecha_inicial"]).date()
    salario = obtener_salario_a_fecha(cedula, fecha_vac)
    if salario is None:
        return 0.0

    conexion = conectar()
    novedad_pts = pd.read_sql_query("""
        SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_vac), str(fecha_vac)))
    concepto_pv = pd.read_sql_query("SELECT divisor_base, dias_base, dias_fijos FROM conceptos_nomina WHERE codigo='PV'", conexion)
    conexion.close()

    valor_pts = 0.0
    if not novedad_pts.empty:
        porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
        valor_pts = salario * porcentaje_pts / 100

    doceava_bsp = redondear(obtener_ultima_bsp_pagada(cedula, fecha_vac) / 12)
    doceava_ps = redondear(obtener_ultima_ps_pagada(cedula, fecha_vac) / 12)

    divisor_pv = float(concepto_pv.iloc[0]["divisor_base"]) if not concepto_pv.empty and concepto_pv.iloc[0]["divisor_base"] else 1
    dias_base_pv = float(concepto_pv.iloc[0]["dias_base"]) if not concepto_pv.empty and concepto_pv.iloc[0]["dias_base"] else 30
    dias_fijos_pv = float(concepto_pv.iloc[0]["dias_fijos"]) if not concepto_pv.empty and concepto_pv.iloc[0]["dias_fijos"] else 15

    base = (salario + valor_pts + doceava_bsp + doceava_ps) / divisor_pv
    return redondear(base / dias_base_pv * dias_fijos_pv)

def obtener_salario_a_fecha(cedula, fecha_corte):
    conexion = conectar()
    vinc = pd.read_sql_query("""
        SELECT asignacion_basica FROM vinculaciones WHERE cedula=? AND fecha_posesion <= ?
        AND asignacion_basica IS NOT NULL AND asignacion_basica != 0
        ORDER BY fecha_posesion DESC, id DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_corte)))
    conexion.close()
    if not vinc.empty:
        return float(vinc.iloc[0]["asignacion_basica"] or 0)
    return None

def calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    if fecha_inicio_periodo.month != 12:
        return {"aplica": False, "valor": 0.0}

    conexion = conectar()
    empleado = pd.read_sql_query("SELECT fecha_ingreso, asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if empleado.empty or not empleado.iloc[0]["fecha_ingreso"]:
        return {"aplica": False, "valor": 0.0}

    fecha_ingreso = pd.to_datetime(empleado.iloc[0]["fecha_ingreso"]).date()

    anio_actual = fecha_inicio_periodo.year
    inicio_causacion = date(anio_actual, 1, 1)
    fin_causacion = date(anio_actual, 12, 31)
    fecha_corte_salario = date(anio_actual, 11, 30)

    salario_historico = obtener_salario_a_fecha(cedula, fecha_corte_salario)
    salario = salario_historico if salario_historico is not None else float(empleado.iloc[0]["asignacion_basica"] or 0)

    if fecha_ingreso > fin_causacion:
        return {"aplica": False, "valor": 0.0}

    inicio_real = max(inicio_causacion, fecha_ingreso)
    # Si el servidor se retira en el anio, la prima se causa solo hasta la fecha de retiro
    fin_dias_pn = fin_causacion
    conexion = conectar()
    retiro_pn = pd.read_sql_query(
        "SELECT fecha_posesion FROM vinculaciones WHERE cedula=? AND tipo_movimiento='Retiro' "
        "AND fecha_posesion >= ? AND fecha_posesion <= ? ORDER BY fecha_posesion DESC LIMIT 1",
        conexion, params=(cedula, str(inicio_causacion), str(fin_causacion)))
    conexion.close()
    if not retiro_pn.empty:
        _f_ret = pd.to_datetime(retiro_pn.iloc[0]["fecha_posesion"], errors="coerce")
        if pd.notna(_f_ret):
            fin_dias_pn = min(fin_causacion, _f_ret.date())
    dias_causados = dias_fiscales_360(inicio_real, fin_dias_pn)
    if dias_causados <= 0:
        return {"aplica": False, "valor": 0.0}

    conexion = conectar()
    novedad_pts = pd.read_sql_query("""
        SELECT porcentaje FROM novedades_periodicas WHERE cedula=? AND concepto='Prima Técnica Salarial'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicial DESC LIMIT 1
    """, conexion, params=(cedula, str(fin_causacion), str(fin_causacion)))
    concepto_pn = pd.read_sql_query("SELECT divisor_base, dias_base FROM conceptos_nomina WHERE codigo='PN'", conexion)
    conexion.close()

    valor_pts = 0.0
    if not novedad_pts.empty:
        porcentaje_pts = float(novedad_pts.iloc[0]["porcentaje"] or 0)
        valor_pts = salario * porcentaje_pts / 100

    doceava_bsp = redondear(obtener_ultima_bsp_pagada(cedula, fin_dias_pn) / 12)
    doceava_ps = redondear(obtener_ultima_ps_pagada(cedula, fin_dias_pn) / 12)
    doceava_pv = redondear(obtener_ultima_pv_pagada(cedula, fin_dias_pn) / 12)

    divisor_pn = float(concepto_pn.iloc[0]["divisor_base"]) if not concepto_pn.empty and concepto_pn.iloc[0]["divisor_base"] else 1
    dias_base_pn = float(concepto_pn.iloc[0]["dias_base"]) if not concepto_pn.empty and concepto_pn.iloc[0]["dias_base"] else 360

    base = (salario + valor_pts + doceava_bsp + doceava_ps + doceava_pv) / divisor_pn
    valor = redondear(base / dias_base_pn * dias_causados)

    return {
        "aplica": True, "inicio_causacion": inicio_real, "fin_causacion": fin_dias_pn,
        "dias_causados": dias_causados, "doceava_bsp": doceava_bsp, "doceava_ps": doceava_ps,
        "doceava_pv": doceava_pv, "valor": valor,
    }

def calcular_cesantias(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    concepto_cesan = pd.read_sql_query("SELECT divisor_base FROM conceptos_nomina WHERE codigo='CESAN'", conexion)
    conexion.close()

    if empleado.empty:
        return {"aplica": False, "valor": 0.0}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    dias_trabajados = calcular_dias_trabajados_mes(
        cedula, fecha_inicio_periodo, fecha_fin_periodo,
        tipos_ausencia_excluir=["Licencia No Remunerada"],
        excluir_vacaciones=False
    )
    if dias_trabajados <= 0:
        return {"aplica": False, "valor": 0.0}

    salario_mes = redondear(salario / 30 * dias_trabajados)

    resultado_pts = calcular_prima_tecnica(cedula, salario, "Prima Técnica Salarial", fecha_inicio_periodo, fecha_fin_periodo)
    valor_pts_mes = resultado_pts["valor"] if resultado_pts["tiene_novedad"] else 0.0

    resultado_bsp = calcular_bsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_bsp_mes = resultado_bsp["valor"] if resultado_bsp["aplica"] and not resultado_bsp.get("error") else 0.0

    resultado_ps = calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_ps_mes = resultado_ps["valor"] if resultado_ps["aplica"] else 0.0

    resultado_pv = calcular_prima_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_pv_mes = resultado_pv["valor"] if resultado_pv["aplica"] else 0.0

    resultado_pn = calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_pn_mes = resultado_pn["valor"] if resultado_pn["aplica"] else 0.0

    divisor_cesan = float(concepto_cesan.iloc[0]["divisor_base"]) if not concepto_cesan.empty and concepto_cesan.iloc[0]["divisor_base"] else 12

    base = salario_mes + valor_pts_mes + valor_bsp_mes + valor_ps_mes + valor_pv_mes + valor_pn_mes
    valor = redondear(base / divisor_cesan)

    return {
        "aplica": True, "salario_mes": salario_mes, "valor_pts_mes": valor_pts_mes,
        "valor_bsp_mes": valor_bsp_mes, "valor_ps_mes": valor_ps_mes,
        "valor_pv_mes": valor_pv_mes, "valor_pn_mes": valor_pn_mes, "valor": valor,
    }

def calcular_asignacion_basica(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if empleado.empty:
        return {"aplica": False, "valor": 0.0}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    dias_trabajados = calcular_dias_trabajados_mes(
        cedula, fecha_inicio_periodo, fecha_fin_periodo,
        tipos_ausencia_excluir=["Incapacidad", "Licencia No Remunerada", "Permiso Remunerado", "Licencia de Luto"],
        excluir_vacaciones=True
    )

    if dias_trabajados <= 0:
        return {"aplica": False, "valor": 0.0}

    valor = redondear(salario / 30 * dias_trabajados)
    return {"aplica": True, "dias_trabajados": dias_trabajados, "valor": valor}

def calcular_ibc_periodo(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud"):
    ibc = calcular_ibc_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera=bandera)

    conexion = conectar()
    smmlv_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    tope_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='TOPE_IBC_SS' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()

    if smmlv_df.empty or tope_df.empty:
        return ibc, f"Falta registrar el SMMLV o el TOPE_IBC_SS del año {fecha_inicio_periodo.year}."

    smmlv = float(smmlv_df.iloc[0]["valor"])
    tope_smmlv = float(tope_df.iloc[0]["valor"])
    tope_pesos = smmlv * tope_smmlv

    return min(ibc, tope_pesos), None

def calcular_ibc_lineas(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud"):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conceptos_ibc_df = pd.read_sql_query(f"SELECT codigo FROM conceptos_nomina WHERE {bandera}='Sí'", conexion)
    smmlv_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    tope_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='TOPE_IBC_SS' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()

    ibc_por_linea = {"salario": 0.0, "incapacidad": 0.0, "permiso": 0.0, "luto": 0.0}

    if empleado.empty:
        return ibc_por_linea, None
    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    if smmlv_df.empty or tope_df.empty:
        return ibc_por_linea, f"Falta registrar el SMMLV o el TOPE_IBC_SS del año {fecha_inicio_periodo.year}."

    for codigo in conceptos_ibc_df["codigo"].tolist():
        valor_codigo = calcular_valor_concepto_para_ibc(codigo, cedula, salario, fecha_inicio_periodo, fecha_fin_periodo, bandera=bandera)
        if codigo.startswith("INC.ASUM") or codigo in ("LM", "LP"):
            ibc_por_linea["incapacidad"] += valor_codigo
        elif codigo == "PR":
            ibc_por_linea["permiso"] += valor_codigo
        elif codigo == "LPL":
            ibc_por_linea["luto"] += valor_codigo
        else:
            ibc_por_linea["salario"] += valor_codigo

    ibc_por_linea["salario"] += _IBC_EXTRA.get((str(cedula), bandera), 0.0)

    for clave in ibc_por_linea:
        ibc_por_linea[clave] = redondear(ibc_por_linea[clave])

    ibc_total_raw = sum(ibc_por_linea.values())

    smmlv = float(smmlv_df.iloc[0]["valor"])
    tope_smmlv = float(tope_df.iloc[0]["valor"])
    tope_pesos = smmlv * tope_smmlv

    if bandera not in ("aplica_ccf", "aplica_icbf", "aplica_sena") and ibc_total_raw > tope_pesos and ibc_total_raw > 0:
        factor = tope_pesos / ibc_total_raw
        for clave in ibc_por_linea:
            ibc_por_linea[clave] = redondear(ibc_por_linea[clave] * factor)

    return ibc_por_linea, None

def calcular_excedente_ley_1393(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    """Ley 1393: (asignación + prima técnica + Bonificación de Dirección) * 40%.
    Excedente para seguridad social y parafiscales = BD - 40% del total (si es negativo, 0)."""
    r_bd = calcular_bonificacion_direccion(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if not r_bd.get("aplica"):
        return 0.0
    total = r_bd["salario"] + r_bd["pts"] + r_bd["ptn"] + r_bd["valor"]
    no_salarial = r_bd["valor"] + r_bd["ptn"]
    return max(0.0, redondear(no_salarial - total * 0.40))


def calcular_valor_concepto_para_ibc(codigo, cedula, salario, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud"):
    if codigo == "AB":
        r = calcular_asignacion_basica(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo in ("PTS", "PTN"):
        nombre_concepto = "Prima Técnica Salarial" if codigo == "PTS" else "Prima Técnica No Salarial"
        r = calcular_prima_tecnica(cedula, salario, nombre_concepto, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["tiene_novedad"] else 0.0
    if codigo == "RPC":
        r = calcular_prima_tecnica(cedula, salario, "Prima de Coordinación", fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["tiene_novedad"] else 0.0
    if codigo == "BSP":
        r = calcular_bsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] and not r.get("error") else 0.0
    if codigo == "BD":
        if bandera in ("aplica_ccf", "aplica_icbf", "aplica_sena"):
            return 0.0
        return calcular_excedente_ley_1393(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if codigo == "PS":
        r = calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo == "VAC":
        r = calcular_sueldo_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo == "PV":
        r = calcular_prima_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo == "BR":
        r = calcular_bonificacion_recreacion(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo == "PN":
        r = calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo == "PR":
        r = calcular_permiso_remunerado(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        if not r["aplica"]:
            return 0.0
        if bandera in ("aplica_ccf", "aplica_icbf", "aplica_sena"):
            return r["valor_nomina"]
        return r["valor_seg_social"]
    if codigo == "LPL":
        r = calcular_licencia_luto(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return r["valor"] if r["aplica"] else 0.0
    if codigo in ("INC.ASUM.ENT", "INC.ASUM.EPS", "INC.ASUM.ARL", "LM", "LP"):
        r = calcular_incapacidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        return sum(n["valor"] for n in r["novedades"] if n["codigo_concepto"] == codigo)
    return 0.0


def calcular_ibc_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud"):
    conexion = conectar()
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conceptos_ibc_df = pd.read_sql_query(f"SELECT codigo FROM conceptos_nomina WHERE {bandera}='Sí'", conexion)
    conexion.close()

    if empleado.empty:
        return 0.0
    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    total = 0.0
    for codigo in conceptos_ibc_df["codigo"].tolist():
        total += calcular_valor_concepto_para_ibc(codigo, cedula, salario, fecha_inicio_periodo, fecha_fin_periodo, bandera=bandera)
    return redondear(total)

def calcular_licencia_luto(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    # Licencia por luto (LPL): salario / 30 * dias calendario de la licencia (los 5 dias habiles ya convertidos a calendario)
    conexion = conectar()
    luto_df = pd.read_sql_query("""
        SELECT codigo_ausencia, fecha_inicial, dias_calendario FROM ausencias_laborales
        WHERE cedula=? AND ausencia_subtipo='Licencia de Luto'
        AND COALESCE(NULLIF(fecha_liquidacion_inicial, ''), fecha_inicial) >= ?
        AND COALESCE(NULLIF(fecha_liquidacion_inicial, ''), fecha_inicial) <= ?
    """, conexion, params=(cedula, str(fecha_inicio_periodo), str(fecha_fin_periodo)))
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if luto_df.empty or empleado.empty:
        return {"aplica": False, "valor": 0.0, "dias_total": 0, "lineas": []}

    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)
    lineas = []
    total = 0.0
    for _, p in luto_df.iterrows():
        dias = int(p["dias_calendario"] or 0)
        if dias <= 0:
            continue
        valor = redondear(salario / 30 * dias)
        lineas.append({"codigo_ausencia": p["codigo_ausencia"], "dias": dias, "valor": valor})
        total += valor
    return {"aplica": bool(lineas), "valor": total, "dias_total": sum(x["dias"] for x in lineas), "lineas": lineas}


def calcular_permiso_remunerado(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    permisos_df = pd.read_sql_query("""
        SELECT fecha_inicial, fecha_liquidacion_inicial, dias_calendario FROM ausencias_laborales
        WHERE cedula=? AND ausencia_subtipo IN ('Permiso Remunerado', 'Calamidad Doméstica')
        AND fecha_liquidacion_inicial >= ? AND fecha_liquidacion_inicial <= ?
    """, conexion, params=(cedula, str(fecha_inicio_periodo), str(fecha_fin_periodo)))
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()

    if permisos_df.empty or empleado.empty:
        return {"aplica": False, "valor_nomina": 0.0, "valor_seg_social": 0.0}

    salario_actual = float(empleado.iloc[0]["asignacion_basica"] or 0)

    valor_nomina_total = 0
    valor_seg_social_total = 0
    for _, p in permisos_df.iterrows():
        dias_permiso = int(p["dias_calendario"] or 0)
        if dias_permiso <= 0:
            continue

        valor_nomina_total += redondear(salario_actual / 30 * dias_permiso)

        fecha_inicio_real = pd.to_datetime(p["fecha_inicial"]).date()
        primer_dia_mes_anterior = date(fecha_inicio_real.year, fecha_inicio_real.month, 1) - pd.Timedelta(days=1)
        primer_dia_mes_anterior = date(primer_dia_mes_anterior.year, primer_dia_mes_anterior.month, 1)
        if primer_dia_mes_anterior.month == 12:
            ultimo_dia_mes_anterior = date(primer_dia_mes_anterior.year, 12, 31)
        else:
            ultimo_dia_mes_anterior = date(primer_dia_mes_anterior.year, primer_dia_mes_anterior.month + 1, 1) - pd.Timedelta(days=1)

        ibc_mes_anterior = calcular_ibc_total_mes(cedula, primer_dia_mes_anterior, ultimo_dia_mes_anterior)

        valor_seg_social_total += redondear(ibc_mes_anterior / 30 * dias_permiso)

    return {"aplica": True, "dias_total": sum(int(p["dias_calendario"] or 0) for _, p in permisos_df.iterrows()),
            "valor_nomina": valor_nomina_total, "valor_seg_social": valor_seg_social_total}

def calcular_salud(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    concepto_emp = pd.read_sql_query("SELECT porcentaje FROM conceptos_nomina WHERE codigo='SALUD_EMP'", conexion)
    conexion.close()
    if concepto_emp.empty:
        return {"aplica": False, "valor": 0.0}
    porcentaje_empleado = float(concepto_emp.iloc[0]["porcentaje"] or 4.0)
    porcentaje_total = 12.5
    porcentaje_patron_lnr = 8.5

    lineas, error = calcular_ibc_lineas(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud")
    if error:
        return {"aplica": True, "error": error, "valor": 0.0}

    valor_total = 0
    valor_empleado = 0
    valor_patron = 0
    ibc_total = 0
    for ibc_linea in lineas.values():
        if ibc_linea <= 0:
            continue
        ibc_total += ibc_linea
        vt = redondear_arriba_centena(ibc_linea * porcentaje_total / 100)
        ve = redondear(ibc_linea * porcentaje_empleado / 100)
        valor_total += vt
        valor_empleado += ve
        valor_patron += (vt - ve)

    dias_lnr, fecha_inicio_real_lnr = calcular_dias_lnr_periodo(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_patron_lnr = 0
    if dias_lnr > 0:
        ibc_base_lnr = obtener_ibc_base_lnr(cedula, fecha_inicio_real_lnr)
        if ibc_base_lnr > 0:
            valor_patron_lnr = redondear_arriba_centena(ibc_base_lnr * porcentaje_patron_lnr / 100 / 30 * dias_lnr)

    valor_patron_vacaciones = 0
    ve_vacaciones_anticipado = 0
    linea_vac = obtener_linea_vacaciones_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if linea_vac and linea_vac["aplica"] and linea_vac["ibc"] > 0:
        ibc_vacaciones = linea_vac["ibc"]
        vt_vac = redondear_arriba_centena(ibc_vacaciones * porcentaje_total / 100)
        if linea_vac["ya_anticipado"]:
            ve_vac = linea_vac["ve_salud_anticipado"]
            ve_vacaciones_anticipado = ve_vac
        else:
            ve_vac = redondear(ibc_vacaciones * porcentaje_empleado / 100)
            valor_empleado += ve_vac
        valor_patron_vacaciones = vt_vac - ve_vac
        valor_total += vt_vac
        valor_patron += valor_patron_vacaciones
        ibc_total += ibc_vacaciones

    if ibc_total <= 0 and valor_patron_lnr <= 0:
        return {"aplica": False, "valor": 0.0}

    return {
        "aplica": True, "error": None, "ibc": ibc_total, "valor_total": valor_total + valor_patron_lnr,
        "valor_empleado": valor_empleado, "valor_patron": valor_patron + valor_patron_lnr,
        "dias_lnr": dias_lnr, "valor_patron_lnr": valor_patron_lnr,
        "valor_patron_vacaciones": valor_patron_vacaciones, "ve_vacaciones_anticipado": ve_vacaciones_anticipado,
        "valor": valor_empleado,
    }
    
def calcular_pension(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    concepto_emp = pd.read_sql_query("SELECT porcentaje FROM conceptos_nomina WHERE codigo='PENSION_EMP'", conexion)
    conexion.close()
    if concepto_emp.empty:
        return {"aplica": False, "valor": 0.0}
    porcentaje_empleado = float(concepto_emp.iloc[0]["porcentaje"] or 4.0)
    porcentaje_total = 16.0
    porcentaje_patron_lnr = 12.0

    lineas, error = calcular_ibc_lineas(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud")
    if error:
        return {"aplica": True, "error": error, "valor": 0.0}

    valor_total = 0
    valor_empleado = 0
    valor_patron = 0
    ibc_total = 0
    for ibc_linea in lineas.values():
        if ibc_linea <= 0:
            continue
        ibc_total += ibc_linea
        vt = redondear_arriba_centena(ibc_linea * porcentaje_total / 100)
        ve = redondear(ibc_linea * porcentaje_empleado / 100)
        valor_total += vt
        valor_empleado += ve
        valor_patron += (vt - ve)

    dias_lnr, fecha_inicio_real_lnr = calcular_dias_lnr_periodo(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_patron_lnr = 0
    if dias_lnr > 0:
        ibc_base_lnr = obtener_ibc_base_lnr(cedula, fecha_inicio_real_lnr)
        if ibc_base_lnr > 0:
            valor_patron_lnr = redondear_arriba_centena(ibc_base_lnr * porcentaje_patron_lnr / 100 / 30 * dias_lnr)

    valor_patron_vacaciones = 0
    ve_vacaciones_anticipado = 0
    linea_vac = obtener_linea_vacaciones_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if linea_vac and linea_vac["aplica"] and linea_vac["ibc"] > 0:
        ibc_vacaciones = linea_vac["ibc"]
        vt_vac = redondear_arriba_centena(ibc_vacaciones * porcentaje_total / 100)
        if linea_vac["ya_anticipado"]:
            ve_vac = linea_vac["ve_pension_anticipado"]
            ve_vacaciones_anticipado = ve_vac
        else:
            ve_vac = redondear(ibc_vacaciones * porcentaje_empleado / 100)
            valor_empleado += ve_vac
        valor_patron_vacaciones = vt_vac - ve_vac
        valor_total += vt_vac
        valor_patron += valor_patron_vacaciones
        ibc_total += ibc_vacaciones

    if ibc_total <= 0 and valor_patron_lnr <= 0:
        return {"aplica": False, "valor": 0.0}

    return {
        "aplica": True, "error": None, "ibc": ibc_total, "valor_total": valor_total + valor_patron_lnr,
        "valor_empleado": valor_empleado, "valor_patron": valor_patron + valor_patron_lnr,
        "dias_lnr": dias_lnr, "valor_patron_lnr": valor_patron_lnr,
        "valor_patron_vacaciones": valor_patron_vacaciones, "ve_vacaciones_anticipado": ve_vacaciones_anticipado,
        "valor": valor_empleado,
    }

def calcular_fsp(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    lineas, error = calcular_ibc_lineas(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud")
    if error:
        return {"aplica": True, "error": error, "valor": 0.0}
    ibc_total = sum(lineas.values())

    linea_vac = obtener_linea_vacaciones_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    ibc_vacaciones = linea_vac["ibc"] if linea_vac and linea_vac["aplica"] else 0
    ya_anticipado_vac = (linea_vac["ya_anticipado"] and linea_vac.get("ve_fsp_anticipado", 0) > 0) if linea_vac and linea_vac["aplica"] else False

    lineas = dict(lineas)
    if ya_anticipado_vac:
        ibc_para_umbral = ibc_total
    else:
        ibc_para_umbral = ibc_total + ibc_vacaciones
        if ibc_vacaciones > 0:
            lineas["vacaciones"] = ibc_vacaciones

    if ibc_para_umbral <= 0:
        return {"aplica": False, "valor": 0.0}

    conexion = conectar()
    smmlv_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    if smmlv_df.empty:
        conexion.close()
        return {"aplica": True, "error": f"Falta registrar el SMMLV del año {fecha_inicio_periodo.year}.", "valor": 0.0}
    smmlv = float(smmlv_df.iloc[0]["valor"])

    ibc_en_smmlv = ibc_para_umbral / smmlv
    if ibc_en_smmlv < 4:
        conexion.close()
        return {"aplica": False, "valor": 0.0}

    tramos_df = pd.read_sql_query(
        "SELECT * FROM parametros_fsp WHERE vigencia_anio=? ORDER BY tope_desde_smmlv", conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()
    if tramos_df.empty:
        return {"aplica": True, "error": f"Faltan registrar los tramos del Fondo de Solidaridad para el año {fecha_inicio_periodo.year}.", "valor": 0.0}

    tramo_aplicable = None
    for _, t in tramos_df.iterrows():
        desde = float(t["tope_desde_smmlv"])
        hasta = t["tope_hasta_smmlv"]
        if hasta is None or pd.isna(hasta):
            if ibc_en_smmlv >= desde:
                tramo_aplicable = t
        else:
            if desde <= ibc_en_smmlv < float(hasta):
                tramo_aplicable = t
                break

    if tramo_aplicable is None:
        return {"aplica": False, "valor": 0.0}

    porcentaje_solidaridad = float(tramo_aplicable["porcentaje_solidaridad"])
    porcentaje_subsistencia = float(tramo_aplicable["porcentaje_subsistencia"])
    porcentaje_total = porcentaje_solidaridad + porcentaje_subsistencia

    valor_solidaridad = 0
    valor_subsistencia = 0
    for ibc_linea in lineas.values():
        if ibc_linea <= 0:
            continue
        valor_solidaridad += redondear_arriba_centena(ibc_linea * porcentaje_solidaridad / 100)
        valor_subsistencia += redondear_arriba_centena(ibc_linea * porcentaje_subsistencia / 100)

    valor_total = valor_solidaridad + valor_subsistencia

    return {
        "aplica": True, "error": None, "ibc": ibc_para_umbral, "ibc_en_smmlv": round(ibc_en_smmlv, 2),
        "porcentaje_total": porcentaje_total, "valor_solidaridad": valor_solidaridad,
        "valor_subsistencia": valor_subsistencia, "valor": valor_total,
    }

def calcular_aporte_patronal_simple(codigo_concepto, cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_salud"):
    conexion = conectar()
    concepto = pd.read_sql_query("SELECT porcentaje FROM conceptos_nomina WHERE codigo=?", conexion, params=(codigo_concepto,))
    conexion.close()
    if concepto.empty:
        return {"aplica": False, "valor": 0.0}
    porcentaje = float(concepto.iloc[0]["porcentaje"] or 0)

    lineas, error = calcular_ibc_lineas(cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera=bandera)
    if error:
        return {"aplica": True, "error": error, "valor": 0.0}

    ibc_total = sum(lineas.values())
    if ibc_total <= 0:
        return {"aplica": False, "valor": 0.0}

    valor = 0
    for ibc_linea in lineas.values():
        if ibc_linea <= 0:
            continue
        valor += redondear_arriba_centena(ibc_linea * porcentaje / 100)

    return {"aplica": True, "error": None, "ibc": ibc_total, "porcentaje": porcentaje, "valor": valor}

def calcular_arl(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    return calcular_aporte_patronal_simple("ARL", cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_arl")

def calcular_ccf(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    return calcular_aporte_patronal_simple("CCF", cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_ccf")

def calcular_icbf(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    return calcular_aporte_patronal_simple("ICBF", cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_icbf")

def calcular_sena(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    return calcular_aporte_patronal_simple("SENA", cedula, fecha_inicio_periodo, fecha_fin_periodo, bandera="aplica_sena")

def calcular_dias_lnr_periodo(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    ausencias_df = pd.read_sql_query(
        "SELECT * FROM ausencias_laborales WHERE cedula=? AND LOWER(ausencia_tipo)='licencia no remunerada'", conexion, params=(cedula,))
    conexion.close()

    dias_totales = 0
    fecha_inicio_real_primera = None
    for _, aus in ausencias_df.iterrows():
        fi_liq = aus.get("fecha_liquidacion_inicial")
        ff_liq = aus.get("fecha_liquidacion_final")
        if not fi_liq or not ff_liq:
            continue
        try:
            fi = pd.to_datetime(fi_liq).date()
            ff = pd.to_datetime(ff_liq).date()
        except Exception:
            continue
        dias_sup = dias_solapados(fi, ff, fecha_inicio_periodo, fecha_fin_periodo)
        if dias_sup > 0:
            dias_totales += dias_sup
            if fecha_inicio_real_primera is None and aus.get("fecha_inicial"):
                try:
                    fecha_inicio_real_primera = pd.to_datetime(aus["fecha_inicial"]).date()
                except Exception:
                    pass
    return dias_totales, fecha_inicio_real_primera

def obtener_ibc_base_lnr(cedula, fecha_inicio_real_lnr):
    if fecha_inicio_real_lnr is None:
        return 0.0

    primer_dia_mes_anterior = date(fecha_inicio_real_lnr.year, fecha_inicio_real_lnr.month, 1) - pd.Timedelta(days=1)
    primer_dia_mes_anterior = date(primer_dia_mes_anterior.year, primer_dia_mes_anterior.month, 1)
    if primer_dia_mes_anterior.month == 12:
        ultimo_dia_mes_anterior = date(primer_dia_mes_anterior.year, 12, 31)
    else:
        ultimo_dia_mes_anterior = date(primer_dia_mes_anterior.year, primer_dia_mes_anterior.month + 1, 1) - pd.Timedelta(days=1)

    cerrado, _ = esta_periodo_cerrado(primer_dia_mes_anterior)
    if cerrado:
        ibc_historico = obtener_ibc_historico_mes(cedula, primer_dia_mes_anterior)
        if ibc_historico and ibc_historico > 0:
            return ibc_historico
    else:
        ibc = calcular_ibc_mes(cedula, primer_dia_mes_anterior, ultimo_dia_mes_anterior, bandera="aplica_salud")
        if ibc and ibc > 0:
            return ibc

    conexion = conectar()
    empleado = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()
    if empleado.empty:
        return 0.0
    salario = float(empleado.iloc[0]["asignacion_basica"] or 0)

    resultado_pts = calcular_prima_tecnica(cedula, salario, "Prima Técnica Salarial", fecha_inicio_real_lnr, fecha_inicio_real_lnr)
    valor_pts = resultado_pts["valor"] if resultado_pts["tiene_novedad"] else 0.0

    return salario + valor_pts

def obtener_linea_vacaciones_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    anio_mes = f"{fecha_inicio_periodo.year}-{fecha_inicio_periodo.month:02d}"

    conexion = conectar()
    antic_df = pd.read_sql_query("""
        SELECT concepto, dias, ibc_prorrateado, valor FROM anticipos_vacaciones
        WHERE cedula=? AND anio_mes_real=?
    """, conexion, params=(cedula, anio_mes))
    conexion.close()

    fila_salud = antic_df[antic_df["concepto"] == "SALUD"]
    fila_pension = antic_df[antic_df["concepto"] == "PENSION"]
    fila_fsp = antic_df[antic_df["concepto"] == "FSP"]

    if not fila_salud.empty or not fila_pension.empty:
        dias = int((fila_salud.iloc[0]["dias"] if not fila_salud.empty else fila_pension.iloc[0]["dias"]) or 0)
        ibc = float((fila_salud.iloc[0]["ibc_prorrateado"] if not fila_salud.empty else fila_pension.iloc[0]["ibc_prorrateado"]) or 0)
        return {
            "aplica": True, "ya_anticipado": True, "dias": dias, "ibc": ibc,
            "ve_salud_anticipado": float(fila_salud.iloc[0]["valor"]) if not fila_salud.empty else 0.0,
            "ve_pension_anticipado": float(fila_pension.iloc[0]["valor"]) if not fila_pension.empty else 0.0,
            "ve_fsp_anticipado": float(fila_fsp.iloc[0]["valor"]) if not fila_fsp.empty else 0.0,
        }

    conexion = conectar()
    vacacion_df = pd.read_sql_query("""
        SELECT fecha_inicial, fecha_final FROM vacaciones WHERE cedula=? AND subtipo IN ('Disfrutar Vacaciones', 'Reanudar Vacaciones')
    """, conexion, params=(cedula,))
    conexion.close()

    if vacacion_df.empty:
        return None

    for _, v in vacacion_df.iterrows():
        try:
            f_ini_vac = pd.to_datetime(v["fecha_inicial"]).date()
            f_fin_vac = pd.to_datetime(v["fecha_final"]).date()
        except Exception:
            continue
        _fin_mes_vac = (pd.Timestamp(fecha_fin_periodo) + pd.offsets.MonthEnd(0)).date()  # cuenta el dia 31
        dias = dias_solapados(f_ini_vac, f_fin_vac, fecha_inicio_periodo, _fin_mes_vac)
        if dias > 0:
            ibc_base = obtener_ibc_base_lnr(cedula, f_ini_vac)
            ibc_prorrateado = redondear(ibc_base / 30 * dias) if ibc_base > 0 else 0
            return {
                "aplica": True, "ya_anticipado": False, "dias": dias, "ibc": ibc_prorrateado,
                "ve_salud_anticipado": 0.0, "ve_pension_anticipado": 0.0, "ve_fsp_anticipado": 0.0,
            }

    return None

def calcular_licencia_no_remunerada(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    ausencias_df = pd.read_sql_query(
            "SELECT * FROM ausencias_laborales WHERE cedula=? AND LOWER(ausencia_tipo)='licencia no remunerada'", conexion, params=(cedula,))
    conexion.close()

    filas = []
    for _, aus in ausencias_df.iterrows():
        fi_liq = aus.get("fecha_liquidacion_inicial")
        ff_liq = aus.get("fecha_liquidacion_final")
        if not fi_liq or not ff_liq:
            continue
        try:
            fi = pd.to_datetime(fi_liq).date()
            ff = pd.to_datetime(ff_liq).date()
        except Exception:
            continue
        if dias_solapados(fi, ff, fecha_inicio_periodo, fecha_fin_periodo) > 0:
            filas.append({
                "codigo_ausencia": aus.get("codigo_ausencia"),
                "dias_habiles": aus.get("dias_habiles"),
                "dias_calendario": aus.get("dias_calendario"),
                "fecha_liquidacion_inicial": fi, "fecha_liquidacion_final": ff,
            })

    return {"aplica": len(filas) > 0, "novedades": filas, "valor": 0.0}

def calcular_libranzas(cedula, fecha_inicio_periodo, fecha_fin_periodo, excluir_anticipadas=True):
    conexion = conectar()
    libranzas_df = pd.read_sql_query("""
        SELECT * FROM novedades_periodicas WHERE cedula=? AND concepto IN ('Libranza', 'Libranza / Préstamo')
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        AND (aplica_prima_servicios IS NULL OR aplica_prima_servicios != 'Sí')
        AND (aplica_prima_navidad IS NULL OR aplica_prima_navidad != 'Sí')
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    conexion.close()

    if libranzas_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    codigos_anticipados = set()
    if excluir_anticipadas:
        anio_mes_lib = f"{fecha_inicio_periodo.year}-{fecha_inicio_periodo.month:02d}"
        conexion = conectar()
        antic_lib_df = pd.read_sql_query("SELECT concepto FROM anticipos_vacaciones WHERE cedula=? AND anio_mes_real=? AND concepto LIKE 'LIBRANZA_%'", conexion, params=(cedula, anio_mes_lib))
        conexion.close()
        codigos_anticipados = set(str(c)[len("LIBRANZA_"):] for c in antic_lib_df["concepto"])

    novedades = []
    valor_total = 0.0
    for _, lib in libranzas_df.iterrows():
        if str(lib.get("codigo_novedad")) in codigos_anticipados:
            continue
        valor = float(lib["valor"] or 0)
        novedades.append({
            "codigo_novedad": lib.get("codigo_novedad"),
            "linea": lib.get("linea_libranza"),
            "banco": lib.get("banco_libranza"),
            "numero_credito": lib.get("numero_credito"),
            "valor": valor,
        })
        valor_total += valor

    return {"aplica": len(novedades) > 0, "novedades": novedades, "valor_total": valor_total}

def calcular_novedad_periodica_deduccion(cedula, conceptos, fecha_inicio_periodo, fecha_fin_periodo):
    if isinstance(conceptos, str):
        conceptos = [conceptos]
    conexion = conectar()
    placeholders = ",".join("?" for _ in conceptos)
    novedades_df = pd.read_sql_query(f"""
        SELECT * FROM novedades_periodicas WHERE cedula=? AND concepto IN ({placeholders})
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
    """, conexion, params=(cedula, *conceptos, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    conexion.close()

    if novedades_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    novedades = []
    valor_total = 0.0
    for _, nov in novedades_df.iterrows():
        valor = float(nov["valor"] or 0)
        novedades.append({
            "codigo_novedad": nov.get("codigo_novedad"),
            "entidad": nov.get("entidad"),
            "concepto": nov.get("concepto"),
            "novedad_calculada": nov.get("novedad_calculada"),
            "valor": valor,
        })
        valor_total += valor

    return {"aplica": True, "novedades": novedades, "valor_total": valor_total}
def calcular_cooperativa(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    _nombres = ["Aporte Adicional", "Aporte Estatutario", "Aporte"]
    for _n in _nombres_por_grupo_db(("Aporte a cooperativa",)):
        if _n not in _nombres:
            _nombres.append(_n)
    return calcular_novedad_periodica_deduccion(cedula, _nombres, fecha_inicio_periodo, fecha_fin_periodo)

def calcular_sindical(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    _nombres = ["Cuota Sindical"]
    for _n in _nombres_por_grupo_db(("Cuota sindical",)):
        if _n not in _nombres:
            _nombres.append(_n)
    return calcular_novedad_periodica_deduccion(cedula, _nombres, fecha_inicio_periodo, fecha_fin_periodo)

def calcular_rentas_exentas_descuento(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    rex_df = pd.read_sql_query("""
        SELECT * FROM tributaria_rentas_exentas WHERE cedula=? AND fecha_inicio <= ?
        AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    conexion.close()

    if rex_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    novedades = []
    valor_total = 0.0
    for _, r in rex_df.iterrows():
        valor = float(r["valor_mensual"] or 0)
        if valor <= 0:
            continue
        novedades.append({
            "tipo": r["tipo_renta_exenta"], "entidad": r.get("entidad"),
            "numero_cuenta": r.get("numero_cuenta"), "valor": valor,
        })
        valor_total += valor

    return {"aplica": len(novedades) > 0, "novedades": novedades, "valor_total": valor_total}

def calcular_libranza_ps(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    libranzas_df = pd.read_sql_query("""
        SELECT * FROM novedades_periodicas WHERE cedula=? AND concepto IN ('Libranza', 'Libranza / Préstamo')
        AND aplica_prima_servicios='Sí'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    conexion.close()

    if libranzas_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    novedades = []
    valor_total = 0.0
    for _, lib in libranzas_df.iterrows():
        valor = float(lib["valor"] or 0)
        novedades.append({
            "codigo_novedad": lib.get("codigo_novedad"), "linea": lib.get("linea_libranza"),
            "banco": lib.get("banco_libranza"), "numero_credito": lib.get("numero_credito"), "valor": valor,
        })
        valor_total += valor

    return {"aplica": True, "novedades": novedades, "valor_total": valor_total}


def calcular_libranza_pn(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    libranzas_df = pd.read_sql_query("""
        SELECT * FROM novedades_periodicas WHERE cedula=? AND concepto IN ('Libranza', 'Libranza / Préstamo')
        AND aplica_prima_navidad='Sí'
        AND fecha_inicial <= ? AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    conexion.close()

    if libranzas_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    novedades = []
    valor_total = 0.0
    for _, lib in libranzas_df.iterrows():
        valor = float(lib["valor"] or 0)
        novedades.append({
            "codigo_novedad": lib.get("codigo_novedad"), "linea": lib.get("linea_libranza"),
            "banco": lib.get("banco_libranza"), "numero_credito": lib.get("numero_credito"), "valor": valor,
        })
        valor_total += valor

    return {"aplica": True, "novedades": novedades, "valor_total": valor_total}


def calcular_embargos(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    embargos_df = pd.read_sql_query("""
        SELECT * FROM novedades_periodicas WHERE cedula=? AND concepto='Embargo'
        AND fecha_inicial <= ?
    """, conexion, params=(cedula, str(fecha_fin_periodo)))
    smmlv_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='SMMLV' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()

    if embargos_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    if smmlv_df.empty:
        return {"aplica": True, "error": f"Falta registrar el SMMLV del año {fecha_inicio_periodo.year}.", "novedades": [], "valor_total": 0.0}
    smmlv = float(smmlv_df.iloc[0]["valor"])

    r_ab = calcular_asignacion_basica(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_ab = r_ab["valor"] if r_ab["aplica"] else 0.0

    r_pr = calcular_permiso_remunerado(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_pr = r_pr["valor_nomina"] if r_pr["aplica"] else 0.0

    r_bsp = calcular_bsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_bsp = r_bsp["valor"] if r_bsp["aplica"] and not r_bsp.get("error") else 0.0

    r_ps = calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_ps = r_ps["valor"] if r_ps["aplica"] else 0.0

    r_pn = calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_pn = r_pn["valor"] if r_pn["aplica"] else 0.0

    r_vac = calcular_sueldo_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_vac = r_vac["valor"] if r_vac["aplica"] else 0.0

    r_pv = calcular_prima_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_pv = r_pv["valor"] if r_pv["aplica"] else 0.0

    r_lpl_emb = calcular_licencia_luto(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_lpl = r_lpl_emb["valor"] if r_lpl_emb["aplica"] else 0.0
    base_bruta_completa = valor_ab + valor_pr + valor_lpl + valor_bsp + valor_ps + valor_pn + valor_vac + valor_pv
    base_bruta_solo_salario = valor_ab + valor_pr + valor_lpl

    r_salud = calcular_salud(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_salud = r_salud["valor_empleado"] if r_salud["aplica"] and not r_salud.get("error") else 0.0

    r_pension = calcular_pension(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_pension = r_pension["valor_empleado"] if r_pension["aplica"] and not r_pension.get("error") else 0.0

    r_fsp = calcular_fsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_fsp = r_fsp["valor"] if r_fsp["aplica"] and not r_fsp.get("error") else 0.0

    r_retencion = calcular_retencion_fuente(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    valor_retencion = r_retencion["valor"] if r_retencion["aplica"] and not r_retencion.get("error") else 0.0

    deducciones_ley = smmlv + valor_salud + valor_pension + valor_fsp + valor_retencion
    base_neta_completa = max(0.0, base_bruta_completa - deducciones_ley)
    base_neta_solo_salario = max(0.0, base_bruta_solo_salario - deducciones_ley)

    novedades = []
    valor_total = 0.0
    for _, emb in embargos_df.iterrows():
        codigo_novedad = emb.get("codigo_novedad")
        monto_embargar = float(emb["monto_embargar"] or 0)
        porcentaje_emb = float(emb["porcentaje"] or 0)
        if monto_embargar <= 0 or porcentaje_emb <= 0:
            continue

        base_neta = base_neta_solo_salario if emb.get("base_embargo") == "Solo Salario" else base_neta_completa
        if base_neta <= 0:
            continue

        conexion = conectar()
        acumulado_df = pd.read_sql_query("""
            SELECT SUM(nl.valor) as total FROM nomina_liquidada nl
            JOIN mes_liquidar ml ON nl.periodo_id = ml.id
            WHERE nl.cedula=? AND nl.codigo_concepto=? AND ml.fecha_inicial < ?
        """, conexion, params=(cedula, f"EMBARGO_{codigo_novedad}", str(fecha_inicio_periodo)))
        conexion.close()
        acumulado_previo = float(acumulado_df.iloc[0]["total"] or 0)

        saldo_restante = monto_embargar - acumulado_previo
        if saldo_restante <= 0:
            continue

        valor_calculado = redondear(base_neta * porcentaje_emb / 100)
        valor_este_periodo = min(valor_calculado, saldo_restante)

        novedades.append({
            "codigo_novedad": codigo_novedad, "numero_proceso": emb.get("numero_proceso"),
            "demandante": emb.get("demandante"), "porcentaje": porcentaje_emb, "base_neta": base_neta,
            "base_embargo": emb.get("base_embargo") or "Salario y Prestaciones",
            "valor": valor_este_periodo, "monto_embargar": monto_embargar, "acumulado_previo": acumulado_previo,
            "saldo_restante_despues": round(saldo_restante - valor_este_periodo, 2),
        })
        valor_total += valor_este_periodo

    return {"aplica": len(novedades) > 0, "error": None, "novedades": novedades, "valor_total": valor_total}


def ejecutar_liquidacion(periodo_id, fecha_inicio_periodo, fecha_fin_periodo, tipo_proceso, cedulas=None):
    conceptos_permitidos = MAPA_TIPO_PROCESO_CONCEPTOS.get(tipo_proceso, [])

    conexion = conectar()
    servidores_df = pd.read_sql_query(
        "SELECT * FROM servidores WHERE estado='Activo' OR cedula IN "
        "(SELECT cedula FROM vinculaciones WHERE tipo_movimiento='Retiro' AND fecha_posesion >= ?)",
        conexion, params=(str(fecha_inicio_periodo),))
    if tipo_proceso == "Nómina de Prestaciones Sociales":
        servidores_df = pd.read_sql_query(
            "SELECT * FROM servidores WHERE cedula IN (SELECT cedula FROM vinculaciones WHERE tipo_movimiento='Retiro')", conexion)
    if cedulas is not None:
        _set_ced = {str(c) for c in cedulas}
        servidores_df = servidores_df[servidores_df["cedula"].astype(str).isin(_set_ced)]
    conexion.close()

    resultados = []
    errores = []
    anticipos_a_guardar = []
    retenciones_detalle = []
    ibc_detalle = {}
    cesantias_detalle = []

    for _, emp in servidores_df.iterrows():
        cedula = emp["cedula"]
        salario = float(emp["asignacion_basica"] or 0)
        _faltan = []
        for _et, _k in (("banco", "banco"), ("tipo de cuenta", "tipo_cuenta"), ("número de cuenta", "numero_cuenta")):
            _v = emp.get(_k)
            if _v is None or str(_v).strip().lower() in ("", "nan", "none"):
                _faltan.append(_et)
        if _faltan:
            errores.append({"cedula": cedula, "nombre": f"{emp['nombres']} {emp['apellidos']}",
                            "error": "Faltan datos bancarios en Datos Básicos: " + ", ".join(_faltan) + ". No se liquidó a este servidor."})
            continue
        try:
            if tipo_proceso == "Nómina de Prestaciones Sociales":
                import liquidacion_final as _lf
                _rf = _lf.liquidar_servidor(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if _rf.get("error"):
                    errores.append({"cedula": cedula, "nombre": f"{emp['nombres']} {emp['apellidos']}", "error": _rf["error"]})
                    continue
                for _cod, _val in _rf["resultados"]:
                    resultados.append((cedula, _cod, _val))
                if _rf.get("retencion_detalle"):
                    retenciones_detalle.append((cedula, dict(_rf["retencion_detalle"])))
                if _rf.get("ibc"):
                    ibc_detalle[cedula] = dict(_rf["ibc"])
                continue
            if "AB" in conceptos_permitidos:
                r_ab = calcular_asignacion_basica(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_ab["aplica"]:
                    resultados.append((cedula, "AB", r_ab["valor"]))

            if "PTS" in conceptos_permitidos:
                r_pts = calcular_prima_tecnica(cedula, salario, "Prima Técnica Salarial", fecha_inicio_periodo, fecha_fin_periodo)
                if r_pts["tiene_novedad"]:
                    resultados.append((cedula, "PTS", r_pts["valor"]))

            if "PTN" in conceptos_permitidos:
                r_ptn = calcular_prima_tecnica(cedula, salario, "Prima Técnica No Salarial", fecha_inicio_periodo, fecha_fin_periodo)
                if r_ptn["tiene_novedad"]:
                    resultados.append((cedula, "PTN", r_ptn["valor"]))

            if "RPC" in conceptos_permitidos:
                r_rpc = calcular_prima_tecnica(cedula, salario, "Prima de Coordinación", fecha_inicio_periodo, fecha_fin_periodo)
                if r_rpc["tiene_novedad"] and r_rpc["valor"]:
                    resultados.append((cedula, "RPC", r_rpc["valor"]))

            if "BSP" in conceptos_permitidos:
                r_bsp = calcular_bsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_bsp["aplica"] and not r_bsp.get("error"):
                    resultados.append((cedula, "BSP", r_bsp["valor"]))

            if "BD" in conceptos_permitidos:
                r_bd = calcular_bonificacion_direccion(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_bd["aplica"]:
                    resultados.append((cedula, "BD", r_bd["valor"]))

            if "PS" in conceptos_permitidos:
                r_ps = calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_ps["aplica"]:
                    resultados.append((cedula, "PS", r_ps["valor"]))

            if "VAC" in conceptos_permitidos:
                r_vac = calcular_sueldo_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_vac["aplica"]:
                    resultados.append((cedula, "VAC", r_vac["valor"]))

            if "PV" in conceptos_permitidos:
                r_pv = calcular_prima_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_pv["aplica"]:
                    resultados.append((cedula, "PV", r_pv["valor"]))

            if "BR" in conceptos_permitidos:
                r_br = calcular_bonificacion_recreacion(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_br["aplica"]:
                    resultados.append((cedula, "BR", r_br["valor"]))

            if "PN" in conceptos_permitidos:
                r_pn = calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_pn["aplica"]:
                    resultados.append((cedula, "PN", r_pn["valor"]))

            if "CESAN" in conceptos_permitidos:
                r_cesan = calcular_cesantias(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_cesan["aplica"]:
                    resultados.append((cedula, "CESAN", r_cesan["valor"]))
                    cesantias_detalle.append((cedula, r_cesan))

            if "PR_NOMINA" in conceptos_permitidos:
                r_pr = calcular_permiso_remunerado(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_pr["aplica"]:
                    resultados.append((cedula, "PR_NOMINA", r_pr["valor_nomina"]))
                    resultados.append((cedula, "PR_SEGSOCIAL", r_pr["valor_seg_social"]))

            if "LPL" in conceptos_permitidos:
                r_lpl = calcular_licencia_luto(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_lpl["aplica"]:
                    resultados.append((cedula, "LPL", r_lpl["valor"]))

            if "SALUD_EMP" in conceptos_permitidos:
                r_salud = calcular_salud(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_salud["aplica"] and not r_salud.get("error"):
                    resultados.append((cedula, "SALUD_EMP", r_salud["valor_empleado"]))
                    resultados.append((cedula, "SALUD_PAT", r_salud["valor_patron"]))
                    ibc_detalle.setdefault(cedula, {})["salud"] = r_salud.get("ibc", 0)

            if "PENSION_EMP" in conceptos_permitidos:
                r_pension = calcular_pension(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_pension["aplica"] and not r_pension.get("error"):
                    resultados.append((cedula, "PENSION_EMP", r_pension["valor_empleado"]))
                    resultados.append((cedula, "PENSION_PAT", r_pension["valor_patron"]))
                    ibc_detalle.setdefault(cedula, {})["pension"] = r_pension.get("ibc", 0)

            if "FSP" in conceptos_permitidos:
                r_fsp = calcular_fsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_fsp["aplica"] and not r_fsp.get("error"):
                    resultados.append((cedula, "FSP", r_fsp["valor"]))

            if "ARL" in conceptos_permitidos:
                r_arl = calcular_arl(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_arl["aplica"] and not r_arl.get("error"):
                    resultados.append((cedula, "ARL", r_arl["valor"]))
                    ibc_detalle.setdefault(cedula, {})["arl"] = r_arl.get("ibc", 0)

            if "CCF" in conceptos_permitidos:
                r_ccf = calcular_ccf(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_ccf["aplica"] and not r_ccf.get("error"):
                    resultados.append((cedula, "CCF", r_ccf["valor"]))
                    ibc_detalle.setdefault(cedula, {})["ccf"] = r_ccf.get("ibc", 0)

            if "ICBF" in conceptos_permitidos:
                r_icbf = calcular_icbf(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_icbf["aplica"] and not r_icbf.get("error"):
                    resultados.append((cedula, "ICBF", r_icbf["valor"]))
                    ibc_detalle.setdefault(cedula, {})["icbf"] = r_icbf.get("ibc", 0)

            if "SENA" in conceptos_permitidos:
                r_sena = calcular_sena(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_sena["aplica"] and not r_sena.get("error"):
                    resultados.append((cedula, "SENA", r_sena["valor"]))
                    ibc_detalle.setdefault(cedula, {})["sena"] = r_sena.get("ibc", 0)

            if "LIBRANZA" in conceptos_permitidos:
                r_lib = calcular_libranzas(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_lib["aplica"]:
                    for nov in r_lib["novedades"]:
                        resultados.append((cedula, f"LIBRANZA_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))

            if "COOP" in conceptos_permitidos:
                r_coop = calcular_cooperativa(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_coop["aplica"]:
                    for nov in r_coop["novedades"]:
                        resultados.append((cedula, f"COOP_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))

            if "SINDICAL" in conceptos_permitidos:
                r_sindical = calcular_sindical(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_sindical["aplica"]:
                    for nov in r_sindical["novedades"]:
                        resultados.append((cedula, f"SINDICAL_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))

            if "LNR" in conceptos_permitidos:
                r_lnr = calcular_licencia_no_remunerada(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_lnr["aplica"]:
                    for nov in r_lnr["novedades"]:
                        resultados.append((cedula, f"LNR_{nov['codigo_ausencia']}", 0.0))

            if "LIBRANZA_PS" in conceptos_permitidos:
                r_lib_ps = calcular_libranza_ps(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_lib_ps["aplica"]:
                    for nov in r_lib_ps["novedades"]:
                        resultados.append((cedula, f"LIBRANZA_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))

            if "LIBRANZA_PN" in conceptos_permitidos:
                r_lib_pn = calcular_libranza_pn(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_lib_pn["aplica"]:
                    for nov in r_lib_pn["novedades"]:
                        resultados.append((cedula, f"LIBRANZA_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))

            if "EMBARGO" in conceptos_permitidos:
                r_emb = calcular_embargos(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_emb["aplica"]:
                    for nov in r_emb["novedades"]:
                        resultados.append((cedula, f"EMBARGO_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))

            if "RETENCION" in conceptos_permitidos:
                _det_ret = {}
                r_ret = calcular_retencion_fuente(cedula, fecha_inicio_periodo, fecha_fin_periodo, _det_ret)
                if r_ret["aplica"] and not r_ret.get("error") and _det_ret:
                    for _k in ("ingreso_gravado_uvt", "impuesto_uvt", "rango_uvt", "porcentaje_tramo", "tarifa_marginal_uvt"):
                        if r_ret.get(_k) is not None:
                            _det_ret[_k] = r_ret.get(_k)
                    _sin_ben = r_ret.get("valor", 0.0)
                    if float(_det_ret.get("afc") or 0) + float(_det_ret.get("avfp") or 0) > 0:
                        r_sb = calcular_retencion_fuente(cedula, fecha_inicio_periodo, fecha_fin_periodo, None, True)
                        if r_sb.get("aplica") and not r_sb.get("error"):
                            _sin_ben = r_sb.get("valor", 0.0)
                    _det_ret["valor_retencion_sin_beneficio"] = _sin_ben
                    _det_ret["valor_retencion"] = r_ret.get("valor", 0.0)
                    retenciones_detalle.append((cedula, dict(_det_ret)))
                if r_ret["aplica"] and not r_ret.get("error") and r_ret.get("valor", 0) > 0:
                    resultados.append((cedula, "RETENCION", r_ret["valor"]))
            
            if "OTRAS_NOV" in conceptos_permitidos:
                r_otras = calcular_otras_novedades_periodicas(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_otras["aplica"]:
                    for nov in r_otras["novedades"]:
                        resultados.append((cedula, f"OTRANOV_{nov['codigo_novedad']}", _redondeo_peso(nov["valor"])))
            
            if "INCAPACIDAD" in conceptos_permitidos:
                r_inc = calcular_incapacidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_inc["aplica"]:
                    for nov in r_inc["novedades"]:
                        resultados.append((cedula, f"{nov['codigo_concepto']}_{nov['codigo_ausencia']}", nov["valor"]))
                                   
            if "RETENCION_PN" in conceptos_permitidos:
                r_ret_pn = calcular_retencion_pn(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_ret_pn["aplica"] and not r_ret_pn.get("error") and r_ret_pn.get("valor", 0) > 0:
                    resultados.append((cedula, "RETENCION_PN", r_ret_pn["valor"]))
                if r_ret_pn.get("aplica") and not r_ret_pn.get("error"):
                    retenciones_detalle.append((cedula, _detalle_retencion_pn(r_ret_pn)))

            if "RENTA_EXENTA" in conceptos_permitidos:
                r_rex = calcular_rentas_exentas_descuento(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_rex["aplica"]:
                    for nov in r_rex["novedades"]:
                        codigo_rex = f"{nov['tipo']}_{nov.get('numero_cuenta') or nov.get('entidad') or ''}"
                        resultados.append((cedula, f"RENTAEXENTA_{codigo_rex}", nov["valor"]))

            if "ANTICIPO_VAC" in conceptos_permitidos:
                r_antic_ss = calcular_anticipo_seguridad_social_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_antic_ss["aplica"] and not r_antic_ss.get("error"):
                    for linea in r_antic_ss["lineas"]:
                        anio_mes = linea["anio_mes"]
                        indice = linea["indice"]
                        if linea["salud"] > 0:
                            resultados.append((cedula, f"ANTICIPO_SALUD_VAC_{anio_mes}", linea["salud"]))
                            anticipos_a_guardar.append((cedula, anio_mes, indice, "SALUD", linea["dias"], linea["ibc_prorrateado"], linea["salud"]))
                        if linea["pension"] > 0:
                            resultados.append((cedula, f"ANTICIPO_PENSION_VAC_{anio_mes}", linea["pension"]))
                            anticipos_a_guardar.append((cedula, anio_mes, indice, "PENSION", linea["dias"], linea["ibc_prorrateado"], linea["pension"]))
                        if linea["fsp"] > 0:
                            resultados.append((cedula, f"ANTICIPO_FSP_VAC_{anio_mes}", linea["fsp"]))
                            anticipos_a_guardar.append((cedula, anio_mes, indice, "FSP", linea["dias"], linea["ibc_prorrateado"], linea["fsp"]))

                r_antic_ded = calcular_anticipo_deducciones_periodicas_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
                if r_antic_ded["aplica"]:
                    for linea in r_antic_ded["lineas"]:
                        if linea["valor"] > 0:
                            resultados.append((cedula, f"ANTICIPO_{linea['concepto']}_{linea['anio_mes']}", linea["valor"]))
                            anticipos_a_guardar.append((cedula, linea["anio_mes"], linea["indice"], linea["concepto"], None, None, linea["valor"]))
        except Exception as e:
            errores.append({"cedula": cedula, "nombre": f"{emp['nombres']} {emp['apellidos']}", "error": str(e)})

    conexion = conectar()
    cursor = conexion.cursor()
    if cedulas is None:
        cursor.execute("DELETE FROM nomina_liquidada WHERE periodo_id=?", (periodo_id,))
    else:
        for _ced in servidores_df["cedula"]:
            cursor.execute("DELETE FROM nomina_liquidada WHERE periodo_id=? AND cedula=?", (periodo_id, _ced))
    for cedula, codigo_concepto, valor in resultados:
        cursor.execute("""
            INSERT INTO nomina_liquidada (periodo_id, cedula, codigo_concepto, valor, fecha_ejecucion)
            VALUES (?, ?, ?, ?, datetime('now'))
        """, (periodo_id, cedula, codigo_concepto, valor))

    if cedulas is None:
        cursor.execute("DELETE FROM anticipos_vacaciones WHERE periodo_id_anticipo=?", (periodo_id,))
    else:
        for _ced in servidores_df["cedula"]:
            cursor.execute("DELETE FROM anticipos_vacaciones WHERE periodo_id_anticipo=? AND cedula=?", (periodo_id, _ced))
    for cedula, anio_mes, indice, concepto, dias, ibc_prorrateado, valor in anticipos_a_guardar:
        cursor.execute("""
            INSERT INTO anticipos_vacaciones (cedula, periodo_id_anticipo, anio_mes_real, indice, concepto, dias, ibc_prorrateado, valor, fecha_registro)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
        """, (cedula, periodo_id, anio_mes, indice, concepto, dias, ibc_prorrateado, valor))

    import json as _json
    _asegurar_retencion_detalle(cursor)
    if cedulas is None:
        cursor.execute("DELETE FROM retencion_detalle WHERE periodo_id=?", (periodo_id,))
    else:
        for _ced in servidores_df["cedula"]:
            cursor.execute("DELETE FROM retencion_detalle WHERE periodo_id=? AND cedula=?", (periodo_id, _ced))
    for _ced, _det in retenciones_detalle:
        cursor.execute(
            "INSERT INTO retencion_detalle (periodo_id, cedula, procedimiento, valor_retencion, detalle_json, fecha_registro) VALUES (?, ?, ?, ?, ?, datetime('now'))",
            (periodo_id, _ced, str(_det.get("procedimiento") or ""), float(_det.get("valor_retencion") or 0),
             _json.dumps(_det, ensure_ascii=False, default=float)))

    _asegurar_ibc_detalle(cursor)
    if cedulas is None:
        cursor.execute("DELETE FROM ibc_detalle WHERE periodo_id=?", (periodo_id,))
    else:
        for _ced in servidores_df["cedula"]:
            cursor.execute("DELETE FROM ibc_detalle WHERE periodo_id=? AND cedula=?", (periodo_id, _ced))
    for _ced, _d in ibc_detalle.items():
        cursor.execute(
            "INSERT INTO ibc_detalle (periodo_id, cedula, ibc_salud, ibc_pension, ibc_arl, ibc_ccf, ibc_icbf, ibc_sena, fecha_registro) VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))",
            (periodo_id, _ced, float(_d.get("salud") or 0), float(_d.get("pension") or 0), float(_d.get("arl") or 0),
             float(_d.get("ccf") or 0), float(_d.get("icbf") or 0), float(_d.get("sena") or 0)))

    _asegurar_cesantias_detalle(cursor)
    if cedulas is None:
        cursor.execute("DELETE FROM cesantias_detalle WHERE periodo_id=?", (periodo_id,))
    else:
        for _ced in servidores_df["cedula"]:
            cursor.execute("DELETE FROM cesantias_detalle WHERE periodo_id=? AND cedula=?", (periodo_id, _ced))
    for _ced, _r in cesantias_detalle:
        cursor.execute(
            "INSERT INTO cesantias_detalle (periodo_id, cedula, salario_mes, pts, bsp, ps, pv, pn, valor, fecha_registro) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))",
            (periodo_id, _ced, float(_r.get("salario_mes") or 0), float(_r.get("valor_pts_mes") or 0),
             float(_r.get("valor_bsp_mes") or 0), float(_r.get("valor_ps_mes") or 0), float(_r.get("valor_pv_mes") or 0),
             float(_r.get("valor_pn_mes") or 0), float(_r.get("valor") or 0)))

    conexion.commit()
    conexion.close()

    codigos_excluidos_conteo = {"SALUD", "PENSION", "FSP", "ARL", "CCF", "ICBF", "SENA", "CESAN"}

    novedades_contables = set()
    for cedula, codigo_concepto, valor in resultados:
        if codigo_concepto in ("PR_NOMINA", "PR_SEGSOCIAL"):
            codigo_agrupado = "PR"
        elif codigo_concepto in ("SALUD_EMP", "SALUD_PAT"):
            codigo_agrupado = "SALUD"
        elif codigo_concepto in ("PENSION_EMP", "PENSION_PAT"):
            codigo_agrupado = "PENSION"
        elif codigo_concepto.startswith("LIBRANZA_"):
            codigo_agrupado = codigo_concepto
        elif codigo_concepto.startswith("COOP_"):
            codigo_agrupado = codigo_concepto
        elif codigo_concepto.startswith("SINDICAL_"):
            codigo_agrupado = codigo_concepto
        elif codigo_concepto.startswith("LNR_"):
            codigo_agrupado = codigo_concepto
        elif codigo_concepto.startswith("EMBARGO_"):
            codigo_agrupado = codigo_concepto
        else:
            codigo_agrupado = codigo_concepto

        if codigo_agrupado in codigos_excluidos_conteo:
            continue

        novedades_contables.add((cedula, codigo_agrupado))

    return {"total_registros": len(novedades_contables), "empleados_procesados": len(servidores_df), "errores": errores}


def borrar_liquidacion(periodo_id, cedulas=None):
    conexion = conectar()
    cursor = conexion.cursor()
    total = 0
    _asegurar_cesantias_detalle(cursor)
    if cedulas is None:
        cursor.execute("DELETE FROM cesantias_detalle WHERE periodo_id=?", (periodo_id,))
    else:
        for _c3 in cedulas:
            _c3 = _c3.item() if hasattr(_c3, "item") else _c3
            cursor.execute("DELETE FROM cesantias_detalle WHERE periodo_id=? AND cedula=?", (periodo_id, _c3))
    _asegurar_ibc_detalle(cursor)
    if cedulas is None:
        cursor.execute("DELETE FROM ibc_detalle WHERE periodo_id=?", (periodo_id,))
    else:
        for _c2 in cedulas:
            _c2 = _c2.item() if hasattr(_c2, "item") else _c2
            cursor.execute("DELETE FROM ibc_detalle WHERE periodo_id=? AND cedula=?", (periodo_id, _c2))
    _asegurar_retencion_detalle(cursor)
    if cedulas is None:
        cursor.execute("DELETE FROM retencion_detalle WHERE periodo_id=?", (periodo_id,))
    else:
        for _c in cedulas:
            _c = _c.item() if hasattr(_c, "item") else _c
            cursor.execute("DELETE FROM retencion_detalle WHERE periodo_id=? AND cedula=?", (periodo_id, _c))
    if cedulas is None:
        cursor.execute("DELETE FROM nomina_liquidada WHERE periodo_id=?", (periodo_id,))
        total = cursor.rowcount
        cursor.execute("DELETE FROM anticipos_vacaciones WHERE periodo_id_anticipo=?", (periodo_id,))
    else:
        for ced in cedulas:
            ced = ced.item() if hasattr(ced, "item") else ced
            cursor.execute("DELETE FROM nomina_liquidada WHERE periodo_id=? AND cedula=?", (periodo_id, ced))
            total += cursor.rowcount
            cursor.execute("DELETE FROM anticipos_vacaciones WHERE periodo_id_anticipo=? AND cedula=?", (periodo_id, ced))
    conexion.commit()
    conexion.close()
    return total



def contar_registros_liquidacion(periodo_id):
    conexion = conectar()
    n = conexion.execute("SELECT COUNT(*) FROM nomina_liquidada WHERE periodo_id=?", (periodo_id,)).fetchone()[0]
    conexion.close()
    return n


def cerrar_periodo(periodo_id):
    if contar_registros_liquidacion(periodo_id) == 0:
        return False
    conexion = conectar()
    conexion.execute("UPDATE mes_liquidar SET estado='Cerrado' WHERE id=?", (periodo_id,))
    conexion.commit()
    conexion.close()
    try:
        from estado_servidores import sincronizar_estados
        sincronizar_estados()
    except Exception:
        pass
    return True



def es_administrador(token):
    if not token:
        return False
    conexion = conectar()
    fila = conexion.execute("SELECT rol FROM sesiones WHERE token=?", (token,)).fetchone()
    conexion.close()
    return bool(fila) and str(fila[0]).strip().lower() == "administrador"


def reabrir_periodo(periodo_id, token):
    if not es_administrador(token):
        return False
    conexion = conectar()
    conexion.execute("UPDATE mes_liquidar SET estado='Abierto' WHERE id=?", (periodo_id,))
    conexion.commit()
    conexion.close()
    try:
        from estado_servidores import sincronizar_estados
        sincronizar_estados()
    except Exception:
        pass
    return True



def _asegurar_cesantias_detalle(cursor):
    cursor.execute("CREATE TABLE IF NOT EXISTS cesantias_detalle (id INTEGER PRIMARY KEY AUTOINCREMENT, periodo_id INTEGER, cedula TEXT, salario_mes REAL, pts REAL, bsp REAL, ps REAL, pv REAL, pn REAL, valor REAL, fecha_registro TEXT)")


def _asegurar_ibc_detalle(cursor):
    cursor.execute("CREATE TABLE IF NOT EXISTS ibc_detalle (id INTEGER PRIMARY KEY AUTOINCREMENT, periodo_id INTEGER, cedula TEXT, ibc_salud REAL, ibc_pension REAL, ibc_arl REAL, ibc_ccf REAL, ibc_icbf REAL, ibc_sena REAL, fecha_registro TEXT)")


def _asegurar_retencion_detalle(cursor):
    cursor.execute("CREATE TABLE IF NOT EXISTS retencion_detalle (id INTEGER PRIMARY KEY AUTOINCREMENT, periodo_id INTEGER, cedula TEXT, procedimiento TEXT, valor_retencion REAL, detalle_json TEXT, fecha_registro TEXT)")


MAPA_TIPO_PROCESO_CONCEPTOS = {
    "Nómina Global": ["AB", "PTS", "PTN", "RPC", "BSP", "BD", "VAC", "PV", "BR", "CESAN", "PR_NOMINA", "PR_SEGSOCIAL", "LPL",
        "SALUD_EMP", "SALUD_PAT", "PENSION_EMP", "PENSION_PAT", "FSP", "ARL", "CCF", "ICBF", "SENA", "LIBRANZA", "COOP", "SINDICAL", "LNR", "EMBARGO", "RETENCION", "OTRAS_NOV", "INCAPACIDAD", "RENTA_EXENTA", "ANTICIPO_VAC"],
    "Nómina Adicional": ["AB", "PTS", "PTN", "RPC", "BSP", "VAC", "PV", "BR", "CESAN", "PR_NOMINA", "PR_SEGSOCIAL", "LPL",
        "SALUD_EMP", "SALUD_PAT", "PENSION_EMP", "PENSION_PAT", "FSP", "ARL", "CCF", "ICBF", "SENA", "LIBRANZA", "COOP", "SINDICAL", "LNR", "EMBARGO", "RETENCION", "OTRAS_NOV", "INCAPACIDAD", "RENTA_EXENTA", "ANTICIPO_VAC"],
    "Nómina Prima de Servicios": ["PS", "LIBRANZA_PS"],
    "Nómina Prima de Navidad": ["PN", "LIBRANZA_PN", "RETENCION_PN"],
    "Nómina de Prestaciones Sociales": [],
    "Nómina de Retroactivo": [],
}

def calcular_bonificacion_direccion(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    """Bonificación de Dirección (Director General, titular o en encargo por vacancia definitiva).
    Se paga en junio y diciembre: ((asignación + prima técnica) * 4) / 360 * días de meses completos del semestre."""
    import calendar
    from datetime import date, timedelta
    fin_per = pd.to_datetime(fecha_fin_periodo).date()
    if fin_per.month not in (6, 12):
        return {"aplica": False, "valor": 0.0}
    sem_ini = date(fin_per.year, 1 if fin_per.month == 6 else 7, 1)

    conexion = conectar()
    try:
        movs_df = pd.read_sql_query(
            "SELECT id, tipo_movimiento, fecha_posesion, ultimo_dia_laborado, fecha_fin_movimiento, codigo_cargo, grado, tipo_vacancia "
            "FROM vinculaciones WHERE cedula=?", conexion, params=(cedula,))
        aus_df = pd.read_sql_query(
            "SELECT fecha_inicial, fecha_final FROM ausencias_laborales WHERE cedula=? AND ausencia_tipo='Licencia No Remunerada'",
            conexion, params=(cedula,))
        emp_df = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    finally:
        conexion.close()

    if movs_df.empty or emp_df.empty:
        return {"aplica": False, "valor": 0.0}

    def _f(v):
        t = pd.to_datetime(v, errors="coerce")
        return None if pd.isna(t) else t.date()

    tipos_cargo = ("Ingreso", "Reingreso", "Nuevo Nombramiento", "Encargo", "Ascenso", "Traslado", "Reubicación o Traslado")
    eventos = []
    for _, m in movs_df.iterrows():
        ini = _f(m["fecha_posesion"])
        if ini is None:
            continue
        tipo = str(m["tipo_movimiento"] or "").strip()
        if tipo == "Retiro":
            ult = _f(m["ultimo_dia_laborado"]) or ini
            eventos.append({"ini": ult + timedelta(days=1), "fin": None, "ok": False, "orden": int(m["id"])})
        elif tipo in tipos_cargo:
            es_dg = str(m["codigo_cargo"] or "").strip() == "104" and str(m["grado"] or "").strip() == "03"
            if tipo == "Encargo" and str(m["tipo_vacancia"] or "").strip() != "Vacancia Definitiva":
                es_dg = False
            fin_m = _f(m["fecha_fin_movimiento"]) if tipo == "Encargo" else None
            eventos.append({"ini": ini, "fin": fin_m, "ok": es_dg, "orden": int(m["id"])})
    eventos.sort(key=lambda e: (e["ini"], e["orden"]))

    def _ocupa(dia):
        for e in reversed(eventos):
            if e["ini"] > dia:
                continue
            if e["fin"] is not None and e["fin"] < dia:
                continue
            return e["ok"]
        return False

    licencias = []
    for _, a in aus_df.iterrows():
        ai = _f(a["fecha_inicial"])
        af = _f(a["fecha_final"]) or date(2999, 12, 31)
        if ai is not None:
            licencias.append((ai, af))

    meses_completos = 0
    detalle = []
    for k in range(6):
        mes = sem_ini.month + k
        ult = calendar.monthrange(sem_ini.year, mes)[1]
        ini_m = date(sem_ini.year, mes, 1)
        fin_m = date(sem_ini.year, mes, ult)
        requeridos = min(30, ult)
        ok = all(_ocupa(date(sem_ini.year, mes, d)) for d in range(1, requeridos + 1))
        if ok and any(ai <= fin_m and af >= ini_m for ai, af in licencias):
            ok = False
        detalle.append((mes, ok))
        if ok:
            meses_completos += 1

    if meses_completos == 0:
        return {"aplica": False, "valor": 0.0, "detalle": detalle}

    salario = float(emp_df.iloc[0]["asignacion_basica"] or 0)
    r_pts = calcular_prima_tecnica(cedula, salario, "Prima Técnica Salarial", fecha_inicio_periodo, fecha_fin_periodo)
    v_pts = r_pts["valor"] if r_pts["tiene_novedad"] else 0.0
    r_ptn = calcular_prima_tecnica(cedula, salario, "Prima Técnica No Salarial", fecha_inicio_periodo, fecha_fin_periodo)
    v_ptn = r_ptn["valor"] if r_ptn["tiene_novedad"] else 0.0
    dias = meses_completos * 30
    valor = redondear((salario + v_pts + v_ptn) * 4 / 360 * dias)
    return {"aplica": True, "valor": valor, "dias": dias, "meses": meses_completos,
            "salario": salario, "pts": v_pts, "ptn": v_ptn, "detalle": detalle}


def calcular_retencion_fuente(cedula, fecha_inicio_periodo, fecha_fin_periodo, detalle_out=None, sin_beneficio=False):
    conexion = conectar()
    trib_df = pd.read_sql_query("""
        SELECT * FROM tributaria_registros WHERE cedula=? AND fecha_inicio <= ?
        AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicio DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    deps_df = pd.read_sql_query("""
        SELECT td.* FROM tributaria_dependientes td
        JOIN tributaria_registros tr ON td.tributaria_id = tr.id
        WHERE tr.cedula=? AND tr.fecha_inicio <= ? AND (tr.fecha_final='' OR tr.fecha_final IS NULL OR tr.fecha_final >= ?)
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    rex_df = pd.read_sql_query("""
        SELECT * FROM tributaria_rentas_exentas WHERE cedula=? AND fecha_inicio <= ?
        AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    uvt_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='UVT' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    topes_df = pd.read_sql_query(
        "SELECT concepto, tope_uvt_mensual FROM topes_deducciones_retencion WHERE vigencia_anio=?",
        conexion, params=(fecha_inicio_periodo.year,))
    tramos_df = pd.read_sql_query(
        "SELECT * FROM parametros_retencion WHERE vigencia_anio=? ORDER BY tope_desde_uvt",
        conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()

    if uvt_df.empty:
        return {"aplica": True, "error": f"Falta registrar la UVT del año {fecha_inicio_periodo.year}.", "valor": 0.0}
    uvt = float(uvt_df.iloc[0]["valor"])

    if tramos_df.empty:
        return {"aplica": True, "error": f"Faltan los tramos del Art. 383 para el año {fecha_inicio_periodo.year}.", "valor": 0.0}

    topes = {row["concepto"]: float(row["tope_uvt_mensual"]) for _, row in topes_df.iterrows()}
    tope_intereses = topes.get("Intereses de Vivienda", 100)
    tope_dependientes = topes.get("Dependientes", 32)
    tope_medicina = topes.get("Medicina Prepagada", 16)
    tope_25_anual = topes.get("Renta Exenta 25% (tope anual en UVT)", 790)
    tope_40_anual = topes.get("Renta Exenta y Deducciones 40% (tope anual en UVT)", 1340)

    if trib_df.empty:
        procedimiento = "Procedimiento 1"
        porcentaje_proc2 = 0.0
        valor_intereses = 0.0
        valor_medicina = 0.0
        tiene_dependientes = False
    else:
        tr = trib_df.iloc[0]
        procedimiento = tr.get("procedimiento") or "Procedimiento 1"
        porcentaje_proc2 = float(tr.get("porcentaje_retencion") or 0)
        valor_intereses = float(tr.get("valor_intereses_hipotecarios") or 0)
        valor_medicina = float(tr.get("valor_medicina_prepagada") or 0)
        tiene_dependientes = not deps_df.empty
    
    valor_pn_diciembre = 0.0
    retencion_pn_ya_aplicada = 0.0
    if fecha_inicio_periodo.month == 12 and procedimiento == "Procedimiento 2":
        r_pn_dic = calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        if r_pn_dic["aplica"]:
            valor_pn_diciembre = r_pn_dic["valor"]
        r_ret_pn_dic = calcular_retencion_pn(cedula, fecha_inicio_periodo, fecha_fin_periodo)
        if r_ret_pn_dic["aplica"]:
            retencion_pn_ya_aplicada = r_ret_pn_dic["valor"]

    # Paso 1: Total Ingresos Laborales del mes
    salario = 0.0
    conexion = conectar()
    emp_df = pd.read_sql_query("SELECT asignacion_basica FROM servidores WHERE cedula=?", conexion, params=(cedula,))
    conexion.close()
    if not emp_df.empty:
        salario = float(emp_df.iloc[0]["asignacion_basica"] or 0)

    r_ab = calcular_asignacion_basica(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_ab = r_ab["valor"] if r_ab["aplica"] else 0.0
    r_pts = calcular_prima_tecnica(cedula, salario, "Prima Técnica Salarial", fecha_inicio_periodo, fecha_fin_periodo)
    v_pts = r_pts["valor"] if r_pts["tiene_novedad"] else 0.0
    r_ptn = calcular_prima_tecnica(cedula, salario, "Prima Técnica No Salarial", fecha_inicio_periodo, fecha_fin_periodo)
    v_ptn = r_ptn["valor"] if r_ptn["tiene_novedad"] else 0.0
    r_rpc = calcular_prima_tecnica(cedula, salario, "Prima de Coordinación", fecha_inicio_periodo, fecha_fin_periodo)
    v_rpc = r_rpc["valor"] if r_rpc["tiene_novedad"] else 0.0
    r_bsp = calcular_bsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_bsp = r_bsp["valor"] if r_bsp["aplica"] and not r_bsp.get("error") else 0.0
    r_vac = calcular_sueldo_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_vac = r_vac["valor"] if r_vac["aplica"] else 0.0
    r_pv = calcular_prima_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_pv = r_pv["valor"] if r_pv["aplica"] else 0.0
    r_br = calcular_bonificacion_recreacion(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_br = r_br["valor"] if r_br["aplica"] else 0.0
    r_pr = calcular_permiso_remunerado(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_pr = r_pr["valor_nomina"] if r_pr["aplica"] else 0.0
    r_ps = calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    r_ps = calcular_prima_servicios(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_ps = r_ps["valor"] if r_ps["aplica"] else 0.0
    r_inc = calcular_incapacidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_inc = r_inc["valor_total"] if r_inc["aplica"] else 0.0
    r_lpl = calcular_licencia_luto(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_lpl = r_lpl["valor"] if r_lpl["aplica"] else 0.0
    r_bd = calcular_bonificacion_direccion(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_bd = r_bd["valor"] if r_bd["aplica"] else 0.0

    _ctxp = _CTX_PRESTACIONES.get(str(cedula))
    if _ctxp is not None:
        v_ab = v_pts = v_ptn = v_rpc = v_pr = v_inc = v_lpl = v_bd = 0.0
        v_bsp = _ctxp.get("BSP", 0.0)
        v_ps = _ctxp.get("PS", 0.0)
        v_vac = _ctxp.get("VACRET", 0.0)
        v_pv = _ctxp.get("PV", 0.0)
        v_br = _ctxp.get("BR", 0.0)
        valor_pn_diciembre = _ctxp.get("PN", 0.0)
        r_inc = {"aplica": False}

    total_ingresos_laborales = v_ab + v_pts + v_ptn + v_rpc + v_bsp + v_vac + v_pv + v_br + v_pr + v_ps + v_inc + v_lpl + v_bd + valor_pn_diciembre

    if total_ingresos_laborales <= 0:
        return {"aplica": False, "valor": 0.0}

    # Paso 2: Ingresos No Constitutivos de Renta ni Ganancia Ocasional
    r_salud = calcular_salud(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_salud_emp = r_salud["valor_empleado"] if r_salud["aplica"] and not r_salud.get("error") else 0.0
    r_pension = calcular_pension(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_pension_emp = r_pension["valor_empleado"] if r_pension["aplica"] and not r_pension.get("error") else 0.0
    r_fsp = calcular_fsp(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_fsp = r_fsp["valor"] if r_fsp["aplica"] and not r_fsp.get("error") else 0.0

    r_ant_ss = calcular_anticipo_seguridad_social_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    v_anticipos_ss = 0.0
    if r_ant_ss.get("aplica") and not r_ant_ss.get("error"):
        for lin_ant in r_ant_ss["lineas"]:
            v_anticipos_ss += lin_ant["salud"] + lin_ant["pension"] + lin_ant["fsp"]

    if _ctxp is not None:
        v_salud_emp = _ctxp.get("SALUD_EMP", 0.0)
        v_pension_emp = _ctxp.get("PENSION_EMP", 0.0)
        v_fsp = _ctxp.get("FSP", 0.0)
        v_anticipos_ss = 0.0
        r_ant_ss = {"aplica": False, "lineas": []}

    total_no_constitutivos = v_salud_emp + v_pension_emp + v_fsp + v_anticipos_ss

    # Paso 3: Subtotal 1
    subtotal_1 = total_ingresos_laborales - total_no_constitutivos

    # Paso 4: Total Deducciones
    valor_intereses_aplicado = min(valor_intereses, tope_intereses * uvt)
    valor_medicina_aplicado = min(valor_medicina, tope_medicina * uvt)
    valor_dependientes_aplicado = 0.0
    if tiene_dependientes:
        valor_dependientes_aplicado = min(total_ingresos_laborales * 0.10, tope_dependientes * uvt)
    total_deducciones = redondear(valor_intereses_aplicado + valor_dependientes_aplicado + valor_medicina_aplicado)

    # Paso 5: Subtotal 2
    subtotal_2 = subtotal_1 - total_deducciones

    # Paso 6: Total Rentas Exentas (AVFP + AFC)
    detalle_afc = []
    detalle_avfp = []
    if not rex_df.empty:
        for _, r in rex_df.iterrows():
            item = {"entidad": r.get("entidad"), "numero_cuenta": r.get("numero_cuenta"), "valor": float(r.get("valor_mensual") or 0)}
            if r["tipo_renta_exenta"] == "AFC":
                detalle_afc.append(item)
            elif r["tipo_renta_exenta"] == "AVFP":
                detalle_avfp.append(item)
    total_afc = sum(d["valor"] for d in detalle_afc)
    total_avfp = sum(d["valor"] for d in detalle_avfp)
    r_ant_ded_ret = calcular_anticipo_deducciones_periodicas_vacaciones(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if r_ant_ded_ret.get("aplica"):
        for lin_ant in r_ant_ded_ret["lineas"]:
            concepto_ant = str(lin_ant["concepto"])
            if concepto_ant.startswith("RENTAEXENTA_AFC"):
                total_afc += lin_ant["valor"]
            elif concepto_ant.startswith("RENTAEXENTA_AVFP"):
                total_avfp += lin_ant["valor"]
    if sin_beneficio:  # SIN BENEFICIO: calculo interno solo para el reporte de cuentas AFC
        total_afc = 0.0
        total_avfp = 0.0
    total_avfp_afc = total_afc + total_avfp
    tope_30_ingreso = total_ingresos_laborales * 0.30
    total_rentas_exentas = redondear(min(total_avfp_afc, tope_30_ingreso))

    # Paso 7: Subtotal 3
    subtotal_3 = subtotal_2 - total_rentas_exentas

    # Paso 8: Control 25% Renta Exenta
    tope_25_mensual_pesos = (tope_25_anual / 12) * uvt
    valor_25_calculado = subtotal_3 * 0.25
    valor_25_renta_exenta = redondear(min(valor_25_calculado, tope_25_mensual_pesos))

    # Paso 9: Subtotal 4
    subtotal_4 = subtotal_3 - valor_25_renta_exenta

    # Paso 10: Control 40%
    control_40 = redondear(subtotal_1 * 0.40)
    tope_40_mensual_pesos = (tope_40_anual / 12) * uvt
    suma_ded_rentas_25 = total_deducciones + total_rentas_exentas + valor_25_renta_exenta
    total_deducciones_y_rentas = redondear(min(suma_ded_rentas_25, tope_40_mensual_pesos))

    # Paso 11: Ingreso Laboral Mensual Base Retención en la Fuente
    if total_deducciones_y_rentas > control_40:
        base_retencion = subtotal_1 - control_40
    else:
        base_retencion = subtotal_1 - total_deducciones_y_rentas

    if detalle_out is not None:
        try:
            _ant_lin = r_ant_ss.get("lineas", []) if (r_ant_ss.get("aplica") and not r_ant_ss.get("error")) else []
            _inc_split = {}
            if r_inc.get("aplica"):
                for _n in (r_inc.get("novedades") or []):
                    _inc_split[_n["codigo_concepto"]] = _inc_split.get(_n["codigo_concepto"], 0.0) + float(_n["valor"] or 0)
            _ingresos = {"AB": v_ab, "PTS": v_pts, "PTN": v_ptn, "RPC": v_rpc, "BSP": v_bsp, "VAC": v_vac, "PV": v_pv,
                         "BR": v_br, "PR": v_pr, "PS": v_ps, "PN": valor_pn_diciembre}
            _ingresos.update(_inc_split)
            detalle_out.update({
                "procedimiento": procedimiento,
                "ingresos": _ingresos,
                "ingresos_laborales": total_ingresos_laborales,
                "aporte_salud": v_salud_emp + sum(l["salud"] for l in _ant_lin),
                "aporte_pension": v_pension_emp + sum(l["pension"] for l in _ant_lin),
                "aporte_fsp": v_fsp + sum(l["fsp"] for l in _ant_lin),
                "total_no_constitutivos": total_no_constitutivos,
                "subtotal_1": subtotal_1,
                "intereses": valor_intereses_aplicado, "dependientes": valor_dependientes_aplicado,
                "medicina": valor_medicina_aplicado,
                "total_deducciones": total_deducciones, "subtotal_2": subtotal_2,
                "avfp": total_avfp, "afc": total_afc,
                "total_rentas_exentas": total_rentas_exentas, "subtotal_3": subtotal_3,
                "renta_25": valor_25_renta_exenta, "subtotal_4": subtotal_4,
                "control_40": control_40, "total_deducciones_y_rentas": total_deducciones_y_rentas,
                "base_retencion": base_retencion, "uvt": uvt, "porcentaje_proc2": porcentaje_proc2,
            })
        except Exception:
            detalle_out.clear()

    if base_retencion <= 0:
        return {"aplica": True, "error": None, "procedimiento": procedimiento, "base_retencion": 0, "valor": 0.0}

    # Paso 12: Ingreso Laboral Gravado en UVT
    ingreso_gravado_uvt = base_retencion / uvt

    if procedimiento == "Procedimiento 2":
        valor_retencion = math.floor(base_retencion * porcentaje_proc2 / 100 / 1000 + 0.5) * 1000
        valor_retencion = max(0, valor_retencion - retencion_pn_ya_aplicada)
        return {
            "aplica": True, "error": None, "procedimiento": procedimiento,
            "total_ingresos_laborales": total_ingresos_laborales, "total_no_constitutivos": total_no_constitutivos,
            "total_deducciones": total_deducciones, "total_rentas_exentas": total_rentas_exentas,
            "base_retencion": base_retencion,
            "porcentaje_proc2": porcentaje_proc2, "valor": valor_retencion,
            "valor_intereses_aplicado": valor_intereses_aplicado, "valor_medicina_aplicado": valor_medicina_aplicado,
            "valor_dependientes_aplicado": valor_dependientes_aplicado,
            "total_afc": total_afc, "total_avfp": total_avfp,
            "detalle_afc": detalle_afc, "detalle_avfp": detalle_avfp,
        }
    # Procedimiento 1: aplicar tabla del Art. 383
    tramo_aplicable = None
    for _, t in tramos_df.iterrows():
        desde = float(t["tope_desde_uvt"])
        hasta = t["tope_hasta_uvt"]
        if hasta is None or pd.isna(hasta):
            if ingreso_gravado_uvt >= desde:
                tramo_aplicable = t
        else:
            if desde <= ingreso_gravado_uvt < float(hasta):
                tramo_aplicable = t
                break

    if tramo_aplicable is None or float(tramo_aplicable["tarifa_marginal"]) == 0:
        return {
            "aplica": True, "error": None, "procedimiento": procedimiento,
            "total_ingresos_laborales": total_ingresos_laborales, "base_retencion": base_retencion,
            "ingreso_gravado_uvt": round(ingreso_gravado_uvt, 2), "valor": 0.0,
        }

    impuesto_uvt = float(tramo_aplicable["uvt_a_restar"])
    porcentaje_tramo = float(tramo_aplicable["tarifa_marginal"])
    uvt_base_adicional = float(tramo_aplicable["uvt_base_adicional"])

    rango_uvt = ingreso_gravado_uvt - impuesto_uvt
    tarifa_marginal_uvt = rango_uvt * (porcentaje_tramo / 100) + uvt_base_adicional
    valor_retencion = math.floor((tarifa_marginal_uvt * uvt) / 1000 + 0.5) * 1000

    return {
        "aplica": True, "error": None, "procedimiento": procedimiento,
        "total_ingresos_laborales": total_ingresos_laborales, "total_no_constitutivos": total_no_constitutivos,
        "total_deducciones": total_deducciones, "total_rentas_exentas": total_rentas_exentas,
        "base_retencion": base_retencion, "ingreso_gravado_uvt": round(ingreso_gravado_uvt, 2),
        "impuesto_uvt": impuesto_uvt, "rango_uvt": round(rango_uvt, 4),
        "porcentaje_tramo": porcentaje_tramo, "tarifa_marginal_uvt": round(tarifa_marginal_uvt, 4),
        "valor": valor_retencion,
            "valor_intereses_aplicado": valor_intereses_aplicado, "valor_medicina_aplicado": valor_medicina_aplicado,
            "valor_dependientes_aplicado": valor_dependientes_aplicado,
            "total_afc": total_afc, "total_avfp": total_avfp,
            "detalle_afc": detalle_afc, "detalle_avfp": detalle_avfp,
        }

def _detalle_retencion_pn(r):
    v = float(r.get("valor_pn") or 0)
    d = {"procedimiento": r.get("procedimiento") or "Procedimiento 1",
         "ingresos": {"PN": v}, "ingresos_laborales": v, "subtotal_1": v,
         "valor_retencion": float(r.get("valor") or 0)}
    for _k in ("valor_25_renta_exenta", "base_retencion", "ingreso_gravado_uvt", "porcentaje_proc2"):
        if r.get(_k) is not None:
            d[_k] = r.get(_k)
    return d


def calcular_retencion_pn(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    r_pn = calcular_prima_navidad(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    if not r_pn["aplica"]:
        return {"aplica": False, "valor": 0.0}

    valor_pn = r_pn["valor"]

    conexion = conectar()
    trib_df = pd.read_sql_query("""
        SELECT * FROM tributaria_registros WHERE cedula=? AND fecha_inicio <= ?
        AND (fecha_final = '' OR fecha_final IS NULL OR fecha_final >= ?)
        ORDER BY fecha_inicio DESC LIMIT 1
    """, conexion, params=(cedula, str(fecha_fin_periodo), str(fecha_inicio_periodo)))
    uvt_df = pd.read_sql_query(
        "SELECT valor FROM parametros_nomina WHERE clave='UVT' AND vigencia_anio=? ORDER BY id DESC LIMIT 1",
        conexion, params=(fecha_inicio_periodo.year,))
    topes_df = pd.read_sql_query(
        "SELECT concepto, tope_uvt_mensual FROM topes_deducciones_retencion WHERE vigencia_anio=?",
        conexion, params=(fecha_inicio_periodo.year,))
    tramos_df = pd.read_sql_query(
        "SELECT * FROM parametros_retencion WHERE vigencia_anio=? ORDER BY tope_desde_uvt",
        conexion, params=(fecha_inicio_periodo.year,))
    conexion.close()

    if uvt_df.empty:
        return {"aplica": True, "error": f"Falta registrar la UVT del año {fecha_inicio_periodo.year}.", "valor": 0.0}
    uvt = float(uvt_df.iloc[0]["valor"])

    if trib_df.empty:
        procedimiento = "Procedimiento 1"
        porcentaje_proc2 = 0.0
    else:
        tr = trib_df.iloc[0]
        procedimiento = tr.get("procedimiento") or "Procedimiento 1"
        porcentaje_proc2 = float(tr.get("porcentaje_retencion") or 0)

    topes = {row["concepto"]: float(row["tope_uvt_mensual"]) for _, row in topes_df.iterrows()}
    tope_25_anual = topes.get("Renta Exenta 25% (tope anual en UVT)", 790)
    tope_40_anual = topes.get("Renta Exenta y Deducciones 40% (tope anual en UVT)", 1340)

    # Subtotal 1 = solo el valor de PN (sin ingresos no constitutivos ni deducciones)
    subtotal_1 = valor_pn

    # Control 25% de Renta Exenta
    tope_25_mensual_pesos = (tope_25_anual / 12) * uvt
    valor_25_calculado = subtotal_1 * 0.25
    valor_25_renta_exenta = redondear(min(valor_25_calculado, tope_25_mensual_pesos))

    # Control 40%
    control_40 = redondear(subtotal_1 * 0.40)
    tope_40_mensual_pesos = (tope_40_anual / 12) * uvt
    total_deducciones_y_rentas = redondear(min(valor_25_renta_exenta, tope_40_mensual_pesos))

    if total_deducciones_y_rentas > control_40:
        base_retencion = subtotal_1 - control_40
    else:
        base_retencion = subtotal_1 - total_deducciones_y_rentas

    if base_retencion <= 0:
        return {"aplica": True, "error": None, "procedimiento": procedimiento, "valor_pn": valor_pn, "base_retencion": 0, "valor": 0.0}

    ingreso_gravado_uvt = base_retencion / uvt

    if procedimiento == "Procedimiento 2":
        valor_retencion = math.floor(base_retencion * porcentaje_proc2 / 100 / 1000 + 0.5) * 1000
        return {
            "aplica": True, "error": None, "procedimiento": procedimiento,
            "valor_pn": valor_pn, "valor_25_renta_exenta": valor_25_renta_exenta,
            "base_retencion": base_retencion, "porcentaje_proc2": porcentaje_proc2, "valor": valor_retencion,
        }

    if tramos_df.empty:
        return {"aplica": True, "error": f"Faltan los tramos del Art. 383 para el año {fecha_inicio_periodo.year}.", "valor": 0.0}

    tramo_aplicable = None
    for _, t in tramos_df.iterrows():
        desde = float(t["tope_desde_uvt"])
        hasta = t["tope_hasta_uvt"]
        if hasta is None or pd.isna(hasta):
            if ingreso_gravado_uvt >= desde:
                tramo_aplicable = t
        else:
            if desde <= ingreso_gravado_uvt < float(hasta):
                tramo_aplicable = t
                break

    if tramo_aplicable is None or float(tramo_aplicable["tarifa_marginal"]) == 0:
        return {
            "aplica": True, "error": None, "procedimiento": procedimiento,
            "valor_pn": valor_pn, "valor_25_renta_exenta": valor_25_renta_exenta,
            "base_retencion": base_retencion, "ingreso_gravado_uvt": round(ingreso_gravado_uvt, 2), "valor": 0.0,
        }

    impuesto_uvt = float(tramo_aplicable["uvt_a_restar"])
    porcentaje_tramo = float(tramo_aplicable["tarifa_marginal"])
    uvt_base_adicional = float(tramo_aplicable["uvt_base_adicional"])

    rango_uvt = ingreso_gravado_uvt - impuesto_uvt
    tarifa_marginal_uvt = rango_uvt * (porcentaje_tramo / 100) + uvt_base_adicional
    valor_retencion = math.floor((tarifa_marginal_uvt * uvt) / 1000 + 0.5) * 1000

    return {
        "aplica": True, "error": None, "procedimiento": procedimiento,
        "valor_pn": valor_pn, "valor_25_renta_exenta": valor_25_renta_exenta,
        "base_retencion": base_retencion, "ingreso_gravado_uvt": round(ingreso_gravado_uvt, 2),
        "valor": valor_retencion,
    }

CONCEPTOS_OTRAS_NOVEDADES_PERIODICAS = [
    "Plan Funerario Vital Coopminprosoc", "Plan Funerario Prever Coopminprosoc",
    "Plan Funerario EMI Coopminprosoc", "Plan Funerario Recordar Coopminprosoc", "Plan Funerario Olivos Coopminprosoc",
    "Ahorro Programado FAVI", "Aportes FAVI", "Cuota Solidaridad FAVI", "Bingo Solidario FAVI",
    "Aportes Cosalud", "Proexequial Family", "Proexequial Manager",
    "Proexequial Premium + Mascota", "Proexequial VIP",
    "Plan Colectivo Emermedica", "Plan Colectivo Inclusión Emermedica", "Póliza Exequial", "Plan de Salud",
]
def _mapa_grupos_db():
    try:
        _con = conectar()
        _df = pd.read_sql_query("SELECT nombre, grupo FROM conceptos_novedades", _con)
        _con.close()
        return {str(r["nombre"]): str(r["grupo"]) for _, r in _df.iterrows()}
    except Exception:
        return {}


def _nombres_por_grupo_db(grupos):
    return [_n for _n, _g in _mapa_grupos_db().items() if _g in grupos]


def calcular_otras_novedades_periodicas(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    # Entra todo concepto de novedad periódica, salvo los grupos que tienen su propia liquidación
    _excluidos = ("Libranza", "Prima", "Embargo", "Aporte a cooperativa", "Cuota sindical")
    _mapa = _mapa_grupos_db()
    _nombres = [_n for _n in CONCEPTOS_OTRAS_NOVEDADES_PERIODICAS if _mapa.get(_n, "Descuento general") not in _excluidos]
    for _n, _g in _mapa.items():
        if _g not in _excluidos and _n not in _nombres:
            _nombres.append(_n)
    return calcular_novedad_periodica_deduccion(cedula, _nombres, fecha_inicio_periodo, fecha_fin_periodo)

def esta_periodo_cerrado(fecha):
    conexion = conectar()
    periodo_df = pd.read_sql_query("""
        SELECT estado FROM mes_liquidar WHERE tipo_proceso='Nómina Global'
        AND fecha_inicial <= ? AND fecha_final >= ?
    """, conexion, params=(str(fecha), str(fecha)))
    conexion.close()
    if periodo_df.empty:
        return False, None
    estado = periodo_df.iloc[0]["estado"]
    return estado == "Cerrado", estado

def obtener_valor_historico(cedula, codigo_concepto, fecha):
    conexion = conectar()
    periodo_df = pd.read_sql_query("""
        SELECT id FROM mes_liquidar WHERE tipo_proceso='Nómina Global'
        AND fecha_inicial <= ? AND fecha_final >= ? AND estado='Cerrado'
    """, conexion, params=(str(fecha), str(fecha)))
    if periodo_df.empty:
        conexion.close()
        return None
    periodo_id = int(periodo_df.iloc[0]["id"])
    valor_df = pd.read_sql_query("""
        SELECT valor FROM nomina_liquidada WHERE periodo_id=? AND cedula=? AND codigo_concepto=?
    """, conexion, params=(periodo_id, cedula, codigo_concepto))
    conexion.close()
    if valor_df.empty:
        return 0.0
    return float(valor_df.iloc[0]["valor"])

def obtener_ibc_historico_mes(cedula, fecha_dentro_del_mes):
    conexion = conectar()
    periodo_df = pd.read_sql_query("""
        SELECT id FROM mes_liquidar WHERE tipo_proceso='Nómina Global'
        AND fecha_inicial <= ? AND fecha_final >= ? AND estado='Cerrado'
    """, conexion, params=(str(fecha_dentro_del_mes), str(fecha_dentro_del_mes)))
    if periodo_df.empty:
        conexion.close()
        return 0.0
    periodo_id = int(periodo_df.iloc[0]["id"])

    conceptos_ibc_df = pd.read_sql_query("SELECT codigo FROM conceptos_nomina WHERE aplica_salud='Sí'", conexion)
    codigos_ibc = [("PR_SEGSOCIAL" if c == "PR" else c) for c in conceptos_ibc_df["codigo"].tolist()]

    registros_df = pd.read_sql_query("""
        SELECT codigo_concepto, valor FROM nomina_liquidada WHERE periodo_id=? AND cedula=?
    """, conexion, params=(periodo_id, cedula))
    conexion.close()

    if not codigos_ibc or registros_df.empty:
        return 0.0

    total = 0.0
    for _, fila in registros_df.iterrows():
        codigo_guardado = fila["codigo_concepto"]
        codigo_base = codigo_guardado.split("_")[0] if codigo_guardado.startswith(("INC.ASUM", "LM_", "LP_")) else codigo_guardado
        if codigo_base in codigos_ibc:
            total += float(fila["valor"] or 0)

    return total

def calcular_ibc_total_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    cerrado, _ = esta_periodo_cerrado(fecha_inicio_periodo)
    if cerrado:
        ibc_base = obtener_ibc_historico_mes(cedula, fecha_inicio_periodo)
        if ibc_base <= 0:
            ibc_base = calcular_ibc_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    else:
        ibc_base = calcular_ibc_mes(cedula, fecha_inicio_periodo, fecha_fin_periodo)

    dias_lnr, fecha_inicio_real_lnr = calcular_dias_lnr_periodo(cedula, fecha_inicio_periodo, fecha_fin_periodo)
    segunda_linea_lnr = 0.0
    if dias_lnr > 0:
        ibc_base_lnr = obtener_ibc_base_lnr(cedula, fecha_inicio_real_lnr)
        if ibc_base_lnr > 0:
            segunda_linea_lnr = redondear(ibc_base_lnr / 30 * dias_lnr)

    return ibc_base + segunda_linea_lnr

def calcular_incapacidad(cedula, fecha_inicio_periodo, fecha_fin_periodo):
    conexion = conectar()
    incapacidades_df = pd.read_sql_query("""
        SELECT * FROM ausencias_laborales WHERE cedula=? AND ausencia_tipo='Incapacidad'
    """, conexion, params=(cedula,))
    conexion.close()

    if incapacidades_df.empty:
        return {"aplica": False, "novedades": [], "valor_total": 0.0}

    novedades = []
    valor_total = 0.0
    for _, inc in incapacidades_df.iterrows():
        fi_liq = inc.get("fecha_liquidacion_inicial")
        ff_liq = inc.get("fecha_liquidacion_final")
        if not fi_liq or not ff_liq:
            continue
        try:
            fi_liq_d = pd.to_datetime(fi_liq).date()
            ff_liq_d = pd.to_datetime(ff_liq).date()
        except Exception:
            continue

        _sub_lic = inc.get("ausencia_subtipo") or ""
        _fin_p = fecha_fin_periodo
        if _sub_lic in ("Licencia de Maternidad", "Licencia de Paternidad"):
            _fin_p = (pd.Timestamp(fecha_fin_periodo) + pd.offsets.MonthEnd(0)).date()  # cuenta el dia 31
        dias_este_mes = dias_solapados(fi_liq_d, ff_liq_d, fecha_inicio_periodo, _fin_p)
        if dias_este_mes <= 0:
            continue

        inicio_solape = max(fi_liq_d, fecha_inicio_periodo)
        dia_inicio_abs = (inicio_solape - fi_liq_d).days + 1
        dia_fin_abs = dia_inicio_abs + dias_este_mes - 1

        fecha_real_ini = pd.to_datetime(inc["fecha_inicial"]).date() if inc.get("fecha_inicial") else fi_liq_d
        primer_dia_mes_anterior = date(fecha_real_ini.year, fecha_real_ini.month, 1) - pd.Timedelta(days=1)
        primer_dia_mes_anterior = date(primer_dia_mes_anterior.year, primer_dia_mes_anterior.month, 1)
        if primer_dia_mes_anterior.month == 12:
            ultimo_dia_mes_anterior = date(primer_dia_mes_anterior.year, 12, 31)
        else:
            ultimo_dia_mes_anterior = date(primer_dia_mes_anterior.year, primer_dia_mes_anterior.month + 1, 1) - pd.Timedelta(days=1)

        ibc_mes_anterior = calcular_ibc_total_mes(cedula, primer_dia_mes_anterior, ultimo_dia_mes_anterior)

        n_antes = len(novedades)
        es_prorroga = (inc.get("prorroga") == "Sí")
        subtipo = inc.get("ausencia_subtipo") or ""
        es_laboral = subtipo in ("Accidente de Trabajo", "Enfermedad Laboral")

        es_licencia = subtipo in ("Licencia de Maternidad", "Licencia de Paternidad")
        if es_licencia:
            valor_lic = redondear(ibc_mes_anterior / 30 * dias_este_mes * 1.0)
            novedades.append({
                "codigo_ausencia": inc.get("codigo_ausencia"),
                "codigo_concepto": "LM" if subtipo == "Licencia de Maternidad" else "LP",
                "dias": dias_este_mes, "valor": valor_lic,
            })
            valor_total += valor_lic
        elif es_laboral:
            valor_arl = redondear(ibc_mes_anterior / 30 * dias_este_mes * 1.0)
            novedades.append({
                "codigo_ausencia": inc.get("codigo_ausencia"), "codigo_concepto": "INC.ASUM.ARL",
                "dias": dias_este_mes, "valor": valor_arl,
            })
            valor_total += valor_arl
        elif es_prorroga:
            valor_eps = redondear(ibc_mes_anterior / 30 * dias_este_mes * (2/3))
            novedades.append({
                "codigo_ausencia": inc.get("codigo_ausencia"), "codigo_concepto": "INC.ASUM.EPS",
                "dias": dias_este_mes, "valor": valor_eps,
            })
            valor_total += valor_eps
        else:
            dias_entidad_este_mes = max(0, min(2, dia_fin_abs) - dia_inicio_abs + 1)
            dias_entidad_este_mes = min(dias_entidad_este_mes, dias_este_mes)
            dias_eps_este_mes = dias_este_mes - dias_entidad_este_mes

            if dias_entidad_este_mes > 0:
                valor_entidad = redondear(ibc_mes_anterior / 30 * dias_entidad_este_mes * 1.0)
                novedades.append({
                    "codigo_ausencia": inc.get("codigo_ausencia"), "codigo_concepto": "INC.ASUM.ENT",
                    "dias": dias_entidad_este_mes, "valor": valor_entidad,
                })
                valor_total += valor_entidad
            if dias_eps_este_mes > 0:
                valor_eps = redondear(ibc_mes_anterior / 30 * dias_eps_este_mes * (2/3))
                novedades.append({
                    "codigo_ausencia": inc.get("codigo_ausencia"), "codigo_concepto": "INC.ASUM.EPS",
                    "dias": dias_eps_este_mes, "valor": valor_eps,
                })
                valor_total += valor_eps

        for nov_nueva in novedades[n_antes:]:
            nov_nueva["fecha_inicial_real"] = str(fecha_real_ini)
            nov_nueva["fecha_final_real"] = str(inc.get("fecha_final") or "")
            nov_nueva["fecha_liq_inicial"] = str(fi_liq_d)
            nov_nueva["fecha_liq_final"] = str(ff_liq_d)

    return {"aplica": len(novedades) > 0, "novedades": novedades, "valor_total": valor_total}