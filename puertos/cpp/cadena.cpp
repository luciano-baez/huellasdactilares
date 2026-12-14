// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// La cadena completa (cadena.py), la plantilla JSON (plantilla.py) y la carpeta de resultados (cadena.guardar).
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <sstream>

#include "huellas.hpp"

namespace huellas {

double redondear(double x, int n);

// parámetros por defecto de la versión de Python (src/huellas/defecto.toml): van en la plantilla
static const char* PARAMETROS =
    R"({"imagen": {"ppp": 500}, "segmentacion": {"radio": 8, "factor": 0.35, "suavizado": 10, "bloque": 8}, )"
    R"("normalizacion": {"radio": 10}, "orientacion": {"sigma_gradiente": 1.0, "radio": 9, "radio_suavizado": 12}, )"
    R"("frecuencia": {"bloque": 12, "largo": 32, "ancho": 16, "periodo_min": 5, "periodo_max": 18, "sigma_interpolacion": 18.0}, )"
    R"("calidad": {"bloque": 12, "coherencia_buena": 0.6}, )"
    R"("realce": {"bins": 16, "periodos": [5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 14.0], "tam": 25, "sigma_relativo": 0.45}, )"
    R"("minucias": {"metodo": "clasico", "margen": 8, "largo_rama": 12, "largo_direccion": 10, "distancia_corte": 10, "tolerancia_corte": 45, "calidad_zona": 0.0}, )"
    R"("singulares": {"paso": 6, "distancia_grupo": 20}, )"
    R"("comparacion": {"fusionar_red": true, "metodo": "mcc"}, )"
    R"("mcc": {"R": 70.0, "NS": 16, "ND": 6, "sigma_s": 9.333, "min_me": 0.6, "min_np": 4, "max_np": 12}})";

// ------------------------------------------------------------------ escritura JSON como json.dumps(indent=1)
namespace {
struct Escritor {
    std::ostringstream o;
    int nivel = 0;
    void sangria() { o << '\n' << std::string(nivel, ' '); }
};

void escribir_valor(Escritor& e, const Json& j) {
    switch (j.tipo) {
        case Json::NULO: e.o << "null"; break;
        case Json::BOOL: e.o << (j.b ? "true" : "false"); break;
        case Json::NUM:
            if (j.entero) e.o << (long long)j.n;
            else e.o << numero_json(j.n);
            break;
        case Json::TEXTO: e.o << texto_json(j.s); break;
        case Json::LISTA:
            if (j.lista.empty()) { e.o << "[]"; break; }
            e.o << '[';
            e.nivel++;
            for (size_t i = 0; i < j.lista.size(); i++) {
                if (i) e.o << ',';
                e.sangria();
                escribir_valor(e, j.lista[i]);
            }
            e.nivel--;
            e.sangria();
            e.o << ']';
            break;
        case Json::OBJETO:
            if (j.objeto.empty()) { e.o << "{}"; break; }
            e.o << '{';
            e.nivel++;
            for (size_t i = 0; i < j.objeto.size(); i++) {
                if (i) e.o << ',';
                e.sangria();
                e.o << texto_json(j.objeto[i].first) << ": ";
                escribir_valor(e, j.objeto[i].second);
            }
            e.nivel--;
            e.sangria();
            e.o << '}';
            break;
    }
}

Json num(double x) { Json j; j.tipo = Json::NUM, j.n = x; return j; }
Json ent(long long x) { Json j = num(double(x)); j.entero = true; return j; }
Json txt(const std::string& s) { Json j; j.tipo = Json::TEXTO, j.s = s; return j; }
Json lista() { Json j; j.tipo = Json::LISTA; return j; }
Json objeto(std::initializer_list<std::pair<std::string, Json>> l) {
    Json j;
    j.tipo = Json::OBJETO;
    for (auto& p : l) j.objeto.push_back(p);
    return j;
}

void escribir_texto(const std::string& ruta, const std::string& s) {
    std::ofstream f(ruta, std::ios::binary);
    if (!f) throw std::runtime_error("no se puede escribir " + ruta);
    f << s;
}
}  // namespace

std::string json_a_texto(const Json& j) {
    Escritor e;
    escribir_valor(e, j);
    return e.o.str();
}

// ------------------------------------------------------------------ plantilla
std::string plantilla_a_json(Plantilla p, const std::string& implementacion) {
    std::stable_sort(p.minucias.begin(), p.minucias.end(), [](const Minucia& a, const Minucia& b) {
        return std::tie(a.y, a.x, a.tipo) < std::tie(b.y, b.x, b.tipo);
    });
    Json param = leer_json(PARAMETROS);
    param.objeto.push_back({"implementacion", txt(implementacion)});
    Json sing = lista(), mins = lista();
    for (auto& s : p.singulares)
        sing.lista.push_back(objeto({{"tipo", txt(s.tipo)}, {"x", num(redondear(s.x, 1))}, {"y", num(redondear(s.y, 1))}}));
    for (auto& m : p.minucias)
        mins.lista.push_back(objeto({{"x", ent(m.x)}, {"y", ent(m.y)}, {"angulo", num(redondear(m.angulo, 4))},
                                     {"tipo", txt(m.tipo)}, {"calidad", num(redondear(m.calidad, 3))}}));
    Json d = objeto({{"formato", txt("huellas-plantilla")},
                     {"version_formato", ent(1)},
                     {"algoritmo", txt(p.algoritmo)},
                     {"parametros", param},
                     {"imagen", objeto({{"ancho", ent(p.ancho)}, {"alto", ent(p.alto)}, {"ppp", ent(p.ppp)}, {"sha256", txt(p.sha256)}})},
                     {"calidad", ent(p.calidad)},
                     {"clase", txt(p.clase)},
                     {"singulares", sing},
                     {"minucias", mins}});
    return json_a_texto(d);
}

Plantilla plantilla_de_json(const std::string& texto) {
    Json d = leer_json(texto);
    if (!d.tiene("formato") || d["formato"].s != "huellas-plantilla") throw std::runtime_error("no es una plantilla de huellas");
    Plantilla p;
    p.ancho = int(d["imagen"]["ancho"].n), p.alto = int(d["imagen"]["alto"].n);
    if (d["imagen"].tiene("ppp")) p.ppp = int(d["imagen"]["ppp"].n);
    if (d["imagen"].tiene("sha256")) p.sha256 = d["imagen"]["sha256"].s;
    if (d.tiene("algoritmo")) p.algoritmo = d["algoritmo"].s;
    if (d.tiene("clase")) p.clase = d["clase"].s;
    if (d.tiene("calidad")) p.calidad = int(d["calidad"].n);
    for (auto& m : d["minucias"].lista)
        p.minucias.push_back({int(m["x"].n), int(m["y"].n), pymod(m["angulo"].n, 2 * M_PI), m["tipo"].s,
                              m.tiene("calidad") ? m["calidad"].n : 1.0});
    if (d.tiene("singulares"))
        for (auto& s : d["singulares"].lista) p.singulares.push_back({s["tipo"].s, s["x"].n, s["y"].n});
    return p;
}

// ------------------------------------------------------------------ cadena
Resultado procesar(const Mapa& imagen, const std::string& sha256) {
    using reloj = std::chrono::steady_clock;
    Resultado r;
    auto t = reloj::now();
    auto marca = [&](const char* etapa) {
        auto ahora = reloj::now();
        r.ms[etapa] = std::chrono::duration<double, std::milli>(ahora - t).count();
        t = ahora;
    };
    r.imagen = imagen;
    r.mascara = segmentar(imagen);
    marca("segmentar");
    r.normalizada = normalizar(imagen, r.mascara);
    marca("normalizar");
    orientacion(r.normalizada, r.mascara, r.orientacion, r.coherencia);
    marca("orientacion");
    r.periodo = frecuencia(r.normalizada, r.orientacion, r.mascara);
    marca("frecuencia");
    r.calidad = calidad(r.coherencia, r.mascara, r.calidad_global, r.area, r.coherencia_media);
    marca("calidad");
    r.realzada = realzar(r.normalizada, r.orientacion, r.periodo, r.mascara);
    marca("realzar");
    r.binaria = binarizar(r.realzada, r.mascara);
    marca("binarizar");
    r.esqueleto = zhang_suen(r.binaria);
    marca("adelgazar");
    extraer_minucias(r.esqueleto, r.mascara, r.calidad, r.orientacion, r.minucias, r.candidatas);
    marca("minucias");
    r.singulares = singulares(r.orientacion, r.mascara);
    r.clase = clasificar(r.singulares);
    marca("singulares");
    Plantilla& p = r.plantilla;
    p.ancho = imagen.w, p.alto = imagen.h, p.minucias = r.minucias, p.singulares = r.singulares;
    p.clase = r.clase, p.calidad = r.calidad_global, p.ppp = 500, p.sha256 = sha256;
    p.algoritmo = std::string("clasico-") + VERSION;
    return r;
}

void guardar(const Resultado& r, const std::string& carpeta, const std::string& implementacion) {
    namespace fs = std::filesystem;
    fs::create_directories(carpeta);
    auto ruta = [&](const char* n) { return (fs::path(carpeta) / n).string(); };
    escribir_png(ruta("01_mascara.png"), r.mascara);
    escribir_npy(ruta("02_normalizada.npy"), r.normalizada);
    escribir_npy(ruta("03_orientacion.npy"), r.orientacion);
    escribir_npy(ruta("03_coherencia.npy"), r.coherencia);
    escribir_npy(ruta("04_periodo.npy"), r.periodo);
    escribir_npy(ruta("05_calidad.npy"), r.calidad);
    escribir_texto(ruta("05_calidad.json"),
                   json_a_texto(objeto({{"global", ent(r.calidad_global)}, {"area", num(redondear(r.area, 3))},
                                        {"coherencia_media", num(redondear(r.coherencia_media, 3))}})));
    escribir_npy(ruta("06_realzada.npy"), r.realzada);
    escribir_png(ruta("07_binaria.png"), r.binaria);
    escribir_png(ruta("08_esqueleto.png"), r.esqueleto);
    Json cand = lista();
    for (auto& c : r.candidatas) {
        Json ang, mot;
        if (c.angulo) ang = num(*c.angulo);
        if (!c.motivo.empty()) mot = txt(c.motivo);
        cand.lista.push_back(objeto({{"x", ent(c.x)}, {"y", ent(c.y)}, {"tipo", txt(c.tipo)}, {"angulo", ang},
                                     {"motivo", mot}, {"calidad", num(c.calidad)}}));
    }
    escribir_texto(ruta("09_candidatas.json"), json_a_texto(cand));
    Json sing = lista();
    for (auto& s : r.singulares) sing.lista.push_back(objeto({{"tipo", txt(s.tipo)}, {"x", num(s.x)}, {"y", num(s.y)}}));
    escribir_texto(ruta("10_singulares.json"), json_a_texto(objeto({{"clase", txt(r.clase)}, {"singulares", sing}})));
    escribir_texto(ruta("plantilla.json"), plantilla_a_json(r.plantilla, implementacion));
}

}  // namespace huellas
