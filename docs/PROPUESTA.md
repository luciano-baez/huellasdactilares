# Sistema de huellas dactilares: propuesta

Un sistema completo, de la imagen a la búsqueda 1:N, que implementa la teoría de las secciones 05 a 13 del sitio.
La primera versión es en Python; después se porta a C++ y Rust sin cambiar los formatos ni la interfaz de línea de comandos.

## 1. Objetivos

- Una **biblioteca** con una función por etapa: segmentación, normalización, orientación, frecuencia, realce, binarización, adelgazamiento, minucias, puntos singulares, clasificación, calidad, plantilla, comparación, indexación y evaluación.
- **Scripts** que ejecutan una etapa por separado: cada uno lee un archivo, escribe el resultado y, si se pide, una imagen de depuración.
- Una **base de datos** de personas, impresiones, imágenes y plantillas.
- **Enrolamiento** (cargar una huella, procesarla y guardarla) y **búsqueda 1:N** (una huella contra toda la base, con lista de candidatos), además de verificación 1:1.
- Un **front-end** para cargar huellas, ver cada etapa, revisar las minucias y buscar.
- Una **evaluación** reproducible: FMR, FNMR, EER y curvas DET sobre bases públicas, para saber si un cambio mejora o empeora el sistema.
- Que se pueda **portar** a C++ y Rust y comprobar que el resultado es el mismo.

Fuera del alcance de la primera versión: la captura con lectores USB, las latentes y la detección de dedos falsos.

## 2. Principios

1. **Las etapas son funciones puras** sobre arreglos (`numpy`): reciben una imagen o un campo y devuelven otro. Sin estado global, sin base de datos y sin interfaz gráfica.
2. **Formatos de intercambio definidos y documentados** entre etapas: PGM o PNG para las imágenes, `.npy` para los campos y JSON para las plantillas. Cualquier implementación (Python, C++ o Rust) lee y escribe lo mismo.
3. **Parámetros explícitos**: un archivo `config.toml` con valores por defecto (el tamaño de bloque, el sigma de Gabor, las tolerancias). Cada plantilla guarda la versión del algoritmo y los parámetros con que se generó.
4. **Vectores de prueba de referencia**: entradas y salidas esperadas por etapa, en `pruebas/referencia/`. Son el contrato que deben cumplir las versiones en C++ y Rust, como hizo el laboratorio de la sección 16 con sus tres lenguajes.
5. **El núcleo depende solo de numpy**. Pillow sirve para leer formatos de imagen. OpenCV y scipy quedan como opcionales, para no atar el diseño a funciones que no existen en Rust.
6. **Privacidad desde el diseño** (sección 14): las huellas reales nunca entran al repositorio; las plantillas se pueden cifrar en reposo; se registran los accesos y las búsquedas.

## 3. Estructura del repositorio

```
huellasdactilares/
├── pyproject.toml            # paquete "huellas", dependencias, punto de entrada de la CLI
├── config.toml               # parámetros por defecto
├── README.md
├── docs/
│   ├── PROPUESTA.md
│   ├── formatos.md           # especificación de imágenes, campos y plantilla JSON
│   └── etapas.md             # qué hace cada etapa, con referencia a la sección del sitio
├── src/huellas/
│   ├── imagen.py             # lectura y escritura PGM/PNG/BMP/WSQ (WSQ opcional), conversión a 500 ppp
│   ├── segmentacion.py       # máscara por varianza de bloques
│   ├── normalizacion.py      # media y varianza deseadas
│   ├── orientacion.py        # gradientes, ángulo doble, suavizado, coherencia
│   ├── frecuencia.py         # período local de las crestas
│   ├── realce.py             # banco de filtros de Gabor según orientación y frecuencia
│   ├── binarizacion.py
│   ├── adelgazamiento.py     # Zhang y Suen
│   ├── minucias.py           # número de cruces, dirección, limpieza de falsas (borde, espolón, corte, puente)
│   ├── singulares.py         # índice de Poincaré: núcleo y delta
│   ├── clasificacion.py      # arco, presilla interna/externa, verticilo (reglas sobre singulares)
│   ├── calidad.py            # calidad local y global (propia; NFIQ 2 externo si está instalado)
│   ├── plantilla.py          # modelo de plantilla, JSON, exportación a ISO/IEC 19794-2 y ANSI 378
│   ├── comparacion.py        # alineación por anclas (sección 09) y, más adelante, MCC
│   ├── indexacion.py         # filtro por clase y descriptores para preseleccionar candidatos
│   ├── evaluacion.py         # FMR, FNMR, EER, DET, FTE/FTA
│   ├── sinteticas.py         # generador de huellas sintéticas (sección 01)
│   ├── cadena.py             # la cadena completa: imagen -> plantilla, con resultados intermedios
│   └── cli.py                # subcomandos (ver 5)
├── servidor/                 # backend: API, base de datos, búsqueda
│   ├── api.py                # FastAPI
│   ├── modelos.py            # SQLAlchemy
│   ├── repositorio.py        # altas, bajas, consultas
│   ├── buscador.py           # plantillas en memoria, preselección y comparación 1:N
│   └── migraciones/          # Alembic
├── web/                      # front-end
├── pruebas/
│   ├── unitarias/
│   └── referencia/           # vectores de prueba por etapa
├── datos/                    # bases públicas y propias (fuera de git)
└── docker-compose.yml        # MariaDB y servidor
```

