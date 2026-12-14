# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Línea de comandos: `huellas <subcomando>`. Ver `huellas -h` y docs/formatos.md."""
from __future__ import annotations

import argparse
import json
import re
import os
import pathlib
import sys
import time

import numpy as np

from . import __version__
from . import cadena
from . import config as configuracion
from . import imagen as io
from . import vista

DESCRIPCION_ETAPAS = {
    "segmentar": "separa la huella del fondo (01_mascara.png)",
    "normalizar": "media 0 y desvío 1 locales (02_normalizada.npy)",
    "orientacion": "orientación y coherencia de las crestas (03_*.npy)",
    "frecuencia": "distancia entre crestas (04_periodo.npy)",
    "calidad": "mapa y valor global de calidad (05_calidad.*)",
    "realzar": "realce con filtros de Gabor (06_realzada.npy)",
    "binarizar": "crestas y fondo (07_binaria.png)",
    "adelgazar": "esqueleto de Zhang y Suen (08_esqueleto.png)",
    "minucias": "minucias candidatas y finales (09_candidatas.json)",
    "minucias_red": "minucias del extractor aprendido (09_candidatas_red.json)",
    "singulares": "núcleos, deltas y clase (10_singulares.json)",
}
EXTENSIONES = {".png", ".pgm", ".bmp", ".tif", ".tiff", ".jpg", ".jpeg"}


def _carpeta_y_estado(entrada, salida):
    """Si la entrada es una imagen, arranca de cero; si es una carpeta de trabajo, carga lo que haya."""
    entrada = pathlib.Path(entrada)
    if entrada.is_dir():
        return pathlib.Path(salida) if salida else entrada, cadena.cargar(entrada)
    if not entrada.exists():
        sys.exit(f"no existe: {entrada}")
    carpeta = pathlib.Path(salida) if salida else pathlib.Path("salida") / entrada.stem
    return carpeta, {"imagen": io.leer(entrada), "sha256": io.sha256(entrada)}


def _guardar_vistas(r, carpeta, etapas):
    for nombre in etapas:
        v = vista.de_etapa(r, nombre)
        if v is not None:
            io.escribir(pathlib.Path(carpeta) / f"{nombre}_ver.png", v)


def cmd_etapa(a):
    cfg = configuracion.cargar(a.config)
    carpeta, r = _carpeta_y_estado(a.entrada, a.salida)
    antes = set(r)
    hechas = cadena.ejecutar(r, a.comando, cfg)
    nuevos = [k for k in r if k not in antes]
    if not pathlib.Path(a.entrada).is_dir():
        nuevos.append("imagen")
    cadena.guardar(r, carpeta, nuevos)
    if a.ver:
        _guardar_vistas(r, carpeta, hechas)
    print(f"{carpeta}: {', '.join(hechas) or 'nada que hacer'}")


def cmd_servidor(a):
    try:
        import uvicorn

        from .servidor.api import crear_app
    except ImportError:
        sys.exit('el servidor necesita FastAPI: pip install -e ".[servidor]"')
    cfg = configuracion.cargar(a.config)
    app = crear_app(cfg, url=a.base or os.environ.get("HUELLAS_BASE_URL"), almacen=a.almacen)
    if not a.sin_precarga:
        t0 = time.perf_counter()
        n = len(app.state.repo.buscador())
        print(f"galería cargada: {n} impresiones en {time.perf_counter() - t0:.1f} s", flush=True)
    print(f"http://127.0.0.1:{a.puerto}/", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=a.puerto, log_level="warning")


def _imagenes(entradas):
    for e in entradas:
        p = pathlib.Path(e)
        if p.is_dir():
            yield from sorted(q for q in p.iterdir() if q.suffix.lower() in EXTENSIONES)
        else:
            yield p


def cmd_procesar(a):
    cfg = configuracion.cargar(a.config)
    rutas = list(_imagenes(a.entrada))
    for ruta in rutas:
        base = pathlib.Path(a.salida or "salida")
        carpeta = base / ruta.stem if (len(rutas) > 1 or a.salida is None) else base
        t0 = time.perf_counter()
        r = cadena.procesar_archivo(ruta, cfg)
        dt = time.perf_counter() - t0
        cadena.guardar(r, carpeta)
        if a.ver:
            _guardar_vistas(r, carpeta, [e.nombre for e in cadena.ETAPAS])
        p = r["plantilla"]
        print(f"{ruta.name}: {len(p.minucias)} minucias, clase {p.clase}, calidad {p.calidad}, "
              f"{dt * 1000:.0f} ms -> {carpeta}")


