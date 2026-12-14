# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Calidad de la imagen (sección 05). Medida propia y sencilla, no es NFIQ 2: combina la coherencia de la
orientación (crestas bien definidas) con el área útil. Sirve para rechazar capturas y para ponderar minucias."""
import numpy as np

from . import filtros


def calidad(coherencia, mascara, bloque=12, coherencia_buena=0.6):
    """Devuelve (mapa en [0, 1], resumen con el valor global de 0 a 100)."""
    q = np.clip(filtros.promedio(coherencia, bloque // 2) / coherencia_buena, 0, 1) * mascara
    area = float(mascara.mean())
    if area == 0:
        return q, {"global": 0, "area": 0.0, "coherencia_media": 0.0}
    media = float(q[mascara].mean())
    factor_area = min(1.0, area / 0.4)            # una captura que cubre menos del 40 % pierde puntos
    return q, {"global": int(round(100 * media * factor_area)), "area": round(area, 3),
               "coherencia_media": round(float(coherencia[mascara].mean()), 3)}
