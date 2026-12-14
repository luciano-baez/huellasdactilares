# Etapas de la cadena

Cada etapa es una función de `src/huellas/` sobre arreglos de numpy. El registro está en `cadena.ETAPAS`,
que declara las entradas y salidas de cada una; los nombres de archivo de la carpeta de trabajo están en
`docs/formatos.md`. Las secciones citadas son las del sitio.

| Etapa (subcomando) | Función | Método | Sección |
|---|---|---|---|
| `segmentar` | `segmentacion.segmentar` | Desvío local del gris sobre un umbral relativo al percentil 95; región conexa más grande, sin agujeros | 06 |
| `normalizar` | `normalizacion.normalizar` | Media 0 y desvío 1 en una ventana; crestas positivas | 06 |
| `orientacion` | `orientacion.orientacion` | Gradientes, suma de productos en ventana, suavizado como vectores de ángulo doble; coherencia | 06 |
| `frecuencia` | `frecuencia.frecuencia` | Firma x de Hong, Wan y Jain por bloque, período por autocorrelación, interpolación gaussiana | 06 |
| `calidad` | `calidad.calidad` | Coherencia local y área útil (medida propia, no NFIQ 2) | 05 |
| `realzar` | `realce.realzar` | Banco de Gabor de 16 orientaciones y 5 períodos, por FFT | 06 |
| `binarizar` | `binarizacion.binarizar` | Respuesta del realce mayor que cero | 06 |
| `adelgazar` | `adelgazamiento.zhang_suen` | Zhang y Suen (1984) | 06 |
| `minucias` | `minucias.extraer` | Número de cruces; dirección con el eje del campo de orientación y el sentido del recorrido; limpieza de borde, espolones, islotes, puentes y cortes | 07 |
| `minucias_red` | `red.inferencia.extraer` | U-Net de 0,5 M de parámetros entrenada con sintéticas (ONNX): mapas de minucia, tipo y dirección; máximos locales | 07 |
| `singulares` | `singulares.singulares`, `singulares.clasificar` | Índice de Poincaré; clase por reglas sobre núcleos y deltas | 07, 08 |
| (final) | `cadena.procesar` | Arma la plantilla con las minucias, los singulares, la clase y la calidad | 11 |
| `comparar` | `mcc` (por defecto) | Minutia Cylinder-Code: cilindros de 16 × 16 × 6 celdas por minucia, similitud local y consolidación por relajación (LSS-R); con `minucias_red` en las dos plantillas, promedio de los dos puntajes | 09 |
| `comparar` (`metodo = "anclas"`) | `comparacion.comparar` | Anclas: cada par de minucias define un giro y una traslación; conteo vectorizado más anclas por estructura local (6 vecinas); emparejamiento uno a uno con consolidación local, reajuste por mínimos cuadrados; puntaje n²/(nA·nB) sobre la zona común | 09 |
| `evaluar` | `evaluacion.resumen` | Protocolo FVC; FMR, FNMR, EER, FNMR a FMR fijo y curva DET | 12 |

## Para portar a C++ o Rust

- Usar solo operaciones con traducción directa: promedios con sumas acumuladas, gaussiano separable,
  convolución por FFT, recorridos de esqueleto.
- Respetar las convenciones de `docs/formatos.md` (en particular, `y` hacia abajo y los ángulos).
- Comparar contra `pruebas/referencia/salida/`, con las tolerancias de `pruebas/unitarias/test_referencia.py`.
