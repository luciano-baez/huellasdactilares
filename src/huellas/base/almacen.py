# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Las imágenes en disco: <carpeta>/ab/cd/<sha256>.<extensión>. Se guarda el archivo original sin tocar
(si es TIFF, queda TIFF): el SHA-256 es el del archivo, y así cualquiera puede verificar que no cambió.

Con un cifrador (cifrado.py), el archivo se guarda cifrado con AES-256-GCM; el SHA-256 sigue siendo el del
original, y se verifica después de descifrar."""
from __future__ import annotations

import hashlib
import os
import pathlib
import tempfile

from .. import cifrado


class Almacen:
    def __init__(self, carpeta, cifrador=None):
        self.carpeta = pathlib.Path(carpeta)
        self.cifrador = cifrador

    @staticmethod
    def sha256(ruta):
        h = hashlib.sha256()
        with open(ruta, "rb") as f:
            for bloque in iter(lambda: f.read(1 << 20), b""):
                h.update(bloque)
        return h.hexdigest()

    def relativa(self, sha, extension):
        return pathlib.Path(sha[:2]) / sha[2:4] / f"{sha}{extension.lower()}"

    @staticmethod
    def _contexto(sha):
        return f"imagen:{sha}"

    def _escribir(self, destino, datos):
        """Escritura atómica: un archivo temporal en la misma carpeta y después un renombre."""
        destino.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=destino.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(datos)
            os.chmod(tmp, 0o600)
            os.replace(tmp, destino)
        except BaseException:
            pathlib.Path(tmp).unlink(missing_ok=True)
            raise

    def guardar(self, ruta):
        """Copia el archivo al almacén (cifrado si hay cifrador). Devuelve (sha256, ruta relativa). Si ya
        estaba, no lo copia otra vez."""
        ruta = pathlib.Path(ruta)
        datos = ruta.read_bytes()
        sha = hashlib.sha256(datos).hexdigest()
        rel = self.relativa(sha, ruta.suffix)
        destino = self.carpeta / rel
        if not destino.exists():
            if self.cifrador is not None:
                datos = self.cifrador.cifrar(datos, self._contexto(sha))
            self._escribir(destino, datos)
        return sha, str(rel)

    def ruta(self, relativa):
        return self.carpeta / relativa

    def leer(self, relativa, sha):
        """Los bytes originales de la imagen (descifrados si hace falta). Verifica el SHA-256."""
        datos = cifrado.bytes_claros(self.ruta(relativa).read_bytes(), self.cifrador, self._contexto(sha))
        if hashlib.sha256(datos).hexdigest() != sha:
            raise cifrado.ErrorCifrado(f"la imagen {relativa} no coincide con su SHA-256")
        return datos

    def verificar(self, relativa, sha):
        """Verdadero si el archivo existe y su SHA-256 (del original) coincide con el guardado en la base."""
        try:
            self.leer(relativa, sha)
            return True
        except (OSError, cifrado.ErrorCifrado):
            return False

    def cifrado(self, relativa):
        with open(self.ruta(relativa), "rb") as f:
            return cifrado.es_cifrado(f.read(4))

    def recifrar(self, relativa, sha):
        """Deja el archivo cifrado con la clave actual. Devuelve True si lo cambió."""
        actual = self.ruta(relativa).read_bytes()
        if self.cifrador.es_actual(actual):
            return False
        datos = self.leer(relativa, sha)
        self._escribir(self.ruta(relativa), self.cifrador.cifrar(datos, self._contexto(sha)))
        return True
