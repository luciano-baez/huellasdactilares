# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from huellas import cli, config  # noqa: E402
from huellas.servidor.api import crear_app  # noqa: E402


@pytest.fixture(scope="module")
def sint(tmp_path_factory):
    d = tmp_path_factory.mktemp("sint_api")
    cli.main(["generar", "-o", str(d), "--dedos", "3", "--impresiones", "2", "--semilla", "23", "--dificultad", "0.2"])
    return d


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.delenv("HUELLAS_API_CLAVE", raising=False)
    app = crear_app(config.defecto(), url=f"sqlite:///{tmp_path}/a.sqlite", almacen=tmp_path / "alm")
    return TestClient(app)


def _archivo(ruta):
    return {"archivo": (ruta.name, ruta.read_bytes(), "image/png")}


def test_web_y_estado(cliente):
    assert cliente.get("/", follow_redirects=False).status_code in (302, 307)
    r = cliente.get("/web/")
    assert r.status_code == 200 and "huellas" in r.text
    assert r.headers["cache-control"] == "no-cache"
    e = cliente.get("/api/estado").json()
    assert e["personas"] == 0 and e["comparacion"] == "mcc"


def test_procesar(cliente, sint):
    r = cliente.post("/api/procesar", files=_archivo(sint / "d001_1.png"))
    assert r.status_code == 200
    d = r.json()
    assert d["resumen"]["minucias"] > 10 and "minucias" in d["vistas"]
    assert d["vistas"]["minucias"].startswith("data:image/png;base64,")
    assert cliente.post("/api/procesar", files={"archivo": ("x.txt", b"hola", "text/plain")}).status_code == 415


def test_enrolar_buscar_verificar_y_baja(cliente, sint):
    for k in (1, 2, 3):
        r = cliente.post(f"/api/personas/p{k}/impresiones", files=_archivo(sint / f"d00{k}_1.png"), data={"dedo": "2"})
        assert r.status_code == 200, r.text
    assert cliente.post("/api/personas/p1/impresiones", files=_archivo(sint / "d001_1.png")).status_code == 409
    b = cliente.post("/api/buscar", files=_archivo(sint / "d002_2.png"), data={"n": "3", "penetracion": "1"}).json()
    assert b["candidatos"][0]["persona"] == "p2" and b["candidatos"][0]["vista"].startswith("data:image/png")
    v = cliente.post("/api/verificar", files=_archivo(sint / "d003_2.png"), data={"persona": "p3"}).json()
    assert v["decision"] == "coincide"
    lista = cliente.get("/api/personas").json()
    assert lista["total"] == 3
    imp = lista["personas"][0]["impresiones"][0]["id"]
    d = cliente.get(f"/api/impresiones/{imp}").json()
    assert d["plantilla"]["formato"] == "huellas-plantilla"
    f = cliente.get(f"/api/impresiones/{imp}/plantilla.fmr")
    assert f.status_code == 200 and f.content[:4] == b"FMR\x00" and f.content[24] == 2      # dedo 2
    img = cliente.get(f"/api/impresiones/{imp}/imagen.png?minucias=true")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert cliente.delete("/api/personas/p1").json()["impresiones_borradas"] == 1
    assert cliente.get("/api/estado").json()["personas"] == 2
    assert cliente.get("/api/impresiones/9999").status_code == 404


def test_clave_de_acceso(tmp_path, monkeypatch):
    monkeypatch.setenv("HUELLAS_API_CLAVE", "prueba-secreta")
    c = TestClient(crear_app(config.defecto(), url=f"sqlite:///{tmp_path}/k.sqlite", almacen=tmp_path / "alm"))
    assert c.get("/api/estado").status_code == 401
    assert c.get("/api/estado", headers={"X-Clave": "otra"}).status_code == 401
    assert c.get("/api/estado", headers={"X-Clave": "prueba-secreta"}).status_code == 200
    assert c.get("/web/").status_code == 200        # el front-end se sirve igual; pide la clave al usarlo


def test_minucias_editadas(cliente, sint):
    import json
    d = cliente.post("/api/procesar", files=_archivo(sint / "d001_1.png"), data={"vistas": "false"}).json()
    assert d["imagen"].startswith("data:image/png")
    lista = d["plantilla"]["minucias"][1:]
    # enrolar con minucias editadas
    r = cliente.post("/api/personas/p1/impresiones", files=_archivo(sint / "d001_1.png"),
                     data={"minucias": json.dumps(lista)}).json()
    assert r["resumen"]["manual"] and r["resumen"]["minucias"] == len(lista)
    i = r["impresion"]
    b = cliente.post("/api/buscar", files=_archivo(sint / "d001_2.png"),
                     data={"minucias": json.dumps(lista[:20]), "vistas": "0"}).json()
    assert b["resumen"]["manual"] and b["candidatos"][0]["persona"] == "p1"
    malas = cliente.post("/api/buscar", files=_archivo(sint / "d001_2.png"),
                         data={"minucias": json.dumps([{"x": -5, "y": 1, "angulo": 0, "tipo": "terminacion"}])})
    assert malas.status_code == 422
    # editar la guardada y volver atrás
    e = cliente.put(f"/api/impresiones/{i}/minucias", json={"minucias": lista[:-3]}).json()
    assert e["edicion"]["quitadas"] == 3
    hist = cliente.get(f"/api/impresiones/{i}").json()["historial"]
    assert len(hist) == 2 and hist[-1]["vigente"] and hist[-1]["edicion"]["total"] == len(lista) - 3
    assert cliente.put(f"/api/impresiones/{i}/minucias", json={"minucias": [{"x": 1, "y": 1, "angulo": 0, "tipo": "otra"}]}).status_code == 422
    assert cliente.post(f"/api/impresiones/{i}/plantillas/{hist[0]['id']}/vigente").status_code == 200
    assert len(cliente.get(f"/api/impresiones/{i}").json()["plantilla"]["minucias"]) == len(lista)
    assert cliente.post(f"/api/impresiones/{i}/plantillas/999/vigente").status_code == 404


def test_edicion_cuenta_cambios_con_angulos_en_empate():
    from huellas.plantilla import Minucia, Plantilla
    p = Plantilla(ancho=100, alto=100, minucias=[Minucia(10, 10, 0.6165, "terminacion"),
                                                 Minucia(20, 20, 1.0, "bifurcacion")])
    lista = [{"x": 10, "y": 10, "angulo": 0.6165 + 2 * 3.141592653589793, "tipo": "terminacion"},
             {"x": 21, "y": 20, "angulo": 1.0, "tipo": "bifurcacion"}]
    e = p.con_minucias(lista).parametros["edicion"]
    assert (e["agregadas"], e["quitadas"]) == (1, 1)


def test_auditoria_de_consultas(cliente, sint):
    i = cliente.post("/api/personas/p9/impresiones", files=_archivo(sint / "d002_1.png")).json()["impresion"]
    cliente.get(f"/api/impresiones/{i}", headers={"X-Usuario": "perito1"})
    cliente.get(f"/api/impresiones/{i}/imagen.png")
    cliente.get(f"/api/impresiones/{i}/plantilla.fmr")
    acciones = [(r["accion"], r["usuario"]) for r in cliente.get("/api/auditoria").json()]
    assert acciones[:4] == [("exportacion_iso", "web"), ("consulta_imagen", "web"),
                            ("consulta_impresion", "perito1"), ("enrolamiento", "web")]
    v = cliente.get("/api/auditoria/verificacion").json()
    assert v["integra"] and v["registros"] == 4