## 4. La cadena de procesamiento

| Etapa | Entrada | Salida | Sección |
|---|---|---|---|
| Lectura | archivo de imagen | imagen en gris, 500 ppp | 05 |
| Segmentación | imagen | máscara | 06 |
| Normalización | imagen y máscara | imagen normalizada | 06 |
| Orientación | imagen normalizada | campo de orientación y coherencia por bloque | 06 |
| Frecuencia | imagen y orientación | período local por bloque | 06 |
| Calidad | orientación, coherencia y contraste | mapa de calidad y valor global de 0 a 100 | 05 |
| Realce | imagen, orientación y frecuencia | imagen realzada | 06 |
| Binarización | imagen realzada | imagen binaria | 06 |
| Adelgazamiento | imagen binaria | esqueleto | 06 |
| Minucias | esqueleto, máscara y orientación | lista (x, y, dirección, tipo, calidad) | 07 |
| Singulares | orientación | núcleos y deltas | 07 |
| Clasificación | singulares | clase y probabilidades | 08 |
| Plantilla | todo lo anterior | JSON con minucias, singulares, clase, calidad, versión y parámetros | 11 |
| Comparación | dos plantillas | puntaje de 0 a 1 y pares emparejados | 09 |

`cadena.procesar(imagen)` devuelve un objeto con todos los resultados intermedios. El front-end los usa para mostrar cada etapa, y los scripts para guardarlos.

## 5. Línea de comandos

Un solo comando, `huellas`, con subcomandos. Cada etapa se puede ejecutar por separado:

```
huellas segmentar   dedo.png -o mascara.png
huellas orientacion dedo.png -o orient.npy --ver orient.png
huellas realzar     dedo.png -o realzada.png
huellas minucias    dedo.png -o plantilla.json --ver minucias.png
huellas procesar    dedo.png -o salida/          # todas las etapas, con imágenes de depuración
huellas comparar    a.json b.json                 # puntaje 1:1
huellas generar     --n 100 -o sinteticas/        # huellas sintéticas
huellas evaluar     datos/fvc2002/DB1_B/          # FMR, FNMR, EER, curva DET
huellas enrolar     dedo.png --persona 123 --dedo 2
huellas buscar      dedo.png --n 10               # lista de candidatos
```

Las versiones en C++ y Rust exponen los mismos subcomandos y formatos. Así se las puede comparar con los mismos scripts de prueba y el backend puede llamar a la que sea más rápida.

## 6. Base de datos

**Motor:** MariaDB sirve bien, igual que PostgreSQL. Propongo usar **SQLAlchemy** para no atar el código a un motor:

- **SQLite** para desarrollo y pruebas: sin instalar nada y con un archivo por base.
- **MariaDB** (en Docker) para el servidor.

La base **no compara huellas**: guarda y recupera. La búsqueda se hace en memoria, en el `buscador`, que carga las plantillas al arrancar. Comparar con SQL sería lentísimo.

**Imágenes:** se guardan en disco con el SHA-256 como nombre (`imagenes/ab/cd/abcd….png`), y la base guarda la ruta y el hash. Así la base queda chica y los respaldos son simples. Si se prefiere todo en un lugar, se pueden guardar como BLOB.

**Tablas principales:**

