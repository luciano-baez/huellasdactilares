# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Huellas dactilares sintéticas con etiquetas (sección 01 del sitio).

Un *dedo* es una huella maestra: un campo de orientación con núcleos y deltas (modelo de Sherlock y
Monro) y crestas que crecen a partir de ruido con filtros de Gabor orientados, la idea del generador SFinGe.
Una *impresión* es una vista de la maestra girada, desplazada, deformada, recortada y degradada.

Cada impresión trae su verdad: la imagen limpia, la máscara de contacto, la orientación y las minucias,
que sirven para medir la extracción y para entrenar redes (docs/PROPUESTA.md, sección 11).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import filtros
from .adelgazamiento import zhang_suen
from .minucias import candidatas, direcciones, numero_de_cruces

W, H = 300, 380          # tamaño de la impresión (como un sensor de unos 15 x 19 mm a 500 ppp)
MW, MH = 380, 460        # tamaño de la maestra, más grande para poder desplazar
CLASES = {"A": "arco", "I": "presilla_interna", "E": "presilla_externa", "V": "verticilo"}
FRECUENCIA = {"A": 0.066, "I": 0.338, "E": 0.317, "V": 0.279}   # aproximada, sección 03


# ------------------------------------------------------------------ campo de orientación
def _orientacion_singulares(x, y, nucleos, deltas):
    """Modelo de Sherlock y Monro: 1/2 (suma arg(z − delta) − suma arg(z − núcleo)), con y hacia arriba."""
    z = x + 1j * y
    th = np.zeros(z.shape)
    for d in deltas:
        th += 0.5 * np.angle(z - d)
    for c in nucleos:
        th -= 0.5 * np.angle(z - c)
    return th


def _orientacion_arco(x, y, altura, ancho):
    pend = -2 * x / ancho ** 2 * altura * np.exp(-x ** 2 / ancho ** 2) * np.clip(1 + (y - 0.6) * 0.5, 0.15, 1.3)
    return np.arctan(pend)


def _malla(w, h):
    xs = np.linspace(-1, 1, w)
    ys = np.linspace(-h / w, h / w, h)
    return np.meshgrid(xs, ys)


def parametros(clase, rng):
    j = lambda s: rng.normal(0, s)  # noqa: E731
    if clase == "A":
        return {"altura": 0.45 + j(0.08), "ancho": 0.45 + j(0.06)}
    if clase == "E":    # delta a la izquierda del observador
        return {"n": [complex(0.10 + j(0.08), 0.15 + j(0.08))], "d": [complex(-0.50 + j(0.07), -0.55 + j(0.05))]}
    if clase == "I":    # delta a la derecha del observador
        return {"n": [complex(-0.10 + j(0.08), 0.15 + j(0.08))], "d": [complex(0.50 + j(0.07), -0.55 + j(0.05))]}
    c = complex(j(0.06), 0.10 + j(0.06))
    s = 0.08 + abs(j(0.03))
    return {"n": [c - s, c + s], "d": [complex(-0.60 + j(0.06), -0.55 + j(0.05)), complex(0.60 + j(0.06), -0.55 + j(0.05))]}


def campo(clase, par, w=MW, h=MH):
    """Orientación de las crestas en cada píxel, en la convención del sistema (y hacia abajo, [0, π))."""
    x, yimg = _malla(w, h)
    y = -yimg
    if clase == "A":
        th = -_orientacion_arco(x, y, par["altura"], par["ancho"])
    else:
        th = _orientacion_singulares(x, y, par["n"], par["d"])
    return np.mod(th, np.pi)


def crestas(th, periodo=10.0, iteraciones=14, semilla=1, bins=24, tam=17):
    """Hace crecer crestas a partir de ruido filtrando una y otra vez con el Gabor de la orientación local."""
    h, w = th.shape
    img = np.random.default_rng(semilla).standard_normal((h, w))
    idx = np.round(th / np.pi * bins).astype(int) % bins
    nucleos = [filtros.gabor(k * np.pi / bins, periodo, tam, media_cero=False) for k in range(bins)]
    for _ in range(iteraciones):
        conv = filtros.ConvolucionFFT(img, tam, modo="reflect")
        nueva = np.zeros_like(img)
        for k in range(bins):
            sel = idx == k
            if sel.any():
                nueva[sel] = conv(nucleos[k])[sel]
        img = np.tanh(3 * nueva / (nueva.std() + 1e-9))
    return img


# ------------------------------------------------------------------ dedos e impresiones
@dataclass
class Dedo:
    id: int
    clase: str
    parametros: dict
    orientacion: np.ndarray       # MH x MW
    crestas: np.ndarray           # MH x MW, en [-1, 1]; positivo = cresta


@dataclass
class Impresion:
    imagen: np.ndarray            # H x W, en [0, 1]
    limpia: np.ndarray            # H x W, bool: crestas sin degradar
    mascara: np.ndarray           # H x W, bool: zona de contacto
    orientacion: np.ndarray       # H x W, verdadera
    minucias: list                # [(x, y, angulo, tipo)] verdaderas
    transformacion: dict = field(default_factory=dict)


def dedo(id, clase=None, semilla=None, periodo=10.0):
    rng = np.random.default_rng(semilla if semilla is not None else id)
    if clase is None:
        clases = list(FRECUENCIA)
        p = np.array([FRECUENCIA[c] for c in clases])
        clase = str(rng.choice(clases, p=p / p.sum()))
    par = parametros(clase, rng)
    th = campo(clase, par)
    cr = crestas(th, periodo=periodo, semilla=int(rng.integers(1 << 30)))
    return Dedo(id, clase, par, th, cr)


