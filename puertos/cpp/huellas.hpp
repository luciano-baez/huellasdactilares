// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// Puerto a C++ de la cadena clásica y del comparador MCC (fase 7). Ver puertos/README.md.
// Cada función replica la de Python con el mismo nombre (src/huellas/...); los comentarios dicen cuál.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

namespace huellas {

inline const char* VERSION = "0.1.0";

template <typename T>
struct Grilla {
    int h = 0, w = 0;
    std::vector<T> v;
    Grilla() = default;
    Grilla(int h_, int w_, T valor = T()) : h(h_), w(w_), v(size_t(h_) * w_, valor) {}
    T& operator()(int y, int x) { return v[size_t(y) * w + x]; }
    const T& operator()(int y, int x) const { return v[size_t(y) * w + x]; }
    size_t size() const { return v.size(); }
};
using Mapa = Grilla<double>;
using Mascara = Grilla<uint8_t>;

// ------------------------------------------------------------------ aritmética como en Python/numpy
inline double pymod(double a, double m) {          // a % m de Python (resultado con el signo de m)
    double r = std::fmod(a, m);
    if (r != 0 && ((r < 0) != (m < 0))) r += m;
    return r;
}
inline double redondear_par(double x) { return std::nearbyint(x); }   // np.round / round(): mitad al par
inline double dphi(double a) { return pymod(a + M_PI, 2 * M_PI) - M_PI; }

// ------------------------------------------------------------------ formatos (formatos.cpp)
Mapa leer_imagen(const std::string& ruta);                     // imagen.leer: gris en [0, 1]
std::string sha256_archivo(const std::string& ruta);
void escribir_png(const std::string& ruta, const Mapa& a);     // imagen.escribir (gris)
void escribir_png(const std::string& ruta, const Mascara& a);
void escribir_npy(const std::string& ruta, const Mapa& a);     // imagen.escribir_campo (float32)

// JSON mínimo: valores, lectura y escritura
struct Json {
    enum Tipo { NULO, BOOL, NUM, TEXTO, LISTA, OBJETO } tipo = NULO;
    bool b = false;
    double n = 0;
    bool entero = false;           // se escribe sin «.0»
    std::string s;
    std::vector<Json> lista;
    std::vector<std::pair<std::string, Json>> objeto;          // conserva el orden de las claves
    const Json& operator[](const std::string& k) const;
    bool tiene(const std::string& k) const;
};
Json leer_json(const std::string& texto);
std::string numero_json(double x);                             // repr de Python (el más corto que vuelve igual)
std::string texto_json(const std::string& s);
std::string json_a_texto(const Json& j);       // como json.dumps(indent=1)
double redondear(double x, int n);             // round(x, n) de Python
double suma_np(const double* a, size_t n, size_t paso);   // suma por pares de numpy
inline double producto(const double* a, const double* b, size_t n) {   // a·b con 8 acumuladores (vectorizable)
    double s[8] = {0, 0, 0, 0, 0, 0, 0, 0};
    size_t k = 0;
    for (; k + 8 <= n; k += 8)
        for (int u = 0; u < 8; u++) s[u] += a[k + u] * b[k + u];
    double r = ((s[0] + s[1]) + (s[2] + s[3])) + ((s[4] + s[5]) + (s[6] + s[7]));
    for (; k < n; k++) r += a[k] * b[k];
    return r;
}

// ------------------------------------------------------------------ plantilla
struct Minucia {
    int x = 0, y = 0;
    double angulo = 0;
    std::string tipo;
    double calidad = 1.0;
};
struct Singular {
    std::string tipo;
    double x = 0, y = 0;
};
struct Candidata {
    int x = 0, y = 0;
    std::string tipo;
    std::optional<double> angulo;
    std::string motivo;            // vacío = queda
    double calidad = 1.0;
};
struct Plantilla {
    int ancho = 0, alto = 0, calidad = 0, ppp = 500;
    std::string sha256, clase = "desconocida", algoritmo;
    std::vector<Minucia> minucias;
    std::vector<Singular> singulares;
};
std::string plantilla_a_json(Plantilla p, const std::string& implementacion);
Plantilla plantilla_de_json(const std::string& texto);

// ------------------------------------------------------------------ cadena (cadena.cpp, minucias.cpp)
struct Resultado {
    Mapa imagen, normalizada, orientacion, coherencia, periodo, calidad, realzada;
    Mascara mascara, binaria, esqueleto;
    int calidad_global = 0;
    double area = 0, coherencia_media = 0;
    std::vector<Candidata> candidatas;
    std::vector<Minucia> minucias;
    std::vector<Singular> singulares;
    std::string clase;
    Plantilla plantilla;
    std::map<std::string, double> ms;     // tiempo de cada etapa
};
Resultado procesar(const Mapa& imagen, const std::string& sha256);
void guardar(const Resultado& r, const std::string& carpeta, const std::string& implementacion);

// filtros (filtros.py)
Mapa promedio(const Mapa& a, int r);
Mapa promedio(const Mascara& a, int r);
Mapa gauss(const Mapa& a, double sigma);
Mascara lejos_del_borde(const Mascara& m, int margen);
std::pair<Grilla<int>, std::vector<int>> componentes(const Mascara& m);

// etapas
Mascara segmentar(const Mapa& img, int radio = 8, double factor = 0.35, int suavizado = 10, int bloque = 8);
Mapa normalizar(const Mapa& img, const Mascara& masc, int radio = 10);
void orientacion(const Mapa& norm, const Mascara& masc, Mapa& theta, Mapa& coher, double sigma_gradiente = 1.0,
                 int radio = 9, int radio_suavizado = 12);
Mapa frecuencia(const Mapa& norm, const Mapa& theta, const Mascara& masc, int bloque = 12, int largo = 32,
                int ancho = 16, int pmin = 5, int pmax = 18, double sigma_interpolacion = 18.0);
Mapa calidad(const Mapa& coher, const Mascara& masc, int& global, double& area, double& coherencia_media,
             int bloque = 12, double coherencia_buena = 0.6);
Mapa realzar(const Mapa& norm, const Mapa& theta, const Mapa& periodo, const Mascara& masc);
Mascara binarizar(const Mapa& realzada, const Mascara& masc);
Mascara zhang_suen(const Mascara& b);
void extraer_minucias(const Mascara& esq, const Mascara& masc, const Mapa& calidad, const Mapa& theta,
                      std::vector<Minucia>& finales, std::vector<Candidata>& cand);
std::vector<Singular> singulares(const Mapa& theta, const Mascara& masc, int paso = 6, double distancia = 20);
std::string clasificar(const std::vector<Singular>& s);

// ------------------------------------------------------------------ MCC (mcc.cpp)
struct Cilindros {
    int n = 0, celdas = 0;                 // celdas = NS·NS·ND
    std::vector<double> valores;           // n × celdas
    std::vector<uint8_t> validas;          // n × celdas
    std::vector<uint8_t> valido;           // n
    // para comparar rápido: validez de las NS·NS celdas espaciales en bits, la misma validez como 0/1
    // y la suma de los cuadrados de los ND valores de cada celda espacial
    std::vector<uint64_t> bits;            // n × 4
    std::vector<double> valida01, cuad;    // n × NS·NS
    std::vector<std::array<double, 3>> minucias;
};
Cilindros cilindros(const std::vector<Minucia>& m);
double comparar_mcc(const Cilindros& a, const Cilindros& b, int* emparejadas = nullptr);
double comparar_mcc(const std::vector<Minucia>& a, const std::vector<Minucia>& b, int* emparejadas = nullptr);

}  // namespace huellas
