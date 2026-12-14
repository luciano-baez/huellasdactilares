# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Entrenamiento del extractor con huellas sintéticas y exportación a ONNX.

    python -m huellas.red.entrenar datos/entren/d03 datos/entren/d06 -o src/huellas/modelos/minucias
"""
from __future__ import annotations

import argparse
import json
import pathlib
import time

import numpy as np
import torch

from . import datos
from .modelo import RedMinucias, perdida


def lote(ejemplos, rng, n, lado):
    m = [datos.muestra(ejemplos[i], rng, lado) for i in rng.integers(0, len(ejemplos), n)]
    return [torch.from_numpy(np.stack(c)) for c in zip(*m)]


def exportar(red, ruta):
    red.eval().cpu()
    x = torch.zeros(1, 1, 384, 296)
    torch.onnx.export(red, x, str(ruta), input_names=["entrada"], output_names=["salida"], opset_version=17,
                      dynamic_axes={"entrada": {0: "n", 2: "alto", 3: "ancho"}, "salida": {0: "n", 2: "alto", 3: "ancho"}},
                      dynamo=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("carpetas", nargs="+", help="carpetas de sintéticas (huellas generar)")
    ap.add_argument("-o", "--salida", required=True, help="prefijo de salida: se escriben .pt, .onnx y .json")
    ap.add_argument("--iteraciones", type=int, default=4000)
    ap.add_argument("--lote", type=int, default=24)
    ap.add_argument("--lado", type=int, default=160)
    ap.add_argument("--canales", type=int, default=16)
    ap.add_argument("--semilla", type=int, default=0)
    ap.add_argument("--validacion", type=float, default=0.05, help="fracción de impresiones apartadas")
    a = ap.parse_args(argv)
    disp = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(a.semilla)
    rng = np.random.default_rng(a.semilla)
    ej = datos.cargar_carpetas(a.carpetas)
    orden = rng.permutation(len(ej))
    nv = max(1, int(len(ej) * a.validacion))
    val, ent = [ej[i] for i in orden[:nv]], [ej[i] for i in orden[nv:]]
    print(f"{len(ent)} impresiones de entrenamiento, {len(val)} de validación, dispositivo {disp}", flush=True)
    red = RedMinucias(a.canales).to(disp)
    opt = torch.optim.AdamW(red.parameters(), lr=2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-3, total_steps=a.iteraciones, pct_start=0.1)
    rng_val = np.random.default_rng(12345)
    lotes_val = [lote(val, rng_val, a.lote, a.lado) for _ in range(4)]
    historia, t0 = [], time.time()
    for it in range(1, a.iteraciones + 1):
        red.train()
        x, t, v, c = (z.to(disp) for z in lote(ent, rng, a.lote, a.lado))
        l, partes = perdida(red(x), t, v, c)
        opt.zero_grad()
        l.backward()
        opt.step()
        sched.step()
        if it % 200 == 0 or it == a.iteraciones:
            red.eval()
            with torch.no_grad():
                lv = np.mean([perdida(red(x.to(disp)), t.to(disp), v.to(disp), c.to(disp))[0].item()
                              for x, t, v, c in lotes_val])
            historia.append({"iteracion": it, "entrenamiento": round(l.item(), 4), "validacion": round(float(lv), 4),
                             **{k: round(x, 4) for k, x in partes.items()}})
            print(json.dumps(historia[-1]), f"{time.time() - t0:.0f} s", flush=True)
    salida = pathlib.Path(a.salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    torch.save(red.state_dict(), salida.with_suffix(".pt"))
    exportar(red, salida.with_suffix(".onnx"))
    info = {"canales": a.canales, "iteraciones": a.iteraciones, "lote": a.lote, "lado": a.lado,
            "carpetas": [pathlib.Path(c).name for c in a.carpetas], "impresiones": len(ent), "historia": historia}
    salida.with_suffix(".json").write_text(json.dumps(info, ensure_ascii=False, indent=1))
    print("guardado", salida.with_suffix(".onnx"))


if __name__ == "__main__":
    main()
