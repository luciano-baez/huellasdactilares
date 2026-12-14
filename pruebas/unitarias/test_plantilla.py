# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import pytest

from huellas.plantilla import Minucia, Plantilla, Singular


def test_ida_y_vuelta_json(tmp_path):
    p = Plantilla(ancho=300, alto=380, clase="verticilo", calidad=70,
                  minucias=[Minucia(10, 20, 7.0, "terminacion", 0.5), Minucia(5, 3, 1.0, "bifurcacion")],
                  singulares=[Singular("nucleo", 150.0, 140.0)])
    ruta = tmp_path / "p.json"
    p.guardar(ruta)
    q = Plantilla.cargar(ruta)
    assert [(m.x, m.y, m.tipo) for m in q.minucias] == [(5, 3, "bifurcacion"), (10, 20, "terminacion")]
    assert q.minucias[1].angulo == pytest.approx(7.0 - 2 * math.pi, abs=1e-4)
    assert q.clase == "verticilo" and q.singulares[0].tipo == "nucleo"


def test_tipo_invalido():
    with pytest.raises(ValueError):
        Minucia(1, 1, 0.0, "islote")
