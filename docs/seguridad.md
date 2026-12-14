# Seguridad: cifrado en reposo y auditoría (fase 6)

Una huella dactilar no se puede cambiar como una contraseña: si se filtran las imágenes o las plantillas,
se filtraron para siempre. Por eso la base guarda los datos biométricos cifrados y deja constancia,
a prueba de alteraciones, de quién hizo qué.

## Cifrado

```bash
pip install -e ".[cifrado]"                    # la biblioteca cryptography
huellas base clave -o /ruta/segura/huellas.clave     # 32 bytes al azar, base64, permisos 600
export HUELLAS_CLAVE_ARCHIVO=/ruta/segura/huellas.clave
huellas base cifrar                            # cifra lo que ya estaba en claro
huellas base estado                            # "cifrado": identificador de la clave, "plantillas_sin_cifrar": 0
```

- **Qué se cifra:** las imágenes del almacén y las plantillas (la vigente y las del historial), con
  AES-256-GCM. La tabla `minucia`, que repetía las minucias en claro para hacer estadísticas con SQL, queda
  vacía: con cifrado no se llena.
- **Qué no:** los identificadores de las personas, el dedo, la calidad y la clase, los SHA-256 de las
  imágenes, las búsquedas (puntajes) y la auditoría. No permiten reconstruir una huella dactilar.
- **Ligado a su impresión:** cada dato cifrado lleva como datos asociados `plantilla:<sha256 de la imagen>`
  o `imagen:<sha256>`. Una plantilla cifrada copiada sobre otra impresión no se descifra, y una imagen
  alterada tampoco (después de descifrar se comprueba además su SHA-256).
- **La clave no está en la base** ni en la configuración: en un archivo aparte, que el sistema se niega a
  usar si lo puede leer otro usuario. Si se pierde, los datos no se recuperan: hay que guardar una copia
  en otro lugar.
- **Cambiar la clave:** se genera una nueva y se cifra todo otra vez con la anterior disponible solo para leer:

  ```bash
  huellas base clave -o nueva.clave
  HUELLAS_CLAVE_ARCHIVO=nueva.clave HUELLAS_CLAVE_ANTERIOR_ARCHIVO=vieja.clave huellas base cifrar
  ```

- **El servidor** usa la misma variable. Las imágenes que sirve la API van con `Cache-Control: no-store`
  para que no queden en la caché del navegador.
- **Formato:** `HUC1` + identificador de la clave (8 bytes, un hash de la clave, no la clave) + nonce
  (12 bytes) + texto cifrado con la etiqueta de autenticación. En la columna de texto, `cif1:` + base64.

## Auditoría

Cada operación queda registrada: enrolamientos (también los rechazados), bajas, verificaciones, búsquedas,
ediciones de minucias y vueltas atrás, reprocesamientos y cifrados. Desde la API, también las consultas de
datos biométricos: ver una impresión, ver su imagen (también las miniaturas), exportarla en ISO y listar
personas.

```bash
huellas base auditoria --ultimas 20            # los últimos registros y la verificación de la cadena
```

Sale con código 1 si la cadena está alterada. En el front-end, la pestaña Base tiene el mismo botón.

- **Sellos encadenados:** cada registro lleva
  `HMAC-SHA256(clave, [id, fecha, usuario, acción, detalle, sello anterior])`. La clave del sello se deriva
  (HKDF) de la de cifrado. Quien pueda escribir en la base pero no tenga la clave no puede modificar,
  insertar ni borrar un registro sin que la verificación lo encuentre.
- **Cabecera:** una tabla de una fila guarda el último sello, así que borrar los últimos registros también
  se nota. Quien controle la base podría volver la cabecera a un estado anterior junto con borrar lo que
  vino después: para cubrir eso, conviene anotar fuera del sistema, cada tanto, el `ultimo_sello` que
  muestra `huellas base auditoria` (anclaje externo).
- **Triggers:** la base rechaza `UPDATE` y `DELETE` sobre la tabla de auditoría (SQLite y MariaDB). Quien
  administre la base puede quitarlos, pero el sello sigue detectando el cambio.
- **Sin clave** el sello es un SHA-256 simple (`h1:`): detecta cambios accidentales, no una falsificación.
  Con una clave configurada, un sello sin clave cuenta como error (si no, se podría rehacer la cadena
  entera sin la clave). `huellas base cifrar` primero verifica la cadena y, si está íntegra, la vuelve a
  sellar entera con la clave actual: es la forma de pasar una base vieja a sellos con clave, y al cambiar
  la clave deja todo sellado con la nueva. Si la cadena está alterada, no cifra nada.
- **Bases anteriores:** al abrirlas, se agrega la columna `sello`, se sellan los registros viejos en orden
  y se crean los triggers.
- **La baja de una persona** borra sus imágenes y plantillas, pero no su rastro en la auditoría: los
  registros conservan el identificador externo, sin datos biométricos.
- La fecha se guarda en segundos y en UTC.

## Prueba con MariaDB

Sobre la base de prueba (40 impresiones FVC2002), la migración selló 45 registros y la cadena dio íntegra.
`huellas base cifrar` cifró 40 imágenes y 41 plantillas, borró 3759 filas de minucias en claro y volvió a
sellar la auditoría con la clave. El trigger rechazó un `UPDATE` (error 1644). La búsqueda y el
front-end funcionan igual con la base cifrada.

## Lo que no cubre

- La clave está en un archivo en la misma máquina: protege una copia de la base o del almacén, no a
  alguien que controla el servidor en ejecución. Un HSM o un servicio de claves sería el paso siguiente.
- No hay control de acceso por usuario: la API tiene una sola clave opcional (`HUELLAS_API_CLAVE`) y el
  usuario que se audita es el que declara el encabezado `X-Usuario`. Para producción hace falta
  autenticación de verdad delante (un proxy con usuarios), que fije ese encabezado.
- Las plantillas no son cancelables: si se filtraran junto con la clave, no hay forma de «revocar» una
  huella dactilar. Las técnicas de plantillas protegidas (por ejemplo, transformaciones no invertibles de
  los cilindros MCC) quedan como trabajo futuro.
