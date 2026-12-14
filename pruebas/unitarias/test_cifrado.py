# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import os

import numpy as np
import pytest

pytest.importorskip("cryptography")
pytest.importorskip("sqlalchemy")

from huellas import cifrado, cli, config  # noqa: E402
from huellas import imagen as io  # noqa: E402
from huellas.base.modelos import Imagen, MinuciaGuardada, PlantillaGuardada  # noqa: E402
from huellas.base.repositorio import Repositorio  # noqa: E402
from sqlalchemy import func, select, update  # noqa: E402


@pytest.fixture(scope="module")
def sint(tmp_path_factory):
    d = tmp_path_factory.mktemp("sint_cif")
    cli.main(["generar", "-o", str(d), "--dedos", "3", "--impresiones", "2", "--semilla", "29", "--dificultad", "0.2"])
    return d


def _cif():
    return cifrado.Cifrador(os.urandom(32))


def test_cifrador():
    c = _cif()
    b = c.cifrar(b"minucias", "plantilla:abc")
    assert cifrado.es_cifrado(b) and b"minucias" not in b
    assert c.descifrar(b, "plantilla:abc") == b"minucias"
    with pytest.raises(cifrado.ErrorCifrado):
        c.descifrar(b, "plantilla:otra")                    # el contexto liga el dato a su impresión
    alterado = bytearray(b)
    alterado[-1] ^= 1
    with pytest.raises(cifrado.ErrorCifrado):
        c.descifrar(bytes(alterado), "plantilla:abc")
    with pytest.raises(cifrado.ErrorCifrado):
        _cif().descifrar(b, "plantilla:abc")               # otra clave
    t = c.cifrar_texto("{}", "x")
    assert cifrado.es_texto_cifrado(t) and c.texto_es_actual(t) and c.descifrar_texto(t, "x") == "{}"


def test_archivo_de_clave(tmp_path):
    r = cifrado.crear_archivo_clave(tmp_path / "clave")
    assert oct(r.stat().st_mode & 0o777) == "0o600" and len(cifrado.leer_archivo_clave(r)) == 32
    with pytest.raises(FileExistsError):
        cifrado.crear_archivo_clave(r)
    os.chmod(r, 0o644)
    with pytest.raises(cifrado.ErrorCifrado, match="chmod 600"):
        cifrado.leer_archivo_clave(r)


def test_base_cifrada(tmp_path, sint):
    c = _cif()
    repo = Repositorio(config.defecto(), url=f"sqlite:///{tmp_path}/c.sqlite", almacen=tmp_path / "alm", cifrador=c).crear()
    ids = [repo.enrolar(sint / f"d00{k}_1.png", f"p{k}") for k in (1, 2, 3)]
    with repo.sesion() as s:
        assert all(d.startswith("cif1:") for d in s.scalars(select(PlantillaGuardada.datos)))
        assert s.scalar(select(func.count()).select_from(MinuciaGuardada)) == 0
        rel = s.scalar(select(Imagen.ruta).where(Imagen.impresion_id == ids[0]))
    original = (sint / "d001_1.png").read_bytes()
    guardado = (tmp_path / "alm" / rel).read_bytes()
    assert cifrado.es_cifrado(guardado) and original[:64] not in guardado
    assert np.array_equal(repo.imagen(repo.impresion(ids[0])["imagen"]), io.leer(sint / "d001_1.png"))
    assert repo.buscar(sint / "d002_2.png", n=3, penetracion=1)["candidatos"][0]["persona"] == "p2"
    assert repo.estado()["plantillas_sin_cifrar"] == 0
    # una plantilla cifrada copiada sobre otra impresión no se descifra
    with repo.sesion() as s:
        datos = s.scalar(select(PlantillaGuardada.datos).where(PlantillaGuardada.impresion_id == ids[0]))
        s.execute(update(PlantillaGuardada).where(PlantillaGuardada.impresion_id == ids[1]).values(datos=datos))
        s.commit()
    with pytest.raises(cifrado.ErrorCifrado):
        repo.impresion(ids[1])
    # sin la clave no se lee
    sin = Repositorio(config.defecto(), url=f"sqlite:///{tmp_path}/c.sqlite", almacen=tmp_path / "alm", cifrador=None)
    with pytest.raises(cifrado.ErrorCifrado, match="falta la clave"):
        sin.plantillas_vigentes()


def test_migrar_y_cambiar_la_clave(tmp_path, sint, monkeypatch):
    url, alm = f"sqlite:///{tmp_path}/m.sqlite", tmp_path / "alm"
    plano = Repositorio(config.defecto(), url=url, almacen=alm, cifrador=None).crear()
    for k in (1, 2):
        plano.enrolar(sint / f"d00{k}_1.png", f"p{k}")
    assert plano.estado()["plantillas_sin_cifrar"] == 2 and plano.estado()["minucias_en_claro"] > 0
    vieja, nueva = tmp_path / "vieja", tmp_path / "nueva"
    cifrado.crear_archivo_clave(vieja)
    cifrado.crear_archivo_clave(nueva)
    monkeypatch.setenv("HUELLAS_CLAVE_ARCHIVO", str(vieja))
    r1 = Repositorio(config.defecto(), url=url, almacen=alm)
    d = r1.cifrar_todo()
    assert (d["imagenes"], d["plantillas"]) == (2, 2) and d["minucias_borradas"] > 0
    e = r1.estado()
    assert e["plantillas_sin_cifrar"] == 0 and e["minucias_en_claro"] == 0 and e["cifrado"] == r1.cifrador.id_hex
    assert r1.cifrar_todo()["plantillas"] == 0                     # ya estaba todo con esta clave
    # cambio de clave: la anterior solo para leer
    monkeypatch.setenv("HUELLAS_CLAVE_ARCHIVO", str(nueva))
    monkeypatch.setenv("HUELLAS_CLAVE_ANTERIOR_ARCHIVO", str(vieja))
    r2 = Repositorio(config.defecto(), url=url, almacen=alm)
    assert (r2.cifrar_todo()["imagenes"], 2) == (2, 2)
    monkeypatch.delenv("HUELLAS_CLAVE_ANTERIOR_ARCHIVO")
    r3 = Repositorio(config.defecto(), url=url, almacen=alm)
    assert r3.buscar(sint / "d001_2.png", n=2, penetracion=1)["candidatos"][0]["persona"] == "p1"
    assert r3.reprocesar(todas=True)                                   # reprocesa desde la imagen cifrada
    monkeypatch.setenv("HUELLAS_CLAVE_ARCHIVO", str(vieja))
    with pytest.raises(cifrado.ErrorCifrado, match="otra clave"):
        Repositorio(config.defecto(), url=url, almacen=alm).plantillas_vigentes()