def transformacion(rng, desplazamiento=14.0, giro_grados=10.0):
    return {"ang": float(rng.normal(0, math.radians(giro_grados))),
            "dx": float(rng.normal(0, desplazamiento)), "dy": float(rng.normal(0, desplazamiento)),
            "def": float(rng.uniform(2.0, 5.0)), "fase": [float(v) for v in rng.uniform(0, 2 * math.pi, 2)],
            "cx": float(rng.normal(0, 18)), "cy": float(rng.normal(0, 22))}


def _a_maestra(u, v, tr):
    """De coordenadas de la impresión (u columnas, v filas) a coordenadas de la maestra."""
    du, dv = u - W / 2, v - H / 2
    du2 = du + tr["def"] * np.sin(dv / 45.0 + tr["fase"][0])     # deformación elástica suave
    dv2 = dv + tr["def"] * np.sin(du / 38.0 + tr["fase"][1])
    c, s = math.cos(tr["ang"]), math.sin(tr["ang"])
    return MW / 2 + tr["dx"] + c * du2 - s * dv2, MH / 2 + tr["dy"] + s * du2 + c * dv2


def minucias_verdaderas(limpia, mascara, orientacion=None, margen=14, dmin=7):
    """Minucias de las crestas limpias, lejos del borde del contacto. Dos muy cercanas suelen ser un
    artefacto del adelgazamiento y se descartan las dos."""
    esq = zhang_suen(limpia & mascara)
    cn = numero_de_cruces(esq)
    lejos = filtros.lejos_del_borde(mascara, margen)
    cand = [c for c in candidatas(esq, cn) if lejos[c["y"], c["x"]]]
    malas = set()
    for i in range(len(cand)):
        for k in range(i + 1, len(cand)):
            if (cand[i]["y"] - cand[k]["y"]) ** 2 + (cand[i]["x"] - cand[k]["x"]) ** 2 < dmin * dmin:
                malas.update((i, k))
    cand = [c for i, c in enumerate(cand) if i not in malas]
    direcciones(esq, cn, cand, largo=10, theta=orientacion)
    return [(c["x"], c["y"], c["angulo"], c["tipo"]) for c in cand if c["angulo"] is not None]


def impresion(d: Dedo, semilla, dificultad=0.5):
    """Una impresión del dedo `d`. `dificultad` en [0, 1] controla el ruido, el contraste y los defectos."""
    rng = np.random.default_rng(semilla)
    tr = transformacion(rng)
    U, V = np.meshgrid(np.arange(W, dtype=float), np.arange(H, dtype=float))
    X, Y = _a_maestra(U, V, tr)
    Xi = np.clip(np.round(X).astype(int), 0, MW - 1)
    Yi = np.clip(np.round(Y).astype(int), 0, MH - 1)
    cr = d.crestas[Yi, Xi]
    th = np.mod(d.orientacion[Yi, Xi] - tr["ang"], np.pi)
    # zona de contacto: una elipse desplazada (cada vez se apoya una parte distinta del dedo)
    escala = 0.44
    xn = (U - W / 2 - tr["cx"]) / (W * escala)
    yn = (V - H / 2 - tr["cy"]) / (H * escala)
    masc = (xn ** 2 + yn ** 2) <= 1
    limpia = cr > 0
    t = np.clip((cr + 0.3) / 0.6, 0, 1)                         # 1 = cresta
    # degradaciones
    g = rng.uniform(-0.5, 0.5, 2) * (0.5 + dificultad)
    contraste = np.clip(0.8 + g[0] * (U / W - 0.5) + g[1] * (V / H - 0.5), 0.25, 1)
    if rng.random() < dificultad:                                # zona seca: crestas cortadas
        cx, cy, r = rng.uniform(60, W - 60), rng.uniform(60, H - 60), rng.uniform(25, 50)
        seco = filtros.gauss(rng.random((H, W)), 2.5) > 0.5
        t = np.where(np.hypot(U - cx, V - cy) < r, t * seco, t)
    if rng.random() < dificultad:                                # mancha húmeda: crestas unidas
        cx, cy, r = rng.uniform(60, W - 60), rng.uniform(60, H - 60), rng.uniform(15, 30)
        mancha = np.exp(-((U - cx) ** 2 + (V - cy) ** 2) / (2 * r * r))
        t = np.maximum(t, 0.85 * mancha * (filtros.gauss(rng.random((H, W)), 1.5) > 0.47))
    if rng.random() < dificultad * 0.5:                          # una cicatriz que corta las crestas
        a, cx, cy = rng.uniform(0, math.pi), rng.uniform(80, W - 80), rng.uniform(80, H - 80)
        dist = np.abs((V - cy) * math.cos(a) - (U - cx) * math.sin(a))
        largo = np.abs((U - cx) * math.cos(a) + (V - cy) * math.sin(a))
        t = np.where((dist < 2.2) & (largo < rng.uniform(30, 70)), 0, t)
    ruido = 0.04 + 0.10 * dificultad
    fondo = 0.92 - 0.08 * rng.random() * (U / W)
    img = fondo - 0.72 * t * contraste * masc + rng.normal(0, ruido, (H, W))
    img = np.clip(filtros.gauss(img, 0.7), 0, 1)
    verdad = minucias_verdaderas(limpia, masc, th)
    return Impresion(img, limpia & masc, masc, th, verdad, tr)
