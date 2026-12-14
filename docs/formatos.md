# Formatos de intercambio

Este documento es el contrato entre las etapas y entre las implementaciones (Python, C++, Rust).
Una implementación es correcta si lee y escribe estos formatos y reproduce los vectores de
`pruebas/referencia/` dentro de las tolerancias indicadas allí. La orientación se compara dentro de la
máscara: fuera de ella el gradiente es nulo y el ángulo depende de residuos de redondeo (puertos/README.md).
Los puertos de `puertos/` se verifican con `python puertos/verificar.py cpp|rust`.

## Convenciones geométricas

- Origen en la esquina superior izquierda. `x` es la columna, `y` la fila; `y` crece hacia abajo.
- Los arreglos se indexan `[y, x]` (fila, columna) y se guardan por filas.
- **Orientación de una cresta**: ángulo en radianes en `[0, π)`, medido desde el eje `x`
  hacia el eje `y` (es decir, en sentido horario tal como se ve la imagen). 0 y π son la misma orientación.
- **Dirección de una minucia**: ángulo en radianes en `[0, 2π)`, con la misma convención.
  - Terminación: apunta desde la cresta hacia donde la cresta termina (hacia afuera).
  - Bifurcación: apunta desde el tronco hacia las dos ramas (la bisectriz de la horquilla).
- Las distancias están en píxeles de la imagen; la resolución nominal es 500 ppp.

## Imágenes

- Escala de grises de 8 bits, PNG o PGM binario (P5). Al leer se pasan a `float` en `[0, 1]`,
  con 0 = negro (cresta en una impresión con tinta) y 1 = blanco.
- Máscaras, imágenes binarias y esqueletos: PNG de 8 bits con 0 (falso) y 255 (verdadero).

## Campos

Arreglos `float32` del tamaño de la imagen, en formato `.npy` de numpy (versión 1.0, little-endian,
orden C). Es un formato simple de leer desde C++ y Rust: una cabecera de texto y los datos crudos.

| Archivo | Contenido |
|---|---|
| `02_normalizada.npy` | imagen normalizada: media 0 y desvío 1 locales; crestas positivas; 0 fuera de la máscara |
| `03_orientacion.npy` | orientación de las crestas, en `[0, π)` |
| `03_coherencia.npy` | coherencia de la orientación, en `[0, 1]`; 0 fuera de la máscara |
| `04_periodo.npy` | distancia local entre crestas, en píxeles |
| `05_calidad.npy` | calidad local, en `[0, 1]` |
| `06_realzada.npy` | respuesta del banco de filtros de Gabor; positiva en las crestas |

## Carpeta de trabajo

`huellas procesar dedo.png -o carpeta/` escribe un archivo por etapa con estos nombres.
Cada subcomando de etapa (`huellas realzar carpeta/`) lee de la carpeta lo que necesita y escribe su salida;
si le falta una entrada, ejecuta antes las etapas anteriores.

| Archivo | Etapa |
|---|---|
| `00_imagen.png` | lectura |
| `01_mascara.png` | segmentación |
| `02_normalizada.npy` | normalización |
| `03_orientacion.npy`, `03_coherencia.npy` | orientación |
| `04_periodo.npy` | frecuencia |
| `05_calidad.npy`, `05_calidad.json` | calidad (mapa y resumen) |
| `06_realzada.npy` | realce |
| `07_binaria.png` | binarización |
| `08_esqueleto.png` | adelgazamiento |
| `09_candidatas.json` | minucias candidatas, con el motivo de descarte de las falsas |
| `09_candidatas_red.json` | minucias del extractor aprendido (solo con `red.en_plantilla = true` o la etapa `minucias_red`) |
| `09_modelo_red.txt` | identificador del modelo que extrajo esas minucias |
| `10_singulares.json` | núcleos y deltas |
| `plantilla.json` | la plantilla final |

Con `--ver` se agrega una imagen `*_ver.png` por etapa, solo para mirar.

## Plantilla (`plantilla.json`)

```json
{
  "formato": "huellas-plantilla",
  "version_formato": 1,
  "algoritmo": "clasico-0.1.0",
  "parametros": {"...": "los de defecto.toml que se usaron"},
  "imagen": {"ancho": 300, "alto": 380, "ppp": 500, "sha256": "..."},
  "calidad": 71,
  "clase": "presilla_externa",
  "singulares": [{"tipo": "nucleo", "x": 152.0, "y": 140.5}, {"tipo": "delta", "x": 80.0, "y": 270.0}],
  "minucias": [
    {"x": 120, "y": 88, "angulo": 1.5708, "tipo": "terminacion", "calidad": 0.82}
  ]
}
```

