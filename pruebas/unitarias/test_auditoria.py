# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import json
import os
from datetime import datetime

import pytest

pytest.importorskip("cryptography")
pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

from huellas import cifrado, config  # noqa: E402
from huellas.base import auditoria  # noqa: E402
from huellas.base.modelos import Base  # noqa: E402
from huellas.base.repositorio import Repositorio  # noqa: E402


def _repo(tmp_path, cif=None, nombre="a"):
    r = Repositorio(config.defecto(), url=f"sqlite:///{tmp_path}/{nombre}.sqlite", almacen=tmp_path / "alm",
                    usuario="prueba", cifrador=cif).crear()
    for k in range(5):
        r.auditar("prueba", {"k": k, "texto": "ñandú"})
    return r


def _sin_triggers(r):
    with r.motor.begin() as c:
        c.execute(text("DROP TRIGGER auditoria_sin_cambios"))
        c.execute(text("DROP TRIGGER auditoria_sin_borrar"))


def test_cadena_integra_y_triggers(tmp_path):
    r = _repo(tmp_path, cifrado.Cifrador(os.urandom(32)))
    v = r.verificar_auditoria()
    assert v["integra"] and v["registros"] == v["verificados"] == 5 and v["ultimo_sello"].startswith("m1:")
    with pytest.raises(DBAPIError, match="no se modifica"):
        with r.motor.begin() as c:
            c.execute(text("UPDATE auditoria SET usuario = 'otro' WHERE id = 2"))
    with pytest.raises(DBAPIError, match="no se borra"):
        with r.motor.begin() as c:
            c.execute(text("DELETE FROM auditoria WHERE id = 5"))
    assert r.auditoria(cantidad=2)[0]["detalle"] == {"k": 4, "texto": "ñandú"}


@pytest.mark.parametrize("ataque", ["modificar", "borrar_medio", "borrar_final", "insertar", "rehacer_sin_clave"])
def test_alteraciones_detectadas(tmp_path, ataque):
    r = _repo(tmp_path, cifrado.Cifrador(os.urandom(32)))
    _sin_triggers(r)
    with r.motor.begin() as c:
        if ataque == "modificar":
            c.execute(text("""UPDATE auditoria SET detalle = '{"k": 99}' WHERE id = 3"""))
        elif ataque == "borrar_medio":
            c.execute(text("DELETE FROM auditoria WHERE id = 2"))
        elif ataque == "borrar_final":
            c.execute(text("DELETE FROM auditoria WHERE id = 5"))
        elif ataque == "insertar":
            c.execute(text("INSERT INTO auditoria (id, fecha, usuario, accion, detalle, sello) "
                           "VALUES (3, '2026-01-01 00:00:00', 'x', 'x', '{}', 'm1:00:00') ON CONFLICT DO NOTHING"))
            c.execute(text("UPDATE auditoria SET usuario = 'intruso' WHERE id = 3"))
        else:   # quien no tiene la clave rehace toda la cadena con sellos SHA-256 y actualiza la cabecera
            filas = c.execute(text("SELECT id, fecha, usuario, accion, detalle FROM auditoria ORDER BY id")).all()
            previo = ""
            for id_, fecha, usuario, accion, detalle in filas:
                f = datetime.fromisoformat(str(fecha))
                previo = auditoria.sellar(None, previo, id_, f, usuario, "falsa" if id_ == 2 else accion, detalle)
                c.execute(text("UPDATE auditoria SET sello = :s, accion = :a WHERE id = :i"),
                          {"s": previo, "a": "falsa" if id_ == 2 else accion, "i": id_})
            c.execute(text("UPDATE auditoria_cabeza SET ultimo_sello = :s"), {"s": previo})
    v = r.verificar_auditoria()
    assert not v["integra"] and v["errores"], ataque


def test_sin_clave_detecta_cambios_accidentales(tmp_path):
    r = _repo(tmp_path, None)
    assert r.verificar_auditoria()["sellados_sin_clave"] == 5 and r.verificar_auditoria()["integra"]
    _sin_triggers(r)
    with r.motor.begin() as c:
        c.execute(text("UPDATE auditoria SET accion = 'otra' WHERE id = 1"))
    assert not r.verificar_auditoria()["integra"]