- `persona`: id, identificador externo, nombre (opcional, separable para seudonimizar), alta.
- `impresion`: id, persona, dedo (1–10 según ANSI/NIST), tipo (rodada o posada), sensor, ppp, fecha, calidad.
- `imagen`: impresion, ruta, sha256, ancho, alto, formato.
- `plantilla`: impresion, versión del algoritmo, parámetros, clase, cantidad de minucias, datos (JSON o binario ISO, opcionalmente cifrados).
- `minucia`: plantilla, x, y, dirección, tipo, calidad. Es redundante con la plantilla, pero sirve para consultas y estadísticas.
- `busqueda`: fecha, usuario, plantilla de consulta, candidatos devueltos con sus puntajes, decisión.
- `auditoria`: quién hizo qué y cuándo.

Guardar la versión del algoritmo en cada plantilla permite **reprocesar** la base cuando mejore el extractor, porque las imágenes se conservan.

## 7. Búsqueda 1:N

Funciona como un AFIS (sección 10):

1. Se procesa la huella de consulta y se rechaza si la calidad no alcanza.
2. **Preselección:** se filtra por clase, con una tolerancia, porque un error de clasificación no se corrige después (sección 08). Luego se usa un descriptor rápido (al principio, histogramas de distancias y ángulos entre minucias; después, MCC) para quedarse con el 5–10 % de la base.
3. **Comparación fina** de los preseleccionados con el comparador por anclas.
4. Se devuelve una **lista de candidatos** ordenada por puntaje, con un umbral para marcar los probables.

Las métricas de la sección 08 (penetración y error de preselección) se miden con `huellas evaluar`.

## 8. Backend y front-end

**Backend:** FastAPI, con estos puntos de acceso:

- `POST /procesar`: imagen → etapas y plantilla, sin guardar.
- `POST /personas` y `POST /personas/{id}/impresiones`: enrolamiento.
- `POST /verificar`: imagen + persona → puntaje y decisión.
- `POST /buscar`: imagen → candidatos.
- `GET /impresiones/{id}`: imagen, plantilla y etapas.

**Front-end, dos opciones:**

- **Web (recomendada).** Una aplicación web servida por el mismo FastAPI. Se usa desde cualquier máquina, encaja con luchonet y es fácil de mostrar. Permite cargar una imagen, ver las etapas en pestañas, superponer las minucias (con la posibilidad de editarlas a mano, como un perito), enrolar, y buscar con los candidatos lado a lado y los pares de minucias emparejados.
- **Escritorio** (PySide6/Qt). Sirve si se va a usar con un lector USB local. Se puede agregar después reutilizando la misma API.

## 9. Datos para probar

- **Sintéticas**, generadas por el propio sistema (sección 01): sin problemas de privacidad, sirven para las pruebas automáticas.
- **FVC2002 y FVC2004, conjuntos B**: 80 impresiones por base (10 dedos × 8), descargables desde la Universidad de Bolonia. Son la referencia clásica para medir la EER.
- **NIST SD 302**: impresiones reales de varios sensores, para pruebas más grandes.
- **Huellas propias**: solo con consentimiento y fuera de git.

## 10. Plan por fases

| Fase | Contenido | Resultado verificable |
|---|---|---|
| 0 | Repositorio, `pyproject`, pruebas, generador de sintéticas, `formatos.md` | `pytest` pasa; se generan huellas |
| 1 | Etapas 1–9 (de la lectura a las minucias), CLI por etapa, imágenes de depuración | `huellas procesar` sobre FVC2002 produce las etapas y la plantilla |
| 2 | Plantilla JSON, comparador 1:1, `huellas evaluar` | EER medida sobre FVC2002 DB1_B; primer número de referencia |
| 3 | Mejoras: frecuencia local, calidad, singulares, clasificación, limpieza de falsas | La EER baja respecto de la fase 2 (hecho en parte: MCC adelantado de la fase 6) |
| 3b | Extractor de minucias aprendido, entrenado con sintéticas y exportado a ONNX; fusión con el clásico | La EER baja respecto de la fase 3 (hecho) |
| 4 | Base de datos (SQLite y MariaDB), enrolamiento, búsqueda 1:N con preselección | Buscar cada huella de FVC contra la base encuentra su dedo en el primer puesto en el X % de los casos (hecho: 89,6 % con 10 % de penetración; ver docs/base.md) |
| 5 | API FastAPI y front-end web | Cargar, ver etapas, enrolar y buscar desde el navegador (hecho, con edición manual de minucias; ver docs/servidor.md) |
| 6 | MCC, exportación ISO/IEC 19794-2, cifrado de plantillas, auditoría | Plantillas legibles por otros sistemas; base protegida (hecho; ver docs/seguridad.md y docs/formatos.md) |
| 7 | Puerto a C++ y Rust | Pasan los vectores de referencia; comparación de tiempos como en la sección 16 (hecho: la cadena clásica y MCC, idénticos a Python; ver puertos/README.md) |

