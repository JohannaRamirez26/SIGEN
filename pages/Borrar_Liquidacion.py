import os
MODO_LIQ = "borrar"
_ruta_liq = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Liquidacion.py")
with open(_ruta_liq, encoding="utf-8") as _f_liq:
    exec(compile(_f_liq.read(), _ruta_liq, "exec"))
