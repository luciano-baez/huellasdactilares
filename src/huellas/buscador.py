# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Búsqueda 1:N en memoria (sección 10 del sitio: cómo funciona un AFIS).

1. Preselección: cilindros MCC de baja resolución de todas las plantillas de la galería, apilados en una sola
   matriz. La similitud de cada cilindro de la consulta contra todos los de la galería sale de unas pocas
   multiplicaciones de matrices; el puntaje rápido de cada plantilla es el promedio de sus mejores
   coincidencias (sin relajación). Se queda la fracción `penetracion` de la galería con mejor puntaje.
2. Comparación fina de los preseleccionados con el comparador configurado (MCC con los cilindros
   precalculados y, si las plantillas lo permiten, fusión con las minucias de la red).
3. Lista de candidatos ordenada por puntaje.

No se filtra por clase: con la clasificación actual (62 % de aciertos) el filtro perdería muchos dedos
verdaderos, y ese error no se corrige después (sección 08).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import comparacion, mcc

PRESELECCION = dict(R=70.0, NS=8, ND=6, sigma_s=28 / 3)


def _arr(minucias):
    return comparacion._arreglo(minucias)[0]


@dataclass
class Candidato:
    impresion: int
    persona: str
    dedo: int
    puntaje: float
    preseleccion: float

    def a_dict(self):
        return {"impresion": self.impresion, "persona": self.persona, "dedo": self.dedo,
                "puntaje": round(self.puntaje, 4), "preseleccion": round(self.preseleccion, 4)}


class _Entrada:
    def __init__(self, impresion, persona, dedo, plantilla, param_mcc, param_pre):
        self.impresion, self.persona, self.dedo, self.plantilla = impresion, persona, dedo, plantilla
        a = _arr(plantilla.minucias)
        self.cil = mcc.cilindros(a, **param_mcc) if len(a) >= 3 else None
        r = _arr(plantilla.minucias_red) if plantilla.minucias_red else np.zeros((0, 3))
        self.cil_red = mcc.cilindros(r, **param_mcc) if len(r) >= 3 else None
        self.pre = mcc.cilindros(a, **param_pre) if len(a) >= 3 else None
        self.pre_red = mcc.cilindros(r, **param_pre) if len(r) >= 3 else None


