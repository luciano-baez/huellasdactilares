# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Lectura y escritura de imágenes y campos (docs/formatos.md)."""
import hashlib
import pathlib

import numpy as np
from PIL import Image


def leer(ruta):
    """Imagen en escala de grises como float en [0, 1] (0 = negro). Acepta PNG, PGM, BMP, TIFF y JPEG."""
    with Image.open(ruta) as im:
        if im.mode in ("I;16", "I;16B", "I;16L", "I"):
            a = np.asarray(im, dtype=float)
            return a / (a.max() if a.max() > 0 else 1.0)
        return np.asarray(im.convert("L"), dtype=float) / 255.0


def sha256(ruta):
    return hashlib.sha256(pathlib.Path(ruta).read_bytes()).hexdigest()


def a_uint8(a):
    return np.round(np.clip(a, 0.0, 1.0) * 255).astype(np.uint8)


def escribir(ruta, a):
    """Escribe una imagen en gris (float en [0, 1]) o binaria (bool) como PNG o PGM, según la extensión."""
    a = np.asarray(a)
    if a.dtype == bool:
        a = a.astype(float)
    if a.ndim == 3:
        Image.fromarray(a_uint8(a), "RGB").save(ruta)
    else:
        Image.fromarray(a_uint8(a), "L").save(ruta)


def leer_binaria(ruta):
    return leer(ruta) > 0.5


def escribir_campo(ruta, a):
    np.save(ruta, np.asarray(a, dtype=np.float32))


def leer_campo(ruta):
    return np.load(ruta).astype(float)


def gris(a, lo=None, hi=None):
    """Lleva un campo cualquiera a [0, 1] para verlo, con los percentiles 1 y 99 como extremos."""
    lo = np.percentile(a, 1) if lo is None else lo
    hi = np.percentile(a, 99) if hi is None else hi
    return np.clip((a - lo) / (hi - lo + 1e-9), 0, 1)