def cmd_generar(a):
    from . import sinteticas as S
    carpeta = pathlib.Path(a.salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    indice = {"dedos": [], "dificultad": a.dificultad, "semilla": a.semilla}
    for k in range(a.dedos):
        ident = k + 1
        d = S.dedo(ident, a.clase, semilla=a.semilla * 100003 + ident)
        imps = []
        for j in range(a.impresiones):
            nombre = f"d{ident:03d}_{j + 1}"
            im = S.impresion(d, semilla=a.semilla * 1000003 + ident * 101 + j, dificultad=a.dificultad)
            io.escribir(carpeta / f"{nombre}.png", im.imagen)
            io.escribir(carpeta / f"{nombre}_limpia.png", ~im.limpia)
            io.escribir(carpeta / f"{nombre}_mascara.png", im.mascara)
            io.escribir_campo(carpeta / f"{nombre}_orientacion.npy", im.orientacion)
            verdad = {"dedo": ident, "clase": S.CLASES[d.clase], "transformacion": im.transformacion,
                      "minucias": [{"x": int(x), "y": int(y), "angulo": round(ang, 4), "tipo": t}
                                   for x, y, ang, t in im.minucias]}
            (carpeta / f"{nombre}_verdad.json").write_text(json.dumps(verdad, ensure_ascii=False, indent=1))
            imps.append(nombre)
        indice["dedos"].append({"dedo": ident, "clase": S.CLASES[d.clase], "impresiones": imps})
        print(f"dedo {ident}: {S.CLASES[d.clase]}, {len(imps)} impresiones")
    (carpeta / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1))


def cmd_medir(a):
    """Procesa las impresiones sintéticas de una carpeta y compara las minucias con la verdad."""
    from . import evaluacion, filtros
    cfg = configuracion.cargar(a.config)
    carpeta = pathlib.Path(a.carpeta)
    indice = json.loads((carpeta / "indice.json").read_text())
    filas, tot = [], {"detectadas": 0, "verdaderas": 0, "emparejadas": 0}
    clases_ok = 0
    for dd in indice["dedos"]:
        for nombre in dd["impresiones"]:
            verdad = json.loads((carpeta / f"{nombre}_verdad.json").read_text())
            masc_v = io.leer_binaria(carpeta / f"{nombre}_mascara.png")
            r = cadena.procesar_archivo(carpeta / f"{nombre}.png", cfg)
            lejos = filtros.lejos_del_borde(masc_v, 14)     # la verdad solo existe lejos del borde del contacto
            det = [m for m in r["plantilla"].minucias if lejos[m.y, m.x]]
            m = evaluacion.extraccion(det, verdad["minucias"], tol_pos=a.tolerancia)
            m.update({"impresion": nombre, "clase_verdadera": verdad["clase"], "clase": r["clase"],
                      "calidad": r["plantilla"].calidad})
            clases_ok += r["clase"] == verdad["clase"]
            filas.append(m)
            for k in tot:
                tot[k] += m[k]
            print(f"{nombre}: verdaderas {m['verdaderas']:3d}  detectadas {m['detectadas']:3d}  "
                  f"precisión {m['precision']:.2f}  exhaustividad {m['exhaustividad']:.2f}  "
                  f"clase {r['clase']} ({verdad['clase']})")
    prec = tot["emparejadas"] / max(tot["detectadas"], 1)
    exh = tot["emparejadas"] / max(tot["verdaderas"], 1)
    resumen = {"impresiones": len(filas), "precision": round(prec, 3), "exhaustividad": round(exh, 3),
               "f1": round(2 * prec * exh / max(prec + exh, 1e-9), 3), "clase_correcta": round(clases_ok / max(len(filas), 1), 3),
               "tolerancia_px": a.tolerancia, "version": __version__}
    (carpeta / "medicion.json").write_text(json.dumps({"resumen": resumen, "impresiones": filas}, ensure_ascii=False, indent=1))
    print(json.dumps(resumen, ensure_ascii=False))


