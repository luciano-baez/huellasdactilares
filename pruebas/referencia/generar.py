# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Genera los vectores de referencia: una impresión sintética fija y la salida de cada etapa.
Son el contrato que deben cumplir las versiones en C++ y Rust (docs/formatos.md).
Regenerarlos solo cuando un cambio en el algoritmo sea intencional:  python pruebas/referencia/generar.py"""
import json
import pathlib
import sys

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))

from huellas import __version__, cadena, imagen as io, sinteticas as S  # noqa: E402

GUARDAR = ["mascara", "normalizada", "orientacion", "coherencia", "periodo", "realzada", "binaria",
           "esqueleto", "candidatas", "singulares", "plantilla"]


def main():
    d = S.dedo(3, "V", semilla=3)
    im = S.impresion(d, semilla=30, dificultad=0.3)
    io.escribir(AQUI / "entrada.png", im.imagen)
    img = io.leer(AQUI / "entrada.png")            # se procesa lo leído del PNG, como hará cualquier versión
    r = cadena.procesar(img, sha256=io.sha256(AQUI / "entrada.png"))
    cadena.guardar(r, AQUI / "salida", GUARDAR)
    (AQUI / "salida" / "version.json").write_text(json.dumps({"version": __version__}))
    print(len(r["plantilla"].minucias), "minucias;", r["clase"])


if __name__ == "__main__":
    main()
