// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// Minucias (minucias.py) y puntos singulares con la clasificación (singulares.py).
#include <algorithm>
#include <cstdio>
#include <cstdlib>

#include "huellas.hpp"

namespace huellas {

namespace {
using Punto = std::pair<int, int>;  // (y, x)
const int V8[8][2] = {{-1, 0}, {-1, 1}, {0, 1}, {1, 1}, {1, 0}, {1, -1}, {0, -1}, {-1, -1}};
const double DOS_PI = 2 * M_PI;

struct Esqueleto {
    const Mascara& esq;
    Grilla<int> cn;

    explicit Esqueleto(const Mascara& e) : esq(e), cn(e.h, e.w, 0) {
        auto P = [&](int y, int x) -> int { return (y >= 0 && y < e.h && x >= 0 && x < e.w) ? e(y, x) : 0; };
        for (int y = 0; y < e.h; y++)
            for (int x = 0; x < e.w; x++) {
                if (!e(y, x)) continue;
                int s = 0;
                for (int i = 0; i < 8; i++) {
                    int j = (i + 1) % 8;
                    s += std::abs(P(y + V8[i][0], x + V8[i][1]) - P(y + V8[j][0], x + V8[j][1]));
                }
                cn(y, x) = s / 2;
            }
    }

    std::vector<Punto> vecinos(int y, int x) const {
        std::vector<Punto> r;
        for (auto& d : V8) {
            int yy = y + d[0], xx = x + d[1];
            if (yy >= 0 && yy < esq.h && xx >= 0 && xx < esq.w && esq(yy, xx)) r.push_back({yy, xx});
        }
        return r;
    }

    // trazar: sigue la cresta hasta `largo` píxeles o hasta otra minucia
    std::pair<std::vector<Punto>, std::string> trazar(int y, int x, const Punto* desde, int largo) const {
        std::vector<Punto> camino, visto;
        auto visto_ = [&](const Punto& p) { return std::find(visto.begin(), visto.end(), p) != visto.end(); };
        auto agregar = [&](const Punto& p) { if (!visto_(p)) visto.push_back(p); };
        if (desde) camino.push_back(*desde);
        camino.push_back({y, x});
        visto.push_back({y, x});
        if (desde) {
            agregar(*desde);
            for (auto& p : vecinos(desde->first, desde->second)) agregar(p);
        }
        int cy = y, cx = x;
        for (int k = 0; k < largo; k++) {
            std::vector<Punto> sig;
            for (auto& p : vecinos(cy, cx))
                if (!visto_(p)) sig.push_back(p);
            if (sig.empty()) return {camino, "fin"};
            std::stable_sort(sig.begin(), sig.end(), [&](const Punto& a, const Punto& b) {
                return std::abs(a.first - cy) + std::abs(a.second - cx) < std::abs(b.first - cy) + std::abs(b.second - cx);
            });
            for (auto& p : vecinos(cy, cx)) agregar(p);
            cy = sig[0].first, cx = sig[0].second;
            camino.push_back({cy, cx});
            if (cn(cy, cx) == 1) return {camino, "terminacion"};
            if (cn(cy, cx) >= 3) return {camino, "bifurcacion"};
        }
        return {camino, "sigue"};
    }

