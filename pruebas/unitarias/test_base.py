# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import json
import os

import numpy as np
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import select, update  # noqa: E402

from huellas import buscador, cli, config  # noqa: E402
from huellas.base.modelos import Auditoria, Base, PlantillaGuardada  # noqa: E402
from huellas.base.repositorio import ErrorEnrolamiento, Repositorio  # noqa: E402
from huellas.plantilla import Minucia, Plantilla  # noqa: E402


@pytest.fixture(scope="module")
def sint(tmp_path_factory):
    d = tmp_path_factory.mktemp("sint")
    cli.main(["generar", "-o", str(d), "--dedos", "4", "--impresiones", "2", "--semilla", "17", "--dificultad", "0.2"])
    return d


# Con HUELLAS_DB_PRUEBA=mariadb+pymysql://... las pruebas usan esa base (se borran sus tablas en cada prueba).
URL_EXTERNA = os.environ.get("HUELLAS_DB_PRUEBA")


def _url(tmp_path, nombre):
    return URL_EXTERNA or f"sqlite:///{tmp_path}/{nombre}.sqlite"


def _limpio(r):
    if URL_EXTERNA:
        Base.metadata.drop_all(r.motor)
    return r.crear()


@pytest.fixture
def repo(tmp_path, sint):
    r = _limpio(Repositorio(config.defecto(), url=_url(tmp_path, "h"), almacen=tmp_path / "alm", usuario="prueba"))
    for k in range(1, 5):
        r.enrolar(sint / f"d00{k}_1.png", f"p{k}", dedo=2)
    return r


def test_enrolar_y_estado(repo, sint, tmp_path):
    e = repo.estado()
    assert e["personas"] == 4 and e["impresiones"] == 4 and e["plantillas_vigentes"] == 4
    assert e["plantillas_desactualizadas"] == 0
    assert len(list((tmp_path / "alm").rglob("*.png"))) == 4
    with pytest.raises(ErrorEnrolamiento):
        repo.enrolar(sint / "d001_1.png", "p1")          # la misma imagen dos veces


def test_buscar_y_verificar(repo, sint):
    r = repo.buscar(sint / "d003_2.png", n=4, penetracion=1.0)
    assert r["candidatos"][0]["persona"] == "p3"
    v = repo.verificar(sint / "d002_2.png", "p2")
    assert v["decision"] == "coincide"
    v = repo.verificar(sint / "d002_2.png", "p4")
    assert v["decision"] == "no_coincide"
    assert repo.estado()["busquedas"] == 3
    # la nueva impresión entra al buscador sin recargarlo
    repo.enrolar(sint / "d003_2.png", "p3")
    assert len(repo.buscador()) == 5


def test_reprocesar_y_auditoria(repo):
    with repo.sesion() as s:
        s.execute(update(PlantillaGuardada).values(algoritmo="clasico-0.0.1"))
        s.commit()
    assert repo.estado()["plantillas_desactualizadas"] == 4
    assert len(repo.reprocesar()) == 4
    e = repo.estado()
    assert e["plantillas_desactualizadas"] == 0 and e["plantillas_vigentes"] == 4
    with repo.sesion() as s:
        assert s.scalar(select(PlantillaGuardada).where(PlantillaGuardada.vigente.is_(False))) is not None
        acciones = [a.accion for a in s.scalars(select(Auditoria))]
    assert acciones.count("enrolamiento") == 4 and "reprocesamiento" in acciones
    assert repo.borrar_persona("p1") == 1
    assert repo.estado()["personas"] == 3


def test_buscador_en_memoria():
    rng = np.random.default_rng(3)

    def azar():
        return [Minucia(int(rng.integers(30, 270)), int(rng.integers(30, 350)), float(rng.uniform(0, 6.28)), "terminacion")
                for _ in range(35)]
    b = buscador.Buscador(config.defecto())
    galeria = {k: Plantilla(300, 380, minucias=azar()) for k in range(30)}
    for k, p in galeria.items():
        b.agregar(k, f"p{k}", 0, p)
    consulta = galeria[17]
    pre = b.preseleccion(consulta)
    assert max(pre, key=pre.get) == 17
    c = b.buscar(consulta, n=3, penetracion=0.1)
    assert c[0].impresion == 17 and len(c) == 3
    b.quitar(17)
    assert all(x.impresion != 17 for x in b.buscar(consulta, n=5))


def test_cli_base(tmp_path, sint):
    url = _url(tmp_path, "c")
    _limpio(Repositorio(config.defecto(), url=url, almacen=tmp_path / "a"))
    base = ["--base", url, "--almacen", str(tmp_path / "a")]
    cli.main(["enrolar", str(sint), "--persona-de-nombre", "--prefijo", "s-"] + base)
    cli.main(["base", "estado"] + base)
    cli.main(["buscar", str(sint / "d002_2.png"), "-n", "2"] + base)
    r = Repositorio(config.defecto(), url=url, almacen=tmp_path / "a")
    e = r.estado()
    assert e["personas"] == 4 and e["impresiones"] == 8 and e["busquedas"] == 1
    assert json.loads(r.plantillas_vigentes("s-d001")[0][3].a_json())["formato"] == "huellas-plantilla"


def test_edicion_manual(repo, sint):
    from huellas.plantilla import Plantilla
    imp = repo.plantillas_vigentes("p1")[0]
    i, p = imp[0], imp[3]
    repo.buscador()                                   # la galería en memoria tiene que enterarse de la edición
    lista = [{"x": m.x, "y": m.y, "angulo": m.angulo, "tipo": m.tipo} for m in p.minucias[2:]]
    lista.append({"x": 10, "y": 12, "angulo": 1.0, "tipo": "bifurcacion"})
    r = repo.editar_minucias(i, lista)
    assert r["edicion"]["agregadas"] == 1 and r["edicion"]["quitadas"] == 2 and r["edicion"]["editor"] == "prueba"
    vig = repo.impresion(i)
    assert vig["plantilla"].manual and len(vig["plantilla"].minucias) == len(lista)
    assert vig["plantilla"].minucias_red == p.minucias_red and vig["plantilla"].calidad == p.calidad
    assert len(repo._buscador.entradas[i].plantilla.minucias) == len(lista)
    e = repo.estado()
    assert e["plantillas_manuales"] == 1 and e["plantillas_desactualizadas"] == 0
    # reprocesar no pisa la edición salvo que se pida
    assert repo.reprocesar(todas=True) == [k for k, *_ in repo.plantillas_vigentes() if k != i]
    assert repo.impresion(i)["plantilla"].manual
    # volver a la plantilla automática
    automatica = next(h["id"] for h in vig["historial"] if not h["vigente"])
    repo.restaurar_plantilla(i, automatica)
    assert not repo.impresion(i)["plantilla"].manual
    assert not repo.buscador().entradas[i].plantilla.manual
    with pytest.raises(ValueError):
        Plantilla.de_dict(p.a_dict()).con_minucias([{"x": 5000, "y": 1, "angulo": 0, "tipo": "terminacion"}])
    with pytest.raises(KeyError):
        repo.editar_minucias(99999, lista)
