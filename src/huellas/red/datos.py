# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Entradas y objetivos para entrenar el extractor (solo numpy y Pillow, sin PyTorch)."""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np
from PIL import Image

from .. import filtros
from .. import imagen as io

MULTIPLO = 8          # el lado de la entrada debe ser múltiplo de esto (tres reducciones a la mitad)
MARGEN_VERDAD = 14    # la verdad de las sintéticas solo existe a esta distancia del borde del contacto


def entrada(img, radio=10):
    """Imagen de gris en [0, 1] -> entrada de la red: normalización local (media 0, desvío 1, crestas
    positivas) sobre toda la imagen, recortada a [-3, 3] y dividida por 3."""
    m = filtros.promedio(img, radio)
    s = np.sqrt(np.maximum(filtros.promedio(img * img, radio) - m * m, 1e-4))
    return np.clip(-(img - m) / s, -3, 3).astype(np.float32) / 3


def rellenar(a, multiplo=MULTIPLO):
    """Agrega filas y columnas de ceros abajo y a la derecha hasta un múltiplo de `multiplo`."""
    h, w = a.shape[-2:]
    H, W = -(-h // multiplo) * multiplo, -(-w // multiplo) * multiplo
    pad = [(0, 0)] * (a.ndim - 2) + [(0, H - h), (0, W - w)]
    return np.pad(a, pad)


def objetivos(forma, minucias, mascara, sigma=2.0):
    """Mapas objetivo (5, h, w) float32:
    0 contacto, 1 calor de minucias (gaussiana de pico 1), 2 tipo (1 = bifurcación), 3-4 cos y sin de la
    dirección; y dos máscaras de validez (h, w): dónde vale la verdad de minucias, y dónde se mide el tipo
    y la dirección (cerca de una minucia)."""
    h, w = forma
    t = np.zeros((5, h, w), np.float32)
    t[0] = mascara
    cerca = np.zeros((h, w), bool)
    r = int(math.ceil(3 * sigma))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    g = np.exp(-(xx ** 2 + yy ** 2) / (2 * sigma ** 2))
    for m in minucias:
        x, y = int(round(m["x"])), int(round(m["y"]))
        if not (0 <= x < w and 0 <= y < h):
            continue
        y0, y1, x0, x1 = max(0, y - r), min(h, y + r + 1), max(0, x - r), min(w, x + r + 1)
        gg = g[y0 - y + r:y1 - y + r, x0 - x + r:x1 - x + r]
        zona = t[1, y0:y1, x0:x1]
        nuevo = gg > zona
        zona[nuevo] = gg[nuevo]
        cerca_l = gg > 0.5
        for c, v in ((2, 1.0 if m["tipo"] == "bifurcacion" else 0.0), (3, math.cos(m["angulo"])), (4, math.sin(m["angulo"]))):
            t[c, y0:y1, x0:x1][nuevo & cerca_l] = v
        cerca[y0:y1, x0:x1] |= cerca_l
    valida = filtros.lejos_del_borde(mascara, MARGEN_VERDAD)
    return t, valida.astype(np.float32), (cerca & valida).astype(np.float32)


class Ejemplo:
    """Una impresión sintética con su verdad, lista para generar recortes aumentados."""

    def __init__(self, ruta_png):
        p = pathlib.Path(ruta_png)
        self.imagen = io.leer(p)
        self.mascara = io.leer_binaria(p.with_name(p.stem + "_mascara.png"))
        self.minucias = json.loads(p.with_name(p.stem + "_verdad.json").read_text())["minucias"]


def cargar_carpetas(carpetas):
    ej = []
    for c in carpetas:
        for p in sorted(pathlib.Path(c).glob("d*_?.png")):
            if p.stem.count("_") == 1:
                ej.append(Ejemplo(p))
    return ej


def _escalar(a, f, metodo):
    h, w = a.shape
    im = Image.fromarray(a.astype(np.float32), mode="F")
    return np.asarray(im.resize((max(8, round(w * f)), max(8, round(h * f))), metodo), np.float32)


def muestra(ej, rng, lado=160, escala=(0.7, 1.25)):
    """Un recorte aumentado: (entrada (1, lado, lado), objetivos (5, ...), válida, cerca)."""
    f = float(np.exp(rng.uniform(np.log(escala[0]), np.log(escala[1]))))
    img = _escalar(ej.imagen, f, Image.BILINEAR)
    masc = _escalar(ej.mascara.astype(np.float32), f, Image.BILINEAR) > 0.5
    mins = [{**m, "x": m["x"] * f, "y": m["y"] * f} for m in ej.minucias]
    # espejos: horizontal (θ -> π - θ) y vertical (θ -> -θ)
    if rng.random() < 0.5:
        img, masc = img[:, ::-1], masc[:, ::-1]
        mins = [{**m, "x": img.shape[1] - 1 - m["x"], "angulo": math.pi - m["angulo"]} for m in mins]
    if rng.random() < 0.5:
        img, masc = img[::-1], masc[::-1]
        mins = [{**m, "y": img.shape[0] - 1 - m["y"], "angulo": -m["angulo"]} for m in mins]
    img = np.ascontiguousarray(img)
    masc = np.ascontiguousarray(masc)
    # degradaciones de gris: gamma, contraste, desenfoque, ruido
    img = np.clip(img, 0, 1) ** float(np.exp(rng.normal(0, 0.3)))
    img = 0.5 + (img - 0.5) * rng.uniform(0.5, 1.3) + rng.normal(0, 0.05)
    if rng.random() < 0.3:
        img = filtros.promedio(img, 1)
    img = img + rng.normal(0, rng.uniform(0, 0.06), img.shape)
    x = entrada(np.clip(img, 0, 1))
    t, valida, cerca = objetivos(x.shape, mins, masc)
    # recorte, preferentemente con contacto
    h, w = x.shape
    if h < lado or w < lado:
        x, t, valida, cerca = (np.pad(a, [(0, 0)] * (a.ndim - 2) + [(0, max(0, lado - h)), (0, max(0, lado - w))])
                               for a in (x, t, valida, cerca))
        h, w = x.shape
    for _ in range(10):
        y0, x0 = rng.integers(0, h - lado + 1), rng.integers(0, w - lado + 1)
        if t[0, y0:y0 + lado, x0:x0 + lado].mean() > 0.3:
            break
    s = (slice(y0, y0 + lado), slice(x0, x0 + lado))
    return x[None][(slice(None),) + s], t[(slice(None),) + s], valida[s], cerca[s]
