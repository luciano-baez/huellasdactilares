# huellas

Sistema de reconocimiento de huellas dactilares que implementa la teoría de la sección de huellas de
[luchonet](https://www.luchonet.com.ar/biometria/huellas.htm): de la imagen a la plantilla de minucias y,
en las fases siguientes, a la comparación y la búsqueda 1:N.

- `docs/PROPUESTA.md`: objetivos, arquitectura y plan por fases.
- `docs/formatos.md`: los formatos de intercambio (el contrato para las versiones en C++ y Rust).
- `docs/etapas.md`: qué hace cada etapa y en qué sección del sitio se explica.
- `docs/base.md`: la base de datos, el almacén de imágenes y la búsqueda 1:N.

## Instalación

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Solo depende de numpy y Pillow. El extra `red` (PyTorch para entrenar; onnx y onnxruntime para usar el
extractor aprendido) se instala con `pip install -e ".[red]"`; el extra `base` (SQLAlchemy) hace falta para
la base de datos, `mariadb` agrega el driver de MariaDB, `servidor` (FastAPI) el servidor web, y
`cifrado` (cryptography) el cifrado de la base.

## Uso

```bash
# huellas sintéticas con su verdad (imagen limpia, máscara, orientación y minucias)
huellas generar -o datos/sint --dedos 20 --impresiones 2

# toda la cadena, con una imagen de depuración por etapa
huellas procesar datos/sint/d001_1.png -o salida/d001_1 --ver

# una etapa por vez: si la entrada es una imagen, ejecuta antes lo necesario;
# si es una carpeta de trabajo, usa lo que ya está calculado
huellas segmentar datos/sint/d001_1.png -o salida/w --ver
huellas realzar salida/w --ver
huellas minucias salida/w --ver

# precisión y exhaustividad de la extracción contra la verdad de las sintéticas
huellas medir datos/sint

# comparación 1:1 (imágenes, carpetas de trabajo o plantillas), con una imagen de los pares emparejados
huellas comparar datos/sint/d001_1.png datos/sint/d001_2.png --ver salida/comparacion.png

# FMR, FNMR, EER y curva DET con el protocolo FVC sobre una carpeta de impresiones «dedo_impresión»
huellas evaluar datos/sint

# la mejor configuración: minucias clásicas y de la red en la plantilla, comparación MCC fusionada
huellas evaluar datos/fvc2002/DB1_B --config configuraciones/fusion.toml

# base de datos (SQLite por defecto; MariaDB con --base mariadb+pymysql://...): enrolar, buscar, verificar
huellas enrolar datos/fvc2002/DB1_B/101_1.tif --persona 101 --dedo 2 --config configuraciones/fusion.toml
huellas enrolar datos/fvc2002/DB1_B --persona-de-nombre --config configuraciones/fusion.toml
huellas buscar datos/fvc2002/DB1_B/101_5.tif -n 10 --config configuraciones/fusion.toml
huellas verificar datos/fvc2002/DB1_B/101_5.tif --persona 101 --config configuraciones/fusion.toml
huellas base estado
huellas base reprocesar          # las de otro algoritmo o modelo de red (no las editadas a mano)

# plantilla en ISO/IEC 19794-2:2005, y de vuelta
huellas exportar datos/fvc2002/DB1_B/101_1.tif -o salida/101_1.fmr --dedo 2 --singulares
huellas importar salida/101_1.fmr -o salida/101_1.json

# cifrado de plantillas e imágenes y auditoría sellada (docs/seguridad.md)
huellas base clave -o ~/huellas.clave && export HUELLAS_CLAVE_ARCHIVO=~/huellas.clave
huellas base cifrar
huellas base auditoria

# API y front-end web en http://127.0.0.1:8000/ (docs/servidor.md)
huellas servidor --config configuraciones/fusion.toml

# entrenar el extractor aprendido con sintéticas (unos 18 minutos en una Mac M2 Pro con MPS)
huellas generar -o datos/entren/d06 --dedos 100 --impresiones 4 --semilla 102 --dificultad 0.6
python -m huellas.red.entrenar datos/entren/d06 -o salida/red/minucias --iteraciones 5000
```

Los parámetros están en `src/huellas/defecto.toml`; para cambiarlos se pasa `--config archivo.toml`
con solo los valores que cambian.

## Pruebas

```bash
.venv/bin/pytest
```

Incluyen los vectores de referencia de `pruebas/referencia/` (una impresión sintética fija y la salida de
cada etapa). Si un cambio en el algoritmo es intencional, se regeneran con `python pruebas/referencia/generar.py`.

## Puertos a C++ y Rust

`puertos/cpp` y `puertos/rust` traducen la cadena clásica y el comparador MCC, con los mismos subcomandos
(`procesar`, `comparar`) y formatos. Pasan los vectores de referencia y dan las mismas plantillas y puntajes
que Python; `python puertos/medir.py` compara los tiempos de los tres. Ver [puertos/README.md](puertos/README.md).

```bash
make -C puertos/cpp && (cd puertos/rust && cargo build --release)
.venv/bin/python puertos/verificar.py cpp && .venv/bin/python puertos/verificar.py rust
```

## Estado

Fases 0 a 7 de la propuesta (la 3, en buena parte): cadena clásica completa hasta la plantilla,
línea de comandos por etapa, generador de sintéticas con etiquetas, comparadores por anclas y MCC, extractor
de minucias aprendido (ONNX), evaluación, base de datos (SQLite o MariaDB) con enrolamiento,
verificación, búsqueda 1:N, reprocesamiento y auditoría sellada, API y front-end web con edición de minucias,
exportación ISO/IEC 19794-2, cifrado de plantillas e imágenes, y los puertos a C++ y Rust.

**Extracción de minucias** contra la verdad de sintéticas no vistas (`huellas medir`, 20 dedos × 2
impresiones, tolerancia de 8 píxeles y 45°):

| Conjunto | Clásico: precisión / exhaustividad / F1 | Red: precisión / exhaustividad / F1 |
|---|---|---|
| dificultad 0,1 | 0,84 / 0,78 / 0,81 | 0,90 / 0,91 / 0,91 |
| dificultad 0,5 | 0,81 / 0,76 / 0,79 | 0,89 / 0,89 / 0,89 |

**Huellas reales: FVC2002, conjuntos B** (10 dedos × 8 impresiones por base; se descargan de la página de
la competencia, en BioLab, Universidad de Bolonia, y van en `datos/fvc2002/DBn_B`). EER con el protocolo FVC
(280 genuinas y 45 impostoras por base):

| Base | Sensor | Fase 2 | Fase 3: anclas | Fase 3: MCC | Fase 3b: MCC + red |
|---|---|---|---|---|---|
| DB1_B | óptico | 6,7 % | 5,3 % | 6,2 % | 4,2 % |
| DB2_B | óptico | 4,4 % | 4,4 % | 2,5 % | 2,2 % |
| DB3_B | capacitivo | 19 % | 15 % | 15 % | 12 % |
| DB4_B | sintético (SFinGe) | 22 % | 13 % | 11 % | 4,9 % |

Con 45 impostoras el FMR más chico medible es 6,7 %, así que esas EER son orientativas. Con todas las
impostoras entre dedos distintos (unas 2900 por base), la EER media de las cuatro bases fue: fase 2, 13,2 %;
anclas mejoradas, 9,6 %; MCC, 8,1 %; solo la red con MCC, 9,8 %; **MCC con la fusión de los dos
extractores, 5,9 %**. Tiempos con la fusión: 160 a 760 ms de extracción según el tamaño de la imagen y 20 a
30 ms por comparación. Como referencia, los mejores algoritmos de la competencia de 2002 quedaron por debajo
de 1 % de EER en las cuatro bases (sobre los conjuntos A, de 100 dedos).

Qué se probó en la fase 3 (medido en FVC2002 B):

- Ayudó: banco de Gabor más fino (de 5,5 a 14 píxeles de período), orientación más suavizada, margen de
  borde de 8 píxeles, distancia de corte de 10; en el comparador por anclas, un piso de 15 minucias comunes
  y la consolidación por estructura local; MCC (Cappelli, Ferrara y Maltoni, 2010) con los parámetros del
  artículo; y sobre todo la fusión del extractor clásico con el aprendido.
- No ayudó: descartar minucias por calidad local o medir el borde desde una zona útil por calidad, la
  tolerancia elástica en las anclas, tolerancias más amplias, el contacto que predice la red y la fusión de
  los puntajes de anclas y MCC. En estas bases cada minucia perdida pesa más que las falsas que se eliminan.

El extractor aprendido es una U-Net de 0,5 M de parámetros entrenada 5000 iteraciones con 1140 impresiones
sintéticas (semillas distintas de las de evaluación), con aumentos de escala, espejos, contraste, desenfoque
y ruido. Sola rinde peor que la clásica en huellas reales (la distancia entre sintéticas y reales), pero
combinada con ella mejora todas las bases. El modelo está en `src/huellas/modelos/` y no contiene datos
personales: se entrenó solo con sintéticas.

**Búsqueda 1:N** (fase 4): galería con la primera impresión de los 40 dedos de FVC2002 B más 360 dedos
sintéticos como distractores (400 en total); consultas, las otras 280 impresiones de FVC. Con la fusión:

| Penetración | Error de preselección | Rango 1 | Rango 10 | Tiempo por búsqueda |
|---|---|---|---|---|
| 5 % | 9,3 % | 88,9 % | 90,4 % | 91 ms |
| 10 % | 7,9 % | 89,6 % | 90,4 % | 125 ms |
| 20 % (por defecto) | 5,7 % | 90,4 % | 91,1 % | 195 ms |
| 100 % | 0 % | 91,1 % | 94,6 % | 737 ms |

Solo con el extractor clásico, el rango 1 es 82,1 % con 10 % de penetración y 84,6 % comparando contra toda
la galería. Los distractores sintéticos son más fáciles de descartar que dedos reales: hace falta una
galería real más grande para medir la búsqueda en serio.

Pendientes: DB3 (capacitivo, húmedo) sigue lejos; la red podría mejorar con sintéticas más parecidas a ese
sensor o con ajuste fino sobre otra base real etiquetada. La calidad global discrimina poco y la
clasificación acierta el 62 %, sobre todo porque los deltas suelen quedar fuera de la zona de contacto.

## Privacidad

Las huellas reales son datos personales (sección 14 del sitio): `datos/` y `salida/` están fuera de git.
