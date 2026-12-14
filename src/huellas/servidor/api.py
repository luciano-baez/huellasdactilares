# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""La API. Todas las rutas de datos están bajo /api; el front-end se sirve en /."""
from __future__ import annotations

import base64
import json
import io as bio
import os
import pathlib
import secrets
import tempfile
import threading
import time

import numpy as np
from typing import Literal

from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field

from .. import __version__, cadena, comparacion, iso, vista
from .. import imagen as io
from ..base.almacen import Almacen
from ..base.repositorio import ErrorEnrolamiento, Repositorio
from ..plantilla import MAXIMO_MINUCIAS

MAXIMO_BYTES = 15 * 1024 * 1024
EXTENSIONES = {".png", ".tif", ".tiff", ".bmp", ".pgm", ".jpg", ".jpeg"}
WEB = pathlib.Path(__file__).parent / "web"


def png(a):
    """Arreglo (gris, binario o RGB en [0, 1]) -> bytes PNG."""
    a = np.asarray(a)
    if a.dtype == bool:
        a = a.astype(float)
    buf = bio.BytesIO()
    Image.fromarray(io.a_uint8(a), "RGB" if a.ndim == 3 else "L").save(buf, "PNG", optimize=False)
    return buf.getvalue()


def data_url(a):
    return "data:image/png;base64," + base64.b64encode(png(a)).decode()


class MinuciaEntrada(BaseModel):
    x: float
    y: float
    angulo: float
    tipo: Literal["terminacion", "bifurcacion"]
    calidad: float = 1.0


class Edicion(BaseModel):
    minucias: list[MinuciaEntrada] = Field(max_length=MAXIMO_MINUCIAS)


