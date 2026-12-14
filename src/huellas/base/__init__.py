# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Base de datos de huellas (fase 4, secciones 10 y 14 del sitio).

La base guarda y recupera; no compara. Las imágenes se guardan en disco con su SHA-256 como nombre y la
base guarda la ruta y el hash. La búsqueda 1:N se hace en memoria (`huellas.buscador`).

- `modelos`: las tablas (SQLAlchemy; SQLite para desarrollo y pruebas, MariaDB para el servidor).
- `almacen`: las imágenes en disco.
- `repositorio`: enrolar, verificar, buscar, reprocesar y auditar.

Necesita SQLAlchemy: pip install -e ".[base]" (o ".[mariadb]" para MariaDB).
"""
