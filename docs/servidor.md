# Servidor web (fase 5)

API FastAPI y front-end web servidos por el mismo proceso. Usa la misma base que la línea de comandos
(docs/base.md): SQLite por defecto o MariaDB.

```bash
pip install -e ".[servidor]"
huellas servidor --config configuraciones/fusion.toml            # http://127.0.0.1:8000/
huellas servidor --puerto 8765 --almacen datos/almacen --config configuraciones/fusion.toml
```

Al arrancar carga la galería en memoria (todas las plantillas vigentes con sus cilindros precalculados),
así cada búsqueda tarda unos 100–200 ms; con `--sin-precarga` la carga ocurre en la primera búsqueda.
Las altas y bajas hechas desde la API actualizan la galería en memoria; las hechas desde la línea de
comandos mientras el servidor corre no se ven hasta reiniciarlo.

## Seguridad

- Escucha solo en `127.0.0.1`. Para exponerlo hay que ponerle delante un proxy con HTTPS y autenticación.
- La URL de la base, que incluye la clave de MariaDB, se pasa con la variable de entorno `HUELLAS_BASE_URL`
  (o `--base`, que queda visible en la lista de procesos):

  ```bash
  export HUELLAS_DB_CLAVE="$(cat archivo_con_la_clave)"
  export HUELLAS_BASE_URL="mariadb+pymysql://huellas:${HUELLAS_DB_CLAVE}@127.0.0.1:3306/huellas"
  unset HUELLAS_DB_CLAVE
  huellas servidor --config configuraciones/fusion.toml
  ```

- Si se define `HUELLAS_API_CLAVE`, todas las rutas `/api` exigen el encabezado `X-Clave` con ese valor
  (comparado en tiempo constante). El front-end la pide la primera vez y la guarda solo en la pestaña
  (`sessionStorage`).
- El encabezado opcional `X-Usuario` se registra en la auditoría (por defecto, `web`).
- Con `HUELLAS_CLAVE_ARCHIVO`, las imágenes y las plantillas se guardan cifradas, y las imágenes se sirven
  con `Cache-Control: no-store`. Ver, listar y exportar datos biométricos queda en la auditoría
  (docs/seguridad.md).
- Imágenes: hasta 15 MB y solo PNG, TIFF, BMP, PGM o JPEG. Se guardan en un archivo temporal que se borra
  al terminar; solo el enrolamiento las copia al almacén.

## API

Todas las rutas de datos están bajo `/api`; la documentación interactiva está en `/docs`.

| Método y ruta | Entrada | Salida |
|---|---|---|
| `GET /api/estado` | — | conteos de la base, algoritmo vigente, umbrales, tamaño de la galería en memoria |
| `POST /api/procesar` | `archivo`, `vistas` (por defecto `true`) | resumen, plantilla y una imagen PNG (data URL) por etapa; no guarda nada |
| `GET /api/personas` | `desde`, `cantidad` (máximo 500), `texto` | personas con sus impresiones |
| `POST /api/personas/{persona}/impresiones` | `archivo`, `dedo`, `nombre`, `sensor` | id de la impresión; 409 si la imagen ya está enrolada o su calidad no alcanza |
| `DELETE /api/personas/{persona}` | — | impresiones borradas; 404 si no existe |
| `POST /api/verificar` | `archivo`, `persona`, `dedo` | decisión, puntajes por impresión y la vista de la mejor comparación |
| `POST /api/buscar` | `archivo`, `n`, `penetracion`, `vistas` (por defecto 3) | candidatos con puntaje y marca de probable; las primeras `vistas` con la comparación lado a lado |
| `GET /api/impresiones/{id}` | — | datos de la impresión, su imagen en el almacén, la plantilla vigente y el historial de plantillas |
| `GET /api/impresiones/{id}/imagen.png` | `minucias` | la imagen guardada, opcionalmente con las minucias dibujadas |
| `GET /api/impresiones/{id}/plantilla.fmr` | `singulares` (por defecto `true`) | la plantilla en ISO/IEC 19794-2:2005 |
| `GET /api/auditoria` | `desde`, `cantidad`, `accion` | registros de auditoría, del más nuevo al más viejo |
| `GET /api/auditoria/verificacion` | — | verificación de la cadena de sellos (docs/seguridad.md) |
| `PUT /api/impresiones/{id}/minucias` | JSON `{"minucias": [{x, y, angulo, tipo}, …]}` | plantilla nueva y vigente con esas minucias; resumen de los cambios |
| `POST /api/impresiones/{id}/plantillas/{pid}/vigente` | — | vuelve vigente una plantilla anterior (deshace una edición) |