def _plantilla_de(entrada, cfg):
    """Plantilla e imagen a partir de un plantilla.json, una carpeta de trabajo o una imagen."""
    from .plantilla import Plantilla
    p = pathlib.Path(entrada)
    if p.is_dir():
        r = cadena.cargar(p)
        if "plantilla" not in r:
            cadena.ejecutar(r, "plantilla", cfg)
        return r["plantilla"], r.get("imagen")
    if p.suffix == ".json":
        img = p.parent / cadena.ARCHIVOS["imagen"]
        return Plantilla.cargar(p), io.leer(img) if img.exists() else None
    if p.suffix.lower() in (".fmr", ".iso", ".ist"):
        from . import iso
        return iso.leer(p.read_bytes())[0], None
    r = cadena.procesar_archivo(p, cfg)
    return r["plantilla"], r["imagen"]


def cmd_exportar(a):
    from . import iso
    cfg = configuracion.cargar(a.config)
    p, _ = _plantilla_de(a.entrada, cfg)
    datos = iso.escribir(p, dedo=a.dedo, singulares=a.singulares)
    pathlib.Path(a.salida).write_bytes(datos)
    print(f"{a.salida}: {len(datos)} bytes, {min(len(p.minucias), iso.MAXIMO)} minucias (ISO/IEC 19794-2:2005)")


def cmd_importar(a):
    from . import iso
    p, dedo = iso.leer(pathlib.Path(a.entrada).read_bytes(), vista=a.vista)
    p.guardar(a.salida)
    print(f"{a.salida}: {len(p.minucias)} minucias, dedo {dedo}, calidad {p.calidad}")


def cmd_comparar(a):
    from . import comparacion
    cfg = configuracion.cargar(a.config)
    pa, ia = _plantilla_de(a.a, cfg)
    pb, ib = _plantilla_de(a.b, cfg)
    t0 = time.perf_counter()
    res = comparacion.comparador_plantillas(cfg)(pa, pb)
    dt = time.perf_counter() - t0
    d = res.a_dict()
    d.pop("pares")
    d["ms"] = round(dt * 1000, 1)
    print(json.dumps(d, ensure_ascii=False))
    if a.ver:
        if ia is None or ib is None:
            print("sin imágenes para dibujar la comparación", file=sys.stderr)
        else:
            io.escribir(a.ver, vista.comparacion(ia, ib, pa.minucias, pb.minucias, res))


