# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Auditoría a prueba de alteraciones (sección 14 del sitio: trazabilidad).

Cada registro lleva un sello que encadena su contenido con el sello del registro anterior:

    sello_n = HMAC-SHA256(clave_sello, [id, fecha, usuario, acción, detalle, sello_{n-1}])   -> "m1:<clave>:<hex>"

La clave del sello se deriva (HKDF) de la clave de cifrado (cifrado.py) y no está en la base: quien
pueda escribir en la base pero no tenga la clave no puede modificar, insertar ni borrar un registro sin que
`huellas base auditoria --verificar` lo detecte. Sin clave configurada el sello es un SHA-256 simple
("h1:<hex>"): detecta cambios accidentales, no una falsificación deliberada.

- Una tabla de una sola fila (auditoria_cabeza) guarda el último sello: si se borran los últimos registros,
  no coincide. Quien controle la base podría volver la cabecera a un estado anterior; para eso conviene
  anotar el último sello fuera del sistema cada tanto (anclaje externo): `huellas base auditoria` lo muestra.
- Triggers en la base impiden UPDATE y DELETE sobre la tabla (defensa adicional; los puede quitar quien
  administre la base, pero el sello sigue detectando el cambio).
- La fecha se guarda en segundos: MariaDB descarta los microsegundos y el sello tiene que coincidir.
- Con una clave configurada, un sello sin clave ("h1") es un error: si no, quien no tiene la clave podría
  rehacer toda la cadena con SHA-256. Por eso `huellas base cifrar`, al pasar una base a cifrada o al
  cambiar la clave, primero verifica la cadena y después la vuelve a sellar entera con la clave actual
  (`resellar`); es el único momento en que se levantan los triggers.
- Si cambia la clave sin `base cifrar`, los registros viejos se informan como «sin clave» (no se pueden
  comprobar), y la cadena se sigue comprobando a partir de ellos: cada sello incluye el anterior.
