# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))


@pytest.fixture(scope="session")
def impresion():
    """Una impresión sintética fija (presilla externa), compartida por las pruebas."""
    from huellas import sinteticas as S
    d = S.dedo(7, "E", semilla=7)
    return S.impresion(d, semilla=70, dificultad=0.3)


@pytest.fixture(scope="session")
def procesada(impresion):
    from huellas import cadena
    return cadena.procesar(impresion.imagen)
