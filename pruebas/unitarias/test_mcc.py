# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import numpy as np

from huellas import comparacion, config, mcc


def _azar(n, semilla):
    rng = np.random.default_rng(semilla)
    return np.c_[rng.uniform(30, 270, n), rng.uniform(30, 350, n), rng.uniform(0, 2 * np.pi, n)]


def _mover(A, g, tx, ty):
    c, s = math.cos(g), math.sin(g)
    return np.c_[c * A[:, 0] - s * A[:, 1] + tx, s * A[:, 0] + c * A[:, 1] + ty, (A[:, 2] + g) % (2 * np.pi)]


def test_cilindros_invariantes_a_giro_y_traslacion():
    A = _azar(35, 1)
    CA, CB = mcc.cilindros(A), mcc.cilindros(_mover(A, 0.7, 40, -15))
    assert CA.valido.sum() > 25
    assert np.allclose(CA.valores, CB.valores, atol=1e-6)


def test_valores_en_rango():
    C = mcc.cilindros(_azar(30, 2))
    assert C.valores.min() >= 0 and C.valores.max() <= 1
    assert C.valores.shape == (30, 16 * 16 * 6)


def test_puntajes_genuino_e_impostor():
    A = _azar(40, 3)
    B = _mover(A, -0.4, 10, 30) + np.c_[np.random.default_rng(4).normal(0, 1.5, (40, 2)), np.zeros(40)]
    assert mcc.comparar_arreglos(A, B)[0] > 0.7
    assert mcc.comparar_arreglos(A, _azar(40, 5))[0] < 0.2


def test_erf():
    for x in (-2.0, -0.3, 0.0, 0.5, 1.7):
        assert abs(mcc._erf(x) - math.erf(x)) < 1e-6


def test_comparador_segun_configuracion():
    cfg = config.defecto()
    A = [tuple(f) + ("terminacion",) for f in _azar(30, 6)]
    for metodo in ("anclas", "mcc", "fusion"):
        cfg["comparacion"]["metodo"] = metodo
        r = comparacion.comparador(cfg)(A, A)
        assert r.puntaje > 0.9 and r.emparejadas >= 4