Cada fase deja algo que funciona y un número que mide si mejoró.

## 11. Métodos aprendidos (redes neuronales)

La cadena clásica sigue siendo la base: es la que explica el sitio, sus resultados se pueden interpretar (cada minucia se ve y se puede discutir, como pide la pericia, sección 04) y es la línea de base contra la que se mide todo lo demás. Las redes se agregan **en paralelo**, como implementaciones alternativas de algunas etapas, con las mismas entradas y salidas, y se elige con `--metodo clasico|red`. `huellas evaluar` decide cuál conviene.

**Dónde aportan más, en orden de utilidad para este proyecto:**

| Módulo | Qué reemplaza o agrega | Trabajos de referencia | Datos para entrenar |
|---|---|---|---|
| Segmentación, orientación y realce con una red U-Net | Etapas 2–7 en imágenes malas (secas, húmedas, con cicatrices) | FingerNet (Tang y otros, 2017) | Sintéticas degradadas, con la versión limpia como objetivo |
| Extractor de minucias con una red | Etapas 8–9 | MinutiaeNet (Nguyen, Cao y Jain, 2018), FingerNet | Sintéticas: las minucias verdaderas salen del esqueleto de la versión limpia |
| Representación de largo fijo (un vector de 128–512 números por huella) | Preselección 1:N (sección 7) | DeepPrint (Engelsma, Cao y Jain, 2021), AFR-Net (Grosz y Jain, 2022) | Muchos dedos con varias impresiones cada uno: sintéticas con deformación, recorte y ruido; después SD 302 |
| Fusión de puntajes | Comparación | Combinar el puntaje por minucias con la similitud entre vectores | Pares genuinos e impostores de la evaluación |

**Datos.** Es el límite real. Las redes publicadas se entrenaron con decenas de miles de dedos, y varias bases del NIST que se usaban para eso ya no se distribuyen. Por eso el generador de sintéticas pasa a ser central: genera dedos ilimitados, varias impresiones de cada uno y, sobre todo, **etiquetas gratuitas** (la imagen limpia, la orientación verdadera y las minucias verdaderas). Las bases reales (FVC, SD 302) se usan para ajustar y, sobre todo, para medir.

**Modelos preentrenados.** Hay pesos publicados de FingerNet y MinutiaeNet, y paquetes que los envuelven. Sirven para comparar desde el primer día, pero antes hay que revisar su licencia y sus datos de entrenamiento (muchos son solo para investigación) y medirlos con `huellas evaluar`. Los modelos genéricos de visión (por ejemplo, los entrenados con fotos) no distinguen dedos sin un reentrenamiento importante.

**Herramientas.** PyTorch para entrenar (en una Mac con Apple Silicon, con el soporte MPS). Los modelos se exportan a **ONNX**, que se ejecuta igual desde C++ (ONNX Runtime) y desde Rust (las bibliotecas `ort` o `tract`). Así el puerto no obliga a reentrenar.

**Precauciones.**
- Un vector de DeepPrint también es un dato biométrico, y de él se puede reconstruir una huella aproximada (sección 13): se protege igual que una plantilla.
- Las redes pueden rendir distinto según el sensor o la población; la evaluación tiene que separar los resultados por sensor.
- Una red que decide sin minucias visibles no sirve para un dictamen pericial; sí para preseleccionar candidatos que después revisa un perito.

**Más adelante:** la captura sin contacto con la cámara del teléfono (sección 05) y su comparación contra impresiones con contacto es hoy uno de los temas más activos, y depende casi por completo de redes.

**Cambios en el plan:** la fase 0 incluye un generador de sintéticas con etiquetas; una fase **3b**, después de tener la evaluación, entrena primero la red de segmentación y realce, y después el extractor de minucias; la representación de largo fijo entra en la fase 4, como preselección de la búsqueda 1:N.

## 12. Decisiones a confirmar

1. **Front-end:** web (recomendado) o escritorio.
2. **Base de datos:** MariaDB para el servidor y SQLite en desarrollo (recomendado), o solo MariaDB.
3. **Imágenes:** en disco con hash (recomendado) o como BLOB.
4. **Versión de Python:** 3.12 o posterior, con `uv` o `venv` para el entorno.
5. **Licencia** del código, si se va a publicar junto con el sitio.
6. **Redes:** incluir PyTorch desde el principio, como dependencia opcional (recomendado), o dejarlo para después de la fase 3.
