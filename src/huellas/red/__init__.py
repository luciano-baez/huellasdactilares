# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Extractor de minucias aprendido (fase 3b de la propuesta).

Una red U-Net chica que, a partir de la imagen normalizada, predice para cada píxel: la zona de contacto,
la probabilidad de que haya una minucia, su tipo y su dirección. Se entrena con las huellas sintéticas
(que traen la verdad) y se exporta a ONNX; la inferencia usa onnxruntime, el mismo camino que tendrán las
versiones en C++ y Rust.

- `datos`: entradas y objetivos de entrenamiento (solo numpy).
- `modelo`, `entrenar`: la red y su entrenamiento (necesitan PyTorch: pip install -e ".[red]").
- `inferencia`: de la imagen a la lista de minucias con el modelo ONNX (necesita onnxruntime).
"""