- `calidad`: valor global de 0 a 100 (medida propia; no es NFIQ 2).
- `clase`: `arco`, `presilla_interna`, `presilla_externa`, `verticilo` o `desconocida`.
- `minucias[].tipo`: `terminacion` o `bifurcacion`. `minucias[].calidad`: de 0 a 1.
- Las minucias se ordenan por `y` y después por `x`, para que dos implementaciones produzcan el mismo archivo.
- `minucias_red` (opcional, mismo formato que `minucias`): las del extractor aprendido. Aparece solo si se
  procesó con `red.en_plantilla = true`; entonces `algoritmo` empieza con `clasico+red`. Si las dos plantillas
  que se comparan la tienen y fueron extraídas por el mismo modelo, el puntaje es el promedio de comparar
  `minucias` con `minucias` y `minucias_red` con `minucias_red`.
- `modelo_red` (acompaña a `minucias_red`): identificador del modelo, `sha256:` seguido de los primeros 16
  dígitos hexadecimales del SHA-256 del archivo ONNX. Si dos plantillas tienen identificadores distintos, se
  comparan solo por `minucias`: un modelo reentrenado ubica las minucias de otra manera. Al cambiar de modelo,
  las plantillas guardadas se reprocesan desde su imagen; el identificador dice cuáles faltan.
- Plantilla con minucias editadas a mano: `algoritmo` termina en `+manual` y `parametros.edicion` tiene
  `editor`, `basada_en` (id de la plantilla de la que salió, o `null`), `agregadas`, `quitadas` y `total`.
  Solo cambian `minucias`; el resto es lo que extrajo el sistema (docs/servidor.md).

## Huellas sintéticas

`huellas generar --dedos N --impresiones K -o carpeta/` escribe, por cada impresión `dNNN_K`:

| Archivo | Contenido |
|---|---|
| `dNNN_K.png` | la impresión, con ruido, contraste desparejo y recorte |
| `dNNN_K_limpia.png` | las mismas crestas sin degradar, en negro sobre blanco como la impresión (objetivo para entrenar el realce) |
| `dNNN_K_mascara.png` | la zona de contacto |
| `dNNN_K_orientacion.npy` | la orientación verdadera |
| `dNNN_K_verdad.json` | las minucias verdaderas, la clase y la transformación aplicada |

y un `indice.json` con la lista de dedos, su clase y sus impresiones.

## Modelo del extractor aprendido

`src/huellas/modelos/minucias.onnx` (con su `minucias.json`: cómo se entrenó). Entrada `entrada` de forma
(n, 1, alto, ancho), con alto y ancho múltiplos de 8: la imagen de gris en [0, 1], normalizada con media y
desvío locales en una ventana de radio 10, recortada a [-3, 3] y dividida por 3, con las crestas positivas
(`huellas.red.datos.entrada`). Salida `salida` de forma (n, 5, alto, ancho): logits de contacto, de minucia y
de bifurcación, y coseno y seno de la dirección. Las minucias son los máximos locales del mapa de minucia
(radio 6) con probabilidad de al menos 0,2 (`huellas.red.inferencia.extraer`).

## Plantilla ISO/IEC 19794-2:2005

`huellas exportar` escribe la plantilla en el formato binario de la norma (registro «FMR», versión « 20»),
el que aceptan la mayoría de los sistemas comerciales; `huellas importar` la lee, y `comparar` y `evaluar`
aceptan archivos `.fmr`. La estructura y la conversión están en `src/huellas/iso.py`:

- Una vista de dedo, con la posición del dedo (0–10, la misma numeración que aquí), el tipo de impresión,
  la calidad global (0–100) y hasta 255 minucias (si hay más, las de mejor calidad).
- Cada minucia: tipo (01 terminación, 10 bifurcación), `x` e `y` en 14 bits, ángulo en unidades de
  360/256 grados (1,4°), calidad de 1 a 100.
- Ángulo: la norma lo mide en sentido antihorario y, para una terminación, hacia adentro de la cresta;
  aquí, en sentido horario y hacia afuera. `ángulo_iso = −(θ + π·[terminación])`.
- Resolución: 197 píxeles por centímetro (500 ppp).
- Con `--singulares`, núcleos y deltas como datos extendidos (tipo 0x0002, sin ángulos).
- Solo van las minucias clásicas: las de la red no tienen lugar en la norma.
- La terminación queda donde termina el esqueleto de la cresta; la norma la ubica unos píxeles más allá, en
  la bifurcación del valle. No se corrige.

Pasar las plantillas por ISO y volver no empeora la comparación: el EER en FVC2002 DB1_B va de 6,41 % a
5,70 % y en DB2_B de 3,20 % a 2,89 % (unos pocos pares; está dentro del ruido). No se comprobó contra un
lector de otro fabricante.
