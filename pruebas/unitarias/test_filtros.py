# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import numpy as np

from huellas import filtros


def test_promedio_igual_al_calculo_directo():
    rng = np.random.default_rng(0)
    a = rng.random((20, 25))
    r = 2
    p = np.pad(a, r, mode="edge")
    directo = np.array([[p[y:y + 5, x:x + 5].mean() for x in range(25)] for y in range(20)])
    assert np.allclose(filtros.promedio(a, r), directo)


def test_gauss_conserva_la_media_de_una_constante():
    assert np.allclose(filtros.gauss(np.full((15, 15), 3.0), 1.5), 3.0)


def test_gabor_tiene_media_cero_y_responde_a_su_orientacion():
    th, per = math.radians(30), 9.0
    g = filtros.gabor(th, per, 25)
    assert abs(g.mean()) < 1e-12
    y, x = np.mgrid[0:60, 0:60]
    a_traves = -x * math.sin(th) + y * math.cos(th)
    onda = np.cos(2 * math.pi * a_traves / per)
    conv = filtros.ConvolucionFFT(onda, 25)
    propia = np.abs(conv(g)[20:40, 20:40]).mean()
    cruzada = np.abs(conv(filtros.gabor(th + math.pi / 2, per, 25))[20:40, 20:40]).mean()
    assert propia > 5 * cruzada


def test_lejos_del_borde():
    m = np.zeros((20, 20), bool)
    m[5:15, 5:15] = True
    lejos = filtros.lejos_del_borde(m, 2)
    assert lejos[7:13, 7:13].all() and not lejos[6, 10] and lejos.sum() == 36
