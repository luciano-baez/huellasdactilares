// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// huellas-cpp: misma interfaz que los subcomandos equivalentes de `huellas` (Python).
//   huellas-cpp procesar IMAGEN [-o CARPETA]     resultados de cada etapa y plantilla.json
//   huellas-cpp comparar A B                     A y B: imágenes o plantillas JSON; puntaje MCC
//   huellas-cpp medir IMAGEN...                  tiempos de extracción y de comparación (todas contra todas)
#include <chrono>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>

#include "huellas.hpp"

using namespace huellas;
using reloj = std::chrono::steady_clock;

static double ms_desde(reloj::time_point t) { return std::chrono::duration<double, std::milli>(reloj::now() - t).count(); }

static std::string leer_texto(const std::string& ruta) {
    std::ifstream f(ruta, std::ios::binary);
    if (!f) throw std::runtime_error("no se puede leer " + ruta);
    std::ostringstream s;
    s << f.rdbuf();
    return s.str();
}

static bool termina(const std::string& s, const std::string& fin) {
    return s.size() >= fin.size() && s.compare(s.size() - fin.size(), fin.size(), fin) == 0;
}

static Plantilla plantilla_de(const std::string& ruta) {
    if (termina(ruta, ".json")) return plantilla_de_json(leer_texto(ruta));
    return procesar(leer_imagen(ruta), sha256_archivo(ruta)).plantilla;
}

static int uso() {
    std::cerr << "uso: huellas-cpp procesar IMAGEN [-o CARPETA] | comparar A B | medir IMAGEN... | version\n";
    return 2;
}

int main(int argc, char** argv) {
    if (argc < 2) return uso();
    std::string cmd = argv[1];
    try {
        if (cmd == "version") {
            std::cout << "{\"version\": \"" << VERSION << "\", \"implementacion\": \"cpp\"}\n";
        } else if (cmd == "procesar" && argc >= 3) {
            std::string entrada = argv[2], salida;
            for (int i = 3; i + 1 < argc; i++)
                if (!std::strcmp(argv[i], "-o") || !std::strcmp(argv[i], "--salida")) salida = argv[i + 1];
            auto t = reloj::now();
            Resultado r = procesar(leer_imagen(entrada), sha256_archivo(entrada));
            double ms = ms_desde(t);
            if (!salida.empty()) guardar(r, salida, "cpp");
            std::cout << "{\"minucias\": " << r.minucias.size() << ", \"clase\": " << texto_json(r.clase)
                      << ", \"calidad\": " << r.calidad_global << ", \"ms\": " << redondear(ms, 1) << ", \"etapas_ms\": {";
            bool primero = true;
            for (auto& [k, v] : r.ms) std::cout << (primero ? "" : ", ") << texto_json(k) << ": " << redondear(v, 2), primero = false;
            std::cout << "}}\n";
        } else if (cmd == "comparar" && argc == 4) {
            Plantilla a = plantilla_de(argv[2]), b = plantilla_de(argv[3]);
            auto t = reloj::now();
            int emp = 0;
            double p = comparar_mcc(a.minucias, b.minucias, &emp);
            double ms = ms_desde(t);
            std::cout << "{\"puntaje\": " << numero_json(redondear(p, 4)) << ", \"puntaje_exacto\": " << numero_json(p)
                      << ", \"emparejadas\": " << emp << ", \"ms\": " << redondear(ms, 2) << "}\n";
        } else if (cmd == "medir" && argc >= 3) {
            std::vector<Plantilla> ps;
            std::map<std::string, double> etapas;
            double ms_ext = 0;
            size_t minucias = 0;
            for (int i = 2; i < argc; i++) {
                Mapa img = leer_imagen(argv[i]);
                auto t = reloj::now();
                Resultado r = procesar(img, "");
                ms_ext += ms_desde(t);
                for (auto& [k, v] : r.ms) etapas[k] += v;
                minucias += r.minucias.size();
                ps.push_back(std::move(r.plantilla));
            }
            auto t = reloj::now();
            std::vector<Cilindros> cs;
            for (auto& p : ps) cs.push_back(cilindros(p.minucias));
            double ms_cil = ms_desde(t);
            t = reloj::now();
            size_t n = 0;
            double control = 0;
            for (size_t i = 0; i < cs.size(); i++)
                for (size_t j = 0; j < cs.size(); j++)
                    if (i != j) control += comparar_mcc(cs[i], cs[j]), n++;
            double ms_cmp = ms_desde(t);
            std::cout << "{\"implementacion\": \"cpp\", \"imagenes\": " << ps.size() << ", \"extraccion_ms\": "
                      << redondear(ms_ext / ps.size(), 2) << ", \"cilindros_ms\": " << redondear(ms_cil / ps.size(), 3)
                      << ", \"comparaciones\": " << n << ", \"comparacion_us\": " << redondear(1000 * ms_cmp / std::max<size_t>(n, 1), 2)
                      << ", \"suma_puntajes\": " << numero_json(redondear(control, 6)) << ", \"minucias\": " << minucias
                      << ", \"etapas_ms\": {";
            bool primero = true;
            for (auto& [k, v] : etapas) std::cout << (primero ? "" : ", ") << texto_json(k) << ": " << redondear(v / ps.size(), 3), primero = false;
            std::cout << "}}\n";
        } else {
            return uso();
        }
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
