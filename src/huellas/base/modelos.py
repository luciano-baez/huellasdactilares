# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Las tablas. Los tipos son portables entre SQLite y MariaDB (cadenas con largo, Text para JSON)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# En MariaDB y MySQL, TEXT llega a 64 KB: una plantilla grande o una lista larga de candidatos podría
# cortarse. MEDIUMTEXT llega a 16 MB. En SQLite no cambia nada.
TextoLargo = Text().with_variant(MEDIUMTEXT(), "mysql", "mariadb")


def ahora():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Persona(Base):
    __tablename__ = "persona"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    externo: Mapped[str] = mapped_column(String(64), unique=True, index=True)   # identificador del sistema que la da de alta
    nombre: Mapped[str | None] = mapped_column(String(200))                     # opcional: se puede seudonimizar
    alta: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    impresiones: Mapped[list[Impresion]] = relationship(back_populates="persona", cascade="all, delete-orphan")


class Impresion(Base):
    __tablename__ = "impresion"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    persona_id: Mapped[int] = mapped_column(ForeignKey("persona.id"), index=True)
    dedo: Mapped[int] = mapped_column(Integer, default=0)          # 1 a 10 según ANSI/NIST; 0 desconocido
    tipo: Mapped[str] = mapped_column(String(16), default="posada")  # posada o rodada
    sensor: Mapped[str | None] = mapped_column(String(64))
    ppp: Mapped[int] = mapped_column(Integer, default=500)
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    calidad: Mapped[int] = mapped_column(Integer, default=0)
    persona: Mapped[Persona] = relationship(back_populates="impresiones")
    imagen: Mapped[Imagen] = relationship(back_populates="impresion", uselist=False, cascade="all, delete-orphan")
    plantillas: Mapped[list[PlantillaGuardada]] = relationship(back_populates="impresion", cascade="all, delete-orphan")


class Imagen(Base):
    __tablename__ = "imagen"
    impresion_id: Mapped[int] = mapped_column(ForeignKey("impresion.id"), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    ruta: Mapped[str] = mapped_column(String(255))                 # relativa a la carpeta del almacén
    ancho: Mapped[int] = mapped_column(Integer)
    alto: Mapped[int] = mapped_column(Integer)
    formato: Mapped[str] = mapped_column(String(16))
    impresion: Mapped[Impresion] = relationship(back_populates="imagen")


class PlantillaGuardada(Base):
    """Una plantilla por cada vez que se procesó la impresión; solo una es la vigente. Guardar el algoritmo
    y el modelo permite reprocesar la base cuando mejore el extractor, porque la imagen se conserva."""
    __tablename__ = "plantilla"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    impresion_id: Mapped[int] = mapped_column(ForeignKey("impresion.id"), index=True)
    vigente: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    algoritmo: Mapped[str] = mapped_column(String(64))
    modelo_red: Mapped[str] = mapped_column(String(32), default="")
    clase: Mapped[str] = mapped_column(String(24))
    calidad: Mapped[int] = mapped_column(Integer)
    n_minucias: Mapped[int] = mapped_column(Integer)
    datos: Mapped[str] = mapped_column(TextoLargo)                       # la plantilla en JSON (docs/formatos.md)
    creada: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    impresion: Mapped[Impresion] = relationship(back_populates="plantillas")
    minucias: Mapped[list[MinuciaGuardada]] = relationship(back_populates="plantilla", cascade="all, delete-orphan")


class MinuciaGuardada(Base):
    """Redundante con `plantilla.datos`, pero permite consultas y estadísticas con SQL."""
    __tablename__ = "minucia"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plantilla_id: Mapped[int] = mapped_column(ForeignKey("plantilla.id"), index=True)
    origen: Mapped[str] = mapped_column(String(8))                 # clasico o red
    x: Mapped[int] = mapped_column(Integer)
    y: Mapped[int] = mapped_column(Integer)
    angulo: Mapped[float] = mapped_column(Float)
    tipo: Mapped[str] = mapped_column(String(16))
    calidad: Mapped[float] = mapped_column(Float)
    plantilla: Mapped[PlantillaGuardada] = relationship(back_populates="minucias")


class Busqueda(Base):
    __tablename__ = "busqueda"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    usuario: Mapped[str] = mapped_column(String(64))
    tipo: Mapped[str] = mapped_column(String(16))                  # verificacion o identificacion
    consulta_sha256: Mapped[str] = mapped_column(String(64))
    candidatos: Mapped[str] = mapped_column(TextoLargo)                  # JSON: [{impresion, persona, dedo, puntaje}]
    decision: Mapped[str | None] = mapped_column(String(32))


class Auditoria(Base):
    __tablename__ = "auditoria"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora, index=True)
    usuario: Mapped[str] = mapped_column(String(64))
    accion: Mapped[str] = mapped_column(String(32))
    detalle: Mapped[str] = mapped_column(TextoLargo)
    # sello encadenado (base/auditoria.py): "m1:<clave>:<hmac>" o "h1:<sha256>"; nulo solo antes de migrar
    sello: Mapped[str | None] = mapped_column(String(100), nullable=True)


class AuditoriaCabeza(Base):
    """Una sola fila: el último registro sellado. Sin ella, borrar los últimos registros no se notaría."""
    __tablename__ = "auditoria_cabeza"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ultimo_id: Mapped[int] = mapped_column(Integer, default=0)
    ultimo_sello: Mapped[str] = mapped_column(String(100), default="")


__all__ = ["Base", "Persona", "Impresion", "Imagen", "PlantillaGuardada", "MinuciaGuardada", "Busqueda",
           "Auditoria", "AuditoriaCabeza", "TextoLargo", "UniqueConstraint"]