def cmd_evaluar(a):
    """Protocolo FVC sobre una carpeta de impresiones «dedo_impresión»: puntajes, tasas de error y curva DET."""
    from . import comparacion, evaluacion
    from .plantilla import Plantilla
    cfg = configuracion.cargar(a.config)
    carpeta = pathlib.Path(a.carpeta)
    salida = pathlib.Path(a.salida) if a.salida else carpeta / "evaluacion"
    cache = salida / "plantillas"
    cache.mkdir(parents=True, exist_ok=True)
    imgs = {q.stem: q for q in sorted(carpeta.iterdir()) if q.suffix.lower() in EXTENSIONES}
    grupos = evaluacion.agrupar_por_dedo(imgs)
    if not grupos:
        sys.exit("no hay imágenes con nombres «dedo_impresión» (por ejemplo d001_1.png o 101_1.tif)")
    plantillas, t_ext = {}, []
    for dedo, nombres in grupos.items():
        for n in nombres:
            ruta = cache / f"{n}.json"
            if ruta.exists() and not a.reprocesar:
                plantillas[n] = Plantilla.cargar(ruta)
                continue
            t0 = time.perf_counter()
            p = cadena.procesar_archivo(imgs[n], cfg)["plantilla"]
            t_ext.append(time.perf_counter() - t0)
            p.guardar(ruta)
            plantillas[n] = p
    genuinas, impostoras = evaluacion.pares_protocolo(grupos)
    print(f"{len(plantillas)} impresiones de {len(grupos)} dedos: {len(genuinas)} comparaciones genuinas, "
          f"{len(impostoras)} impostoras")
    comparar = comparacion.comparador_plantillas(cfg)
    filas, t_cmp = [], []
    for tipo, pares in (("genuina", genuinas), ("impostora", impostoras)):
        for x, y in pares:
            t0 = time.perf_counter()
            r = comparar(plantillas[x], plantillas[y])
            t_cmp.append(time.perf_counter() - t0)
            filas.append((tipo, x, y, r.puntaje, r.emparejadas))
    gen = [f[3] for f in filas if f[0] == "genuina"]
    imp = [f[3] for f in filas if f[0] == "impostora"]
    res = evaluacion.resumen(gen, imp)
    res["ms_extraccion"] = round(1000 * float(np.mean(t_ext)), 1) if t_ext else None
    res["ms_comparacion"] = round(1000 * float(np.mean(t_cmp)), 2)
    res["version"] = __version__
    with open(salida / "puntajes.csv", "w", encoding="utf-8") as f:
        f.write("tipo,a,b,puntaje,emparejadas\n")
        for t, x, y, p, n in filas:
            f.write(f"{t},{x},{y},{p:.5f},{n}\n")
    peores = sorted((f for f in filas if f[0] == "genuina"), key=lambda f: f[3])[:5]
    mejores_imp = sorted((f for f in filas if f[0] == "impostora"), key=lambda f: -f[3])[:5]
    res["genuinas_mas_bajas"] = [[x, y, round(p, 4)] for _, x, y, p, _ in peores]
    res["impostoras_mas_altas"] = [[x, y, round(p, 4)] for _, x, y, p, _ in mejores_imp]
    (salida / "resumen.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    try:
        evaluacion.dibujar_det({carpeta.name: (gen, imp)}, salida / "det.png")
    except ImportError:
        pass
    print(json.dumps({k: v for k, v in res.items() if not isinstance(v, list)}, ensure_ascii=False))


# ------------------------------------------------------------------ base de datos (fase 4)
def _repo(a):
    try:
        from .base.repositorio import Repositorio
    except ImportError:
        sys.exit('la base necesita SQLAlchemy: pip install -e ".[base]"')
    cfg = configuracion.cargar(a.config)
    return Repositorio(cfg, url=a.base or os.environ.get("HUELLAS_BASE_URL"), almacen=a.almacen,
                       usuario=a.usuario).crear()


def cmd_base(a):
    if a.accion == "clave":
        from . import cifrado
        if not a.salida:
            sys.exit("falta -o ARCHIVO para la clave nueva")
        try:
            cifrado.crear_archivo_clave(a.salida)
        except FileExistsError:
            sys.exit(f"{a.salida} ya existe: no se pisa una clave")
        print(f"clave nueva en {a.salida} (permisos 600). Guardala aparte: sin ella no se recuperan los datos.")
        return
    repo = _repo(a)
    if a.accion == "cifrar":
        print(json.dumps(repo.cifrar_todo(), ensure_ascii=False))
    if a.accion == "auditoria":
        for r in reversed(repo.auditoria(cantidad=a.ultimas)):
            print(f"{r['id']:>6}  {r['fecha']}  {r['usuario']:<12} {r['accion']:<24} "
                  f"{json.dumps(r['detalle'], ensure_ascii=False)[:100]}")
        v = repo.verificar_auditoria()
        print(json.dumps(v, ensure_ascii=False, indent=1 if v["errores"] else None))
        if not v["integra"]:
            sys.exit(1)
        return
    if a.accion == "reprocesar":
        hechas = repo.reprocesar(todas=a.todas, incluir_manuales=a.incluir_manuales)
        print(f"{len(hechas)} impresiones reprocesadas")
    print(json.dumps(repo.estado(), ensure_ascii=False))


def cmd_enrolar(a):
    from .base.repositorio import ErrorEnrolamiento
    repo = _repo(a)
    entradas = _imagenes(a.entrada)
    ok = 0
    for ruta in entradas:
        persona, dedo = a.persona, a.dedo
        if a.persona_de_nombre:
            m = re.match(r"^(.+?)_(\d+)$", ruta.stem)
            if not m:
                print(f"{ruta.name}: el nombre no es «persona_impresión»", file=sys.stderr)
                continue
            persona = f"{a.prefijo}{m[1]}"
        if persona is None:
            sys.exit("falta --persona (o --persona-de-nombre)")
        try:
            i = repo.enrolar(ruta, persona, dedo=dedo, nombre=a.nombre, sensor=a.sensor)
            ok += 1
            if len(entradas) <= 20:
                print(f"{ruta.name}: impresión {i} de {persona}")
        except ErrorEnrolamiento as e:
            print(f"{ruta.name}: {e}", file=sys.stderr)
    print(f"{ok} de {len(entradas)} impresiones enroladas")


def cmd_verificar(a):
    r = _repo(a).verificar(a.imagen, a.persona, a.dedo)
    print(json.dumps(r, ensure_ascii=False, indent=1))


def cmd_buscar(a):
    r = _repo(a).buscar(a.imagen, n=a.n, penetracion=a.penetracion)
    print(json.dumps(r, ensure_ascii=False, indent=1))


def cmd_servidor(a):
    try:
        import uvicorn

        from .servidor.api import crear_app
    except ImportError:
        sys.exit('el servidor necesita FastAPI: pip install -e ".[servidor]"')
    cfg = configuracion.cargar(a.config)
    app = crear_app(cfg, url=a.base or os.environ.get("HUELLAS_BASE_URL"), almacen=a.almacen)
    if not a.sin_precarga:
        t0 = time.perf_counter()
        n = len(app.state.repo.buscador())
        print(f"galería cargada: {n} impresiones en {time.perf_counter() - t0:.1f} s", flush=True)
    print(f"http://127.0.0.1:{a.puerto}/", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=a.puerto, log_level="warning")


def _imagenes(entradas):
    rutas = []
    for e in entradas:
        p = pathlib.Path(e)
        if p.is_dir():
            rutas += [q for q in sorted(p.iterdir()) if q.suffix.lower() in EXTENSIONES and q.stem.count("_") <= 1]
        else:
            rutas.append(p)
    return rutas


def main(argv=None):
    ap = argparse.ArgumentParser(prog="huellas", description="Reconocimiento de huellas dactilares.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="comando", required=True)

    for nombre, ayuda in DESCRIPCION_ETAPAS.items():
        p = sub.add_parser(nombre, help=ayuda, description=f"Etapa «{nombre}»: {ayuda}. Si la entrada es una "
                           "imagen, ejecuta antes las etapas anteriores; si es una carpeta de trabajo, usa lo que haya.")
        p.add_argument("entrada", help="imagen o carpeta de trabajo")
        p.add_argument("-o", "--salida", help="carpeta de trabajo (por defecto, la de entrada o salida/<nombre>)")
        p.add_argument("--ver", action="store_true", help="guardar también imágenes de depuración")
        p.add_argument("--config", help="archivo TOML con parámetros que cambian")
        p.set_defaults(func=cmd_etapa)

    p = sub.add_parser("procesar", help="toda la cadena: de la imagen a la plantilla")
    p.add_argument("entrada", nargs="+", help="imágenes o carpetas con imágenes")
    p.add_argument("-o", "--salida", help="carpeta de salida (una subcarpeta por imagen si son varias)")
    p.add_argument("--ver", action="store_true", help="guardar también imágenes de depuración")
    p.add_argument("--config")
    p.set_defaults(func=cmd_procesar)

    p = sub.add_parser("generar", help="huellas sintéticas con su verdad")
    p.add_argument("-o", "--salida", required=True)
    p.add_argument("--dedos", type=int, default=10)
    p.add_argument("--impresiones", type=int, default=4)
    p.add_argument("--dificultad", type=float, default=0.5, help="de 0 (limpias) a 1 (muy degradadas)")
    p.add_argument("--clase", choices=["A", "I", "E", "V"], help="forzar una clase (por defecto, según su frecuencia)")
    p.add_argument("--semilla", type=int, default=1)
    p.set_defaults(func=cmd_generar)

    p = sub.add_parser("medir", help="compara las minucias extraídas con la verdad de las sintéticas")
    p.add_argument("carpeta", help="carpeta creada con «huellas generar»")
    p.add_argument("--tolerancia", type=float, default=8.0, help="distancia máxima para emparejar (píxeles)")
    p.add_argument("--config")
    p.set_defaults(func=cmd_medir)

    p = sub.add_parser("exportar", help="plantilla en formato ISO/IEC 19794-2:2005 (.fmr)")
    p.add_argument("entrada", help="imagen, carpeta de trabajo o plantilla JSON")
    p.add_argument("-o", "--salida", required=True)
    p.add_argument("--dedo", type=int, default=0, help="posición del dedo (0 desconocido, 1–10)")
    p.add_argument("--singulares", action="store_true", help="agregar núcleos y deltas como datos extendidos")
    p.add_argument("--config")
    p.set_defaults(func=cmd_exportar)

    p = sub.add_parser("importar", help="registro ISO/IEC 19794-2:2005 -> plantilla JSON")
    p.add_argument("entrada")
    p.add_argument("-o", "--salida", required=True)
    p.add_argument("--vista", type=int, default=0, help="qué vista del registro leer (si trae varias)")
    p.set_defaults(func=cmd_importar)

    p = sub.add_parser("comparar", help="compara dos huellas 1:1 (imágenes, carpetas de trabajo o plantillas JSON o ISO)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--ver", metavar="PNG", help="guardar una imagen con los pares emparejados")
    p.add_argument("--config")
    p.set_defaults(func=cmd_comparar)

    p = sub.add_parser("evaluar", help="FMR, FNMR, EER y curva DET con el protocolo de las competencias FVC")
    p.add_argument("carpeta", help="carpeta con impresiones «dedo_impresión»")
    p.add_argument("-o", "--salida", help="carpeta de resultados (por defecto, <carpeta>/evaluacion)")
    p.add_argument("--reprocesar", action="store_true", help="no usar las plantillas ya calculadas")
    p.add_argument("--config")
    p.set_defaults(func=cmd_evaluar)

    def opciones_base(p):
        p.add_argument("--base", help="URL de la base (por defecto, la de [base] en la configuración)")
        p.add_argument("--almacen", help="carpeta de las imágenes (por defecto, la de [base])")
        p.add_argument("--usuario", default=os.environ.get("USER", "sistema"), help="para la auditoría")
        p.add_argument("--config")

    p = sub.add_parser("base", help="crear la base, ver su estado, reprocesar, cifrar o verificar la auditoría")
    p.add_argument("accion", choices=["crear", "estado", "reprocesar", "clave", "cifrar", "auditoria"],
                   help="clave: genera un archivo de clave; cifrar: cifra la base y el almacén con la clave "
                        "actual (también para cambiarla, con la anterior en HUELLAS_CLAVE_ANTERIOR_ARCHIVO); "
                        "auditoria: muestra los últimos registros y verifica la cadena de sellos (sale con 1 "
                        "si está alterada)")
    p.add_argument("-o", "--salida", help="archivo para la clave nueva (base clave)")
    p.add_argument("--ultimas", type=int, default=20, help="registros de auditoría a mostrar (base auditoria)")
    p.add_argument("--todas", action="store_true", help="reprocesar todas, no solo las desactualizadas")
    p.add_argument("--incluir-manuales", action="store_true",
                   help="reprocesar también las plantillas con minucias editadas a mano (pierden la edición)")
    opciones_base(p)
    p.set_defaults(func=cmd_base)

    p = sub.add_parser("enrolar", help="procesar imágenes y guardarlas en la base con su plantilla")
    p.add_argument("entrada", nargs="+", help="imágenes o carpetas")
    p.add_argument("--persona", help="identificador externo de la persona")
    p.add_argument("--persona-de-nombre", action="store_true",
                   help="tomar la persona del nombre «persona_impresión» de cada archivo (por ejemplo 101_3.tif)")
    p.add_argument("--prefijo", default="", help="prefijo para la persona tomada del nombre")
    p.add_argument("--dedo", type=int, default=0, help="1 a 10 según ANSI/NIST; 0 desconocido")
    p.add_argument("--nombre")
    p.add_argument("--sensor")
    opciones_base(p)
    p.set_defaults(func=cmd_enrolar)

    p = sub.add_parser("verificar", help="1:1: ¿esta huella es de esta persona?")
    p.add_argument("imagen")
    p.add_argument("--persona", required=True)
    p.add_argument("--dedo", type=int)
    opciones_base(p)
    p.set_defaults(func=cmd_verificar)

    p = sub.add_parser("buscar", help="1:N: candidatos de la base para esta huella")
    p.add_argument("imagen")
    p.add_argument("-n", type=int, default=10)
    p.add_argument("--penetracion", type=float, help="fracción de la base que pasa a la comparación fina")
    opciones_base(p)
    p.set_defaults(func=cmd_buscar)

    p = sub.add_parser("servidor", help="API y front-end web en http://127.0.0.1:PUERTO/")
    p.add_argument("--puerto", type=int, default=8000)
    p.add_argument("--sin-precarga", action="store_true", help="no cargar la galería al arrancar")
    p.add_argument("--base", help="URL de la base (o la variable de entorno HUELLAS_BASE_URL)")
    p.add_argument("--almacen")
    p.add_argument("--config")
    p.set_defaults(func=cmd_servidor)

    a = ap.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
