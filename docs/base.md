# Base de datos y búsqueda 1:N

La base guarda y recupera; no compara (comparar con SQL sería lentísimo). Al buscar, `huellas.buscador`
carga en memoria las plantillas vigentes con sus cilindros MCC ya calculados.

## Motores

- **SQLite** para desarrollo y pruebas: `sqlite:///datos/huellas.sqlite` (por defecto, en `[base] url`).
- **MariaDB** para el servidor: `mariadb+pymysql://huellas:CLAVE@127.0.0.1:3306/huellas`. El archivo
  `docker-compose.yml` levanta una con el juego de caracteres `utf8mb4`; la clave se pasa por la variable de
  entorno `HUELLAS_DB_CLAVE` y no se escribe en ningún archivo del repositorio.

Las tablas se crean con `huellas base crear`. Los tipos son portables entre los dos motores; en MariaDB,
las columnas JSON (`plantilla.datos`, `busqueda.candidatos`, `auditoria.detalle`) son `MEDIUMTEXT`, porque
`TEXT` llega solo a 64 KB y una plantilla con minucias clásicas y de la red ya ocupa hasta 17 KB.

Probado con MariaDB 11.4 en Podman (también sirve Docker):

```bash
export HUELLAS_DB_CLAVE='una clave larga'      # mejor desde un gestor de claves que escrita a mano
podman compose -p huellas up -d                 # o: docker compose up -d
huellas base crear --base "mariadb+pymysql://huellas:$HUELLAS_DB_CLAVE@127.0.0.1:3306/huellas"
```

Las pruebas de la base corren contra SQLite; para correrlas contra MariaDB (borran sus tablas):

```bash
HUELLAS_DB_PRUEBA="mariadb+pymysql://huellas:$HUELLAS_DB_CLAVE@127.0.0.1:3306/huellas" .venv/bin/pytest pruebas/unitarias/test_base.py
```

Con MariaDB, enrolar las primeras impresiones de los 40 dedos de FVC2002 B con la fusión llevó 18 s (incluye
procesar las imágenes), y cada búsqueda desde la línea de comandos, 1,1 s con 10 impresiones en la base (casi todo es arrancar Python,
cargar el modelo y la galería; dentro de un servidor la galería queda en memoria).

## Tablas

| Tabla | Contenido |
|---|---|
| `persona` | identificador externo (único), nombre opcional (separable para seudonimizar), fecha de alta |
| `impresion` | persona, dedo (1 a 10 según ANSI/NIST; 0 desconocido), tipo (posada o rodada), sensor, ppp, fecha, calidad |
| `imagen` | por impresión: SHA-256 del archivo, ruta relativa en el almacén, ancho, alto, formato |
| `plantilla` | una por cada vez que se procesó la impresión; `vigente` marca la actual. Algoritmo, modelo de red, clase, calidad, cantidad de minucias y la plantilla JSON (`docs/formatos.md`), cifrada si hay clave (`docs/seguridad.md`) |
| `minucia` | copia de las minucias de cada plantilla (origen `clasico` o `red`), para consultas y estadísticas; vacía si la base está cifrada |
| `busqueda` | cada verificación e identificación: usuario, SHA-256 de la consulta, candidatos con sus puntajes, decisión |
| `auditoria` | quién hizo qué y cuándo (enrolamientos, rechazos, bajas, búsquedas, ediciones, consultas, reprocesamientos, cifrado), con un sello encadenado; no admite `UPDATE` ni `DELETE` |
| `auditoria_cabeza` | una fila: el último registro sellado (`docs/seguridad.md`) |

## Almacén de imágenes

`<almacen>/ab/cd/<sha256>.<extensión>`: el archivo original, sin tocar (o cifrado con AES-256-GCM si hay
clave; el SHA-256 sigue siendo el del original y se comprueba después de descifrar). Antes de reprocesar se verifica que
su SHA-256 siga coincidiendo con el de la base.

## Reprocesamiento

Cada plantilla guarda el algoritmo (`clasico-0.1.0` o `clasico+red-0.1.0`) y el identificador del modelo de
red. `huellas base estado` cuenta las plantillas vigentes que no coinciden con lo que produciría la
configuración actual, y `huellas base reprocesar` las vuelve a calcular desde la imagen guardada (la
anterior queda, marcada como no vigente). Con `--todas` se reprocesan todas, por ejemplo después de cambiar
parámetros de la extracción.

## Búsqueda 1:N

1. Se procesa la consulta.
2. **Preselección:** cilindros MCC de baja resolución (8 × 8 × 6 celdas) de toda la galería, apilados en una
   matriz; la similitud contra todos sale de unas pocas multiplicaciones de matrices. El puntaje rápido de
   cada impresión es el promedio de sus 8 mejores coincidencias. Si las plantillas traen minucias de la red
   del mismo modelo, se promedian los dos puntajes rápidos.
3. **Comparación fina** de la fracción `[busqueda] penetracion` (20 % por defecto, nunca menos de 20
   impresiones) con MCC completo y la fusión.
4. **Candidatos** ordenados por puntaje; los que superan `[busqueda] umbral` se marcan como probables.

No se filtra por clase: con la clasificación actual (62 % de aciertos) el filtro perdería muchos dedos
verdaderos, y ese error ya no se corrige (sección 08 del sitio).

## Umbrales

El puntaje MCC con relajación es chico en valor absoluto. En FVC2002 B, con 2880 comparaciones impostoras
entre dedos distintos: con MCC, 0,0197 da un FMR de 1 % y 0,0215 de 0,1 %; con la fusión, 0,0184 y 0,0196.
Por defecto se usa 0,022 para verificar y para marcar candidatos probables. Con 2880 impostoras, un FMR de
0,1 % son 3 comparaciones: el umbral es orientativo hasta medirlo con una base más grande.
