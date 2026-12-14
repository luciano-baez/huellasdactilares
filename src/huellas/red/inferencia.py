# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Inferencia del extractor con onnxruntime (no necesita PyTorch)."""
from __future__ import annotations

import math
import pathlib

import numpy as np

from .. import filtros
from ..plantilla import Minucia
from . import datos

MODELO_POR_DEFECTO = pathlib.Path(__file__).resolve().parent.parent / "modelos" / "minucias.onnx"
_sesiones = {}


def _sesion(ruta):
    ruta = str(pathlib.Path(ruta) if ruta else MODELO_POR_DEFECTO)
    if ruta not in _sesiones:
        try:
            import onnxruntime as ort
        except ImportError as e:
            raise ImportError("el extractor por red necesita onnxruntime: pip install -e \".[red]\"") from e
        if not pathlib.Path(ruta).exists():
            raise FileNotFoundError(f"no existe el modelo {ruta} (se entrena con python -m huellas.red.entrenar)")
        op = ort.SessionOptions()
        op.log_severity_level = 3
        _sesiones[ruta] = ort.InferenceSession(ruta, op, providers=["CPUExecutionProvider"])
    return _sesiones[ruta]


_ids = {}


def id_modelo(ruta=None):
    """Identificador del modelo: «sha256:» y los primeros 16 dígitos hexadecimales del SHA-256 del archivo
    ONNX. Se guarda en la plantilla para no mezclar minucias de modelos distintos al comparar."""
    import hashlib
    ruta = pathlib.Path(ruta) if ruta else MODELO_POR_DEFECTO
    clave = (str(ruta.resolve()), ruta.stat().st_mtime_ns)
    if clave not in _ids:
        _ids[clave] = "sha256:" + hashlib.sha256(ruta.read_bytes()).hexdigest()[:16]
    return _ids[clave]


def _sigmoide(x):
    return 1 / (1 + np.exp(-np.clip(x, -40, 40)))


def mapas(img, modelo=None):
    """Imagen de gris en [0, 1] -> diccionario de mapas (h, w): contacto, minucia, bifurcacion (probabilidades)
    y angulo (radianes en [0, 2π))."""
    h, w = img.shape
    x = datos.rellenar(datos.entrada(img))[None, None]
    s = _sesion(modelo)
    y = s.run(None, {s.get_inputs()[0].name: x.astype(np.float32)})[0][0, :, :h, :w]
    return {"contacto": _sigmoide(y[0]), "minucia": _sigmoide(y[1]), "bifurcacion": _sigmoide(y[2]),
            "angulo": np.arctan2(y[4], y[3]) % (2 * math.pi)}


def _maximo_local(a, r):
    p = np.pad(a, r, constant_values=-np.inf)
    v = np.lib.stride_tricks.sliding_window_view(p, 2 * r + 1, axis=0).max(-1)
    return np.lib.stride_tricks.sliding_window_view(v, 2 * r + 1, axis=1).max(-1)


def extraer(img, mascara=None, modelo=None, umbral=0.35, distancia=6, margen=8, usar_contacto=True):
    """Minucias por red. Devuelve (lista de Minucia, candidatas como diccionarios, mapas).
    La zona válida es la máscara de la cadena, intersecada con el contacto que predice la red."""
    m = mapas(img, modelo)
    zona = np.ones(img.shape, bool) if mascara is None else mascara.astype(bool)
    if usar_contacto:
        zona &= filtros.promedio((m["contacto"] > 0.5).astype(float), 4) > 0.5
    lejos = filtros.lejos_del_borde(zona, margen)
    calor = m["minucia"]
    pico = (calor >= _maximo_local(calor, distancia)) & (calor >= umbral)
    ys, xs = np.nonzero(pico)
    cand, finales = [], []
    for y, x in sorted(zip(ys.tolist(), xs.tolist()), key=lambda p: -calor[p]):
        tipo = "bifurcacion" if m["bifurcacion"][y, x] > 0.5 else "terminacion"
        c = {"x": int(x), "y": int(y), "tipo": tipo, "angulo": round(float(m["angulo"][y, x]), 4),
             "calidad": round(float(calor[y, x]), 3), "motivo": None if lejos[y, x] else "borde"}
        cand.append(c)
        if c["motivo"] is None:
            finales.append(Minucia(c["x"], c["y"], c["angulo"], c["tipo"], c["calidad"]))
    return finales, cand, m
