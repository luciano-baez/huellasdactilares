# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Comparación de tiempos de Python, C++ y Rust, como en la sección 16 del sitio: la mediana de varias
corridas de cada etapa, verificando que las tres versiones den la misma salida.

    python puertos/medir.py [--imagenes 'datos/fvc2002/DB1_B/*.tif'] [--corridas 5] [-o puertos/tiempos.json]

Sin imágenes propias usa 20 impresiones sintéticas. Mide la extracción completa por etapa (promedio por
imagen), el cálculo de los cilindros MCC y la comparación de todas contra todas (promedio por par).
"""
import argparse
import glob
import json
import pathlib
import platform
import statistics
import subprocess
import sys
import tempfile
import time

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from huellas import config as configuracion, imagen as io, mcc, sinteticas as S  # noqa: E402
from huellas.binarizacion import binarizar  # noqa: E402
from huellas.adelgazamiento import zhang_suen  # noqa: E402
from huellas.calidad import calidad  # noqa: E402
from huellas.comparacion import _arreglo  # noqa: E402
from huellas.frecuencia import frecuencia  # noqa: E402
from huellas.minucias import extraer  # noqa: E402
from huellas.normalizacion import normalizar  # noqa: E402
from huellas.orientacion import orientacion  # noqa: E402
from huellas.realce import realzar  # noqa: E402
from huellas.segmentacion import segmentar  # noqa: E402
from huellas.singulares import clasificar, singulares  # noqa: E402

BINARIOS = {"C++": RAIZ / "puertos" / "cpp" / "build" / "huellas-cpp",
            "Rust": RAIZ / "puertos" / "rust" / "target" / "release" / "huellas-rust"}
ETAPAS = ["segmentar", "normalizar", "orientacion", "frecuencia", "calidad", "realzar", "binarizar", "adelgazar",
          "minucias", "singulares"]


def medir_python(rutas):
    """Lo mismo que `medir` de los puertos, con las funciones de Python y los parámetros por defecto."""
    cfg = configuracion.defecto()
    param_min = {k: v for k, v in cfg["minucias"].items() if k != "metodo"}
    etapas = dict.fromkeys(ETAPAS, 0.0)
    plantillas, total_min = [], 0
    for ruta in rutas:
        img = io.leer(ruta)
        t = time.perf_counter()

        def marca(etapa):
            nonlocal t
            ahora = time.perf_counter()
            etapas[etapa] += (ahora - t) * 1000
            t = ahora
        m = segmentar(img, **cfg["segmentacion"]); marca("segmentar")                      # noqa: E702
        n = normalizar(img, m, **cfg["normalizacion"]); marca("normalizar")                # noqa: E702
        th, coh = orientacion(n, m, **cfg["orientacion"]); marca("orientacion")             # noqa: E702
        per = frecuencia(n, th, m, **cfg["frecuencia"]); marca("frecuencia")                # noqa: E702
        q, _ = calidad(coh, m, **cfg["calidad"]); marca("calidad")                          # noqa: E702
        rz = realzar(n, th, per, m, **cfg["realce"]); marca("realzar")                      # noqa: E702
        b = binarizar(rz, m); marca("binarizar")                                            # noqa: E702
        e = zhang_suen(b); marca("adelgazar")                                               # noqa: E702
        fin, _ = extraer(e, m, q, th, **param_min); marca("minucias")                       # noqa: E702
        clasificar(singulares(th, m, **cfg["singulares"])); marca("singulares")             # noqa: E702
        total_min += len(fin)
        plantillas.append(fin)
    prm = {**mcc.DEFECTO, **cfg["mcc"]}
    t = time.perf_counter()
    cil = [mcc.cilindros(_arreglo(p)[0], **prm) for p in plantillas]
    ms_cil = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    control, n = 0.0, 0
    for i, a in enumerate(cil):
        for j, b in enumerate(cil):
            if i != j:
                if len(a) >= 3 and len(b) >= 3:
                    control += mcc.puntaje(a, b, mcc.similitudes(a, b, **prm), **prm)[0]
                n += 1
    ms_cmp = (time.perf_counter() - t) * 1000
    k = len(rutas)
    return {"implementacion": "python", "imagenes": k, "extraccion_ms": sum(etapas.values()) / k,
            "cilindros_ms": ms_cil / k, "comparaciones": n, "comparacion_us": 1000 * ms_cmp / max(n, 1),
            "suma_puntajes": round(control, 6), "minucias": total_min,
            "etapas_ms": {e: v / k for e, v in etapas.items()}}


def medir_puerto(binario, rutas):
    r = subprocess.run([str(binario), "medir", *map(str, rutas)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def mediana(corridas):
    """Mediana de cada número entre las corridas (también dentro de etapas_ms)."""
    res = dict(corridas[0])
    for k in ("extraccion_ms", "cilindros_ms", "comparacion_us"):
        res[k] = round(statistics.median(c[k] for c in corridas), 3)
    res["etapas_ms"] = {e: round(statistics.median(c["etapas_ms"][e] for c in corridas), 3) for e in ETAPAS}
    return res


def version(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout.splitlines()[0]
    except (OSError, IndexError):
        return ""


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--imagenes", default="", help="patrón de las imágenes (por defecto, 20 sintéticas)")
    a.add_argument("--corridas", type=int, default=5)
    a.add_argument("-o", "--salida", default=str(RAIZ / "puertos" / "tiempos.json"))
    a = a.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        rutas = sorted(glob.glob(a.imagenes)) if a.imagenes else []
        origen = a.imagenes
        if not rutas:
            origen = "20 impresiones sintéticas (10 dedos × 2)"
            for k in range(10):
                d = S.dedo(k, "AIEVI"[k % 5], semilla=200 + k)
                for j in range(2):
                    ruta = pathlib.Path(tmp) / f"s{k}_{j}.png"
                    io.escribir(ruta, S.impresion(d, semilla=2000 + 10 * k + j, dificultad=0.4).imagen)
                    rutas.append(str(ruta))
        res = {}
        medidores = {"Python": lambda: medir_python(rutas)}
        medidores.update({n: (lambda b=b: medir_puerto(b, rutas)) for n, b in BINARIOS.items() if b.exists()})
        for nombre, f in medidores.items():
            res[nombre] = mediana([f() for _ in range(a.corridas)])
            print(f"{nombre}: extracción {res[nombre]['extraccion_ms']:.1f} ms, "
                  f"comparación {res[nombre]['comparacion_us']:.1f} µs", flush=True)
    controles = {n: (r["minucias"], round(r["suma_puntajes"], 5)) for n, r in res.items()}
    datos = {"imagenes": origen, "cantidad": len(rutas), "corridas": a.corridas, "tiempos": res,
             "iguales": len(set(controles.values())) == 1, "controles": controles,
             "maquina": platform.machine(), "python": platform.python_version(),
             "clang": version(["c++", "--version"]), "rustc": version(["rustc", "--version"])}
    pathlib.Path(a.salida).write_text(json.dumps(datos, ensure_ascii=False, indent=1))
    print("misma salida en las tres:", datos["iguales"], controles)
    py = res["Python"]
    print(f"\n{'etapa':<14}" + "".join(f"{n:>12}" for n in res))
    for e in ETAPAS + ["extraccion_ms", "cilindros_ms", "comparacion_us"]:
        fila = [r["etapas_ms"][e] if e in ETAPAS else r[e] for r in res.values()]
        print(f"{e:<14}" + "".join(f"{v:>12.3f}" for v in fila))
    for n, r in res.items():
        if n != "Python":
            print(f"{n}: {py['extraccion_ms'] / r['extraccion_ms']:.1f}× más rápido en la extracción, "
                  f"{py['comparacion_us'] / r['comparacion_us']:.1f}× en la comparación")


if __name__ == "__main__":
    main()
