# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Comparación 1:1 de plantillas de minucias (sección 09 del sitio).

1. Hipótesis de alineación: cada par (minucia de A, minucia de B) define un giro y una traslación que
   llevan la primera sobre la segunda. Se descartan los giros mayores que `giro_max`.
2. Para todas las hipótesis a la vez (vectorizado) se cuenta aproximadamente cuántas minucias de A caen
   cerca de una de B con una dirección parecida, y se quedan las mejores. Se agregan las anclas cuyas
   estructuras locales (las vecinas más cercanas, en coordenadas propias de la minucia) se parecen más.
   Con `apoyo_minimo`, un par solo puede emparejarse si sus estructuras locales coinciden en al menos
   tantas vecinas: eso elimina buena parte de las coincidencias casuales entre dedos distintos.
3. Para esas pocas se hace el emparejamiento exacto uno a uno y se reajusta la transformación por
   mínimos cuadrados con los pares encontrados.
4. El puntaje es n² / (nA · nB), contando en nA y nB solo las minucias que caen en la zona común de las
   dos impresiones (la envolvente convexa de cada una, llevada a la otra): una impresión que se superpone
   poco con la otra no se castiga por las minucias que la otra no podía ver.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Resultado:
    puntaje: float                     # de 0 a 1
    emparejadas: int
    pares: list = field(default_factory=list)          # [(i en A, j en B)]
    transformacion: tuple = (0.0, 0.0, 0.0)            # (giro en radianes, tx, ty): lleva A sobre B
    comunes: tuple = (0, 0)                            # minucias de A y de B en la zona común

    def a_dict(self):
        return {"puntaje": round(self.puntaje, 4), "emparejadas": self.emparejadas,
                "giro_grados": round(math.degrees(self.transformacion[0]), 1),
                "tx": round(self.transformacion[1], 1), "ty": round(self.transformacion[2], 1),
                "comunes": list(self.comunes), "pares": [list(p) for p in self.pares]}


def _arreglo(minucias):
    """De una lista de Minucia (o tuplas x, y, angulo, tipo) a un arreglo (n, 3) y los tipos."""
    filas, tipos = [], []
    for m in minucias:
        if hasattr(m, "x"):
            filas.append((m.x, m.y, m.angulo))
            tipos.append(m.tipo)
        else:
            filas.append(tuple(m[:3]))
            tipos.append(m[3])
    return np.array(filas, float).reshape(-1, 3), tipos


def _dif_ang(a, b):
    return np.abs((a - b + np.pi) % (2 * np.pi) - np.pi)


def _transformar(P, ang, tx, ty):
    c, s = math.cos(ang), math.sin(ang)
    return np.stack([c * P[:, 0] - s * P[:, 1] + tx, s * P[:, 0] + c * P[:, 1] + ty, (P[:, 2] + ang) % (2 * np.pi)], 1)


def _emparejar(At, B, tol_pos, tol_ang, ancla=None, elastico=0.0, permitidos=None):
    """Emparejamiento uno a uno, de los pares más cercanos a los más lejanos. Con `ancla` (un punto de B),
    la tolerancia de posición crece `elastico` píxeles por píxel de distancia al ancla: la piel se deforma
    más cuanto más lejos del punto donde las dos impresiones coinciden."""
    d = np.hypot(At[:, None, 0] - B[None, :, 0], At[:, None, 1] - B[None, :, 1])
    tol = tol_pos
    if ancla is not None and elastico:
        tol = tol_pos + elastico * np.hypot(B[None, :, 0] - ancla[0], B[None, :, 1] - ancla[1])
    ok = (d <= tol) & (_dif_ang(At[:, None, 2], B[None, :, 2]) <= tol_ang)
    if permitidos is not None:
        ok &= permitidos
    ii, jj = np.nonzero(ok)
    orden = np.argsort(d[ii, jj], kind="stable")
    usadas_a, usadas_b, pares = set(), set(), []
    for k in orden:
        i, j = int(ii[k]), int(jj[k])
        if i not in usadas_a and j not in usadas_b:
            usadas_a.add(i)
            usadas_b.add(j)
            pares.append((i, j))
    return pares


def _ajustar(A, B, pares):
    """Giro y traslación de mínimos cuadrados (Procrustes en el plano) que llevan los pares de A sobre B."""
    pa = A[[i for i, _ in pares], :2]
    pb = B[[j for _, j in pares], :2]
    ca, cb = pa.mean(0), pb.mean(0)
    qa, qb = pa - ca, pb - cb
    ang = math.atan2((qa[:, 0] * qb[:, 1] - qa[:, 1] * qb[:, 0]).sum(), (qa * qb).sum())
    c, s = math.cos(ang), math.sin(ang)
    return ang, cb[0] - (c * ca[0] - s * ca[1]), cb[1] - (s * ca[0] + c * ca[1])


