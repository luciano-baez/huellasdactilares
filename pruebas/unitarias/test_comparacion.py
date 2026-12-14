# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import numpy as np
import pytest

from huellas import comparacion, evaluacion
from huellas.plantilla import Minucia


def _al_azar(n, semilla):
    rng = np.random.default_rng(semilla)
    return [Minucia(int(rng.integers(30, 270)), int(rng.integers(30, 350)), float(rng.uniform(0, 2 * math.pi)),
                    "terminacion" if rng.random() < 0.6 else "bifurcacion") for _ in range(n)]


def _mover(M, giro, tx, ty, ruido=0.0, semilla=0):
    rng = np.random.default_rng(semilla)
    c, s = math.cos(giro), math.sin(giro)
    return [Minucia(int(round(c * m.x - s * m.y + tx + rng.normal(0, ruido))),
                    int(round(s * m.x + c * m.y + ty + rng.normal(0, ruido))), m.angulo + giro, m.tipo) for m in M]


def test_la_misma_plantilla_girada_y_desplazada():
    A = _al_azar(40, 1)
    B = _mover(A, math.radians(20), 15, -10, ruido=1.0)
    r = comparacion.comparar(A, B)
    assert r.emparejadas >= 36 and r.puntaje > 0.8
    assert math.degrees(r.transformacion[0]) == pytest.approx(20, abs=2)


def test_plantillas_distintas_dan_puntaje_bajo():
    r = comparacion.comparar(_al_azar(40, 1), _al_azar(40, 2))
    assert r.puntaje < 0.25


def test_giro_fuera_de_rango_no_se_acepta():
    A = _al_azar(30, 3)
    B = _mover(A, math.radians(120), 0, 0)
    assert comparacion.comparar(A, B, giro_max_grados=60).puntaje < 0.3
    assert comparacion.comparar(A, B, giro_max_grados=180).puntaje > 0.8


def test_pocas_minucias():
    assert comparacion.comparar(_al_azar(2, 1), _al_azar(40, 2)).puntaje == 0.0


def test_tasas_y_eer():
    gen = [0.6, 0.7, 0.8, 0.3]
    imp = [0.1, 0.2, 0.35, 0.05]
    u, fmr, fnmr = evaluacion.tasas(gen, imp)
    e, _ = evaluacion.eer(u, fmr, fnmr)
    assert e == pytest.approx(0.25)
    assert evaluacion.resumen([0.9, 0.8], [0.1, 0.2])["eer"] == 0.0


def test_protocolo_fvc():
    g = evaluacion.agrupar_por_dedo(["101_2", "101_1", "102_1", "102_2", "103_1", "103_2", "x"])
    gen, imp = evaluacion.pares_protocolo(g)
    assert g["101"] == ["101_1", "101_2"] and len(gen) == 3 and len(imp) == 3


def test_estructura_local_no_cambia_al_girar():
    A = _al_azar(20, 4)
    B = _mover(A, math.radians(35), 40, -25)
    a, _ = comparacion._arreglo(A)
    b, _ = comparacion._arreglo(B)
    sim = comparacion.similitud_local(comparacion.estructura_local(a), comparacion.estructura_local(b), tol_dist=2.0)
    assert (np.diag(sim) >= 5).all()


def test_consolidacion_baja_las_coincidencias_casuales():
    A, B = _al_azar(40, 5), _al_azar(40, 6)
    sin = comparacion.comparar(A, B, vecinos=0)
    con = comparacion.comparar(A, B, vecinos=6, apoyo_minimo=1)
    assert con.emparejadas <= sin.emparejadas
    C = _mover(A, math.radians(10), 5, 5, ruido=1.0)
    assert comparacion.comparar(A, C, vecinos=6, apoyo_minimo=1).puntaje > 0.8


def test_zona_util():
    from huellas.minucias import zona_util
    m = np.ones((40, 40), bool)
    q = np.ones((40, 40))
    q[:, :20] = 0.1
    z = zona_util(m, q, 0.5)
    assert not z[:, :15].any() and z[:, 25:].all()
    assert zona_util(m, q, 0.0).all()