def crear_app(cfg, url=None, almacen=None):
    repo = Repositorio(cfg, url=url, almacen=almacen, usuario="web").crear()
    candado = threading.Lock()
    clave = os.environ.get("HUELLAS_API_CLAVE")
    app = FastAPI(title="huellas", version=__version__,
                  description="Reconocimiento de huellas dactilares: procesar, enrolar, verificar y buscar.")

    def acceso(x_clave: str | None = Header(None), x_usuario: str | None = Header(None)):
        if clave and not (x_clave and secrets.compare_digest(x_clave, clave)):
            raise HTTPException(401, "falta la clave de acceso (encabezado X-Clave)")
        return (x_usuario or "web")[:64]

    async def recibir(archivo: UploadFile):
        ext = pathlib.Path(archivo.filename or "").suffix.lower()
        if ext not in EXTENSIONES:
            raise HTTPException(415, f"formato no admitido: {ext or 'sin extensión'}")
        datos = await archivo.read(MAXIMO_BYTES + 1)
        if len(datos) > MAXIMO_BYTES:
            raise HTTPException(413, "la imagen supera los 15 MB")
        tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
        tmp.write(datos)
        tmp.close()
        return pathlib.Path(tmp.name)

    def procesar(ruta):
        try:
            return cadena.procesar_archivo(ruta, cfg)
        except Exception as e:  # imagen ilegible o vacía
            raise HTTPException(422, f"no se pudo procesar la imagen: {e}") from e

    def editar(r, minucias, usuario):
        """Si vienen minucias editadas a mano (JSON), reemplazan a las clásicas de la plantilla procesada."""
        if not minucias:
            return
        try:
            lista = [MinuciaEntrada(**m).model_dump() for m in json.loads(minucias)]
            r["plantilla"] = r["plantilla"].con_minucias(lista, editor=usuario)
        except (ValueError, TypeError) as e:
            raise HTTPException(422, f"minucias editadas inválidas: {e}") from e

    def resumen(p):
        return {"calidad": p.calidad, "clase": p.clase, "minucias": len(p.minucias),
                "minucias_red": len(p.minucias_red), "algoritmo": p.algoritmo, "modelo_red": p.modelo_red,
                "ancho": p.ancho, "alto": p.alto, "manual": p.manual}

    def imagen_impresion(datos):
        return repo.imagen(datos["imagen"])

    def vista_comparacion(img_q, pq, impresion_id):
        d = repo.impresion(impresion_id)
        if d is None or d["plantilla"] is None:
            return None
        pc = d["plantilla"]
        res = comparacion.comparador(cfg)(pq.minucias, pc.minucias)
        return data_url(vista.comparacion(img_q, imagen_impresion(d), pq.minucias, pc.minucias, res))

    # ------------------------------------------------------------------ rutas
    @app.get("/", include_in_schema=False)
    def raiz():
        return RedirectResponse("/web/")

    @app.get("/api/estado")
    def estado(usuario=Depends(acceso)):
        e = repo.estado()
        e.update({"version": __version__, "galeria_en_memoria": len(repo._buscador) if repo._buscador else None,
                  "comparacion": cfg["comparacion"]["metodo"], "red_en_plantilla": cfg["red"].get("en_plantilla", False),
                  "umbral_verificacion": cfg["verificacion"]["umbral"], "umbral_busqueda": cfg["busqueda"]["umbral"]})
        return e

    @app.post("/api/procesar")
    async def api_procesar(archivo: UploadFile = File(...), vistas: bool = Form(True), usuario=Depends(acceso)):
        ruta = await recibir(archivo)
        try:
            t0 = time.perf_counter()
            r = procesar(ruta)
            dt = time.perf_counter() - t0
            p = r["plantilla"]
            salida = {"resumen": resumen(p), "plantilla": p.a_dict(), "ms": round(1000 * dt),
                      "imagen": data_url(r["imagen"])}
            if vistas:
                v = {}
                for e in cadena.ETAPAS:
                    img = vista.de_etapa(r, e.nombre)
                    if img is not None:
                        v[e.nombre] = data_url(img)
                salida["vistas"] = v
            return salida
        finally:
            ruta.unlink(missing_ok=True)

    @app.get("/api/personas")
    def personas(desde: int = 0, cantidad: int = 50, texto: str | None = None, usuario=Depends(acceso)):
        with candado:
            repo.usuario = usuario
            repo.auditar("listado_personas", {"desde": desde, "cantidad": cantidad, "texto": texto})
        return repo.personas(desde, min(cantidad, 500), texto)

    @app.post("/api/personas/{persona}/impresiones")
    async def enrolar(persona: str, archivo: UploadFile = File(...), dedo: int = Form(0), nombre: str | None = Form(None),
                      sensor: str | None = Form(None), minucias: str | None = Form(None), usuario=Depends(acceso)):
        ruta = await recibir(archivo)
        try:
            r = procesar(ruta)
            editar(r, minucias, usuario)
            with candado:
                repo.usuario = usuario
                repo.buscador()          # que la galería esté cargada antes, así el alta entra en ella
                try:
                    i = repo.enrolar(ruta, persona, dedo=dedo, nombre=nombre, sensor=sensor, plantilla=r["plantilla"])
                except ErrorEnrolamiento as e:
                    raise HTTPException(409, str(e)) from e
            return {"impresion": i, "persona": persona, "resumen": resumen(r["plantilla"])}
        finally:
            ruta.unlink(missing_ok=True)

    @app.delete("/api/personas/{persona}")
    def baja(persona: str, usuario=Depends(acceso)):
        with candado:
            repo.usuario = usuario
            n = repo.borrar_persona(persona)
        if n == 0:
            raise HTTPException(404, "no existe esa persona")
        return {"persona": persona, "impresiones_borradas": n}

    @app.post("/api/verificar")
    async def verificar(archivo: UploadFile = File(...), persona: str = Form(...), dedo: int | None = Form(None),
                        minucias: str | None = Form(None), usuario=Depends(acceso)):
        ruta = await recibir(archivo)
        try:
            r = procesar(ruta)
            editar(r, minucias, usuario)
            with candado:
                repo.usuario = usuario
                res = repo.verificar(ruta, persona, dedo, plantilla=r["plantilla"], sha=Almacen.sha256(ruta))
            if res["candidatos"]:
                res["vista"] = vista_comparacion(r["imagen"], r["plantilla"], res["candidatos"][0]["impresion"])
            res["resumen"] = resumen(r["plantilla"])
            return res
        finally:
            ruta.unlink(missing_ok=True)

    @app.post("/api/buscar")
    async def buscar(archivo: UploadFile = File(...), n: int = Form(10), penetracion: float | None = Form(None),
                     vistas: int = Form(3), minucias: str | None = Form(None), usuario=Depends(acceso)):
        ruta = await recibir(archivo)
        try:
            r = procesar(ruta)
            editar(r, minucias, usuario)
            t0 = time.perf_counter()
            with candado:
                repo.usuario = usuario
                res = repo.buscar(ruta, n=min(n, 100), penetracion=penetracion, plantilla=r["plantilla"],
                                  sha=Almacen.sha256(ruta))
            res["ms_busqueda"] = round(1000 * (time.perf_counter() - t0))
            for c in res["candidatos"][:max(0, vistas)]:
                c["vista"] = vista_comparacion(r["imagen"], r["plantilla"], c["impresion"])
            res["resumen"] = resumen(r["plantilla"])
            return res
        finally:
            ruta.unlink(missing_ok=True)

    @app.get("/api/impresiones/{impresion_id}")
    def impresion(impresion_id: int, usuario=Depends(acceso)):
        d = repo.impresion(impresion_id)
        if d is None:
            raise HTTPException(404, "no existe esa impresión")
        with candado:
            repo.usuario = usuario
            repo.auditar("consulta_impresion", {"impresion": impresion_id})
        p = d.pop("plantilla")
        d["plantilla"] = p.a_dict() if p else None
        return d

    @app.get("/api/auditoria")
    def ver_auditoria(desde: int = 0, cantidad: int = 50, accion: str | None = None, usuario=Depends(acceso)):
        return repo.auditoria(desde, min(cantidad, 500), accion)

    @app.get("/api/auditoria/verificacion")
    def verificar_auditoria(usuario=Depends(acceso)):
        return repo.verificar_auditoria()

    @app.get("/api/impresiones/{impresion_id}/plantilla.fmr")
    def impresion_iso(impresion_id: int, singulares: bool = True, usuario=Depends(acceso)):
        d = repo.impresion(impresion_id)
        if d is None or d["plantilla"] is None:
            raise HTTPException(404, "no existe esa impresión o no tiene plantilla")
        datos = iso.escribir(d["plantilla"], dedo=d["dedo"], tipo_impresion=d["tipo"], singulares=singulares)
        with candado:
            repo.usuario = usuario
            repo.auditar("exportacion_iso", {"impresion": impresion_id, "bytes": len(datos)})
        nombre = f"impresion_{impresion_id}.fmr"
        return Response(datos, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"', "Cache-Control": "no-store"})

    @app.put("/api/impresiones/{impresion_id}/minucias")
    def editar_minucias(impresion_id: int, edicion: Edicion = Body(...), usuario=Depends(acceso)):
        with candado:
            repo.usuario = usuario
            repo.buscador()
            try:
                return repo.editar_minucias(impresion_id, [m.model_dump() for m in edicion.minucias])
            except KeyError as e:
                raise HTTPException(404, "no existe esa impresión") from e
            except (ValueError, ErrorEnrolamiento) as e:
                raise HTTPException(422, str(e)) from e

    @app.post("/api/impresiones/{impresion_id}/plantillas/{plantilla_id}/vigente")
    def restaurar(impresion_id: int, plantilla_id: int, usuario=Depends(acceso)):
        with candado:
            repo.usuario = usuario
            repo.buscador()
            try:
                return repo.restaurar_plantilla(impresion_id, plantilla_id)
            except KeyError as e:
                raise HTTPException(404, "no existe esa impresión o esa plantilla") from e

    @app.get("/api/impresiones/{impresion_id}/imagen.png")
    def impresion_imagen(impresion_id: int, minucias: bool = False, usuario=Depends(acceso)):
        d = repo.impresion(impresion_id)
        if d is None:
            raise HTTPException(404, "no existe esa impresión")
        img = imagen_impresion(d)
        with candado:
            repo.usuario = usuario
            repo.auditar("consulta_imagen", {"impresion": impresion_id, "minucias": minucias})
        if minucias and d["plantilla"] is not None:
            cand = [{"x": m.x, "y": m.y, "angulo": m.angulo, "tipo": m.tipo, "motivo": None}
                    for m in d["plantilla"].minucias]
            img = vista.minucias(0.35 + 0.65 * img, cand)
        return Response(png(img), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.middleware("http")
    async def sin_cache_web(request, call_next):
        # el front-end se revalida siempre: después de actualizar el paquete no queda una versión vieja
        r = await call_next(request)
        if request.url.path.startswith("/web"):
            r.headers["Cache-Control"] = "no-cache"
        return r

    app.mount("/web", StaticFiles(directory=WEB, html=True), name="web")
    app.state.repo = repo
    return app
