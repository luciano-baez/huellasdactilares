# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

# huellas-cpp: C++17 y la zlib del sistema. make; make prueba (necesita el entorno de Python para comparar).
CXX ?= c++
CXXFLAGS ?= -std=c++17 -O3 -Wall -Wextra -Wno-unused-parameter
LDLIBS = -lz
FUENTES = formatos.cpp etapas.cpp minucias.cpp cadena.cpp mcc.cpp main.cpp
OBJ = $(FUENTES:%.cpp=build/%.o)

build/huellas-cpp: $(OBJ)
	$(CXX) $(CXXFLAGS) -o $@ $(OBJ) $(LDLIBS)

build/%.o: %.cpp huellas.hpp | build
	$(CXX) $(CXXFLAGS) -c -o $@ $<

build:
	mkdir -p build

prueba: build/huellas-cpp
	cd ../.. && .venv/bin/python puertos/verificar.py cpp

clean:
	rm -rf build

.PHONY: prueba clean