"""
from __future__ import annotations

import hashlib
import hmac
import json

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from .modelos import Auditoria, AuditoriaCabeza, ahora


def _canonico(id_, fecha, usuario, accion, detalle, previo):
    return json.dumps([int(id_), fecha.strftime("%Y-%m-%dT%H:%M:%S"), usuario, accion, detalle, previo],
                      ensure_ascii=False, separators=(",", ":")).encode()


def sellar(cifrador, previo, id_, fecha, usuario, accion, detalle, clave_id=None):
    c = _canonico(id_, fecha, usuario, accion, detalle, previo)
    if cifrador is None and clave_id is None:
        return "h1:" + hashlib.sha256(c).hexdigest()
    clave_id = clave_id or cifrador.id_hex
    return f"m1:{clave_id}:" + hmac.new(cifrador.claves_sello[clave_id], c, hashlib.sha256).hexdigest()


def _cabeza(s, bloquear=True):
    q = select(AuditoriaCabeza).where(AuditoriaCabeza.id == 1)
    cab = s.scalar(q.with_for_update() if bloquear else q)
    if cab is None:
        ultimo = s.execute(select(Auditoria.id, Auditoria.sello).where(Auditoria.sello.is_not(None))
                           .order_by(Auditoria.id.desc()).limit(1)).first()
        cab = AuditoriaCabeza(id=1, ultimo_id=ultimo[0] if ultimo else 0, ultimo_sello=ultimo[1] if ultimo else "")
        s.add(cab)
        s.flush()
    return cab


def registrar(s: Session, cifrador, usuario, accion, detalle: str):
    """Agrega un registro sellado a la sesión (se guarda con su commit). La cabecera se bloquea hasta el
    commit, así dos procesos no encadenan dos registros al mismo anterior."""
    cab = _cabeza(s)
    nuevo = max(cab.ultimo_id, s.scalar(select(func.max(Auditoria.id))) or 0) + 1
    fecha = ahora().replace(microsecond=0)
    usuario, accion = str(usuario)[:64], str(accion)[:32]
    sello = sellar(cifrador, cab.ultimo_sello, nuevo, fecha, usuario, accion, detalle)
    s.add(Auditoria(id=nuevo, fecha=fecha, usuario=usuario, accion=accion, detalle=detalle, sello=sello))
    cab.ultimo_id, cab.ultimo_sello = nuevo, sello


TRIGGERS = {
    "sqlite": [
        "CREATE TRIGGER IF NOT EXISTS auditoria_sin_cambios BEFORE UPDATE ON auditoria "
        "BEGIN SELECT RAISE(ABORT, 'la auditoria no se modifica'); END",
        "CREATE TRIGGER IF NOT EXISTS auditoria_sin_borrar BEFORE DELETE ON auditoria "
        "BEGIN SELECT RAISE(ABORT, 'la auditoria no se borra'); END",
    ],
    "mysql": [
        "CREATE TRIGGER IF NOT EXISTS auditoria_sin_cambios BEFORE UPDATE ON auditoria FOR EACH ROW "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'la auditoria no se modifica'",
        "CREATE TRIGGER IF NOT EXISTS auditoria_sin_borrar BEFORE DELETE ON auditoria FOR EACH ROW "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'la auditoria no se borra'",
    ],
}


def migrar(motor, cifrador):
    """Pone al día una base creada antes del sellado: agrega la columna, sella los registros viejos en orden
    (con la clave actual) y crea los triggers. Se puede llamar siempre: si no hay nada que hacer, no hace nada."""
    columnas = {c["name"] for c in inspect(motor).get_columns("auditoria")}
    if "sello" not in columnas:
        with motor.begin() as con:
            con.execute(text("ALTER TABLE auditoria ADD COLUMN sello VARCHAR(100) NULL"))
    with Session(motor) as s:
        cab = _cabeza(s)
        sueltos = s.scalars(select(Auditoria).where(Auditoria.sello.is_(None), Auditoria.id > cab.ultimo_id)
                            .order_by(Auditoria.id)).all()
        for a in sueltos:
            a.fecha = a.fecha.replace(microsecond=0)
            a.sello = sellar(cifrador, cab.ultimo_sello, a.id, a.fecha, a.usuario, a.accion, a.detalle)
            cab.ultimo_id, cab.ultimo_sello = a.id, a.sello
        s.commit()
    _triggers(motor, crear=True)
    return len(sueltos)


def verificar(motor, cifrador, permitir_sin_clave=False):
    """Recorre la auditoría en orden y comprueba cada sello y la cabecera. Con `cifrador`, un sello sin
    clave es un error (salvo `permitir_sin_clave`, que usa `resellar` antes de sellar con la clave)."""
    errores, verificados, sin_clave, debiles, con_clave = [], 0, 0, 0, False
    previo, ultimo = "", (0, "")
    with Session(motor) as s:
        cab = _cabeza(s, bloquear=False)
        filas = s.execute(select(Auditoria.id, Auditoria.fecha, Auditoria.usuario, Auditoria.accion,
                                 Auditoria.detalle, Auditoria.sello).order_by(Auditoria.id))
        n = 0
        for id_, fecha, usuario, accion, detalle, sello in filas:
            n += 1
            if not sello:
                errores.append({"id": id_, "motivo": "sin sello"})
                continue
            partes = sello.split(":")
            if partes[0] == "h1":
                debiles += 1
                if con_clave or (cifrador is not None and not permitir_sin_clave):
                    errores.append({"id": id_, "motivo": "sello sin clave con una clave configurada (si la base "
                                                         "es anterior a la clave: huellas base cifrar)"})
                esperado = sellar(None, previo, id_, fecha, usuario, accion, detalle)
            elif partes[0] == "m1" and len(partes) == 3:
                con_clave = True
                if cifrador is None or partes[1] not in cifrador.claves_sello:
                    sin_clave += 1
                    previo, ultimo = sello, (id_, sello)
                    continue
                esperado = sellar(cifrador, previo, id_, fecha, usuario, accion, detalle, clave_id=partes[1])
            else:
                errores.append({"id": id_, "motivo": "sello con formato desconocido"})
                previo, ultimo = sello, (id_, sello)
                continue
            if hmac.compare_digest(esperado, sello):
                verificados += 1
            else:
                errores.append({"id": id_, "motivo": "el sello no coincide: registro alterado, o falta o se "
                                                     "agregó uno antes"})
            previo, ultimo = sello, (id_, sello)
        if (cab.ultimo_id, cab.ultimo_sello) != ultimo:
            errores.append({"id": cab.ultimo_id, "motivo": "la cabecera no coincide con el último registro: "
                                                          "faltan registros al final o se alteró la cabecera"})
    return {"integra": not errores, "registros": n, "verificados": verificados, "sin_clave": sin_clave,
            "sellados_sin_clave": debiles, "ultimo_id": ultimo[0], "ultimo_sello": ultimo[1],
            "errores": errores[:50], "total_errores": len(errores)}


def _triggers(motor, crear):
    dialecto = "mysql" if motor.dialect.name in ("mysql", "mariadb") else motor.dialect.name
    if dialecto not in TRIGGERS:
        return
    with motor.begin() as con:
        if crear:
            for sql in TRIGGERS[dialecto]:
                con.execute(text(sql))
        else:
            for nombre in ("auditoria_sin_cambios", "auditoria_sin_borrar"):
                con.execute(text(f"DROP TRIGGER IF EXISTS {nombre}"))


def resellar(motor, cifrador):
    """Vuelve a sellar toda la auditoría con la clave actual, solo si la cadena está íntegra y se pudo
    comprobar entera (si hay sellos de una clave anterior, esa clave tiene que estar disponible)."""
    v = verificar(motor, cifrador, permitir_sin_clave=True)
    if not v["integra"]:
        raise ValueError(f"la auditoría está alterada ({v['total_errores']} problemas): no se vuelve a sellar")
    if v["sin_clave"]:
        raise ValueError(f"{v['sin_clave']} registros están sellados con una clave que no está disponible "
                         "(HUELLAS_CLAVE_ANTERIOR_ARCHIVO)")
    _triggers(motor, crear=False)
    try:
        with Session(motor) as s:
            cab = _cabeza(s)
            previo, n = "", 0
            for a in s.scalars(select(Auditoria).order_by(Auditoria.id)):
                a.sello = sellar(cifrador, previo, a.id, a.fecha, a.usuario, a.accion, a.detalle)
                previo, n = a.sello, n + 1
                cab.ultimo_id, cab.ultimo_sello = a.id, a.sello
            s.commit()
    finally:
        _triggers(motor, crear=True)
    return n
