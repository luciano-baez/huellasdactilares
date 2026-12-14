# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Los puertos a C++ y Rust (puertos/) cumplen los vectores de referencia y dan los mismos puntajes MCC que
Python. Se saltean si el puerto no está compilado: make -C puertos/cpp; cargo build --release en puertos/rust."""
import pathlib
import subprocess
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[2]
BINARIOS = {"cpp": RAIZ / "puertos" / "cpp" / "build" / "huellas-cpp",
            "rust": RAIZ / "puertos" / "rust" / "target" / "release" / "huellas-rust"}


@pytest.mark.parametrize("puerto", sorted(BINARIOS))
def test_puerto(puerto):
    if not BINARIOS[puerto].exists():
        pytest.skip(f"{puerto} sin compilar")
    r = subprocess.run([sys.executable, str(RAIZ / "puertos" / "verificar.py"), puerto, "--pares", "3"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
