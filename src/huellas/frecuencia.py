# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Frecuencia de las crestas (sección 06): la «firma x» de Hong, Wan y Jain. En cada bloque se promedia
el gris a lo largo de las crestas para cada posición sobre la perpendicular; si hay crestas, resulta una
onda, y su período es la distancia entre crestas. Se estima con la autocorrelación."""
import numpy as np


def firmas(norm, theta, centros, largo=32, ancho=16):
    """Firmas x de todos los bloques a la vez: arreglo (n_bloques, largo)."""
    yc, xc = centros[:, 0], centros[:, 1]
    t = theta[yc, xc]
    ux, uy = np.cos(t), np.sin(t)                 # a lo largo de la cresta
    vx, vy = -np.sin(t), np.cos(t)                # perpendicular
    k = np.arange(largo) - largo / 2
    d = np.arange(ancho) - ancho / 2
    px = xc[:, None, None] + k[None, :, None] * vx[:, None, None] + d[None, None, :] * ux[:, None, None]
    py = yc[:, None, None] + k[None, :, None] * vy[:, None, None] + d[None, None, :] * uy[:, None, None]
    i, j = np.round(py).astype(int), np.round(px).astype(int)
    dentro = (i >= 0) & (i < norm.shape[0]) & (j >= 0) & (j < norm.shape[1])
    val = np.where(dentro, norm[np.clip(i, 0, norm.shape[0] - 1), np.clip(j, 0, norm.shape[1] - 1)], 0.0)
    return val.sum(2) / ancho


def periodos(f, pmin=5, pmax=18, minimo=0.25):
    """Período de cada firma: el máximo local más alto de la autocorrelación, si supera `minimo`. NaN si no hay."""
    f = f - f.mean(1, keepdims=True)
    n = f.shape[1]
    ac = np.stack([(f[:, :n - p] * f[:, p:]).sum(1) for p in range(n)], 1)
    ok = ac[:, 0] > 1e-9
    ac = ac / np.where(ok, ac[:, 0], 1)[:, None]
    res = np.full(len(f), np.nan)
    mejor = np.full(len(f), minimo)
    for p in range(pmin, min(pmax, n - 2)):
        pico = (ac[:, p] > ac[:, p - 1]) & (ac[:, p] >= ac[:, p + 1]) & (ac[:, p] > mejor) & ok
        res = np.where(pico, p, res)
        mejor = np.where(pico, ac[:, p], mejor)
    return res


def frecuencia(norm, theta, mascara, bloque=12, largo=32, ancho=16, periodo_min=5, periodo_max=18,
               sigma_interpolacion=18.0):
    """Mapa del período (píxeles) en toda la imagen, interpolado entre los bloques con estimación válida."""
    h, w = norm.shape
    ys, xs = np.mgrid[bloque // 2:h:bloque, bloque // 2:w:bloque]
    centros = np.stack([ys.ravel(), xs.ravel()], 1)
    centros = centros[mascara[centros[:, 0], centros[:, 1]]]
    if len(centros) == 0:
        return np.full((h, w), (periodo_min + periodo_max) / 2)
    p = periodos(firmas(norm, theta, centros, largo, ancho), periodo_min, periodo_max)
    val = ~np.isnan(p)
    if not val.any():
        return np.full((h, w), (periodo_min + periodo_max) / 2)
    c, p = centros[val], p[val]
    mediana = float(np.median(p))
    # interpolación gaussiana sobre una grilla gruesa y después ampliada
    gy, gx = np.mgrid[0:h:4, 0:w:4]
    num = np.zeros(gy.shape)
    den = np.zeros(gy.shape)
    s2 = 2 * sigma_interpolacion ** 2
    for (yc, xc), pv in zip(c, p):
        wgt = np.exp(-((gy - yc) ** 2 + (gx - xc) ** 2) / s2)
        num += wgt * pv
        den += wgt
    grueso = np.where(den > 1e-3, num / np.maximum(den, 1e-9), mediana)
    return np.kron(grueso, np.ones((4, 4)))[:h, :w]
