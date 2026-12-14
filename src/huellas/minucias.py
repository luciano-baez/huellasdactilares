# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Extracción de minucias (sección 07): número de cruces sobre el esqueleto, dirección de cada minucia
recorriendo la cresta, y reglas de limpieza de minucias falsas (borde, espolón, islote, puente, corte)."""
from __future__ import annotations

import math

import numpy as np

from . import filtros
from .plantilla import Minucia

V8 = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]   # vecinos en sentido horario


def numero_de_cruces(esq):
    """La mitad de los cambios entre cresta y fondo al recorrer los 8 vecinos: 1 terminación, 3 bifurcación."""
    P = np.pad(np.asarray(esq).astype(int), 1)
    vec = [P[:-2, 1:-1], P[:-2, 2:], P[1:-1, 2:], P[2:, 2:], P[2:, 1:-1], P[2:, :-2], P[1:-1, :-2], P[:-2, :-2]]
    cn = sum(np.abs(vec[i] - vec[(i + 1) % 8]) for i in range(8)) // 2
    return np.where(esq, cn, 0)


def candidatas(esq, cn):
    c = [{"x": int(x), "y": int(y), "tipo": "terminacion"} for y, x in zip(*np.nonzero(esq & (cn == 1)))]
    c += [{"x": int(x), "y": int(y), "tipo": "bifurcacion"} for y, x in zip(*np.nonzero(esq & (cn == 3)))]
    c.sort(key=lambda m: (m["y"], m["x"]))
    return c


# ------------------------------------------------------------------ recorrido del esqueleto
def _vecinos(esq, y, x):
    h, w = esq.shape
    return [(y + dy, x + dx) for dy, dx in V8 if 0 <= y + dy < h and 0 <= x + dx < w and esq[y + dy, x + dx]]


def trazar(esq, cn, y, x, desde=None, largo=12):
    """Sigue la cresta desde (y, x) hasta `largo` píxeles o hasta otra minucia.
    Devuelve el camino [(y, x), ...] y cómo terminó: "fin", "terminacion", "bifurcacion" o "sigue"."""
    camino = [(y, x)] if desde is None else [desde, (y, x)]
    visto = {(y, x)}
    if desde is not None:
        # al salir de una bifurcación, sus otros vecinos son el comienzo de las otras ramas: no se entra en ellas
        visto.add(desde)
        visto.update(_vecinos(esq, *desde))
        visto.discard((y, x))
        visto.add((y, x))
    cy, cx = y, x
    for _ in range(largo):
        sig = [p for p in _vecinos(esq, cy, cx) if p not in visto]
        if not sig:
            return camino, "fin"
        sig.sort(key=lambda p: abs(p[0] - cy) + abs(p[1] - cx))   # primero los de lado, para no saltear esquinas
        visto.update(_vecinos(esq, cy, cx))
        cy, cx = sig[0]
        camino.append((cy, cx))
        if cn[cy, cx] == 1:
            return camino, "terminacion"
        if cn[cy, cx] >= 3:
            return camino, "bifurcacion"
    return camino, "sigue"


def _angulo(hacia, desde):
    """Ángulo (radianes, y hacia abajo) del vector que va de `desde` a `hacia`, puntos (y, x)."""
    return math.atan2(hacia[0] - desde[0], hacia[1] - desde[1]) % (2 * math.pi)


def direccion(esq, cn, c, largo=10, theta=None):
    """Dirección de una minucia (docs/formatos.md): la terminación apunta hacia donde termina la cresta;
    la bifurcación, desde el tronco hacia las dos ramas. El recorrido del esqueleto da una dirección
    aproximada; si se pasa el campo de orientación `theta`, el eje se toma de él (es mucho más estable)
    y el recorrido solo decide el sentido."""
    y, x = c["y"], c["x"]
    votos = None
    if c["tipo"] == "terminacion":
        cam, _ = trazar(esq, cn, y, x, largo=largo)
        if len(cam) <= 2:
            return None
        bruta = _angulo((y, x), cam[-1])
    else:
        ramas = []
        for p in _inicios_de_rama(esq, y, x):
            cam, _ = trazar(esq, cn, p[0], p[1], desde=(y, x), largo=largo)
            ramas.append(_angulo(cam[-1], (y, x)))
        if len(ramas) != 3:
            return None
        # las dos ramas de la horquilla apuntan hacia un lado y el tronco hacia el opuesto
        sx = sum(math.cos(a) for a in ramas)
        sy = sum(math.sin(a) for a in ramas)
        bruta = math.atan2(sy, sx) % (2 * math.pi) if math.hypot(sx, sy) >= 0.2 else None
        votos = ramas
    if theta is None:
        return bruta
    eje = float(theta[y, x])
    opciones = (eje % (2 * math.pi), (eje + math.pi) % (2 * math.pi))
    if votos is not None:
        # sentido de la horquilla: el lado del eje hacia el que apuntan dos de las tres ramas
        lado = [sum(math.cos(r - o) > 0 for r in votos) for o in opciones]
        if lado[0] != lado[1]:
            return opciones[0] if lado[0] > lado[1] else opciones[1]
    if bruta is None:
        return None
    dif = [abs((bruta - o + math.pi) % (2 * math.pi) - math.pi) for o in opciones]
    return opciones[0] if dif[0] <= dif[1] else opciones[1]


def direcciones(esq, cn, cand, largo=10, theta=None):
    for c in cand:
        c["angulo"] = direccion(esq, cn, c, largo, theta)
    return cand


def _inicios_de_rama(esq, y, x):
    """Un píxel por rama alrededor de (y, x). Los vecinos contiguos en el anillo de 8 pertenecen a la misma
    rama (el número de cruces cuenta justamente esos tramos); de cada tramo se elige un vecino de lado si hay."""
    h, w = esq.shape
    anillo = [(y + dy, x + dx) for dy, dx in V8]
    val = [0 <= yy < h and 0 <= xx < w and bool(esq[yy, xx]) for yy, xx in anillo]
    if all(val) or not any(val):
        return []
    k0 = val.index(False)                        # empezar en un hueco para no partir un tramo
    tramos, actual = [], []
    for k in range(8):
        i = (k0 + 1 + k) % 8
        if val[i]:
            actual.append(i)
        elif actual:
            tramos.append(actual)
            actual = []
    if actual:
        tramos.append(actual)
    res = []
    for t in tramos:
        lado = [i for i in t if i % 2 == 0]      # índices pares de V8 = vecinos de lado (4-vecindad)
        res.append(anillo[(lado or t)[0]])
    return res


# ------------------------------------------------------------------ limpieza
def limpiar(esq, cn, mascara, cand, margen=12, largo_rama=12, distancia_corte=15, tolerancia_corte=45):
    """Marca en cada candidata el motivo por el que se descarta (None si queda)."""
    lejos = filtros.lejos_del_borde(mascara, margen)
    pos = {(c["y"], c["x"]): k for k, c in enumerate(cand)}
    for c in cand:
        c["motivo"] = None if lejos[c["y"], c["x"]] else "borde"
        if c["motivo"] is None and c.get("angulo") is None:
            c["motivo"] = "sin_direccion"
    # espolones e islotes: una terminación que llega enseguida a otra minucia
    for c in cand:
        if c["motivo"] or c["tipo"] != "terminacion":
            continue
        cam, fin = trazar(esq, cn, c["y"], c["x"], largo=largo_rama)
        if fin in ("bifurcacion", "terminacion") and cam[-1] in pos:
            motivo = "espolon" if fin == "bifurcacion" else "islote"
            c["motivo"] = motivo
            otra = cand[pos[cam[-1]]]
            if otra["motivo"] is None:
                otra["motivo"] = motivo
    # puentes: dos bifurcaciones unidas por un tramo corto
    for c in cand:
        if c["motivo"] or c["tipo"] != "bifurcacion":
            continue
        for p in _vecinos(esq, c["y"], c["x"]):
            cam, fin = trazar(esq, cn, p[0], p[1], desde=(c["y"], c["x"]), largo=largo_rama)
            if fin == "bifurcacion" and cam[-1] in pos and cam[-1] != (c["y"], c["x"]):
                otra = cand[pos[cam[-1]]]
                if otra["motivo"] is None:
                    c["motivo"] = otra["motivo"] = "puente"
                    break
    # cortes: dos terminaciones cercanas y enfrentadas
    term = [c for c in cand if c["motivo"] is None and c["tipo"] == "terminacion"]
    tol = math.radians(tolerancia_corte)
    for i, a in enumerate(term):
        for b in term[i + 1:]:
            if a["motivo"] or b["motivo"]:
                continue
            if math.hypot(a["y"] - b["y"], a["x"] - b["x"]) > distancia_corte:
                continue
            if abs((a["angulo"] - b["angulo"]) % (2 * math.pi) - math.pi) < tol:
                a["motivo"] = b["motivo"] = "corte"
    return cand


def zona_util(mascara, calidad, umbral, radio=8):
    """La parte de la máscara con calidad local de al menos `umbral`, suavizada: fuera de ella las crestas
    no están bien definidas y el realce las inventa."""
    if calidad is None or umbral <= 0:
        return mascara
    return mascara & (filtros.promedio((calidad >= umbral).astype(float), radio) > 0.5)


def extraer(esqueleto, mascara, calidad=None, orientacion=None, margen=12, largo_rama=12, largo_direccion=10,
            distancia_corte=15, tolerancia_corte=45, calidad_zona=0.0):
    """Devuelve (minucias finales como lista de Minucia, todas las candidatas con su motivo).
    Con `calidad_zona` > 0, el margen de borde se mide desde el límite de la zona útil y no desde la máscara."""
    cn = numero_de_cruces(esqueleto)
    cand = direcciones(esqueleto, cn, candidatas(esqueleto, cn), largo_direccion, orientacion)
    zona = zona_util(mascara, calidad, calidad_zona)
    cand = limpiar(esqueleto, cn, zona, cand, margen, largo_rama, distancia_corte, tolerancia_corte)
    for c in cand:
        c["calidad"] = round(float(calidad[c["y"], c["x"]]), 3) if calidad is not None else 1.0
    finales = [Minucia(c["x"], c["y"], c["angulo"], c["tipo"], c["calidad"]) for c in cand if c["motivo"] is None]
    return finales, cand
