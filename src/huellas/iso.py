# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Plantillas en formato ISO/IEC 19794-2:2005 (registro binario «FMR», sección 11 del sitio).

Es el formato de minucias que aceptan la mayoría de los sistemas comerciales. Estructura (big-endian):

    Encabezado del registro (24 bytes)
      "FMR\\0"  " 20\\0"  largo total (4)  equipo (2: certificación 4 bits + tipo de dispositivo 12 bits)
      ancho (2)  alto (2)  resolución x (2, píxeles por cm)  resolución y (2)  vistas (1)  reservado (1)
    Por cada vista de dedo
      posición del dedo (1)  número de vista (4 bits) + tipo de impresión (4 bits)  calidad (1, 0–100)
      cantidad de minucias (1)
      por minucia (6 bytes): tipo (2 bits: 01 terminación, 10 bifurcación, 00 otra) + x (14 bits)
                             reservado (2 bits) + y (14 bits)  ángulo (1, unidades de 360/256 grados)
                             calidad (1, 1–100; 0 = no informada)
      largo de los datos extendidos (2) y los datos extendidos
    Datos extendidos opcionales: núcleos y deltas (tipo 0x0002), sin ángulos.

Conversión de ángulos. Aquí (docs/formatos.md) el ángulo crece en sentido horario tal como se ve la imagen
y una terminación apunta hacia afuera de la cresta. En la norma crece en sentido antihorario y la dirección
es la de la bisectriz de la horquilla: para una bifurcación, hacia las ramas (igual que aquí); para una
terminación, la del valle que se bifurca alrededor de ella, o sea, hacia adentro de la cresta. Entonces:

    ángulo_iso = −(θ + π·[terminación])   (módulo 2π)

