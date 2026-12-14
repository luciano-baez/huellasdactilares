# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Filtros básicos en numpy puro: promedio en ventana, gaussiano, convolución por FFT y núcleos de Gabor.
Se evitan scipy y OpenCV para que cada operación tenga una traducción directa a C++ y Rust."""
import math

import numpy as np


def promedio(a, r):
    """Promedio en una ventana cuadrada de lado 2r+1, con los bordes extendidos (sumas acumuladas)."""
    if r <= 0:
        return a.astype(float)
    p = np.pad(a.astype(float), r + 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    n = 2 * r + 1
    s = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return s[:a.shape[0], :a.shape[1]] / (n * n)


def nucleo_gauss(sigma):
    r = max(1, int(math.ceil(3 * sigma)))
    k = np.exp(-np.arange(-r, r + 1) ** 2 / (2 * sigma * sigma))
    return k / k.sum()


def gauss(a, sigma):
    """Filtro gaussiano separable con los bordes extendidos."""
    if sigma <= 0:
        return a.astype(float)
    k = nucleo_gauss(sigma)
    r = len(k) // 2
    p = np.pad(a.astype(float), r, mode="edge")
    v = np.lib.stride_tricks.sliding_window_view(p, len(k), axis=0) @ k        # filas
    return np.lib.stride_tricks.sliding_window_view(v, len(k), axis=1) @ k     # columnas


def gabor(theta, periodo, tam, sigma_relativo=0.45, media_cero=True):
    """Núcleo de Gabor par para crestas con orientación `theta` (radianes, y hacia abajo) y el período dado.
    La onda varía a través de las crestas y la envolvente es una gaussiana circular."""
    r = np.arange(tam) - tam // 2
    X, Y = np.meshgrid(r, r)
    a_traves = -X * math.sin(theta) + Y * math.cos(theta)    # coordenada perpendicular a la cresta
    s = periodo * sigma_relativo
    g = np.exp(-(X ** 2 + Y ** 2) / (2 * s * s)) * np.cos(2 * math.pi * a_traves / periodo)
    if media_cero:
        g = g - g.mean()
    return g


class ConvolucionFFT:
    """Convoluciona una misma imagen con varios núcleos del mismo tamaño, reutilizando su transformada."""

    def __init__(self, img, tam, modo="constant"):
        self.h, self.w = img.shape
        self.tam = tam
        self.forma = (self.h + 2 * tam, self.w + 2 * tam)
        self.F = np.fft.rfft2(np.pad(img.astype(float), tam, mode=modo))

    def __call__(self, nucleo):
        tam = self.tam
        K = np.zeros(self.forma)
        K[:tam, :tam] = nucleo
        K = np.roll(K, (-(tam // 2), -(tam // 2)), axis=(0, 1))   # centro del núcleo en (0, 0)
        out = np.fft.irfft2(self.F * np.fft.rfft2(K), s=self.forma)
        return out[tam:tam + self.h, tam:tam + self.w]


def lejos_del_borde(masc, margen):
    """Verdadero donde toda la ventana de lado 2·margen+1 cae dentro de la máscara (erosión cuadrada)."""
    if margen <= 0:
        return masc.astype(bool)
    m = np.pad(masc.astype(np.uint8), margen)
    # erosión separable: mínimo por filas y después por columnas
    v = np.lib.stride_tricks.sliding_window_view(m, 2 * margen + 1, axis=0).min(-1)
    return np.lib.stride_tricks.sliding_window_view(v, 2 * margen + 1, axis=1).min(-1) > 0


def componentes(m):
    """Etiqueta las regiones conexas (4-vecindad) de una máscara chica. Devuelve (etiquetas, tamaños)."""
    h, w = m.shape
    et = np.zeros((h, w), int)
    tam = [0]
    n = 0
    for y0, x0 in zip(*np.nonzero(m)):
        if et[y0, x0]:
            continue
        n += 1
        et[y0, x0] = n
        pila, t = [(y0, x0)], 0
        while pila:
            y, x = pila.pop()
            t += 1
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < h and 0 <= xx < w and m[yy, xx] and not et[yy, xx]:
                    et[yy, xx] = n
                    pila.append((yy, xx))
        tam.append(t)
    return et, np.array(tam)
