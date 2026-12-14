# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Puntos singulares (sección 07) y clasificación por reglas (sección 08).

El índice de Poincaré suma las diferencias de orientación (módulo 180°) alrededor de un camino cerrado:
+180° indica un núcleo, −180° un delta. Con los núcleos y deltas se asigna una clase de Vucetich."""
from __future__ import annotations

import math

import numpy as np

from . import filtros
from .plantilla import Singular

ANILLO = [(-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1)]


def poincare(theta, mascara, paso=6):
    """Índice de Poincaré (grados) en una grilla de puntos con separación `paso`. Devuelve [(y, x, índice)]."""
    h, w = theta.shape
    # orientación promediada en bloques para que el índice no dependa del ruido de cada píxel
    c = filtros.promedio(np.cos(2 * theta), paso // 2)
    s = filtros.promedio(np.sin(2 * theta), paso // 2)
    th = np.mod(0.5 * np.arctan2(s, c), np.pi)
    dentro = filtros.lejos_del_borde(mascara, 2 * paso)
    res = []
    for y in range(2 * paso, h - 2 * paso, paso):
        for x in range(2 * paso, w - 2 * paso, paso):
            if not dentro[y, x]:
                continue
            angs = [th[y + dy * paso, x + dx * paso] for dy, dx in ANILLO]
            tot = 0.0
            for k in range(8):
                d = angs[(k + 1) % 8] - angs[k]
                tot += (d + math.pi / 2) % math.pi - math.pi / 2
            res.append((y, x, round(math.degrees(tot))))
    return res


def _agrupar(puntos, valor, distancia):
    sel = [(y, x) for y, x, v in puntos if abs(v - valor) < 30]
    grupos = []
    for y, x in sel:
        for g in grupos:
            if math.hypot(g[0] / g[2] - y, g[1] / g[2] - x) < distancia:
                g[0] += y
                g[1] += x
                g[2] += 1
                break
        else:
            grupos.append([y, x, 1])
    return [(g[0] / g[2], g[1] / g[2]) for g in grupos if g[2] >= 2]


def singulares(theta, mascara, paso=6, distancia_grupo=20):
    pc = poincare(theta, mascara, paso)
    res = [Singular("nucleo", x, y) for y, x in _agrupar(pc, 180, distancia_grupo)]
    res += [Singular("delta", x, y) for y, x in _agrupar(pc, -180, distancia_grupo)]
    return res


def clasificar(sing):
    """Reglas sobre los puntos singulares (sección 08). Las presillas se distinguen por la posición del
    delta respecto del núcleo, vista por el observador: a la derecha, interna; a la izquierda, externa."""
    nucleos = [s for s in sing if s.tipo == "nucleo"]
    deltas = [s for s in sing if s.tipo == "delta"]
    if len(nucleos) >= 2 or len(deltas) >= 2:
        return "verticilo"
    if len(nucleos) == 1 and len(deltas) == 1:
        return "presilla_interna" if deltas[0].x > nucleos[0].x else "presilla_externa"
    if not nucleos and not deltas:
        return "arco"
    return "desconocida"
