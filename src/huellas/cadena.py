# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""La cadena completa: imagen -> plantilla, con todos los resultados intermedios.

Cada etapa declara qué necesita y qué produce. `procesar` las ejecuta en orden; la línea de comandos usa
el mismo registro para ejecutar una sola etapa leyendo sus entradas de una carpeta de trabajo
(docs/formatos.md)."""
from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass
from typing import Callable

import numpy as np

from . import config as configuracion
from . import imagen as io
from .adelgazamiento import zhang_suen
from .binarizacion import binarizar
from .calidad import calidad
from .frecuencia import frecuencia
from .minucias import extraer
from .normalizacion import normalizar
from .orientacion import orientacion
from .plantilla import Plantilla
from .realce import realzar
from .segmentacion import segmentar
from .singulares import clasificar, singulares


@dataclass
class Etapa:
    nombre: str
    entradas: tuple
    salidas: tuple
    funcion: Callable
    entradas_segun: Callable | None = None     # cfg -> entradas, si dependen de la configuración

    def entradas_para(self, cfg):
        return self.entradas_segun(cfg) if self.entradas_segun and cfg is not None else self.entradas


def _e_mascara(r, cfg):
    return {"mascara": segmentar(r["imagen"], **cfg["segmentacion"])}


def _e_normalizada(r, cfg):
    return {"normalizada": normalizar(r["imagen"], r["mascara"], **cfg["normalizacion"])}


def _e_orientacion(r, cfg):
    th, coh = orientacion(r["normalizada"], r["mascara"], **cfg["orientacion"])
    return {"orientacion": th, "coherencia": coh}


def _e_periodo(r, cfg):
    return {"periodo": frecuencia(r["normalizada"], r["orientacion"], r["mascara"], **cfg["frecuencia"])}


def _e_calidad(r, cfg):
    mapa, resumen = calidad(r["coherencia"], r["mascara"], **cfg["calidad"])
    return {"calidad": mapa, "calidad_resumen": resumen}


def _e_realzada(r, cfg):
    return {"realzada": realzar(r["normalizada"], r["orientacion"], r["periodo"], r["mascara"], **cfg["realce"])}


def _e_binaria(r, cfg):
    return {"binaria": binarizar(r["realzada"], r["mascara"])}


def _e_esqueleto(r, cfg):
    return {"esqueleto": zhang_suen(r["binaria"])}


def _metodo_minucias(cfg):
    return cfg["minucias"].get("metodo", "clasico")


def _e_minucias(r, cfg):
    param = dict(cfg["minucias"])
    metodo = param.pop("metodo", "clasico")
    if metodo == "red":
        from .red import inferencia
        finales, cand, _ = inferencia.extraer(r["imagen"], r["mascara"], **cfg.get("red", {}))
        return {"minucias": finales, "candidatas": cand}
    if metodo != "clasico":
        raise ValueError(f"método de extracción desconocido: {metodo}")
    finales, cand = extraer(r["esqueleto"], r["mascara"], r["calidad"], r["orientacion"], **param)
    return {"minucias": finales, "candidatas": cand}


def _e_minucias_red(r, cfg):
    from .red import inferencia
    param = {k: v for k, v in cfg.get("red", {}).items() if k != "en_plantilla"}
    finales, cand, _ = inferencia.extraer(r["imagen"], r["mascara"], **param)
    return {"minucias_red": finales, "candidatas_red": cand, "modelo_red": inferencia.id_modelo(param.get("modelo"))}


def _con_red(cfg):
    return bool(cfg.get("red", {}).get("en_plantilla", False))


def _e_singulares(r, cfg):
    s = singulares(r["orientacion"], r["mascara"], **cfg["singulares"])
    return {"singulares": s, "clase": clasificar(s)}


def _e_plantilla(r, cfg):
    h, w = r["imagen"].shape
    p = Plantilla(ancho=w, alto=h, minucias=list(r["minucias"]), singulares=list(r["singulares"]),
                  clase=r["clase"], calidad=r["calidad_resumen"]["global"], ppp=cfg["imagen"]["ppp"],
                  sha256=r.get("sha256", ""), parametros=cfg)
    if _con_red(cfg):
        p.minucias_red = list(r["minucias_red"])
        p.modelo_red = r.get("modelo_red", "")
        p.algoritmo = p.algoritmo.replace("clasico", "clasico+red")
    return {"plantilla": p.ordenar()}


ETAPAS = [
    Etapa("segmentar", ("imagen",), ("mascara",), _e_mascara),
    Etapa("normalizar", ("imagen", "mascara"), ("normalizada",), _e_normalizada),
    Etapa("orientacion", ("normalizada", "mascara"), ("orientacion", "coherencia"), _e_orientacion),
    Etapa("frecuencia", ("normalizada", "orientacion", "mascara"), ("periodo",), _e_periodo),
    Etapa("calidad", ("coherencia", "mascara"), ("calidad", "calidad_resumen"), _e_calidad),
    Etapa("realzar", ("normalizada", "orientacion", "periodo", "mascara"), ("realzada",), _e_realzada),
    Etapa("binarizar", ("realzada", "mascara"), ("binaria",), _e_binaria),
    Etapa("adelgazar", ("binaria",), ("esqueleto",), _e_esqueleto),
    Etapa("minucias", ("esqueleto", "mascara", "calidad", "orientacion"), ("minucias", "candidatas"), _e_minucias,
          lambda cfg: ("imagen", "mascara") if _metodo_minucias(cfg) == "red"
          else ("esqueleto", "mascara", "calidad", "orientacion")),
    Etapa("singulares", ("orientacion", "mascara"), ("singulares", "clase"), _e_singulares),
    Etapa("minucias_red", ("imagen", "mascara"), ("minucias_red", "candidatas_red", "modelo_red"), _e_minucias_red),
    Etapa("plantilla", ("imagen", "minucias", "singulares", "clase", "calidad_resumen"), ("plantilla",), _e_plantilla,
          lambda cfg: ("imagen", "minucias", "singulares", "clase", "calidad_resumen")
          + (("minucias_red",) if _con_red(cfg) else ())),
]
POR_NOMBRE = {e.nombre: e for e in ETAPAS}
PRODUCTOR = {s: e for e in ETAPAS for s in e.salidas}


def ejecutar(r, objetivo, cfg):
    """Ejecuta lo necesario para tener todas las salidas de la etapa `objetivo`, reutilizando lo que ya
    esté en `r`. Devuelve los nombres de las etapas ejecutadas."""
    hechas = []

    def asegurar(nombre):
        if nombre in r:
            return
        etapa = PRODUCTOR.get(nombre)
        if etapa is None:
            raise KeyError(f"falta la entrada «{nombre}» y ninguna etapa la produce")
        for ent in etapa.entradas_para(cfg):
            asegurar(ent)
        r.update(etapa.funcion(r, cfg))
        hechas.append(etapa.nombre)

    etapa = POR_NOMBRE[objetivo]
    for ent in etapa.entradas_para(cfg):
        asegurar(ent)
    if not all(s in r for s in etapa.salidas):
        r.update(etapa.funcion(r, cfg))
        hechas.append(etapa.nombre)
    return hechas


def procesar(img, cfg=None, sha256=""):
    """Toda la cadena sobre una imagen en gris en [0, 1]. Devuelve un diccionario con cada resultado;
    r["plantilla"] es la plantilla final."""
    cfg = cfg or configuracion.defecto()
    r = {"imagen": np.asarray(img, float), "sha256": sha256}
    ejecutar(r, "plantilla", cfg)
    return r


def procesar_archivo(ruta, cfg=None):
    return procesar(io.leer(ruta), cfg, io.sha256(ruta))


# ------------------------------------------------------------------ carpeta de trabajo
ARCHIVOS = {
    "imagen": "00_imagen.png",
    "mascara": "01_mascara.png",
    "normalizada": "02_normalizada.npy",
    "orientacion": "03_orientacion.npy",
    "coherencia": "03_coherencia.npy",
    "periodo": "04_periodo.npy",
    "calidad": "05_calidad.npy",
    "calidad_resumen": "05_calidad.json",
    "realzada": "06_realzada.npy",
    "binaria": "07_binaria.png",
    "esqueleto": "08_esqueleto.png",
    "candidatas": "09_candidatas.json",
    "candidatas_red": "09_candidatas_red.json",
    "modelo_red": "09_modelo_red.txt",
    "singulares": "10_singulares.json",
    "plantilla": "plantilla.json",
}


def guardar(r, carpeta, nombres=None):
    """Escribe en la carpeta los resultados indicados (todos si `nombres` es None)."""
    carpeta = pathlib.Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    for k in nombres or ARCHIVOS:
        if k not in r or k not in ARCHIVOS:
            continue
        ruta = carpeta / ARCHIVOS[k]
        v = r[k]
        if k == "plantilla":
            v.guardar(ruta)
        elif k in ("candidatas", "candidatas_red"):
            ruta.write_text(json.dumps(v, ensure_ascii=False, indent=1))
        elif k == "singulares":
            ruta.write_text(json.dumps({"clase": r.get("clase", "desconocida"),
                                        "singulares": [s.__dict__ for s in v]}, ensure_ascii=False, indent=1))
        elif k == "calidad_resumen":
            ruta.write_text(json.dumps(v, indent=1))
        elif k == "modelo_red":
            ruta.write_text(v + "\n")
        elif ruta.suffix == ".npy":
            io.escribir_campo(ruta, v)
        else:
            io.escribir(ruta, v)


def cargar(carpeta):
    """Lee de la carpeta todo lo que haya. Las minucias finales salen de las candidatas sin motivo."""
    from .plantilla import Minucia, Singular
    carpeta = pathlib.Path(carpeta)
    r = {}
    for k, nombre in ARCHIVOS.items():
        ruta = carpeta / nombre
        if not ruta.exists():
            continue
        if k == "plantilla":
            r[k] = Plantilla.cargar(ruta)
        elif k in ("candidatas", "candidatas_red"):
            r[k] = json.loads(ruta.read_text())
            r["minucias" if k == "candidatas" else "minucias_red"] = [
                Minucia(c["x"], c["y"], c["angulo"], c["tipo"], c.get("calidad", 1.0)) for c in r[k] if c["motivo"] is None]
        elif k == "singulares":
            d = json.loads(ruta.read_text())
            r[k] = [Singular(**s) for s in d["singulares"]]
            r["clase"] = d["clase"]
        elif k == "calidad_resumen":
            r[k] = json.loads(ruta.read_text())
        elif k == "modelo_red":
            r[k] = ruta.read_text().strip()
        elif ruta.suffix == ".npy":
            r[k] = io.leer_campo(ruta)
        elif k == "imagen":
            r[k] = io.leer(ruta)
        else:
            r[k] = io.leer_binaria(ruta)
    return r