`POST /api/procesar` devuelve además la imagen leída (`imagen`, data URL), sobre la que trabaja el editor.
Enrolar, verificar y buscar aceptan un campo opcional `minucias` (JSON con la misma forma) que reemplaza a
las minucias clásicas extraídas de la imagen.

La persona se crea al enrolar su primera impresión (no hace falta un `POST /personas` aparte).
Cada verificación y búsqueda queda registrada en las tablas `busqueda` y `auditoria`.

```bash
curl -s -F archivo=@datos/fvc2002/DB1_B/105_3.tif -F n=5 http://127.0.0.1:8000/api/buscar | jq '.candidatos[] | {persona, puntaje, probable}'
```

## Front-end

Una página sin dependencias externas (`src/huellas/servidor/web/`), con cinco pestañas:

- **Procesar:** las etapas de la cadena en pestañas (segmentación, orientación, realce, esqueleto,
  minucias clásicas y de la red, singulares) y la plantilla para descargar.
- **Enrolar:** persona, nombre, dedo, sensor e imagen.
- **Verificar:** decisión 1:1 y la comparación lado a lado con los pares de minucias emparejados.
- **Buscar:** la lista de candidatos con su puntaje frente al umbral, los probables marcados, y las
  comparaciones de los tres primeros.
- **Base:** conteos, personas con miniaturas, el detalle de cada impresión y la baja.

## Edición manual de minucias

Como hace un perito: en **Procesar** (sobre una imagen que todavía no está en la base) o en el detalle de una
impresión de **Base**, «Editar minucias» abre un editor sobre la imagen:

- clic en un lugar vacío agrega una minucia del tipo elegido; arrastrando, se le da la dirección;
- arrastrar una minucia la mueve; arrastrar el punto del extremo de su línea la gira (`[` y `]` giran de a 5°);
- `Supr` borra, `T` cambia entre terminación y bifurcación, `Esc` deselecciona, `Ctrl+Z` deshace;
- lo cambiado a mano se ve en verde, con la cuenta de agregadas, modificadas y quitadas.

En Procesar, las minucias editadas se pueden usar para buscar, verificar o enrolar esa misma imagen, o
descargar la plantilla. En una impresión guardada, «Guardar» crea una plantilla nueva y vigente; la anterior
queda en el historial, desde donde se puede volver a ella.

Qué guarda una plantilla editada:

- el algoritmo termina en `+manual` (por ejemplo `clasico+red-0.1.0+manual`);
- `parametros.edicion` registra quién la editó (el encabezado `X-Usuario`), sobre qué plantilla, cuántas
  minucias se agregaron y quitaron (mover o girar cuenta como quitar una y agregar otra) y el total;
- solo cambian las minucias clásicas: la calidad, la clase, los singulares y las minucias de la red quedan
  como las extrajo el sistema; con la fusión, el puntaje sigue promediando las dos comparaciones;
- cada edición y cada vuelta atrás quedan en la auditoría.

`huellas base reprocesar` no toca las plantillas editadas a mano (perderían la edición); para incluirlas,
`--incluir-manuales`. `huellas base estado` las cuenta aparte (`plantillas_manuales`) y no las da por
desactualizadas.

## Aspecto

Se adapta a pantallas angostas. Los archivos del front-end se sirven con `Cache-Control: no-cache` para que
una versión nueva del paquete no conviva con una vieja en la caché del navegador.

Prueba con MariaDB y las 40 primeras impresiones de FVC2002 B: la segunda búsqueda de un dedo (DB1 105,
impresión 3) lo pone primero y probable (0,170 contra 0,022) en 104 ms; la verificación de DB3 102 con
la impresión 4 coincide (0,132).

## Pendiente

- Una imagen girada o recortada con un relleno liso (por ejemplo, blanco) alrededor engaña a la
  segmentación: el escalón entre el relleno y el fondo de la imagen tiene más contraste que las crestas.
  Excluir las zonas planas lo arregla, pero empeora DB1 (sus valles saturados también son planos: EER de
  6,4 % a 25 %), así que no se adoptó.