def test_migra_una_base_vieja(tmp_path):
    url = f"sqlite:///{tmp_path}/vieja.sqlite"
    motor = create_engine(url)
    Base.metadata.create_all(motor)
    with motor.begin() as c:                      # el esquema anterior: sin sello ni cabecera
        c.execute(text("DROP TABLE auditoria_cabeza"))
        c.execute(text("ALTER TABLE auditoria DROP COLUMN sello"))
        for k in range(3):
            c.execute(text("INSERT INTO auditoria (fecha, usuario, accion, detalle) VALUES (:f, 'viejo', 'enrolamiento', :d)"),
                      {"f": f"2026-12-0{k + 1} 10:00:00.123456", "d": json.dumps({"k": k})})
    cif = cifrado.Cifrador(os.urandom(32))
    r = Repositorio(config.defecto(), url=url, almacen=tmp_path / "alm", cifrador=cif).crear()
    r.auditar("nuevo", {})
    v = r.verificar_auditoria()
    assert v["integra"] and v["registros"] == v["verificados"] == 4
    assert Repositorio(config.defecto(), url=url, almacen=tmp_path / "alm", cifrador=cif).crear()  # idempotente


def test_cambio_de_clave(tmp_path):
    vieja, nueva = os.urandom(32), os.urandom(32)
    r = _repo(tmp_path, cifrado.Cifrador(vieja), "k")
    r2 = Repositorio(config.defecto(), url=r.url, almacen=tmp_path / "alm", cifrador=cifrado.Cifrador(nueva)).crear()
    r2.auditar("despues", {})
    v = r2.verificar_auditoria()
    assert v["integra"] and v["sin_clave"] == 5 and v["verificados"] == 1
    r3 = Repositorio(config.defecto(), url=r.url, almacen=tmp_path / "alm",
                     cifrador=cifrado.Cifrador(nueva, [vieja])).crear()
    assert r3.verificar_auditoria()["verificados"] == 6


def test_cifrar_vuelve_a_sellar_la_auditoria(tmp_path, monkeypatch):
    r = _repo(tmp_path, None, "p")
    assert r.verificar_auditoria()["sellados_sin_clave"] == 5
    clave = tmp_path / "clave"
    cifrado.crear_archivo_clave(clave)
    monkeypatch.setenv("HUELLAS_CLAVE_ARCHIVO", str(clave))
    r2 = Repositorio(config.defecto(), url=r.url, almacen=tmp_path / "alm").crear()
    assert not r2.verificar_auditoria()["integra"]           # con clave, los sellos sin clave no alcanzan
    assert r2.cifrar_todo()["auditoria_resellada"] == 6
    v = r2.verificar_auditoria()
    assert v["integra"] and v["verificados"] == 6 and v["sellados_sin_clave"] == 0
    with pytest.raises(DBAPIError):                         # los triggers volvieron
        with r2.motor.begin() as c:
            c.execute(text("DELETE FROM auditoria"))
    # cambio de clave: con la anterior disponible, queda todo sellado con la nueva
    nueva = tmp_path / "nueva"
    cifrado.crear_archivo_clave(nueva)
    monkeypatch.setenv("HUELLAS_CLAVE_ARCHIVO", str(nueva))
    monkeypatch.setenv("HUELLAS_CLAVE_ANTERIOR_ARCHIVO", str(clave))
    Repositorio(config.defecto(), url=r.url, almacen=tmp_path / "alm").crear().cifrar_todo()
    monkeypatch.delenv("HUELLAS_CLAVE_ANTERIOR_ARCHIVO")
    v = Repositorio(config.defecto(), url=r.url, almacen=tmp_path / "alm").crear().verificar_auditoria()
    assert v["integra"] and v["verificados"] == 7 and v["sin_clave"] == 0


def test_no_cifra_sobre_una_auditoria_alterada(tmp_path, monkeypatch):
    r = _repo(tmp_path, None, "q")
    _sin_triggers(r)
    with r.motor.begin() as c:
        c.execute(text("UPDATE auditoria SET usuario = 'otro' WHERE id = 2"))
    clave = tmp_path / "clave"
    cifrado.crear_archivo_clave(clave)
    monkeypatch.setenv("HUELLAS_CLAVE_ARCHIVO", str(clave))
    with pytest.raises(cifrado.ErrorCifrado, match="auditoría"):
        Repositorio(config.defecto(), url=r.url, almacen=tmp_path / "alm").crear().cifrar_todo()
