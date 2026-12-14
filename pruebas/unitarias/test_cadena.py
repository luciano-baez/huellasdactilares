# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

from huellas import cadena, config, evaluacion, filtros


def test_extraccion_sobre_sintetica(impresion, procesada):
    p = procesada["plantilla"]
    assert 20 < len(p.minucias) < 120
    lejos = filtros.lejos_del_borde(impresion.mascara, 14)
    det = [m for m in p.minucias if lejos[m.y, m.x]]
    m = evaluacion.extraccion(det, impresion.minucias)
    assert m["precision"] > 0.55 and m["exhaustividad"] > 0.55, m


def test_carpeta_de_trabajo_ida_y_vuelta(tmp_path, procesada):
    cadena.guardar(procesada, tmp_path)
    r = cadena.cargar(tmp_path)
    assert (r["mascara"] == procesada["mascara"]).all()
    assert (r["esqueleto"] == procesada["esqueleto"]).all()
    assert len(r["minucias"]) == len(procesada["minucias"])
    assert r["plantilla"].a_dict()["minucias"] == procesada["plantilla"].a_dict()["minucias"]


def test_ejecutar_una_etapa_reutiliza_lo_que_hay(impresion):
    cfg = config.defecto()
    r = {"imagen": impresion.imagen}
    assert cadena.ejecutar(r, "orientacion", cfg) == ["segmentar", "normalizar", "orientacion"]
    assert cadena.ejecutar(r, "frecuencia", cfg) == ["frecuencia"]
    assert cadena.ejecutar(r, "frecuencia", cfg) == []