    std::vector<Punto> inicios_de_rama(int y, int x) const {
        Punto anillo[8];
        bool val[8];
        bool todos = true, alguno = false;
        for (int i = 0; i < 8; i++) {
            int yy = y + V8[i][0], xx = x + V8[i][1];
            anillo[i] = {yy, xx};
            val[i] = yy >= 0 && yy < esq.h && xx >= 0 && xx < esq.w && esq(yy, xx);
            todos &= val[i], alguno |= val[i];
        }
        if (todos || !alguno) return {};
        int k0 = 0;
        while (val[k0]) k0++;
        std::vector<std::vector<int>> tramos;
        std::vector<int> actual;
        for (int k = 0; k < 8; k++) {
            int i = (k0 + 1 + k) % 8;
            if (val[i]) actual.push_back(i);
            else if (!actual.empty()) tramos.push_back(actual), actual.clear();
        }
        if (!actual.empty()) tramos.push_back(actual);
        std::vector<Punto> res;
        for (auto& t : tramos) {
            int elegido = t[0];
            for (int i : t)
                if (i % 2 == 0) { elegido = i; break; }
            res.push_back(anillo[elegido]);
        }
        return res;
    }
};

double angulo(const Punto& hacia, const Punto& desde) {
    return pymod(std::atan2(double(hacia.first - desde.first), double(hacia.second - desde.second)), DOS_PI);
}

std::optional<double> direccion(const Esqueleto& E, const Candidata& c, int largo, const Mapa& theta) {
    const int y = c.y, x = c.x;
    std::optional<double> bruta;
    std::vector<double> votos;
    if (c.tipo == "terminacion") {
        auto [cam, fin] = E.trazar(y, x, nullptr, largo);
        if (cam.size() <= 2) return std::nullopt;
        bruta = angulo({y, x}, cam.back());
    } else {
        Punto desde{y, x};
        std::vector<double> ramas;
        for (auto& p : E.inicios_de_rama(y, x)) {
            auto [cam, fin] = E.trazar(p.first, p.second, &desde, largo);
            ramas.push_back(angulo(cam.back(), desde));
        }
        if (ramas.size() != 3) return std::nullopt;
        double sx = 0, sy = 0;
        for (double a : ramas) sx += std::cos(a);
        for (double a : ramas) sy += std::sin(a);
        if (std::hypot(sx, sy) >= 0.2) bruta = pymod(std::atan2(sy, sx), DOS_PI);
        votos = ramas;
    }
    const double eje = theta(y, x);
    const double op[2] = {pymod(eje, DOS_PI), pymod(eje + M_PI, DOS_PI)};
    if (!votos.empty()) {
        int lado[2] = {0, 0};
        for (int k = 0; k < 2; k++)
            for (double r : votos) lado[k] += std::cos(r - op[k]) > 0;
        if (lado[0] != lado[1]) return lado[0] > lado[1] ? op[0] : op[1];
    }
    if (!bruta) return std::nullopt;
    double dif[2];
    for (int k = 0; k < 2; k++) dif[k] = std::abs(pymod(*bruta - op[k] + M_PI, DOS_PI) - M_PI);
    return dif[0] <= dif[1] ? op[0] : op[1];
}
}  // namespace

// redondeo decimal como round(x, n) de Python (sobre el valor binario exacto)
double redondear(double x, int n) {
    char b[64];
    std::snprintf(b, sizeof b, "%.*f", n, x);
    return std::strtod(b, nullptr);
}

void extraer_minucias(const Mascara& esq, const Mascara& masc, const Mapa& calidad, const Mapa& theta,
                      std::vector<Minucia>& finales, std::vector<Candidata>& cand) {
    const int margen = 8, largo_rama = 12, largo_direccion = 10;
    const double distancia_corte = 10, tolerancia_corte = 45;
    Esqueleto E(esq);
    cand.clear();
    for (const char* tipo : {"terminacion", "bifurcacion"})
        for (int y = 0; y < esq.h; y++)
            for (int x = 0; x < esq.w; x++)
                if (esq(y, x) && E.cn(y, x) == (tipo[0] == 't' ? 1 : 3)) cand.push_back({x, y, tipo, std::nullopt, "", 1.0});
    std::stable_sort(cand.begin(), cand.end(), [](const Candidata& a, const Candidata& b) {
        return std::make_pair(a.y, a.x) < std::make_pair(b.y, b.x);
    });
    for (auto& c : cand) c.angulo = direccion(E, c, largo_direccion, theta);
    // limpieza (calidad_zona = 0: la zona útil es la máscara)
    Mascara lejos = lejos_del_borde(masc, margen);
    std::map<Punto, size_t> pos;
    for (size_t k = 0; k < cand.size(); k++) pos[{cand[k].y, cand[k].x}] = k;
    for (auto& c : cand) {
        c.motivo = lejos(c.y, c.x) ? "" : "borde";
        if (c.motivo.empty() && !c.angulo) c.motivo = "sin_direccion";
    }
    for (auto& c : cand) {           // espolones e islotes
        if (!c.motivo.empty() || c.tipo != "terminacion") continue;
        auto [cam, fin] = E.trazar(c.y, c.x, nullptr, largo_rama);
        if ((fin == "bifurcacion" || fin == "terminacion") && pos.count(cam.back())) {
            std::string motivo = fin == "bifurcacion" ? "espolon" : "islote";
            c.motivo = motivo;
            auto& otra = cand[pos[cam.back()]];
            if (otra.motivo.empty()) otra.motivo = motivo;
        }
    }
    for (auto& c : cand) {           // puentes
        if (!c.motivo.empty() || c.tipo != "bifurcacion") continue;
        Punto yo{c.y, c.x};
        for (auto& p : E.vecinos(c.y, c.x)) {
            auto [cam, fin] = E.trazar(p.first, p.second, &yo, largo_rama);
            if (fin == "bifurcacion" && pos.count(cam.back()) && cam.back() != yo) {
                auto& otra = cand[pos[cam.back()]];
                if (otra.motivo.empty()) {
                    c.motivo = otra.motivo = "puente";
                    break;
                }
            }
        }
    }
    std::vector<Candidata*> term;    // cortes
    for (auto& c : cand)
        if (c.motivo.empty() && c.tipo == "terminacion") term.push_back(&c);
    const double tol = tolerancia_corte * M_PI / 180;
    for (size_t i = 0; i < term.size(); i++)
        for (size_t j = i + 1; j < term.size(); j++) {
            Candidata &a = *term[i], &b = *term[j];
            if (!a.motivo.empty() || !b.motivo.empty()) continue;
            if (std::hypot(double(a.y - b.y), double(a.x - b.x)) > distancia_corte) continue;
            if (std::abs(pymod(*a.angulo - *b.angulo, DOS_PI) - M_PI) < tol) a.motivo = b.motivo = "corte";
        }
    finales.clear();
    for (auto& c : cand) {
        c.calidad = redondear(calidad(c.y, c.x), 3);
        if (c.motivo.empty()) finales.push_back({c.x, c.y, pymod(*c.angulo, DOS_PI), c.tipo, c.calidad});
    }
}

// ------------------------------------------------------------------ puntos singulares
std::vector<Singular> singulares(const Mapa& theta, const Mascara& masc, int paso, double distancia) {
    const int h = theta.h, w = theta.w;
    Mapa c2(h, w), s2(h, w);
    for (size_t k = 0; k < theta.size(); k++) c2.v[k] = std::cos(2 * theta.v[k]), s2.v[k] = std::sin(2 * theta.v[k]);
    Mapa c = promedio(c2, paso / 2), s = promedio(s2, paso / 2), th(h, w);
    for (size_t k = 0; k < th.size(); k++) {
        double a = std::fmod(0.5 * std::atan2(s.v[k], c.v[k]), M_PI);
        th.v[k] = a < 0 ? a + M_PI : a;
    }
    Mascara dentro = lejos_del_borde(masc, 2 * paso);
    static const int ANILLO[8][2] = {{-1, -1}, {-1, 0}, {-1, 1}, {0, 1}, {1, 1}, {1, 0}, {1, -1}, {0, -1}};
    std::vector<std::array<int, 3>> pc;
    for (int y = 2 * paso; y < h - 2 * paso; y += paso)
        for (int x = 2 * paso; x < w - 2 * paso; x += paso) {
            if (!dentro(y, x)) continue;
            double angs[8], tot = 0;
            for (int k = 0; k < 8; k++) angs[k] = th(y + ANILLO[k][0] * paso, x + ANILLO[k][1] * paso);
            for (int k = 0; k < 8; k++) tot += pymod(angs[(k + 1) % 8] - angs[k] + M_PI / 2, M_PI) - M_PI / 2;
            pc.push_back({y, x, int(redondear_par(tot * (180.0 / M_PI)))});
        }
    auto agrupar = [&](int valor) {
        std::vector<std::array<double, 3>> grupos;
        for (auto& p : pc) {
            if (std::abs(p[2] - valor) >= 30) continue;
            double y = p[0], x = p[1];
            bool unido = false;
            for (auto& g : grupos)
                if (std::hypot(g[0] / g[2] - y, g[1] / g[2] - x) < distancia) {
                    g[0] += y, g[1] += x, g[2] += 1, unido = true;
                    break;
                }
            if (!unido) grupos.push_back({y, x, 1});
        }
        std::vector<std::pair<double, double>> r;
        for (auto& g : grupos)
            if (g[2] >= 2) r.push_back({g[0] / g[2], g[1] / g[2]});
        return r;
    };
    std::vector<Singular> res;
    for (auto [y, x] : agrupar(180)) res.push_back({"nucleo", x, y});
    for (auto [y, x] : agrupar(-180)) res.push_back({"delta", x, y});
    return res;
}

std::string clasificar(const std::vector<Singular>& sing) {
    std::vector<const Singular*> nuc, del;
    for (auto& s : sing) (s.tipo == "nucleo" ? nuc : del).push_back(&s);
    if (nuc.size() >= 2 || del.size() >= 2) return "verticilo";
    if (nuc.size() == 1 && del.size() == 1) return del[0]->x > nuc[0]->x ? "presilla_interna" : "presilla_externa";
    if (nuc.empty() && del.empty()) return "arco";
    return "desconocida";
}

}  // namespace huellas
