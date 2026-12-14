# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Operaciones sobre la base: enrolar, verificar (1:1), buscar (1:N), reprocesar y auditar.

Cada operación queda en la tabla de auditoría con el usuario que la hizo. Las búsquedas y verificaciones
quedan en la tabla de búsquedas con los candidatos y sus puntajes (sección 14: trazabilidad).
"""
from __future__ import annotations

import io as bio
import json
import pathlib

from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session, selectinload

from .. import cadena, cifrado, comparacion
from .. import imagen as io
from ..buscador import Buscador
from ..plantilla import MANUAL, Plantilla
from . import auditoria
from .almacen import Almacen
from .modelos import (Auditoria, Base, Busqueda, Imagen, Impresion, MinuciaGuardada, Persona,
                      PlantillaGuardada)


class ErrorEnrolamiento(Exception):
    pass


def esperado(cfg):
    """(algoritmo, modelo_red) que tendría una plantilla procesada ahora con esta configuración."""
    from .. import __version__
    mod = _id_modelo_actual(cfg)
    return (f"clasico+red-{__version__}" if mod else f"clasico-{__version__}"), mod


def _id_modelo_actual(cfg):
    if not cfg.get("red", {}).get("en_plantilla", False):
        return ""
    from ..red import inferencia
    return inferencia.id_modelo(cfg["red"].get("modelo") or None)


class Repositorio:
    def __init__(self, cfg, url=None, almacen=None, usuario="sistema", cifrador=False):
        self.cfg = cfg
        self.url = url or cfg["base"]["url"]
        if self.url.startswith("sqlite:///") and not self.url.startswith("sqlite:///:memory:"):
            pathlib.Path(self.url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
        self.motor = create_engine(self.url, future=True)
        # cifrador=False: el de la configuración (HUELLAS_CLAVE_ARCHIVO o [seguridad] clave_archivo)
        self.cifrador = cifrado.desde_config(cfg) if cifrador is False else cifrador
        self.almacen = Almacen(almacen or cfg["base"]["almacen"], self.cifrador)
        self.usuario = usuario
        self._buscador = None

    # ------------------------------------------------------------------ utilidades
    def crear(self):
        Base.metadata.create_all(self.motor)
        auditoria.migrar(self.motor, self.cifrador)
        return self

    def sesion(self):
        return Session(self.motor, expire_on_commit=False)

    def _auditar(self, s, accion, detalle):
        auditoria.registrar(s, self.cifrador, self.usuario, accion, json.dumps(detalle, ensure_ascii=False))

    def auditar(self, accion, detalle):
        """Un registro de auditoría suelto (por ejemplo, una consulta de datos biométricos)."""
        with self.sesion() as s:
            self._auditar(s, accion, detalle)
            s.commit()

    def auditoria(self, desde=0, cantidad=50, accion=None):
        """Los registros de auditoría, del más nuevo al más viejo."""
        with self.sesion() as s:
            q = select(Auditoria).order_by(Auditoria.id.desc())
            if accion:
                q = q.where(Auditoria.accion == accion)
            return [{"id": a.id, "fecha": a.fecha.isoformat(), "usuario": a.usuario, "accion": a.accion,
                     "detalle": json.loads(a.detalle), "sello": a.sello}
                    for a in s.scalars(q.offset(desde).limit(cantidad))]

    def verificar_auditoria(self):
        return auditoria.verificar(self.motor, self.cifrador)

    def _procesar(self, ruta):
        r = cadena.procesar_archivo(pathlib.Path(ruta), self.cfg)
        return r["plantilla"]

    def imagen(self, imagen):
        """La imagen de una impresión (fila Imagen o dict con ruta y sha256) como arreglo, descifrada."""
        rel, sha = (imagen["ruta"], imagen["sha256"]) if isinstance(imagen, dict) else (imagen.ruta, imagen.sha256)
        return io.leer(bio.BytesIO(self.almacen.leer(rel, sha)))

    # las plantillas se cifran ligadas a la imagen: no se pueden mover a otra impresión
    def _datos(self, p: Plantilla, sha):
        texto = p.a_json(indent=None)
        return self.cifrador.cifrar_texto(texto, f"plantilla:{sha}") if self.cifrador else texto

    def _leer(self, datos, sha):
        return Plantilla.de_json(cifrado.texto_claro(datos, self.cifrador, f"plantilla:{sha}"))

    def _plantilla_guardada(self, p: Plantilla, sha):
        g = PlantillaGuardada(algoritmo=p.algoritmo, modelo_red=p.modelo_red, clase=p.clase, calidad=int(p.calidad),
                              n_minucias=len(p.minucias), datos=self._datos(p, sha), vigente=True)
        if self.cifrador is not None:      # la tabla de minucias sería la plantilla en claro
            return g
        for origen, lista in (("clasico", p.minucias), ("red", p.minucias_red)):
            for m in lista:
                g.minucias.append(MinuciaGuardada(origen=origen, x=int(m.x), y=int(m.y), angulo=float(m.angulo),
                                                  tipo=m.tipo, calidad=float(m.calidad)))
        return g

    # ------------------------------------------------------------------ enrolamiento
    def enrolar(self, ruta, persona, dedo=0, nombre=None, tipo="posada", sensor=None, ppp=None, plantilla=None):
        """Procesa la imagen (salvo que venga `plantilla`) y la guarda con su plantilla. Devuelve el id de la
        impresión."""
        ruta = pathlib.Path(ruta)
        sha = Almacen.sha256(ruta)
        with self.sesion() as s:
            if s.scalar(select(Imagen).where(Imagen.sha256 == sha)) is not None:
                raise ErrorEnrolamiento(f"la imagen {ruta.name} ya está enrolada")
            p = plantilla or self._procesar(ruta)
            minima = self.cfg["base"].get("calidad_minima", 0)
            if p.calidad < minima:
                self._auditar(s, "enrolamiento_rechazado", {"archivo": ruta.name, "calidad": p.calidad})
                s.commit()
                raise ErrorEnrolamiento(f"calidad {p.calidad} menor que la mínima ({minima})")
            per = s.scalar(select(Persona).where(Persona.externo == str(persona)))
            if per is None:
                per = Persona(externo=str(persona), nombre=nombre)
                s.add(per)
            elif nombre and not per.nombre:
                per.nombre = nombre
            sha2, rel = self.almacen.guardar(ruta)
            imp = Impresion(persona=per, dedo=int(dedo), tipo=tipo, sensor=sensor, ppp=ppp or p.ppp,
                            calidad=int(p.calidad))
            imp.imagen = Imagen(sha256=sha2, ruta=rel, ancho=p.ancho, alto=p.alto, formato=ruta.suffix.lstrip(".").lower())
            imp.plantillas.append(self._plantilla_guardada(p, sha2))
            s.add(imp)
            s.flush()
            self._auditar(s, "enrolamiento", {"impresion": imp.id, "persona": per.externo, "dedo": imp.dedo,
                                              "sha256": sha2, "calidad": p.calidad, "minucias": len(p.minucias)})
            s.commit()
            if self._buscador is not None:
                self._buscador.agregar(imp.id, per.externo, imp.dedo, p)
            return imp.id

    def borrar_persona(self, persona):
        """Borra la persona con sus impresiones y plantillas (las imágenes quedan en el almacén)."""
        with self.sesion() as s:
            per = s.scalar(select(Persona).where(Persona.externo == str(persona)))
            if per is None:
                return 0
            ids = [i.id for i in per.impresiones]
            s.delete(per)
            self._auditar(s, "baja", {"persona": str(persona), "impresiones": ids})
            s.commit()
        if self._buscador is not None:
            for i in ids:
                self._buscador.quitar(i)
        return len(ids)

    # ------------------------------------------------------------------ consultas
    def plantillas_vigentes(self, persona=None):
        """[(impresion_id, persona, dedo, Plantilla)] de las plantillas vigentes."""
        with self.sesion() as s:
            q = (select(PlantillaGuardada.datos, Impresion.id, Impresion.dedo, Persona.externo, Imagen.sha256)
                 .join(Impresion, PlantillaGuardada.impresion_id == Impresion.id)
                 .join(Persona, Impresion.persona_id == Persona.id)
                 .join(Imagen, Imagen.impresion_id == Impresion.id)
                 .where(PlantillaGuardada.vigente.is_(True)))
            if persona is not None:
                q = q.where(Persona.externo == str(persona))
            return [(i, ext, dedo, self._leer(datos, sha)) for datos, i, dedo, ext, sha in s.execute(q)]

    def personas(self, desde=0, cantidad=50, texto=None):
        """Lista de personas con sus impresiones: [{persona, nombre, impresiones: [{id, dedo, calidad, sensor}]}]."""
        with self.sesion() as s:
            q = select(Persona).options(selectinload(Persona.impresiones)).order_by(Persona.externo)
            if texto:
                q = q.where(Persona.externo.contains(texto))
            total = s.scalar(select(func.count()).select_from(q.subquery()))
            filas = s.scalars(q.offset(desde).limit(cantidad)).all()
            return {"total": total, "personas": [
                {"persona": p.externo, "nombre": p.nombre, "alta": p.alta.isoformat(timespec="seconds"),
                 "impresiones": [{"id": i.id, "dedo": i.dedo, "calidad": i.calidad, "sensor": i.sensor}
                                 for i in sorted(p.impresiones, key=lambda i: i.id)]} for p in filas]}

    def impresion(self, impresion_id):
        """Datos de una impresión: persona, dedo, imagen (ruta en el almacén) y plantilla vigente."""
        with self.sesion() as s:
            imp = s.get(Impresion, int(impresion_id), options=[selectinload(Impresion.plantillas),
                                                               selectinload(Impresion.imagen),
                                                               selectinload(Impresion.persona)])
            if imp is None:
                return None
            vig = next((g for g in imp.plantillas if g.vigente), None)
            return {"id": imp.id, "persona": imp.persona.externo, "dedo": imp.dedo, "tipo": imp.tipo,
                    "sensor": imp.sensor, "ppp": imp.ppp, "calidad": imp.calidad,
                    "fecha": imp.fecha.isoformat(timespec="seconds"),
                    "imagen": {"sha256": imp.imagen.sha256, "ruta": imp.imagen.ruta, "ancho": imp.imagen.ancho,
                               "alto": imp.imagen.alto, "formato": imp.imagen.formato},
                    "plantilla": self._leer(vig.datos, imp.imagen.sha256) if vig else None,
                    "historial": [{"id": g.id, "algoritmo": g.algoritmo, "modelo_red": g.modelo_red,
                                   "vigente": g.vigente, "creada": g.creada.isoformat(timespec="seconds"),
                                   "minucias": g.n_minucias,
                                   "edicion": self._leer(g.datos, imp.imagen.sha256).parametros.get("edicion")
                                   if g.algoritmo.endswith(MANUAL) else None}
                                  for g in imp.plantillas]}

    def estado(self):
        with self.sesion() as s:
            actual_alg, actual_mod = esperado(self.cfg)
            desact = s.scalar(select(func.count()).select_from(PlantillaGuardada).where(
                PlantillaGuardada.vigente.is_(True), ~PlantillaGuardada.algoritmo.endswith(MANUAL),
                (PlantillaGuardada.algoritmo != actual_alg) | (PlantillaGuardada.modelo_red != actual_mod)))
            manuales = s.scalar(select(func.count()).select_from(PlantillaGuardada).where(
                PlantillaGuardada.vigente.is_(True), PlantillaGuardada.algoritmo.endswith(MANUAL)))
            return {"personas": s.scalar(select(func.count()).select_from(Persona)),
                    "impresiones": s.scalar(select(func.count()).select_from(Impresion)),
                    "plantillas_vigentes": s.scalar(select(func.count()).select_from(PlantillaGuardada)
                                                    .where(PlantillaGuardada.vigente.is_(True))),
                    "plantillas_desactualizadas": desact, "plantillas_manuales": manuales,
                    "algoritmo_actual": actual_alg,
                    "modelo_red_actual": actual_mod,
                    "busquedas": s.scalar(select(func.count()).select_from(Busqueda)),
                    "cifrado": self.cifrador.id_hex if self.cifrador else None,
                    "plantillas_sin_cifrar": s.scalar(select(func.count()).select_from(PlantillaGuardada).where(
                        ~PlantillaGuardada.datos.startswith(cifrado.PREFIJO))),
                    "minucias_en_claro": s.scalar(select(func.count()).select_from(MinuciaGuardada))}

    # ------------------------------------------------------------------ verificación y búsqueda
    def buscador(self):
        if self._buscador is None:
            b = Buscador(self.cfg)
            for i, per, dedo, p in self.plantillas_vigentes():
                b.agregar(i, per, dedo, p)
            self._buscador = b
        return self._buscador

    def _registrar(self, tipo, sha, candidatos, decision):
        with self.sesion() as s:
            b = Busqueda(usuario=self.usuario, tipo=tipo, consulta_sha256=sha,
                         candidatos=json.dumps(candidatos, ensure_ascii=False), decision=decision)
            s.add(b)
            self._auditar(s, tipo, {"consulta_sha256": sha, "decision": decision, "candidatos": len(candidatos)})
            s.commit()
            return b.id

    def verificar(self, ruta, persona, dedo=None, plantilla=None, sha=None):
        """1:1: compara contra las impresiones vigentes de la persona (y del dedo, si se indica).
        Con `plantilla` (y `sha`) no vuelve a procesar la imagen."""
        p = plantilla or self._procesar(ruta)
        comparar = comparacion.comparador_plantillas(self.cfg)
        res = []
        for i, per, d, g in self.plantillas_vigentes(persona):
            if dedo is None or d == int(dedo):
                res.append({"impresion": i, "persona": per, "dedo": d, "puntaje": round(comparar(p, g).puntaje, 4)})
        res.sort(key=lambda c: -c["puntaje"])
        umbral = self.cfg["verificacion"]["umbral"]
        decision = "sin_referencias" if not res else ("coincide" if res[0]["puntaje"] >= umbral else "no_coincide")
        bid = self._registrar("verificacion", sha or Almacen.sha256(ruta), res, decision)
        return {"busqueda": bid, "decision": decision, "umbral": umbral, "calidad": p.calidad, "candidatos": res}

    def buscar(self, ruta, n=10, penetracion=None, plantilla=None, sha=None):
        """1:N: la lista de candidatos, con los probables marcados. Con `plantilla` no vuelve a procesar."""
        p = plantilla or self._procesar(ruta)
        cand = self.buscador().buscar(p, n=n, penetracion=penetracion)
        umbral = self.cfg["busqueda"]["umbral"]
        lista = [{**c.a_dict(), "probable": c.puntaje >= umbral} for c in cand]
        decision = "candidatos_probables" if any(c["probable"] for c in lista) else "sin_candidatos_probables"
        bid = self._registrar("identificacion", sha or Almacen.sha256(ruta), lista, decision)
        return {"busqueda": bid, "decision": decision, "umbral": umbral, "calidad": p.calidad,
                "galeria": len(self.buscador()), "candidatos": lista}

    # ------------------------------------------------------------------ edición manual
    def editar_minucias(self, impresion_id, minucias):
        """Guarda una plantilla nueva, vigente, con las minucias clásicas editadas a mano (como hace un perito).
        La anterior queda en el historial. Devuelve el id de la plantilla nueva y el resumen de los cambios."""
        with self.sesion() as s:
            imp = s.get(Impresion, int(impresion_id), options=[selectinload(Impresion.plantillas),
                                                               selectinload(Impresion.persona),
                                                               selectinload(Impresion.imagen)])
            if imp is None:
                raise KeyError(impresion_id)
            vig = [g for g in imp.plantillas if g.vigente]
            if not vig:
                raise ErrorEnrolamiento("la impresión no tiene plantilla vigente")
            sha = imp.imagen.sha256
            p = self._leer(vig[0].datos, sha).con_minucias(minucias, editor=self.usuario, basada_en=vig[0].id)
            for g in vig:
                g.vigente = False
            nueva = self._plantilla_guardada(p, sha)
            imp.plantillas.append(nueva)
            s.flush()
            edicion = p.parametros["edicion"]
            self._auditar(s, "edicion_minucias", {"impresion": imp.id, "plantilla": nueva.id, **edicion})
            s.commit()
            persona, dedo = imp.persona.externo, imp.dedo
        if self._buscador is not None:
            self._buscador.agregar(int(impresion_id), persona, dedo, p)
        return {"impresion": int(impresion_id), "plantilla": nueva.id, "edicion": edicion}

    def restaurar_plantilla(self, impresion_id, plantilla_id):
        """Vuelve vigente una plantilla anterior de la impresión (por ejemplo, para deshacer una edición)."""
        with self.sesion() as s:
            imp = s.get(Impresion, int(impresion_id), options=[selectinload(Impresion.plantillas),
                                                               selectinload(Impresion.persona),
                                                               selectinload(Impresion.imagen)])
            if imp is None:
                raise KeyError(impresion_id)
            elegida = next((g for g in imp.plantillas if g.id == int(plantilla_id)), None)
            if elegida is None:
                raise KeyError(plantilla_id)
            for g in imp.plantillas:
                g.vigente = g is elegida
            self._auditar(s, "restauracion_plantilla", {"impresion": imp.id, "plantilla": elegida.id})
            s.commit()
            p = self._leer(elegida.datos, imp.imagen.sha256)
            persona, dedo = imp.persona.externo, imp.dedo
        if self._buscador is not None:
            self._buscador.agregar(int(impresion_id), persona, dedo, p)
        return {"impresion": int(impresion_id), "plantilla": int(plantilla_id)}

    # ------------------------------------------------------------------ cifrado
    def cifrar_todo(self):
        """Cifra con la clave actual las imágenes del almacén y las plantillas (todas, también las del
        historial) que estén en claro o cifradas con la clave anterior; borra la tabla de minucias, que las
        repetía en claro. Sirve para pasar una base existente a cifrada y para cambiar la clave."""
        if self.cifrador is None:
            raise cifrado.ErrorCifrado("falta la clave (HUELLAS_CLAVE_ARCHIVO o [seguridad] clave_archivo)")
        # la auditoría se verifica antes de tocar nada: después se vuelve a sellar con esta clave
        v = auditoria.verificar(self.motor, self.cifrador, permitir_sin_clave=True)
        if not v["integra"] or v["sin_clave"]:
            raise cifrado.ErrorCifrado("la auditoría no se pudo comprobar entera (alterada, o sellada con una clave "
                                       "anterior que falta): no se cifra; ver huellas base auditoria")
        imagenes = plantillas = 0
        with self.sesion() as s:
            imps = s.scalars(select(Impresion).options(selectinload(Impresion.plantillas),
                                                       selectinload(Impresion.imagen))).all()
            for imp in imps:
                sha = imp.imagen.sha256
                imagenes += self.almacen.recifrar(imp.imagen.ruta, sha)
                for g in imp.plantillas:
                    if not self.cifrador.texto_es_actual(g.datos):
                        g.datos = self._datos(self._leer(g.datos, sha), sha)
                        plantillas += 1
            minucias = s.execute(delete(MinuciaGuardada)).rowcount
            detalle = {"clave": self.cifrador.id_hex, "imagenes": imagenes, "plantillas": plantillas,
                       "minucias_borradas": minucias}
            self._auditar(s, "cifrado", detalle)
            s.commit()
        detalle["auditoria_resellada"] = auditoria.resellar(self.motor, self.cifrador)
        return detalle

    # ------------------------------------------------------------------ reprocesamiento
    def reprocesar(self, todas=False, incluir_manuales=False):
        """Vuelve a procesar desde la imagen guardada las impresiones cuya plantilla vigente es de otro
        algoritmo o de otro modelo de red (o todas). La plantilla anterior queda, marcada como no vigente.
        Las plantillas editadas a mano no se tocan salvo con `incluir_manuales`: reprocesar perdería la
        edición (queda en el historial, pero dejaría de ser la vigente)."""
        hechas = []
        alg, mod = esperado(self.cfg)
        with self.sesion() as s:
            imps = s.scalars(select(Impresion).options(selectinload(Impresion.plantillas),
                                                       selectinload(Impresion.imagen))).all()
            for imp in imps:
                vig = [g for g in imp.plantillas if g.vigente]
                if not todas and vig and vig[0].algoritmo == alg and vig[0].modelo_red == mod:
                    continue
                if vig and vig[0].algoritmo.endswith(MANUAL) and not incluir_manuales:
                    continue
                if not self.almacen.verificar(imp.imagen.ruta, imp.imagen.sha256):
                    raise RuntimeError(f"la imagen de la impresión {imp.id} no coincide con su SHA-256")
                datos = self.almacen.leer(imp.imagen.ruta, imp.imagen.sha256)
                p = cadena.procesar(io.leer(bio.BytesIO(datos)), self.cfg, imp.imagen.sha256)["plantilla"]
                for g in vig:
                    g.vigente = False
                imp.plantillas.append(self._plantilla_guardada(p, imp.imagen.sha256))
                imp.calidad = int(p.calidad)
                hechas.append(imp.id)
            self._auditar(s, "reprocesamiento", {"impresiones": hechas})
            s.commit()
        self._buscador = None
        return hechas
