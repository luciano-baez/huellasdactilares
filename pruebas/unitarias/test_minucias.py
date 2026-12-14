# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import numpy as np

from huellas.minucias import candidatas, direcciones, numero_de_cruces


def _dir(c):
    return math.degrees(c["angulo"]) % 360


def test_linea_horizontal_dos_terminaciones_hacia_afuera():
    esq = np.zeros((20, 40), bool)
    esq[10, 5:35] = True
    cn = numero_de_cruces(esq)
    c = direcciones(esq, cn, candidatas(esq, cn))
    assert [(m["x"], m["tipo"]) for m in c] == [(5, "terminacion"), (34, "terminacion")]
    izq, der = c
    assert abs(_dir(izq) - 180) < 1 and _dir(der) < 1


def test_bifurcacion_apunta_hacia_las_ramas():
    esq = np.zeros((40, 40), bool)
    esq[20, 2:20] = True                         # tronco desde la izquierda
    for k in range(15):                          # dos ramas hacia la derecha, arriba y abajo
        esq[20 - k, 20 + k] = True
        esq[20 + k, 20 + k] = True
    cn = numero_de_cruces(esq)
    bif = [m for m in direcciones(esq, cn, candidatas(esq, cn)) if m["tipo"] == "bifurcacion"]
    assert len(bif) == 1
    d = _dir(bif[0])
    assert min(d, 360 - d) < 15                 # hacia la derecha (0°)