def estructura_local(P, k=6):
    """Para cada minucia, sus k vecinas más cercanas en coordenadas propias: distancia, ángulo de la línea
    hacia la vecina medido desde la dirección de la minucia, y dirección de la vecina relativa a la propia.
    No cambia con giros ni traslaciones. Devuelve (n, k, 3) y una máscara (n, k) de vecinas válidas."""
    n = len(P)
    k = min(k, n - 1)
    dx = P[None, :, 0] - P[:, None, 0]
    dy = P[None, :, 1] - P[:, None, 1]
    d = np.hypot(dx, dy)
    np.fill_diagonal(d, np.inf)
    idx = np.argsort(d, 1)[:, :k]
    fila = np.arange(n)[:, None]
    dist = d[fila, idx]
    phi = (np.arctan2(dy[fila, idx], dx[fila, idx]) - P[:, None, 2]) % (2 * np.pi)
    delta = (P[idx, 2] - P[:, None, 2]) % (2 * np.pi)
    return np.stack([dist, phi, delta], -1)


def similitud_local(EA, EB, tol_dist=10.0, tol_ang=math.radians(30)):
    """Matriz (nA, nB): cuántas vecinas de cada minucia de A encuentran pareja entre las vecinas de una de B."""
    a = EA[:, None, :, None, :]
    b = EB[None, :, None, :, :]
    ok = (np.abs(a[..., 0] - b[..., 0]) <= tol_dist) & (_dif_ang(a[..., 1], b[..., 1]) <= tol_ang) \
        & (_dif_ang(a[..., 2], b[..., 2]) <= tol_ang)
    return np.minimum(ok.any(3).sum(2), ok.any(2).sum(2))


