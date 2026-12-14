# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Cifrado en reposo de plantillas e imágenes (sección 14 del sitio: protección de los datos biométricos).

AES-256-GCM (cifrado autenticado) con la biblioteca `cryptography`: pip install -e ".[cifrado]".

- La clave son 32 bytes al azar, en un archivo aparte (base64, permisos 600) que se indica con la variable
  de entorno HUELLAS_CLAVE_ARCHIVO o con `[seguridad] clave_archivo`. La clave nunca va en la base.
- Cada dato cifrado lleva un contexto como «datos asociados»: «plantilla:<sha256 de la imagen>» o
  «imagen:<sha256>». Así una plantilla cifrada no se puede copiar sobre otra impresión sin que el
  descifrado falle.
- Formato binario: "HUC1" + identificador de la clave (8 bytes) + nonce (12) + texto cifrado con la
  etiqueta. En columnas de texto: "cif1:" + base64 de lo anterior.
- El identificador de la clave (primeros bytes de un hash de la clave, no la clave) permite cambiarla:
  con la anterior en HUELLAS_CLAVE_ANTERIOR_ARCHIVO, `huellas base cifrar` vuelve a cifrar todo con la nueva.
- De la misma clave se deriva (HKDF) otra para sellar la auditoría (base/auditoria.py).
"""
from __future__ import annotations

import base64
import hashlib
import os
import pathlib
import stat

MAGIA = b"HUC1"
PREFIJO = "cif1:"
LARGO_CLAVE = 32


class ErrorCifrado(Exception):
    pass


def _aes():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:
        raise ErrorCifrado('el cifrado necesita la biblioteca cryptography: pip install -e ".[cifrado]"') from e
    return AESGCM


def es_cifrado(datos: bytes) -> bool:
    return datos[:4] == MAGIA


def es_texto_cifrado(texto: str) -> bool:
    return texto.startswith(PREFIJO)


def crear_archivo_clave(ruta):
    """Genera una clave nueva en `ruta` (base64), con permisos 600. No pisa un archivo existente."""
    ruta = pathlib.Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(base64.b64encode(os.urandom(LARGO_CLAVE)).decode() + "\n")
    return ruta


def leer_archivo_clave(ruta):
    ruta = pathlib.Path(ruta)
    if not ruta.exists():
        raise ErrorCifrado(f"no existe el archivo de clave {ruta}")
    modo = ruta.stat().st_mode
    if os.name == "posix" and modo & (stat.S_IRWXG | stat.S_IRWXO):
        raise ErrorCifrado(f"el archivo de clave {ruta} puede leerlo otro usuario: chmod 600")
    try:
        clave = base64.b64decode(ruta.read_text().strip(), validate=True)
    except ValueError as e:
        raise ErrorCifrado(f"el archivo de clave {ruta} no es base64") from e
    if len(clave) != LARGO_CLAVE:
        raise ErrorCifrado(f"la clave tiene que tener {LARGO_CLAVE} bytes")
    return clave


def identificador(clave: bytes) -> bytes:
    return hashlib.sha256(b"huellas-identificador-de-clave" + clave).digest()[:8]


def _clave_sello(clave: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(hashes.SHA256(), 32, salt=None, info=b"huellas-auditoria").derive(clave)


class Cifrador:
    def __init__(self, clave: bytes, anteriores=()):
        AESGCM = _aes()
        self.id = identificador(clave)
        self._aes = AESGCM(clave)
        self._claves = {self.id: self._aes}
        for c in anteriores:
            self._claves.setdefault(identificador(c), AESGCM(c))
        # claves para sellar la auditoría, por identificador (la actual y las anteriores, para verificar)
        self.claves_sello = {identificador(c).hex(): _clave_sello(c) for c in (clave, *anteriores)}
        self.clave_sello = self.claves_sello[self.id.hex()]

    @property
    def id_hex(self):
        return self.id.hex()

    def cifrar(self, datos: bytes, contexto: str) -> bytes:
        nonce = os.urandom(12)
        return MAGIA + self.id + nonce + self._aes.encrypt(nonce, datos, contexto.encode())

    def descifrar(self, blob: bytes, contexto: str) -> bytes:
        if not es_cifrado(blob):
            raise ErrorCifrado("el dato no está cifrado")
        aes = self._claves.get(blob[4:12])
        if aes is None:
            raise ErrorCifrado(f"el dato está cifrado con otra clave ({blob[4:12].hex()})")
        from cryptography.exceptions import InvalidTag
        try:
            return aes.decrypt(blob[12:24], blob[24:], contexto.encode())
        except InvalidTag as e:
            raise ErrorCifrado(f"no se pudo descifrar ({contexto}): el dato fue alterado o no corresponde") from e

    def es_actual(self, blob: bytes) -> bool:
        return es_cifrado(blob) and blob[4:12] == self.id

    def cifrar_texto(self, texto: str, contexto: str) -> str:
        return PREFIJO + base64.b64encode(self.cifrar(texto.encode(), contexto)).decode()

    def descifrar_texto(self, texto: str, contexto: str) -> str:
        return self.descifrar(base64.b64decode(texto[len(PREFIJO):]), contexto).decode()

    def texto_es_actual(self, texto: str) -> bool:
        return es_texto_cifrado(texto) and self.es_actual(base64.b64decode(texto[len(PREFIJO):len(PREFIJO) + 16]))


def desde_config(cfg):
    """El cifrador configurado (o None, sin cifrado). La clave anterior, si la hay, solo sirve para leer."""
    ruta = os.environ.get("HUELLAS_CLAVE_ARCHIVO") or cfg.get("seguridad", {}).get("clave_archivo") or ""
    if not ruta:
        return None
    anterior = os.environ.get("HUELLAS_CLAVE_ANTERIOR_ARCHIVO")
    return Cifrador(leer_archivo_clave(ruta), [leer_archivo_clave(anterior)] if anterior else [])


def texto_claro(texto: str, cifrador, contexto: str) -> str:
    """El texto, descifrado si hace falta."""
    if not es_texto_cifrado(texto):
        return texto
    if cifrador is None:
        raise ErrorCifrado("la base tiene datos cifrados: falta la clave (HUELLAS_CLAVE_ARCHIVO)")
    return cifrador.descifrar_texto(texto, contexto)


def bytes_claros(datos: bytes, cifrador, contexto: str) -> bytes:
    if not es_cifrado(datos):
        return datos
    if cifrador is None:
        raise ErrorCifrado("el almacén tiene imágenes cifradas: falta la clave (HUELLAS_CLAVE_ARCHIVO)")
    return cifrador.descifrar(datos, contexto)
