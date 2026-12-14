# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Imágenes de depuración de cada etapa (solo para mirar; no son parte del contrato entre etapas)."""
from __future__ import annotations

import math

import numpy as np

from . import imagen as io

ROJO, AZUL, VERDE, NARANJA, GRIS = (0.85, 0.15, 0.1), (0.1, 0.35, 0.85), (0.1, 0.6, 0.2), (0.95, 0.55, 0.1), (0.6, 0.6, 0.6)


def rgb(g):
    g = np.clip(g, 0, 1)
    return np.dstack([g, g, g]).astype(float)


def _poner(img, ys, xs, color):
    h, w = img.shape[:2]
    ys, xs = np.round(ys).astype(int), np.round(xs).astype(int)
    ok = (ys >= 0) & (ys < h) & (xs >= 0) & (xs < w)
    img[ys[ok], xs[ok]] = color


def linea(img, x0, y0, x1, y1, color, grosor=1):
    n = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 2
    t = np.linspace(0, 1, n)
    xs, ys = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
    for d in range(-(grosor // 2), grosor // 2 + 1):
        _poner(img, ys + d, xs, color)
        _poner(img, ys, xs + d, color)


def circulo(img, x, y, r, color):
    t = np.linspace(0, 2 * math.pi, int(8 * r) + 8)
    for rr in (r, r + 0.6):
        _poner(img, y + rr * np.sin(t), x + rr * np.cos(t), color)


def cuadrado(img, x, y, r, color):
    linea(img, x - r, y - r, x + r, y - r, color)
    linea(img, x + r, y - r, x + r, y + r, color)
    linea(img, x + r, y + r, x - r, y + r, color)
    linea(img, x - r, y + r, x - r, y - r, color)


def triangulo(img, x, y, r, color):
    p = [(x, y - r), (x + r, y + r * 0.8), (x - r, y + r * 0.8)]
    for i in range(3):
        linea(img, *p[i], *p[(i + 1) % 3], color, 2)


def mapa_color(v):
    """De [0, 1] a un degradé rojo-amarillo-verde."""
    v = np.clip(v, 0, 1)
    return np.dstack([np.clip(2 - 2 * v, 0, 1), np.clip(2 * v, 0, 1), 0.15 * np.ones_like(v)])


def mascara(img, m):
    out = rgb(img)
    out[~m] = out[~m] * 0.5 + np.array([0.75, 0.82, 0.95]) * 0.5
    borde = m & ~(np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1))
    out[borde] = AZUL
    return out


def orientacion(img, th, coh, m, paso=12):
    out = rgb(0.55 + 0.45 * img)
    h, w = th.shape
    for y in range(paso // 2, h, paso):
        for x in range(paso // 2, w, paso):
            if m[y, x]:
                c, s = math.cos(th[y, x]), math.sin(th[y, x])
                col = tuple(mapa_color(np.array([[coh[y, x]]]))[0, 0])
                linea(out, x - 5 * c, y - 5 * s, x + 5 * c, y + 5 * s, col)
    return out


def periodo(per, m, lo=6, hi=14):
    out = mapa_color(1 - (per - lo) / (hi - lo))
    out[~m] = 1.0
    return out


def calidad(q, m):
    out = mapa_color(q)
    out[~m] = 1.0
    return out


def esqueleto(esq, binaria):
    return rgb(np.where(esq, 0.0, np.where(binaria, 0.82, 1.0)))


def minucias(fondo, cand, largo=9):
    """Minucias sobre el fondo (imagen o esqueleto): terminaciones en rojo (círculo), bifurcaciones en azul
    (cuadrado), con una línea en su dirección; las candidatas descartadas, en gris."""
    out = rgb(0.4 + 0.6 * fondo) if fondo.ndim == 2 else fondo.copy()
    for c in cand:
        x, y = c["x"], c["y"]
        if c.get("motivo"):
            linea(out, x - 2, y - 2, x + 2, y + 2, GRIS)
            linea(out, x - 2, y + 2, x + 2, y - 2, GRIS)
            continue
        col = ROJO if c["tipo"] == "terminacion" else AZUL
        (circulo if c["tipo"] == "terminacion" else cuadrado)(out, x, y, 3.5, col)
        a = c.get("angulo")
        if a is not None:
            linea(out, x, y, x + largo * math.cos(a), y + largo * math.sin(a), col)
    return out


def singulares(img, th, m, sing):
    out = orientacion(img, th, np.ones_like(th), m)
    for s in sing:
        if s.tipo == "nucleo":
            circulo(out, s.x, s.y, 7, ROJO)
            circulo(out, s.x, s.y, 6, ROJO)
        else:
            triangulo(out, s.x, s.y, 7, VERDE)
    return out


def de_etapa(r, nombre):
    """La imagen de depuración de la etapa `nombre`, o None si no tiene."""
    img = r.get("imagen")
    if nombre == "segmentar":
        return mascara(img, r["mascara"])
    if nombre == "normalizar":
        return rgb(io.gris(-r["normalizada"], -2.5, 2.5))
    if nombre == "orientacion":
        return orientacion(img, r["orientacion"], r["coherencia"], r["mascara"])
    if nombre == "frecuencia":
        return periodo(r["periodo"], r["mascara"])
    if nombre == "calidad":
        return calidad(r["calidad"], r["mascara"])
    if nombre == "realzar":
        return rgb(np.where(r["mascara"], io.gris(-r["realzada"]), 1.0))
    if nombre == "binarizar":
        return rgb(~r["binaria"])
    if nombre == "adelgazar":
        return esqueleto(r["esqueleto"], r["binaria"])
    if nombre in ("minucias", "plantilla"):
        return minucias(np.where(r["esqueleto"], 0.0, 1.0), r["candidatas"])
    if nombre == "minucias_red" and "candidatas_red" in r:
        return minucias(0.35 + 0.65 * img, r["candidatas_red"])
    if nombre == "singulares":
        return singulares(img, r["orientacion"], r["mascara"], r["singulares"])
    return None


def comparacion(img_a, img_b, A, B, res, sep=12):
    """Las dos impresiones lado a lado, con las minucias emparejadas unidas por líneas.
    A y B son listas de Minucia; res es un comparacion.Resultado."""
    h = max(img_a.shape[0], img_b.shape[0])
    wa = img_a.shape[1]
    lienzo = np.ones((h, wa + sep + img_b.shape[1], 3))
    lienzo[:img_a.shape[0], :wa] = rgb(0.45 + 0.55 * img_a)
    lienzo[:img_b.shape[0], wa + sep:] = rgb(0.45 + 0.55 * img_b)
    emp_a = {i for i, _ in res.pares}
    emp_b = {j for _, j in res.pares}
    for lista, emp, dx in ((A, emp_a, 0), (B, emp_b, wa + sep)):
        for k, m in enumerate(lista):
            col = VERDE if k in emp else GRIS
            circulo(lienzo, m.x + dx, m.y, 3.5, col)
            linea(lienzo, m.x + dx, m.y, m.x + dx + 8 * math.cos(m.angulo), m.y + 8 * math.sin(m.angulo), col)
    for i, j in res.pares:
        linea(lienzo, A[i].x, A[i].y, B[j].x + wa + sep, B[j].y, NARANJA)
    return lienzo
