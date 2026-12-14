# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math
import struct

import pytest

from huellas import cli, comparacion, config, iso
from huellas.plantilla import Minucia, Plantilla, Singular


def _plantilla():
    return Plantilla(ancho=388, alto=374, calidad=77, ppp=500,
                     minucias=[Minucia(10, 20, 0.0, "terminacion", 0.8), Minucia(200, 30, math.pi / 2, "bifurcacion", 0.5),
                               Minucia(387, 373, 5.0, "terminacion", 0.004)],
                     singulares=[Singular("nucleo", 150.4, 180.0), Singular("delta", 90.0, 300.0)])


def test_estructura_del_registro():
    d = iso.escribir(_plantilla(), dedo=2)
    assert d[:8] == b"FMR\x00 20\x00"
    largo, _, ancho, alto, rx, ry, vistas, _ = struct.unpack(">IHHHHHBB", d[8:24])
    assert (largo, ancho, alto, rx, ry, vistas) == (len(d), 388, 374, 197, 197, 1)
    assert d[24:28] == bytes([2, 0, 77, 3])                # dedo, vista/impresión, calidad, minucias
    assert len(d) == 24 + 4 + 3 * 6 + 2
    a, b, ang, q = struct.unpack(">HHBB", d[28:34])        # la primera, ordenadas por y: (10, 20)
    assert a >> 14 == 1 and a & 0x3FFF == 10 and b == 20 and q == 80
    assert ang == 128                                      # terminación hacia +x: hacia adentro es π
    a, b, ang, q = struct.unpack(">HHBB", d[34:40])
    assert a >> 14 == 2 and ang == 192                     # bifurcación hacia abajo (horario): 270° antihorario


def test_ida_y_vuelta():
    p = _plantilla()
    q, dedo = iso.leer(iso.escribir(p, dedo=7, singulares=True))
    assert dedo == 7 and (q.ancho, q.alto, q.calidad, q.ppp) == (388, 374, 77, 500)
    for m, n in zip(sorted(p.minucias, key=lambda m: (m.y, m.x)), q.minucias):
        assert (m.x, m.y, m.tipo) == (n.x, n.y, n.tipo)
        assert abs((m.angulo - n.angulo + math.pi) % (2 * math.pi) - math.pi) <= iso.UNIDAD / 2 + 1e-9
    assert q.minucias[-1].calidad == 0.01                  # la calidad mínima de la norma es 1
    assert [(s.tipo, round(s.x), s.y) for s in q.singulares] == [("nucleo", 150, 180), ("delta", 90, 300)]


def test_rechaza_lo_que_no_es_iso():
    with pytest.raises(iso.ErrorISO):
        iso.leer(b"hola" * 10)
    d = iso.escribir(_plantilla())
    with pytest.raises(iso.ErrorISO):
        iso.leer(d[:-1])
    with pytest.raises(iso.ErrorISO):
        iso.escribir(_plantilla(), dedo=11)


def test_mas_de_255_minucias_se_quedan_las_mejores():
    p = Plantilla(ancho=500, alto=500, minucias=[Minucia(k % 500, k // 2, 1.0, "terminacion", k / 300) for k in range(300)])
    q, _ = iso.leer(iso.escribir(p))
    assert len(q.minucias) == 255 and min(m.calidad for m in q.minucias) >= 0.15


def test_cli_exportar_importar_y_comparar(tmp_path):
    d = tmp_path / "s"
    cli.main(["generar", "-o", str(d), "--dedos", "1", "--impresiones", "2", "--semilla", "5", "--dificultad", "0.2"])
    cli.main(["exportar", str(d / "d001_1.png"), "-o", str(tmp_path / "a.fmr"), "--dedo", "3", "--singulares"])
    cli.main(["importar", str(tmp_path / "a.fmr"), "-o", str(tmp_path / "a.json")])
    q = Plantilla.cargar(tmp_path / "a.json")
    p, _ = cli._plantilla_de(d / "d001_1.png", config.defecto())
    assert len(q.minucias) == len(p.minucias)
    # la plantilla ISO compara contra la original casi como la original contra sí misma
    cmp = comparacion.comparador(config.defecto())
    assert cmp(q.minucias, p.minucias).puntaje > 0.8 * cmp(p.minucias, p.minucias).puntaje
    cli.main(["comparar", str(tmp_path / "a.fmr"), str(d / "d001_2.png")])
