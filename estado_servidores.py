"""Mantiene el estado (Activo / Inactivo) de la tabla Servidores segun sus vinculaciones y la nomina.

Regla: el servidor queda Inactivo cuando su ultimo movimiento es un Retiro y la nomina (mes) donde cae la fecha de
ese retiro ya esta CERRADA. Mientras ese mes siga abierto, el servidor sigue Activo. Si despues del retiro hay un
reingreso (u otro movimiento), el servidor vuelve a quedar Activo. Si se reabre el mes del retiro, vuelve a Activo.
Los servidores que no tienen ningun movimiento registrado no se tocan.
"""
from datetime import date

from core_liquidacion import conectar


def _fecha(x):
    try:
        return date.fromisoformat(str(x or "").strip()[:10])
    except Exception:
        return None


def estado_por_vinculaciones(con):
    cerrados = []
    for fi, ff in con.execute("SELECT fecha_inicial, fecha_final FROM mes_liquidar WHERE estado='Cerrado'"):
        a, b = _fecha(fi), _fecha(ff)
        if a and b:
            cerrados.append((a, b))

    def mes_cerrado(d):
        return any(a <= d <= b for a, b in cerrados)

    movs = {}
    for id_, ced, tipo, fpos in con.execute("SELECT id, cedula, tipo_movimiento, fecha_posesion FROM vinculaciones"):
        f = _fecha(fpos)
        if f is None:
            continue
        movs.setdefault(ced, []).append((f, id_ or 0, str(tipo)))
    resultado = {}
    for ced, lista in movs.items():
        lista.sort()
        f, _, tipo = lista[-1]
        resultado[ced] = "Inactivo" if (tipo == "Retiro" and mes_cerrado(f)) else "Activo"
    return resultado


def sincronizar_estados():
    """Actualiza servidores.estado. Devuelve la lista de cambios [(cedula, nombre, antes, despues)]."""
    con = conectar()
    try:
        esperado = estado_por_vinculaciones(con)
        cambios = []
        for ced, nom, ape, est in con.execute("SELECT cedula, COALESCE(nombres,''), COALESCE(apellidos,''), COALESCE(estado,'') FROM servidores").fetchall():
            nuevo = esperado.get(ced)
            if nuevo and nuevo != est:
                cambios.append((ced, (nom + " " + ape).strip(), est, nuevo))
        for ced, _, _, nuevo in cambios:
            con.execute("UPDATE servidores SET estado=? WHERE cedula=?", (nuevo, ced))
        if cambios:
            con.commit()
        return cambios
    finally:
        con.close()
