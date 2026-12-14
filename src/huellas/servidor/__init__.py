# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Servidor web (fase 5): API FastAPI y front-end. Necesita: pip install -e ".[servidor]".

    huellas servidor --puerto 8000

Escucha solo en 127.0.0.1. La URL de la base (que puede incluir su clave) se pasa con --base o con la
variable de entorno HUELLAS_BASE_URL; si se define HUELLAS_API_CLAVE, la API exige el encabezado X-Clave.
"""
