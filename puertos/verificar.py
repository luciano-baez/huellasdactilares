# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Verifica un puerto (C++ o Rust) contra los vectores de referencia (pruebas/referencia) y contra el
comparador MCC de Python. Mismas tolerancias que pruebas/unitarias/test_referencia.py.

    python puertos/verificar.py cpp|rust [--pares N]
"""
import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from huellas import cadena, comparacion, config as configuracion, imagen as io, sinteticas as S  # noqa: E402
from huellas.plantilla import Plantilla  # noqa: E402

REF = RAIZ / "pruebas" / "referencia"
BINARIOS = {"cpp": RAIZ / "puertos" / "cpp" / "build" / "huellas-cpp",
            "rust": RAIZ / "puertos" / "rust" / "target" / "release" / "huellas-rust"}
fallas = []


def ver(nombre, ok, detalle=""):
    print(f"  {'bien ' if ok else 'FALLA'} {nombre}{(': ' + detalle) if detalle else ''}")
    if not ok:
        fallas.append(nombre)


def correr(binario, *args):
    r = subprocess.run([str(binario), *map(str, args)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"{binario.name} {' '.join(map(str, args))} falló:\n{r.stderr}")
    return json.loads(r.stdout)


def referencia(binario, carpeta):
    print("Vectores de referencia")
    correr(binario, "procesar", REF / "entrada.png", "-o", carpeta)
    act, ref = cadena.cargar(carpeta), cadena.cargar(REF / "salida")
    for campo, tol in [("normalizada", 1e-4), ("coherencia", 1e-4), ("periodo", 1e-3), ("realzada", 1e-3)]:
        d = float(np.abs(act[campo] - ref[campo]).max())
        ver(campo, d < tol, f"diferencia máxima {d:.2e} (tolerancia {tol:g})")
    # fuera de la máscara el gradiente es nulo y el ángulo sale del signo de residuos de redondeo (~1e-12):
    # ninguna etapa lo usa, así que se compara dentro de la máscara y lo de afuera solo se informa
    dif = np.abs((act["orientacion"] - ref["orientacion"] + np.pi / 2) % np.pi - np.pi / 2)
    dentro = ref["mascara"]
    d = float(dif[dentro].max())
    ver("orientacion", d < 1e-4, f"diferencia máxima {d:.2e} (módulo π) dentro de la máscara; "
        f"{int((dif[~dentro] > 1e-4).sum())} píxeles distintos fuera, sin uso")
    for campo in ("mascara", "binaria", "esqueleto"):
        f = float((act[campo] != ref[campo]).mean())
        ver(campo, f < 1e-3, f"{f:.2e} de los píxeles distintos")
    esperada = json.loads((REF / "salida" / "plantilla.json").read_text())
    obtenida = json.loads((carpeta / "plantilla.json").read_text())
    ver("plantilla: minucias", obtenida["minucias"] == esperada["minucias"],
        f"{len(obtenida['minucias'])} minucias, {len(esperada['minucias'])} esperadas")
    ver("plantilla: clase", obtenida["clase"] == esperada["clase"], obtenida["clase"])
    ver("plantilla: singulares", obtenida["singulares"] == esperada["singulares"])
    ref_cand = json.loads((REF / "salida" / "09_candidatas.json").read_text())
    act_cand = json.loads((carpeta / "09_candidatas.json").read_text())
    motivos = [(c["x"], c["y"], c["tipo"], c["motivo"]) for c in act_cand] == \
              [(c["x"], c["y"], c["tipo"], c["motivo"]) for c in ref_cand]
    ver("candidatas y motivos de descarte", motivos, f"{len(act_cand)} candidatas")
    Plantilla.cargar(carpeta / "plantilla.json")          # Python lee la plantilla del puerto


def comparaciones(binario, carpeta, pares):
    print(f"Comparación MCC contra Python ({pares} pares de impresiones sintéticas)")
    cfg = configuracion.defecto()
    comparar = comparacion.comparador_plantillas(cfg)
    plantillas = []
    for k in range(pares):
        d = S.dedo(k % 5, "AIEVI"[k % 5], semilla=100 + k)
        for j in range(2):
            ruta = carpeta / f"s{k}_{j}.png"
            io.escribir(ruta, S.impresion(d, semilla=1000 + 10 * k + j, dificultad=0.4).imagen)
            p = cadena.procesar(io.leer(ruta), cfg)["plantilla"]
            p.guardar(carpeta / f"s{k}_{j}.json")
            p = Plantilla.cargar(carpeta / f"s{k}_{j}.json")    # con los ángulos redondeados, como los lee el puerto
            plantillas.append((carpeta / f"s{k}_{j}.json", p))
    peor, distintas = 0.0, 0
    for i in range(0, len(plantillas), 2):
        for j in (i + 1, (i + 2) % len(plantillas)):     # un par genuino y uno impostor
            (ra, pa), (rb, pb) = plantillas[i], plantillas[j]
            esperado = comparar(pa, pb).puntaje
            obtenido = correr(binario, "comparar", ra, rb)["puntaje_exacto"]
            peor = max(peor, abs(obtenido - esperado))
            distintas += abs(obtenido - esperado) > 1e-9
    ver("puntajes MCC", peor < 1e-9, f"diferencia máxima {peor:.1e}; {distintas} pares distintos")
    # extracción sobre las mismas imágenes: las minucias del puerto y las de Python
    iguales = 0
    for ruta, p in plantillas:
        q = correr(binario, "procesar", ruta.with_suffix(".png"), "-o", carpeta / "x")
        obt = json.loads((carpeta / "x" / "plantilla.json").read_text())["minucias"]
        iguales += obt == p.a_dict()["minucias"]
    ver("minucias idénticas en impresiones sintéticas", iguales == len(plantillas), f"{iguales} de {len(plantillas)}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("puerto", choices=sorted(BINARIOS))
    a.add_argument("--pares", type=int, default=10)
    a = a.parse_args()
    binario = BINARIOS[a.puerto]
    if not binario.exists():
        raise SystemExit(f"falta compilar: {binario}")
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        referencia(binario, t / "ref")
        comparaciones(binario, t, a.pares)
    print("todo bien" if not fallas else f"{len(fallas)} falla(s): {', '.join(fallas)}")
    sys.exit(1 if fallas else 0)


if __name__ == "__main__":
    main()
