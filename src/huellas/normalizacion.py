# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Normalización (sección 06): media 0 y desvío 1 en cada vecindario, para borrar las diferencias de
iluminación y de presión. Se invierte el signo para que las crestas (oscuras) sean positivas."""
import numpy as np

from . import filtros


def normalizar(img, mascara, radio=10):
    m = filtros.promedio(img, radio)
    s = np.sqrt(np.maximum(filtros.promedio(img * img, radio) - m * m, 1e-6))
    return np.where(mascara, -(img - m) / s, 0.0)
