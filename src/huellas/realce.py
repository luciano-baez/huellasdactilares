# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Realce (sección 06): un banco de filtros de Gabor, uno por orientación y período; cada píxel toma la
respuesta del filtro que corresponde a su orientación y su distancia entre crestas. Refuerza las crestas
y borra el ruido y los cortes."""
import numpy as np

from . import filtros


def realzar(norm, theta, periodo, mascara, bins=16, periodos=(7.0, 8.5, 10.0, 11.5, 13.0), tam=25,
            sigma_relativo=0.45):
    periodos = np.asarray(periodos, float)
    ip = np.abs(periodo[..., None] - periodos).argmin(-1)
    it = np.round(theta / np.pi * bins).astype(int) % bins
    conv = filtros.ConvolucionFFT(norm, tam)
    out = np.zeros_like(norm)
    for a, p in enumerate(periodos):
        for k in range(bins):
            sel = (ip == a) & (it == k) & mascara
            if sel.any():
                out[sel] = conv(filtros.gabor(k * np.pi / bins, p, tam, sigma_relativo))[sel]
    return out
