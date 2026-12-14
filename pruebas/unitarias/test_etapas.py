# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import numpy as np

from huellas.frecuencia import frecuencia
from huellas.normalizacion import normalizar
from huellas.orientacion import orientacion


def _ondas(th, per, n=120):
    y, x = np.mgrid[0:n, 0:n]
    return 0.5 + 0.4 * np.cos(2 * math.pi * (-x * math.sin(th) + y * math.cos(th)) / per)


def test_orientacion_y_periodo_de_ondas_conocidas():
    for grados, per in ((0, 8.0), (35, 10.0), (100, 12.0)):
        th = math.radians(grados)
        img = _ondas(th, per)
        m = np.ones(img.shape, bool)
        n = normalizar(img, m)
        est, coh = orientacion(n, m)
        c = est[40:80, 40:80]
        err = np.degrees(np.abs((c - th + math.pi / 2) % math.pi - math.pi / 2)).mean()
        assert err < 3, (grados, err)
        assert coh[40:80, 40:80].mean() > 0.8
        p = frecuencia(n, est, m)
        assert abs(np.median(p[30:90, 30:90]) - per) <= 1.0, (per, np.median(p))
