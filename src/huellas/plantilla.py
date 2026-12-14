# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""La plantilla: lo que el sistema guarda de una huella para compararla (sección 07 y 11 del sitio).
El formato JSON está especificado en docs/formatos.md."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, replace

from . import __version__

TIPOS_MINUCIA = ("terminacion", "bifurcacion")
MANUAL = "+manual"          # sufijo del algoritmo de una plantilla con las minucias editadas a mano
MAXIMO_MINUCIAS = 300
CLASES = ("arco", "presilla_interna", "presilla_externa", "verticilo", "desconocida")


@dataclass
class Minucia:
    x: int
    y: int
    angulo: float            # radianes, [0, 2π), y hacia abajo
    tipo: str                # "terminacion" o "bifurcacion"
    calidad: float = 1.0     # [0, 1]

    def __post_init__(self):
        if self.tipo not in TIPOS_MINUCIA:
            raise ValueError(f"tipo de minucia desconocido: {self.tipo}")
        self.angulo = float(self.angulo) % (2 * math.pi)


@dataclass
class Singular:
    tipo: str                # "nucleo" o "delta"
    x: float
    y: float


@dataclass
class Plantilla:
    ancho: int
    alto: int
    minucias: list[Minucia] = field(default_factory=list)
    singulares: list[Singular] = field(default_factory=list)
    clase: str = "desconocida"
    calidad: int = 0
    ppp: int = 500
    sha256: str = ""
    algoritmo: str = f"clasico-{__version__}"
    parametros: dict = field(default_factory=dict)
    minucias_red: list[Minucia] = field(default_factory=list)   # opcional: las del extractor aprendido
    modelo_red: str = ""                                          # identificador del modelo que las extrajo

    def ordenar(self):
        self.minucias.sort(key=lambda m: (m.y, m.x, m.tipo))
        self.minucias_red.sort(key=lambda m: (m.y, m.x, m.tipo))
        return self

    def a_dict(self):
        self.ordenar()
        d = {
            "formato": "huellas-plantilla",
            "version_formato": 1,
            "algoritmo": self.algoritmo,
            "parametros": self.parametros,
            "imagen": {"ancho": self.ancho, "alto": self.alto, "ppp": self.ppp, "sha256": self.sha256},
            "calidad": int(self.calidad),
            "clase": self.clase,
            "singulares": [{"tipo": s.tipo, "x": round(s.x, 1), "y": round(s.y, 1)} for s in self.singulares],
            "minucias": [{"x": int(m.x), "y": int(m.y), "angulo": round(m.angulo, 4), "tipo": m.tipo,
                          "calidad": round(float(m.calidad), 3)} for m in self.minucias],
        }
        if self.minucias_red:
            d["minucias_red"] = [{"x": int(m.x), "y": int(m.y), "angulo": round(m.angulo, 4), "tipo": m.tipo,
                                  "calidad": round(float(m.calidad), 3)} for m in self.minucias_red]
            d["modelo_red"] = self.modelo_red
        return d

    @property
    def manual(self):
        return self.algoritmo.endswith(MANUAL)

    def con_minucias(self, minucias, editor="", basada_en=None):
        """Una copia con las minucias clásicas reemplazadas por `minucias` (dicts o Minucia), editadas a mano.
        Se conservan la calidad, la clase, los singulares y las minucias de la red. Valida tipos y que cada
        minucia caiga dentro de la imagen; los cambios quedan en parametros["edicion"]."""
        if len(minucias) > MAXIMO_MINUCIAS:
            raise ValueError(f"demasiadas minucias (máximo {MAXIMO_MINUCIAS})")
        nuevas = []
        for m in minucias:
            if isinstance(m, dict):
                m = Minucia(x=int(round(float(m["x"]))), y=int(round(float(m["y"]))), angulo=float(m["angulo"]),
                            tipo=str(m["tipo"]), calidad=min(1.0, max(0.0, float(m.get("calidad", 1.0)))))
            if not (0 <= m.x < self.ancho and 0 <= m.y < self.alto):
                raise ValueError(f"minucia fuera de la imagen: ({m.x}, {m.y})")
            if not math.isfinite(m.angulo):
                raise ValueError("ángulo inválido")
            nuevas.append(m)
        # una minucia sigue igual si coincide en posición y tipo y su ángulo difiere menos de 0,001 rad
        # (los ángulos se guardan con 4 decimales: redondear para comparar fallaría en los empates)
        libres = list(self.minucias)
        iguales = 0
        for m in nuevas:
            for k, o in enumerate(libres):
                d = abs((m.angulo - o.angulo + math.pi) % (2 * math.pi) - math.pi)
                if (int(o.x), int(o.y), o.tipo) == (int(m.x), int(m.y), m.tipo) and d < 1e-3:
                    del libres[k]
                    iguales += 1
                    break
        edicion = {"editor": editor, "basada_en": basada_en, "agregadas": len(nuevas) - iguales,
                   "quitadas": len(self.minucias) - iguales, "total": len(nuevas)}
        base = self.algoritmo[:-len(MANUAL)] if self.manual else self.algoritmo
        return replace(self, minucias=nuevas, algoritmo=base + MANUAL,
                       parametros={**self.parametros, "edicion": edicion}).ordenar()

    def a_json(self, indent=1):
        return json.dumps(self.a_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def de_dict(cls, d):
        if d.get("formato") != "huellas-plantilla":
            raise ValueError("no es una plantilla de huellas")
        im = d["imagen"]
        return cls(ancho=im["ancho"], alto=im["alto"], ppp=im.get("ppp", 500), sha256=im.get("sha256", ""),
                   minucias=[Minucia(**m) for m in d["minucias"]],
                   singulares=[Singular(**s) for s in d.get("singulares", [])],
                   clase=d.get("clase", "desconocida"), calidad=d.get("calidad", 0),
                   algoritmo=d.get("algoritmo", ""), parametros=d.get("parametros", {}),
                   minucias_red=[Minucia(**m) for m in d.get("minucias_red", [])],
                   modelo_red=d.get("modelo_red", ""))

    @classmethod
    def de_json(cls, texto):
        return cls.de_dict(json.loads(texto))

    def guardar(self, ruta):
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(self.a_json())

    @classmethod
    def cargar(cls, ruta):
        with open(ruta, encoding="utf-8") as f:
            return cls.de_json(f.read())
