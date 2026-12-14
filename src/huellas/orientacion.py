# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Orientación de las crestas (sección 06): a partir de los gradientes, sumados como vectores de
ángulo doble para que 0° y 180° no se cancelen. La coherencia mide qué tan definida es la orientación."""
import numpy as np

from . import filtros


def orientacion(norm, mascara, sigma_gradiente=1.0, radio=7, radio_suavizado=5):
    """Devuelve (theta en [0, π), coherencia en [0, 1])."""
    g = filtros.gauss(norm, sigma_gradiente)
    gy, gx = np.gradient(g)
    gxx = filtros.promedio(gx * gx, radio)
    gyy = filtros.promedio(gy * gy, radio)
    gxy = filtros.promedio(gx * gy, radio)
    c, s = gxx - gyy, 2 * gxy                     # dirección del gradiente con el ángulo duplicado
    coher = np.sqrt(c * c + s * s) / (gxx + gyy + 1e-9)
    c, s = filtros.promedio(c, radio_suavizado), filtros.promedio(s, radio_suavizado)
    theta = np.mod(0.5 * np.arctan2(s, c) + np.pi / 2, np.pi)   # las crestas, perpendiculares al gradiente
    return theta, np.clip(coher, 0, 1) * mascara
