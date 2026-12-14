# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Binarización (sección 06): después del realce, una cresta es simplemente donde la respuesta es positiva."""


def binarizar(realzada, mascara):
    return (realzada > 0) & mascara
