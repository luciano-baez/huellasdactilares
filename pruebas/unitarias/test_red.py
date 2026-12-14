# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import math

import numpy as np
import pytest

from huellas.red import datos


def test_objetivos():
    masc = np.zeros((100, 120), bool)
    masc[5:95, 5:115] = True
    mins = [{"x": 60, "y": 50, "angulo": 1.0, "tipo": "bifurcacion"}, {"x": 8, "y": 8, "angulo": 0.0, "tipo": "terminacion"}]
    t, valida, cerca = datos.objetivos(masc.shape, mins, masc)
    assert t.shape == (5, 100, 120)
    assert t[1, 50, 60] == pytest.approx(1.0) and t[2, 50, 60] == 1.0
    assert t[3, 50, 60] == pytest.approx(math.cos(1.0)) and t[4, 50, 60] == pytest.approx(math.sin(1.0))
    assert valida[50, 60] == 1 and valida[8, 8] == 0       # la verdad no existe cerca del borde
    assert cerca[50, 60] == 1 and cerca[8, 8] == 0


def test_espejo_conserva_las_direcciones(tmp_path):
    from huellas import cli
    cli.main(["generar", "-o", str(tmp_path), "--dedos", "1", "--impresiones", "1", "--semilla", "3"])
    ej = datos.cargar_carpetas([tmp_path])[0]
    rng = np.random.default_rng(0)
    for _ in range(4):
        x, t, v, c = datos.muestra(ej, rng, lado=128)
        assert x.shape == (1, 128, 128) and t.shape == (5, 128, 128)
        assert np.all(np.abs(x) <= 1.0)
        sel = c > 0
        if sel.any():
            assert np.allclose(t[3][sel] ** 2 + t[4][sel] ** 2, 1, atol=1e-4)


def test_rellenar():
    assert datos.rellenar(np.ones((13, 17))).shape == (16, 24)
    assert datos.rellenar(np.ones((2, 16, 8))).shape == (2, 16, 8)


def test_inferencia_si_hay_modelo():
    ort = pytest.importorskip("onnxruntime")  # noqa: F841
    from huellas.red import inferencia
    if not inferencia.MODELO_POR_DEFECTO.exists():
        pytest.skip("sin modelo entrenado")
    img = np.random.default_rng(0).uniform(0, 1, (120, 100))
    mins, cand, m = inferencia.extraer(img)
    assert m["minucia"].shape == (120, 100)
    assert all(0 <= c["x"] < 100 and 0 <= c["y"] < 120 for c in cand)


def test_plantilla_con_minucias_de_la_red_y_fusion():
    from huellas import comparacion, config
    from huellas.plantilla import Minucia, Plantilla
    rng = np.random.default_rng(7)
    mins = [Minucia(int(rng.integers(20, 280)), int(rng.integers(20, 360)), float(rng.uniform(0, 6.28)), "terminacion")
            for _ in range(30)]
    otras = [Minucia(int(rng.integers(20, 280)), int(rng.integers(20, 360)), float(rng.uniform(0, 6.28)), "bifurcacion")
             for _ in range(30)]
    p = Plantilla(300, 380, minucias=list(mins), minucias_red=list(otras))
    q = Plantilla.de_json(p.a_json())
    assert len(q.minucias_red) == 30 and "minucias_red" in p.a_dict()
    assert "minucias_red" not in Plantilla(300, 380, minucias=list(mins)).a_dict()
    cfg = config.defecto()
    sin_red = Plantilla(300, 380, minucias=list(mins))
    f = comparacion.comparador_plantillas(cfg)
    assert f(q, q).puntaje > 0.9
    # sin minucias de la red en alguna de las dos, se usa solo el puntaje clásico
    assert f(q, sin_red).puntaje == pytest.approx(comparacion.comparador(cfg)(q.minucias, sin_red.minucias).puntaje)


def test_fusion_solo_con_el_mismo_modelo():
    from huellas import comparacion, config
    from huellas.plantilla import Minucia, Plantilla
    rng = np.random.default_rng(9)

    def azar(n, tipo):
        return [Minucia(int(rng.integers(20, 280)), int(rng.integers(20, 360)), float(rng.uniform(0, 6.28)), tipo)
                for _ in range(n)]
    clasicas, red_a, red_b = azar(30, "terminacion"), azar(30, "bifurcacion"), azar(30, "bifurcacion")
    a = Plantilla(300, 380, minucias=clasicas, minucias_red=red_a, modelo_red="sha256:aaaa")
    b_mismo = Plantilla(300, 380, minucias=clasicas, minucias_red=red_b, modelo_red="sha256:aaaa")
    b_otro = Plantilla(300, 380, minucias=clasicas, minucias_red=red_b, modelo_red="sha256:bbbb")
    cfg = config.defecto()
    f = comparacion.comparador_plantillas(cfg)
    solo_clasico = comparacion.comparador(cfg)(clasicas, clasicas).puntaje
    assert f(a, b_otro).puntaje == pytest.approx(solo_clasico)            # modelos distintos: no se fusiona
    assert f(a, b_mismo).puntaje < solo_clasico - 0.2                      # mismo modelo: se promedia
    assert Plantilla.de_json(a.a_json()).modelo_red == "sha256:aaaa"


def test_id_modelo(tmp_path):
    from huellas.red import inferencia
    m = tmp_path / "m.onnx"
    m.write_bytes(b"uno")
    i1 = inferencia.id_modelo(m)
    assert i1.startswith("sha256:") and len(i1) == 7 + 16
    import os
    m.write_bytes(b"dos")
    os.utime(m, ns=(1, 10 ** 18))
    assert inferencia.id_modelo(m) != i1


def test_carpeta_de_trabajo_con_red(tmp_path):
    pytest.importorskip("onnxruntime")
    from huellas import cadena, cli, config
    from huellas.red import inferencia
    if not inferencia.MODELO_POR_DEFECTO.exists():
        pytest.skip("sin modelo entrenado")
    cli.main(["generar", "-o", str(tmp_path / "s"), "--dedos", "1", "--impresiones", "1", "--semilla", "5"])
    cfg = config.defecto()
    cfg["red"]["en_plantilla"] = True
    r = cadena.procesar_archivo(tmp_path / "s" / "d001_1.png", cfg)
    assert r["plantilla"].modelo_red == inferencia.id_modelo()
    cadena.guardar(r, tmp_path / "w")
    assert cadena.cargar(tmp_path / "w")["modelo_red"] == inferencia.id_modelo()
