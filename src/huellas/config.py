# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Carga de parámetros: los valores por defecto del paquete, más los que cambie el usuario."""
import copy
import pathlib
import tomllib

_DEFECTO = pathlib.Path(__file__).with_name("defecto.toml")


def _mezclar(base, cambios):
    for k, v in cambios.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _mezclar(base[k], v)
        else:
            base[k] = v
    return base


def cargar(ruta=None):
    """Devuelve un diccionario {sección: {parámetro: valor}}."""
    cfg = tomllib.loads(_DEFECTO.read_text(encoding="utf-8"))
    if ruta:
        _mezclar(cfg, tomllib.loads(pathlib.Path(ruta).read_text(encoding="utf-8")))
    return cfg


def defecto():
    return copy.deepcopy(cargar())
