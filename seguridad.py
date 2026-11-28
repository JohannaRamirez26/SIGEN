# -*- coding: utf-8 -*-
"""Cifrado de claves (PBKDF2-SHA256 con sal). La clave nunca se guarda en texto."""
import hashlib, hmac, os, base64

_ITER = 200000


def es_hash(v):
    return isinstance(v, str) and v.startswith("pbkdf2$")


def hash_clave(clave):
    if not clave:
        return ""
    sal = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", str(clave).encode("utf-8"), sal, _ITER)
    return "pbkdf2$%d$%s$%s" % (_ITER, base64.b64encode(sal).decode(), base64.b64encode(h).decode())


def verificar_clave(clave, almacenada):
    if not almacenada or clave is None:
        return False
    if not es_hash(almacenada):  # clave antigua sin cifrar: se acepta y el ingreso la convierte
        return hmac.compare_digest(str(almacenada).encode("utf-8"), str(clave).encode("utf-8"))
    try:
        _, it, sal, h = almacenada.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", str(clave).encode("utf-8"), base64.b64decode(sal), int(it))
        return hmac.compare_digest(calc, base64.b64decode(h))
    except Exception:
        return False