La norma ubica la terminación en la bifurcación del valle, unos píxeles más allá de donde termina el
esqueleto de la cresta; no se corrige (la diferencia queda dentro de la tolerancia de cualquier comparador).
"""
from __future__ import annotations

import math
import struct

from .plantilla import Minucia, Plantilla, Singular

FORMATO = b"FMR\x00"
VERSION = b" 20\x00"
MAXIMO = 255
TIPO_ISO = {"terminacion": 1, "bifurcacion": 2}
TIPO_NUESTRO = {1: "terminacion", 2: "bifurcacion"}
IMPRESION = {"posada": 0, "rodada": 1, "posada_tinta": 2, "rodada_tinta": 3, "latente": 7, "barrida": 8}
UNIDAD = 2 * math.pi / 256
NUCLEO_DELTA = 0x0002


class ErrorISO(ValueError):
    pass


def _angulo_iso(m):
    a = -(m.angulo + (math.pi if m.tipo == "terminacion" else 0.0))
    return int(round((a % (2 * math.pi)) / UNIDAD)) % 256


def _angulo_nuestro(codigo, tipo):
    a = -(codigo * UNIDAD) - (math.pi if tipo == "terminacion" else 0.0)
    return a % (2 * math.pi)


def _nucleos_deltas(singulares, ancho, alto):
    dentro = lambda s: 0 <= s.x < min(ancho, 1 << 14) and 0 <= s.y < min(alto, 1 << 14)  # noqa: E731
    nucleos = [s for s in singulares if s.tipo == "nucleo" and dentro(s)][:15]
    deltas = [s for s in singulares if s.tipo == "delta" and dentro(s)][:15]
    if not nucleos and not deltas:
        return b""
    d = bytes([len(nucleos)])                       # tipo de información 00: sin ángulos
    d += b"".join(struct.pack(">HH", int(round(s.x)), int(round(s.y))) for s in nucleos)
    d += bytes([len(deltas)])
    d += b"".join(struct.pack(">HH", int(round(s.x)), int(round(s.y))) for s in deltas)
    return struct.pack(">HH", NUCLEO_DELTA, len(d) + 4) + d


def escribir(p: Plantilla, dedo=0, tipo_impresion="posada", singulares=False, equipo=0):
    """La plantilla como registro ISO/IEC 19794-2:2005 (bytes). Solo las minucias clásicas: las de la red no
    tienen lugar en la norma. Si hay más de 255, se guardan las de mejor calidad. Con `singulares`, agrega
    núcleos y deltas como datos extendidos."""
    if not (0 <= int(dedo) <= 10):
        raise ErrorISO(f"posición de dedo fuera de rango: {dedo}")
    if p.ancho >= 1 << 14 or p.alto >= 1 << 14:
        raise ErrorISO("la imagen es demasiado grande para el formato (máximo 16383 píxeles)")
    minucias = sorted(p.minucias, key=lambda m: -m.calidad)[:MAXIMO]
    minucias.sort(key=lambda m: (m.y, m.x))
    cuerpo = bytearray()
    for m in minucias:
        if m.tipo not in TIPO_ISO:
            raise ErrorISO(f"tipo de minucia sin código ISO: {m.tipo}")
        cuerpo += struct.pack(">HHBB", (TIPO_ISO[m.tipo] << 14) | int(m.x), int(m.y) & 0x3FFF, _angulo_iso(m),
                              max(1, min(100, int(round(100 * m.calidad)))))
    extendido = _nucleos_deltas(p.singulares, p.ancho, p.alto) if singulares else b""
    vista = struct.pack(">BBBB", int(dedo), (0 << 4) | IMPRESION.get(tipo_impresion, 0),
                        max(0, min(100, int(p.calidad))), len(minucias))
    vista += bytes(cuerpo) + struct.pack(">H", len(extendido)) + extendido
    ppcm = int(round((p.ppp or 500) / 2.54))
    largo = 24 + len(vista)
    encabezado = FORMATO + VERSION + struct.pack(">IHHHHHBB", largo, equipo & 0xFFFF, p.ancho, p.alto, ppcm, ppcm, 1, 0)
    return encabezado + vista


def leer(datos: bytes, vista=0):
    """Un registro ISO/IEC 19794-2:2005 como Plantilla (la vista indicada). Devuelve (plantilla, dedo)."""
    if len(datos) < 24 or datos[:4] != FORMATO:
        raise ErrorISO("no es un registro de minucias ISO/IEC 19794-2 (falta «FMR»)")
    if datos[4:8] != VERSION:
        raise ErrorISO(f"versión no admitida: {datos[4:8]!r} (solo la de 2005, « 20»)")
    largo, _equipo, ancho, alto, rx, _ry, vistas, _ = struct.unpack(">IHHHHHBB", datos[8:24])
    if largo != len(datos):
        raise ErrorISO(f"el largo declarado ({largo}) no coincide con el del archivo ({len(datos)})")
    if not 0 <= vista < vistas:
        raise ErrorISO(f"el registro tiene {vistas} vista(s)")
    pos = 24
    for k in range(vistas):
        if pos + 4 > len(datos):
            raise ErrorISO("registro truncado")
        dedo, _vt, calidad, n = struct.unpack(">BBBB", datos[pos:pos + 4])
        pos += 4
        fin = pos + 6 * n
        if fin + 2 > len(datos):
            raise ErrorISO("registro truncado")
        minucias = []
        for j in range(n):
            a, b, ang, q = struct.unpack(">HHBB", datos[pos + 6 * j:pos + 6 * j + 6])
            tipo = TIPO_NUESTRO.get(a >> 14)
            if tipo is None:                     # «otra»: no tiene equivalente aquí
                continue
            minucias.append(Minucia(a & 0x3FFF, b & 0x3FFF, _angulo_nuestro(ang, tipo), tipo, (q or 100) / 100))
        (ext,) = struct.unpack(">H", datos[fin:fin + 2])
        extendido = datos[fin + 2:fin + 2 + ext]
        pos = fin + 2 + ext
        if k == vista:
            p = Plantilla(ancho=ancho, alto=alto, minucias=minucias, calidad=calidad,
                          ppp=int(round(rx * 2.54)) if rx else 500, algoritmo="iso19794-2",
                          singulares=_leer_singulares(extendido))
            return p.ordenar(), dedo
    raise ErrorISO("vista no encontrada")


def _leer_singulares(ext):
    out, pos = [], 0
    while pos + 4 <= len(ext):
        tipo, largo = struct.unpack(">HH", ext[pos:pos + 4])
        if largo < 4:
            break
        d = ext[pos + 4:pos + largo]
        if tipo == NUCLEO_DELTA and d:
            try:
                info, n = d[0] >> 6, d[0] & 0x0F
                paso = 5 if info == 1 else 4
                i = 1
                for _ in range(n):
                    x, y = struct.unpack(">HH", d[i:i + 4])
                    out.append(Singular("nucleo", x & 0x3FFF, y & 0x3FFF))
                    i += paso
                info, n = d[i] >> 6, d[i] & 0x0F
                paso = 7 if info == 1 else 4
                i += 1
                for _ in range(n):
                    x, y = struct.unpack(">HH", d[i:i + 4])
                    out.append(Singular("delta", x & 0x3FFF, y & 0x3FFF))
                    i += paso
            except (IndexError, struct.error):
                pass
        pos += largo
    return out
