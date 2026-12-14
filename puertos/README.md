# Puertos a C++ y Rust (fase 7)

Dos traducciones de la cadena clásica (de la lectura de la imagen a la plantilla) y del comparador MCC, con
la misma interfaz y los mismos formatos que la versión de Python (docs/formatos.md). Son el contrato de los
vectores de referencia puesto a prueba, como el laboratorio de la sección 16 del sitio con sus tres lenguajes.

| | C++ (`puertos/cpp`) | Rust (`puertos/rust`) |
|---|---|---|
| Compilar | `make -C puertos/cpp` (C++17; clang o gcc) | `cargo build --release` en `puertos/rust` |
| Dependencias | la zlib del sistema (PNG) | ninguna: inflate y SHA-256 propios |
| Binario | `puertos/cpp/build/huellas-cpp` | `puertos/rust/target/release/huellas-rust` |

## Uso

```bash
huellas-cpp procesar IMAGEN [-o CARPETA]   # la salida de cada etapa y plantilla.json, como `huellas procesar`
huellas-cpp comparar A B                   # A y B: imágenes o plantillas JSON; puntaje MCC
huellas-cpp medir IMAGEN...                # tiempos por etapa y de la comparación de todas contra todas
```

`huellas-rust` acepta lo mismo. Leen PNG (gris, RGB o paleta de 8 bits; gris de 16), TIFF sin comprimir de
8 bits (las imágenes de FVC) y PGM binario; escriben PNG, `.npy` (float32) y JSON con el mismo formato que
Python (mismos números, misma sangría), de modo que `huellas` lee sus plantillas y sus carpetas de etapas.

Qué se portó: segmentación, normalización, orientación, frecuencia, calidad, realce de Gabor, binarización,
adelgazamiento, minucias con su limpieza, puntos singulares y clasificación, la plantilla JSON y MCC. Los
parámetros son los de `src/huellas/defecto.toml`, fijos en el código; no leen `--config`. Quedan fuera el
extractor aprendido (ONNX), la base de datos, el servidor, la exportación ISO y el cifrado.

## Verificación

```bash
.venv/bin/python puertos/verificar.py cpp      # o rust
.venv/bin/pytest pruebas/unitarias/test_puertos.py
```

`verificar.py` procesa `pruebas/referencia/entrada.png` con el puerto y compara cada etapa con
`pruebas/referencia/salida/` con las tolerancias de `test_referencia.py`; después compara los puntajes MCC
y las minucias con los de Python sobre impresiones sintéticas nuevas. Resultado de los dos puertos:

- Los campos (normalizada, coherencia, período, realzada) coinciden en float32 sin diferencia; máscara,
  binaria y esqueleto, píxel por píxel; las 47 minucias de la plantilla, las 114 candidatas con su motivo
  de descarte, los singulares y la clase, exactamente.
- Los puntajes MCC difieren de los de Python en menos de 1e-15.
- Sobre 40 imágenes reales de FVC2002 (DB1 a DB4), las plantillas son idénticas a las de Python:
  minucias, clase, calidad, singulares y sha256.

Una salvedad sobre la orientación: fuera de la máscara el gradiente es nulo y el ángulo sale del signo de
residuos de redondeo del orden de 1e-12, que dependen del orden de las sumas (numpy usa BLAS en el filtro
gaussiano). Ahí los puertos y Python pueden diferir en π/2. Ninguna etapa usa la orientación fuera de la
máscara, así que el verificador la compara dentro de ella e informa lo de afuera.

Para que coincidan bit a bit se copió la aritmética de numpy donde decide un umbral: los promedios en
ventana por sumas acumuladas en el mismo orden, la suma por pares de numpy (`pairwise_sum`) en las medias,
el redondeo al par (`np.round`), el módulo de Python y el percentil con la interpolación de numpy.

## Tiempos

`python puertos/medir.py --imagenes 'datos/fvc2002/DB1_B/*.tif'` mide las tres versiones como la sección 16:
mediana de 5 corridas, un solo hilo, verificando que den la misma salida (las tres extraen 2835 minucias
de las 80 imágenes y suman los mismos puntajes en las 6320 comparaciones). Los números quedan en
`puertos/tiempos.json`. Mac con Apple Silicon (arm64), Python 3.14 con numpy, Apple clang 21 (`-O3`),
Rust 1.79 (`--release`). Milisegundos por imagen, salvo la comparación, en microsegundos por par:

| Etapa | Python | C++ | Rust |
|---|---:|---:|---:|
| Segmentación | 12,0 | 2,3 | 4,3 |
| Normalización | 3,2 | 0,8 | 1,6 |
| Orientación | 10,1 | 4,0 | 5,6 |
| Frecuencia | 26,5 | 2,3 | 2,3 |
| Calidad | 1,9 | 0,5 | 0,9 |
| Realce (Gabor) | 192,6 | 9,5 | 7,6 |
| Binarización | 0,06 | 0,12 | 0,13 |
| Adelgazamiento | 19,0 | 2,9 | 2,8 |
| Minucias | 9,2 | 2,3 | 2,0 |
| Singulares | 11,1 | 4,2 | 5,2 |
| **Extracción completa** | **285,7** | **28,9** | **32,4** |
| Cilindros MCC | 4,2 | 0,8 | 0,8 |
| **Comparación MCC (µs por par)** | **522** | **368** | **349** |

La extracción es unas 10 veces más rápida en C++ y 9 en Rust. La comparación, solo 1,4 a 1,5 veces: en
Python la similitud entre cilindros son productos de matrices que numpy resuelve con BLAS, código ya
compilado y vectorizado, y en los puertos ese mismo cálculo (un producto escalar de 1536 valores y dos de 256 en
doble precisión por cada par de minucias) queda limitado por la lectura de memoria. Es la diferencia con el
laboratorio de la sección 16, cuyo comparador era un bucle de Python puro y ganaba 19 veces en C++. Para la
búsqueda 1:N, lo que más rinde no es el lenguaje sino la preselección y repartir la galería entre núcleos.

Lo que más cambió el tiempo al portar: el realce, que Python hace con hasta 144 convoluciones por FFT de toda la
imagen y los puertos calculan solo en los píxeles de la máscara con el núcleo que corresponde a cada uno; la
interpolación del período, separando la gaussiana en filas y columnas; y en MCC, la validez de las celdas
como bits (popcount) y productos escalares con varios acumuladores para que el compilador los vectorice.
Ninguno cambia los resultados (el verificador lo comprueba). Entre C++ y Rust la diferencia es de un 10 %,
con el mismo algoritmo en los dos; Rust queda atrás en los promedios en ventana y adelante en el realce.
