# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Adelgazamiento de Zhang y Suen (1984), sección 06: borra en dos subpasos los píxeles del borde de las
crestas que no rompen la conexión, hasta dejar líneas de un píxel."""
import numpy as np


def zhang_suen(binaria):
    b = np.asarray(binaria).astype(np.uint8).copy()
    while True:
        cambio = False
        for paso in (0, 1):
            P = np.pad(b, 1)
            p2, p3, p4 = P[:-2, 1:-1], P[:-2, 2:], P[1:-1, 2:]
            p5, p6, p7 = P[2:, 2:], P[2:, 1:-1], P[2:, :-2]
            p8, p9 = P[1:-1, :-2], P[:-2, :-2]
            vec = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            vecinos = sum(v.astype(int) for v in vec[:8])
            transiciones = sum(((vec[i] == 0) & (vec[i + 1] == 1)).astype(int) for i in range(8))
            if paso == 0:
                c = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                c = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            borrar = (b == 1) & (vecinos >= 2) & (vecinos <= 6) & (transiciones == 1) & c
            if borrar.any():
                b[borrar] = 0
                cambio = True
        if not cambio:
            return b.astype(bool)
