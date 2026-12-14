# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""La salida actual coincide con los vectores de referencia (pruebas/referencia)."""
import json
import pathlib

import numpy as np
import pytest

from huellas import cadena, imagen as io

REF = pathlib.Path(__file__).resolve().parent.parent / "referencia"


@pytest.fixture(scope="module")
def actual():
    return cadena.procesar(io.leer(REF / "entrada.png"))


@pytest.fixture(scope="module")
def ref():
    return cadena.cargar(REF / "salida")


@pytest.mark.parametrize("campo,tol", [("normalizada", 1e-4), ("coherencia", 1e-4), ("periodo", 1e-3), ("realzada", 1e-3)])
def test_campos(actual, ref, campo, tol):
    assert np.abs(actual[campo] - ref[campo]).max() < tol


def test_orientacion(actual, ref):
    d = np.abs((actual["orientacion"] - ref["orientacion"] + np.pi / 2) % np.pi - np.pi / 2)
    assert d.max() < 1e-4


@pytest.mark.parametrize("campo", ["mascara", "binaria", "esqueleto"])
def test_binarias(actual, ref, campo):
    assert (actual[campo] != ref[campo]).mean() < 1e-3


def test_plantilla(actual):
    esperada = json.loads((REF / "salida" / "plantilla.json").read_text())
    obtenida = actual["plantilla"].a_dict()
    assert obtenida["minucias"] == esperada["minucias"]
    assert obtenida["clase"] == esperada["clase"]