def _envolvente(P):
    """Envolvente convexa (cadena monótona de Andrew), en sentido antihorario con y hacia arriba."""
    pts = sorted(set(map(tuple, P)))
    if len(pts) < 3:
        return np.array(pts, float)

    def cruz(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    inf, sup = [], []
    for p in pts:
        while len(inf) >= 2 and cruz(inf[-2], inf[-1], p) <= 0:
            inf.pop()
        inf.append(p)
    for p in reversed(pts):
        while len(sup) >= 2 and cruz(sup[-2], sup[-1], p) <= 0:
            sup.pop()
        sup.append(p)
    return np.array(inf[:-1] + sup[:-1], float)


def _dentro(P, poli, margen):
    """Puntos dentro del polígono convexo, o a menos de `margen` píxeles de él."""
    if len(poli) < 3:
        return np.ones(len(P), bool)
    a, b = poli, np.roll(poli, -1, 0)
    ab = b - a
    largo = np.hypot(ab[:, 0], ab[:, 1]) + 1e-9
    # distancia con signo a cada lado (positiva hacia adentro para un polígono antihorario)
    cruz = (ab[None, :, 0] * (P[:, None, 1] - a[None, :, 1]) - ab[None, :, 1] * (P[:, None, 0] - a[None, :, 0])) / largo
    return (cruz >= -margen).all(1)


def comparar(A, B, tol_pos=12.0, tol_ang_grados=25.0, giro_max_grados=60.0, hipotesis=12, minimo_comun=10,
             margen_comun=8.0, elastico=0.0, vecinos=0, hipotesis_locales=12, apoyo_minimo=0, bloque=256):
    """Compara dos listas de minucias. Devuelve un Resultado; el puntaje va de 0 a 1."""
    A, _ = _arreglo(A)
    B, _ = _arreglo(B)
    nA, nB = len(A), len(B)
    if nA < 3 or nB < 3:
        return Resultado(0.0, 0)
    tol_ang = math.radians(tol_ang_grados)
    # 1. hipótesis: cada par (i, j) con un giro plausible
    I, J = np.meshgrid(np.arange(nA), np.arange(nB), indexing="ij")
    I, J = I.ravel(), J.ravel()
    giro = (B[J, 2] - A[I, 2] + np.pi) % (2 * np.pi) - np.pi
    sel = np.abs(giro) <= math.radians(giro_max_grados)
    I, J, giro = I[sel], J[sel], giro[sel]
    if len(I) == 0:
        return Resultado(0.0, 0)
    c, s = np.cos(giro), np.sin(giro)
    tx = B[J, 0] - (c * A[I, 0] - s * A[I, 1])
    ty = B[J, 1] - (s * A[I, 0] + c * A[I, 1])
    # 2. conteo aproximado, por bloques de hipótesis para acotar la memoria
    cuenta = np.zeros(len(I), int)
    for k in range(0, len(I), bloque):
        sl = slice(k, k + bloque)
        X = c[sl, None] * A[None, :, 0] - s[sl, None] * A[None, :, 1] + tx[sl, None]
        Y = s[sl, None] * A[None, :, 0] + c[sl, None] * A[None, :, 1] + ty[sl, None]
        T = (A[None, :, 2] + giro[sl, None]) % (2 * np.pi)
        cerca = (np.abs(X[:, :, None] - B[None, None, :, 0]) <= tol_pos) & (np.abs(Y[:, :, None] - B[None, None, :, 1]) <= tol_pos)
        cerca &= _dif_ang(T[:, :, None], B[None, None, :, 2]) <= tol_ang
        cuenta[sl] = np.minimum(cerca.any(2).sum(1), cerca.any(1).sum(1))
    mejores = list(np.argsort(-cuenta, kind="stable")[:hipotesis])
    simAB, permitidos = None, None
    if vecinos and nA > vecinos and nB > vecinos:
        simAB = similitud_local(estructura_local(A, vecinos), estructura_local(B, vecinos))
        if hipotesis_locales:
            # además, las anclas cuyas vecinas se parecen más (no dependen del conteo global)
            sim = simAB[I, J]
            mejores += [h for h in np.argsort(-sim, kind="stable")[:hipotesis_locales] if h not in mejores]
        if apoyo_minimo:
            # consolidación: un par solo cuenta si las dos minucias tienen vecinas parecidas
            permitidos = simAB >= apoyo_minimo
    # 3. emparejamiento exacto y reajuste
    mejor = None
    for h in mejores:
        tr = (float(giro[h]), float(tx[h]), float(ty[h]))
        ancla = B[J[h], :2]
        pares = _emparejar(_transformar(A, *tr), B, tol_pos, tol_ang, ancla, elastico, permitidos)
        for _ in range(2):
            if len(pares) < 3:
                break
            tr2 = _ajustar(A, B, pares)
            pares2 = _emparejar(_transformar(A, *tr2), B, tol_pos, tol_ang, ancla, elastico, permitidos)
            if len(pares2) < len(pares):
                break
            tr, pares = tr2, pares2
        if mejor is None or len(pares) > len(mejor[0]):
            mejor = (pares, tr)
    pares, tr = mejor
    n = len(pares)
    # 4. puntaje sobre la zona común
    At = _transformar(A, *tr)
    comunA = int(_dentro(At[:, :2], _envolvente(B[:, :2]), margen_comun).sum())
    ang, txx, tyy = tr
    cb, sb = math.cos(-ang), math.sin(-ang)
    Bt = np.stack([cb * (B[:, 0] - txx) - sb * (B[:, 1] - tyy), sb * (B[:, 0] - txx) + cb * (B[:, 1] - tyy)], 1)
    comunB = int(_dentro(Bt, _envolvente(A[:, :2]), margen_comun).sum())
    denA, denB = max(comunA, minimo_comun, n), max(comunB, minimo_comun, n)
    return Resultado(min(1.0, n * n / (denA * denB)), n, pares, tr, (comunA, comunB))


def comparar_mcc(A, B, **param):
    """Comparación con Minutia Cylinder-Code (módulo mcc). Mismo Resultado que `comparar`; la transformación
    se estima a posteriori con los pares elegidos, solo para dibujar."""
    from . import mcc
    a, _ = _arreglo(A)
    b, _ = _arreglo(B)
    if len(a) < 3 or len(b) < 3:
        return Resultado(0.0, 0)
    p, pares = mcc.comparar_arreglos(a, b, **param)
    tr = _ajustar(a, b, pares) if len(pares) >= 2 else (0.0, 0.0, 0.0)
    return Resultado(p, len(pares), pares, tr, (len(a), len(b)))


def comparador(cfg):
    """La función de comparación que indica la configuración: f(A, B) -> Resultado."""
    param = dict(cfg["comparacion"])
    param.pop("fusionar_red", None)
    metodo = param.pop("metodo", "anclas")
    if metodo == "mcc":
        mcc_param = dict(cfg.get("mcc", {}))
        return lambda A, B: comparar_mcc(A, B, **mcc_param)
    if metodo == "fusion":
        # promedio de los dos puntajes: se equivocan en pares distintos
        mcc_param = dict(cfg.get("mcc", {}))

        def fusion(A, B):
            r1, r2 = comparar(A, B, **param), comparar_mcc(A, B, **mcc_param)
            r1.puntaje = (r1.puntaje + r2.puntaje) / 2
            return r1
        return fusion
    if metodo != "anclas":
        raise ValueError(f"método de comparación desconocido: {metodo}")
    return lambda A, B: comparar(A, B, **param)


def comparador_plantillas(cfg):
    """Como `comparador`, pero sobre plantillas: si las dos traen minucias del extractor aprendido, las
    extrajo el mismo modelo (`modelo_red`) y `comparacion.fusionar_red` está activo, el puntaje es el
    promedio de comparar las minucias clásicas entre sí y las de la red entre sí (los dos extractores se
    equivocan en lugares distintos). Con modelos distintos se usa solo el puntaje clásico: un modelo
    reentrenado ubica las minucias de otra manera, y mezclarlas degradaría la comparación sin avisar."""
    base = comparador(cfg)
    fusionar = cfg["comparacion"].get("fusionar_red", True)

    def f(pa, pb):
        r = base(pa.minucias, pb.minucias)
        if fusionar and pa.minucias_red and pb.minucias_red and pa.modelo_red == pb.modelo_red:
            r.puntaje = (r.puntaje + base(pa.minucias_red, pb.minucias_red).puntaje) / 2
        return r
    return f
