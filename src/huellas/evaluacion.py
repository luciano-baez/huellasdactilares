# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Medidas de rendimiento (sección 12 del sitio).

- La extracción de minucias contra la verdad de las sintéticas: precisión y exhaustividad.
- El comparador: FMR y FNMR para cada umbral, EER, FNMR a un FMR fijo y la curva DET, a partir de los
  puntajes de comparaciones genuinas (mismo dedo) e impostoras (dedos distintos).
"""
from __future__ import annotations

import math
import re
from itertools import combinations

import numpy as np


def emparejar_minucias(detectadas, verdaderas, tol_pos=8.0, tol_ang=math.radians(45), mismo_tipo=False):
    """Empareja cada minucia detectada con la verdadera más cercana todavía libre, dentro de las tolerancias.
    Las minucias son tuplas o diccionarios con x, y, angulo y tipo. Devuelve la lista de pares (i, j)."""
    def campos(m):
        if isinstance(m, dict):
            return m["x"], m["y"], m.get("angulo"), m.get("tipo")
        if hasattr(m, "x"):
            return m.x, m.y, m.angulo, m.tipo
        return m[0], m[1], m[2], m[3]

    D = [campos(m) for m in detectadas]
    V = [campos(m) for m in verdaderas]
    opciones = []
    for i, (x, y, a, t) in enumerate(D):
        for j, (xv, yv, av, tv) in enumerate(V):
            d = math.hypot(x - xv, y - yv)
            if d > tol_pos:
                continue
            if mismo_tipo and t != tv:
                continue
            if a is not None and av is not None and tol_ang is not None:
                da = abs((a - av + math.pi) % (2 * math.pi) - math.pi)
                if da > tol_ang:
                    continue
            opciones.append((d, i, j))
    opciones.sort()
    usadas_i, usadas_j, pares = set(), set(), []
    for d, i, j in opciones:
        if i not in usadas_i and j not in usadas_j:
            usadas_i.add(i)
            usadas_j.add(j)
            pares.append((i, j))
    return pares


def extraccion(detectadas, verdaderas, **kw):
    """Precisión (qué parte de lo detectado es verdadero) y exhaustividad (qué parte de lo verdadero se detectó)."""
    pares = emparejar_minucias(detectadas, verdaderas, **kw)
    n_d, n_v, n = len(detectadas), len(verdaderas), len(pares)
    prec = n / n_d if n_d else 0.0
    exh = n / n_v if n_v else 0.0
    f1 = 2 * prec * exh / (prec + exh) if prec + exh else 0.0
    return {"detectadas": n_d, "verdaderas": n_v, "emparejadas": n, "falsas": n_d - n, "perdidas": n_v - n,
            "precision": round(prec, 3), "exhaustividad": round(exh, 3), "f1": round(f1, 3)}


# ------------------------------------------------------------------ protocolo y tasas de error
_NOMBRE = re.compile(r"^(?P<dedo>.+?)_(?P<imp>\d+)$")


def agrupar_por_dedo(nombres):
    """Agrupa nombres «dedo_impresión» (d001_1, 101_3): {dedo: [nombres ordenados por impresión]}."""
    g = {}
    for n in nombres:
        m = _NOMBRE.match(n)
        if m:
            g.setdefault(m["dedo"], []).append((int(m["imp"]), n))
    return {d: [n for _, n in sorted(v)] for d, v in sorted(g.items())}


def pares_protocolo(grupos):
    """Protocolo de las competencias FVC: genuinas, todos los pares de impresiones de cada dedo;
    impostoras, la primera impresión de cada dedo contra la primera de cada otro dedo."""
    genuinas = [(a, b) for imps in grupos.values() for a, b in combinations(imps, 2)]
    primeras = [imps[0] for imps in grupos.values()]
    impostoras = list(combinations(primeras, 2))
    return genuinas, impostoras


def tasas(genuinos, impostores):
    """FMR y FNMR para cada umbral posible. Se acepta una comparación si puntaje >= umbral."""
    g = np.sort(np.asarray(genuinos, float))
    im = np.sort(np.asarray(impostores, float))
    umbrales = np.unique(np.concatenate([g, im, [0.0, 1.0 + 1e-9]]))
    fnmr = np.searchsorted(g, umbrales, side="left") / max(len(g), 1)        # genuinos por debajo del umbral
    fmr = 1 - np.searchsorted(im, umbrales, side="left") / max(len(im), 1)    # impostores en o sobre el umbral
    return umbrales, fmr, fnmr


def eer(umbrales, fmr, fnmr):
    """Tasa de error igual: donde FMR y FNMR se cruzan (promedio de los dos en el punto más cercano)."""
    k = int(np.argmin(np.abs(fmr - fnmr)))
    return float((fmr[k] + fnmr[k]) / 2), float(umbrales[k])


def fnmr_a_fmr(umbrales, fmr, fnmr, objetivo):
    """FNMR con el umbral más bajo cuyo FMR no supera `objetivo` (FMR100: 1 %; FMR1000: 0,1 %; ZeroFMR: 0)."""
    ok = np.nonzero(fmr <= objetivo)[0]
    k = int(ok[0])
    return float(fnmr[k]), float(umbrales[k])


def resumen(genuinos, impostores):
    u, fmr, fnmr = tasas(genuinos, impostores)
    e, ue = eer(u, fmr, fnmr)
    r = {"genuinas": len(genuinos), "impostoras": len(impostores), "eer": round(e, 4), "umbral_eer": round(ue, 4)}
    for nombre, obj in (("fmr100", 0.01), ("fmr1000", 0.001), ("zerofmr", 0.0)):
        f, um = fnmr_a_fmr(u, fmr, fnmr, obj)
        r[nombre] = round(f, 4)
        r["umbral_" + nombre] = round(um, 4)
    # con pocas comparaciones, un FMR muy chico no se puede medir (regla de 3, sección 12)
    r["fmr_minimo_medible"] = round(3 / max(len(impostores), 1), 4)
    return r


def curva_det(genuinos, impostores):
    """Puntos (FMR, FNMR) de la curva DET, sin repetir."""
    _, fmr, fnmr = tasas(genuinos, impostores)
    puntos = sorted({(round(float(a), 6), round(float(b), 6)) for a, b in zip(fmr, fnmr)})
    return puntos


def dibujar_det(curvas, ruta):
    """Dibuja una o varias curvas DET {nombre: (genuinos, impostores)} en escala logarítmica. Necesita matplotlib."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(5.5, 5))
    for nombre, (g, im) in curvas.items():
        # las tasas nulas se dibujan sobre el borde del gráfico (en escala logarítmica no existen)
        p = [(max(a, 1e-4), max(b, 1e-3)) for a, b in curva_det(g, im)]
        ax.loglog([a for a, _ in p], [b for _, b in p], drawstyle="steps-post", label=nombre)
    ax.plot([1e-4, 1], [1e-4, 1], ls=":", color="gray", lw=0.8)
    ax.set_xlabel("FMR (falsa coincidencia)")
    ax.set_ylabel("FNMR (falsa no coincidencia)")
    ax.set_xlim(1e-4, 1)
    ax.set_ylim(1e-3, 1)
    ax.grid(True, which="both", lw=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(ruta, dpi=110)
    plt.close(fig)
