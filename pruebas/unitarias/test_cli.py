# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import json

from huellas import cli


def test_generar_procesar_y_medir(tmp_path):
    sint = tmp_path / "sint"
    cli.main(["generar", "-o", str(sint), "--dedos", "1", "--impresiones", "1", "--clase", "V", "--semilla", "5"])
    assert (sint / "d001_1.png").exists() and (sint / "d001_1_verdad.json").exists()
    cli.main(["procesar", str(sint / "d001_1.png"), "-o", str(tmp_path / "p"), "--ver"])
    assert (tmp_path / "p" / "plantilla.json").exists() and (tmp_path / "p" / "minucias_ver.png").exists()
    cli.main(["medir", str(sint)])
    res = json.loads((sint / "medicion.json").read_text())["resumen"]
    assert res["impresiones"] == 1 and res["f1"] > 0.4


def test_comparar_y_evaluar(tmp_path):
    sint = tmp_path / "sint"
    cli.main(["generar", "-o", str(sint), "--dedos", "3", "--impresiones", "2", "--semilla", "8", "--dificultad", "0.2"])
    cli.main(["comparar", str(sint / "d001_1.png"), str(sint / "d001_2.png"), "--ver", str(tmp_path / "c.png")])
    assert (tmp_path / "c.png").exists()
    cli.main(["evaluar", str(sint)])
    res = json.loads((sint / "evaluacion" / "resumen.json").read_text())
    assert res["genuinas"] == 3 and res["impostoras"] == 3 and res["eer"] <= 0.34
    assert (sint / "evaluacion" / "puntajes.csv").exists()