class Buscador:
    def __init__(self, cfg):
        self.cfg = cfg
        b = cfg.get("busqueda", {})
        self.penetracion = float(b.get("penetracion", 0.1))
        self.minimo_preseleccion = int(b.get("minimo_preseleccion", 20))
        self.mejores_pre = int(b.get("mejores_preseleccion", 8))
        self.param_mcc = {**mcc.DEFECTO, **cfg.get("mcc", {})}
        self.param_pre = {**mcc.DEFECTO, **PRESELECCION, **b.get("cilindros", {})}
        self.metodo = cfg["comparacion"].get("metodo", "mcc")
        self.fusionar = cfg["comparacion"].get("fusionar_red", True)
        self._comparar_plantillas = comparacion.comparador_plantillas(cfg)
        self.entradas: dict[int, _Entrada] = {}
        self._matriz = None

    # ------------------------------------------------------------------ galería
    def agregar(self, impresion, persona, dedo, plantilla):
        self.entradas[impresion] = _Entrada(impresion, persona, dedo, plantilla, self.param_mcc, self.param_pre)
        self._matriz = None

    def quitar(self, impresion):
        self.entradas.pop(impresion, None)
        self._matriz = None

    def __len__(self):
        return len(self.entradas)

    def _armar(self):
        ids = [e.impresion for e in self.entradas.values()]
        self._matriz = {"ids": np.array(ids), "clasico": self._apilar("pre"), "red": self._apilar("pre_red"),
                        "modelos": [e.plantilla.modelo_red for e in self.entradas.values()]}

    def _apilar(self, atributo):
        vals, val, ang, seg = [], [], [], []
        for k, e in enumerate(self.entradas.values()):
            c = getattr(e, atributo)
            if c is None:
                continue
            ok = c.valido
            vals.append(c.valores[ok].astype(np.float32))
            val.append(c.validas[ok].astype(np.float32))
            ang.append(c.minucias[ok, 2])
            seg.append(np.full(int(ok.sum()), k))
        if not vals or sum(len(v) for v in vals) == 0:
            return None
        V = np.concatenate(vals)
        return dict(V=V, V2=V * V, W=np.concatenate(val), ang=np.concatenate(ang), seg=np.concatenate(seg))

    def _puntaje_rapido(self, minucias, M, n):
        """Puntaje rápido de cada plantilla de la galería contra estas minucias, y si cada una tiene datos."""
        a = _arr(minucias) if minucias else np.zeros((0, 3))
        if M is None or len(a) < 3:
            return None
        q = mcc.cilindros(a, **self.param_pre)
        Q = q.valores[q.valido].astype(np.float32)
        QW = q.validas[q.valido].astype(np.float32)
        if len(Q) == 0:
            return None
        # similitud MCC restringida a las celdas válidas en los dos cilindros (como mcc.similitudes)
        comunes = QW @ M["W"].T
        na2 = (Q * Q) @ M["W"].T
        nb2 = QW @ M["V2"].T
        ab = Q @ M["V"].T
        dif = np.sqrt(np.maximum(na2 + nb2 - 2 * ab, 0))
        suma = np.sqrt(na2) + np.sqrt(nb2)
        G = np.where(suma > 0, 1 - dif / np.maximum(suma, 1e-9), 0.0)
        celdas = q.validas.shape[1]
        ok = comunes >= self.param_pre["min_me"] * 0.78 * celdas
        dt = np.abs((q.minucias[q.valido, 2][:, None] - M["ang"][None, :] + np.pi) % (2 * np.pi) - np.pi)
        G = np.where(ok & (dt <= self.param_pre["delta_theta"]), G, 0.0)
        mejor = G.max(0)                                   # mejor coincidencia de cada cilindro de la galería
        # promedio de las k mejores de cada plantilla
        orden = np.lexsort((-mejor, M["seg"]))
        seg = M["seg"][orden]
        rango = np.arange(len(seg)) - np.searchsorted(seg, seg, side="left")
        sel = rango < self.mejores_pre
        suma_k = np.bincount(seg[sel], weights=mejor[orden][sel], minlength=n)
        cuenta = np.bincount(M["seg"], minlength=n)
        k = np.minimum(cuenta, self.mejores_pre)
        return suma_k / np.maximum(k, 1) * np.minimum(1.0, k / self.mejores_pre), cuenta > 0

    def preseleccion(self, plantilla):
        """Puntaje rápido de cada impresión de la galería: {impresion: puntaje}. Si la consulta y la impresión
        traen minucias de la red del mismo modelo, se promedian los dos puntajes rápidos."""
        if self._matriz is None:
            self._armar()
        M = self._matriz
        n = len(M["ids"])
        if n == 0:
            return {}
        r1 = self._puntaje_rapido(plantilla.minucias, M["clasico"], n)
        pre = r1[0] if r1 is not None else np.zeros(n)
        if self.fusionar and plantilla.minucias_red:
            r2 = self._puntaje_rapido(plantilla.minucias_red, M["red"], n)
            if r2 is not None:
                mismo = np.array([m == plantilla.modelo_red for m in M["modelos"]]) & r2[1]
                pre = np.where(mismo, (pre + r2[0]) / 2, pre)
        return {int(i): float(p) for i, p in zip(M["ids"], pre)}

    def _fino(self, plantilla, q_cil, q_red, e):
        if self.metodo != "mcc":
            return self._comparar_plantillas(plantilla, e.plantilla).puntaje
        p = 0.0
        if q_cil is not None and e.cil is not None:
            p = mcc.puntaje(q_cil, e.cil, mcc.similitudes(q_cil, e.cil, **self.param_mcc), **self.param_mcc)[0]
        if (self.fusionar and q_red is not None and e.cil_red is not None
                and plantilla.modelo_red == e.plantilla.modelo_red):
            pr = mcc.puntaje(q_red, e.cil_red, mcc.similitudes(q_red, e.cil_red, **self.param_mcc), **self.param_mcc)[0]
            p = (p + pr) / 2
        return float(p)

    def buscar(self, plantilla, n=10, penetracion=None):
        """Los n mejores candidatos. Con penetracion=1 compara contra toda la galería."""
        if not self.entradas:
            return []
        pen = self.penetracion if penetracion is None else penetracion
        pre = self.preseleccion(plantilla)
        k = min(len(pre), max(self.minimo_preseleccion, math.ceil(pen * len(pre)), n))
        elegidos = sorted(pre, key=lambda i: -pre[i])[:k]
        a = _arr(plantilla.minucias)
        q_cil = mcc.cilindros(a, **self.param_mcc) if len(a) >= 3 else None
        r = _arr(plantilla.minucias_red) if plantilla.minucias_red else np.zeros((0, 3))
        q_red = mcc.cilindros(r, **self.param_mcc) if len(r) >= 3 else None
        cand = []
        for i in elegidos:
            e = self.entradas[i]
            cand.append(Candidato(i, e.persona, e.dedo, self._fino(plantilla, q_cil, q_red, e), pre[i]))
        cand.sort(key=lambda c: -c.puntaje)
        return cand[:n]
