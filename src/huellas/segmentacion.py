# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Segmentación (sección 06): separa la zona de la huella del fondo por el desvío local del gris,
porque donde hay crestas y surcos alternados el gris varía mucho."""
import numpy as np

from . import filtros


def desvio_local(img, r):
    m = filtros.promedio(img, r)
    return np.sqrt(np.maximum(filtros.promedio(img * img, r) - m * m, 0.0))


def segmentar(img, radio=8, factor=0.35, suavizado=10, bloque=8):
    """Devuelve la máscara (bool): la región conexa más grande con desvío alto, sin agujeros."""
    dev = desvio_local(img, radio)
    m = dev > factor * np.percentile(dev, 95)
    m = filtros.promedio(m, suavizado) > 0.5
    # región conexa más grande, buscada sobre celdas de `bloque` píxeles (mucho más rápido)
    h, w = m.shape
    hb, wb = (h + bloque - 1) // bloque, (w + bloque - 1) // bloque
    pad = np.zeros((hb * bloque, wb * bloque), bool)
    pad[:h, :w] = m
    celdas = pad.reshape(hb, bloque, wb, bloque).mean(axis=(1, 3)) > 0.5
    et, tam = filtros.componentes(celdas)
    if len(tam) <= 1:
        return np.zeros_like(m)
    mayor = et == (int(np.argmax(tam[1:])) + 1)
    # se rellenan los agujeros: regiones de fondo que no tocan el borde
    fondo, _ = filtros.componentes(~mayor)
    borde = set(np.unique(np.concatenate([fondo[0], fondo[-1], fondo[:, 0], fondo[:, -1]])))
    agujeros = (fondo > 0) & ~np.isin(fondo, list(borde))
    ampliar = lambda c: np.kron(c, np.ones((bloque, bloque), bool))[:h, :w]  # noqa: E731
    cerca = filtros.promedio(ampliar(mayor), bloque) > 0
    final = (m & cerca) | ampliar(agujeros)
    return filtros.promedio(final, 3) > 0.5
