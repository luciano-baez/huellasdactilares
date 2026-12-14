// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// Filtros (filtros.py) y etapas de la cadena: segmentación, normalización, orientación, frecuencia, calidad,
// realce, binarización y adelgazamiento. Mismo orden de operaciones que numpy donde decide un umbral.
#include <algorithm>
#include <numeric>

#include "huellas.hpp"

namespace huellas {

// suma por pares de numpy (pairwise_sum): así las medias de numpy y las de aquí coinciden en el último bit
double suma_np(const double* a, size_t n, size_t paso) {
    if (n < 8) {
        double r = 0;
        for (size_t i = 0; i < n; i++) r += a[i * paso];
        return r;
    }
    if (n <= 128) {
        double r[8];
        for (int j = 0; j < 8; j++) r[j] = a[j * paso];
        size_t i = 8;
        for (; i < n - (n % 8); i += 8)
            for (int j = 0; j < 8; j++) r[j] += a[(i + j) * paso];
        double res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        for (; i < n; i++) res += a[i * paso];
        return res;
    }
    size_t n2 = n / 2;
    n2 -= n2 % 8;
    return suma_np(a, n2, paso) + suma_np(a + n2 * paso, n - n2, paso);
}

static double media_np(const std::vector<double>& v) { return v.empty() ? NAN : suma_np(v.data(), v.size(), 1) / double(v.size()); }

// ------------------------------------------------------------------ filtros
Mapa promedio(const Mapa& a, int r) {
    if (r <= 0) return a;
    const int h = a.h, w = a.w, P = r + 1, H = h + 2 * P, W = w + 2 * P, n = 2 * r + 1;
    std::vector<double> c(size_t(H) * W);
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) c[size_t(y) * W + x] = a(std::clamp(y - P, 0, h - 1), std::clamp(x - P, 0, w - 1));
    for (int y = 1; y < H; y++)                       // cumsum(0)
        for (int x = 0; x < W; x++) c[size_t(y) * W + x] += c[size_t(y - 1) * W + x];
    for (int y = 0; y < H; y++)                       // cumsum(1)
        for (int x = 1; x < W; x++) c[size_t(y) * W + x] += c[size_t(y) * W + x - 1];
    Mapa out(h, w);
    const double nn = double(n * n);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            auto C = [&](int i, int j) { return c[size_t(i) * W + j]; };
            out(y, x) = (C(y + n, x + n) - C(y, x + n) - C(y + n, x) + C(y, x)) / nn;
        }
    return out;
}

Mapa promedio(const Mascara& a, int r) {
    Mapa f(a.h, a.w);
    for (size_t k = 0; k < a.size(); k++) f.v[k] = a.v[k] ? 1.0 : 0.0;
    return promedio(f, r);
}

static std::vector<double> nucleo_gauss(double sigma) {
    int r = std::max(1, int(std::ceil(3 * sigma)));
    std::vector<double> k(2 * r + 1);
    for (int i = -r; i <= r; i++) k[i + r] = std::exp(-double(i * i) / (2 * sigma * sigma));
    double s = suma_np(k.data(), k.size(), 1);
    for (auto& x : k) x /= s;
    return k;
}

Mapa gauss(const Mapa& a, double sigma) {
    if (sigma <= 0) return a;
    auto k = nucleo_gauss(sigma);
    const int r = int(k.size()) / 2, h = a.h, w = a.w;
    Mapa v(h, w), out(h, w);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            double s = 0;
            for (int i = -r; i <= r; i++) s += a(std::clamp(y + i, 0, h - 1), x) * k[i + r];
            v(y, x) = s;
        }
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            double s = 0;
            for (int i = -r; i <= r; i++) s += v(y, std::clamp(x + i, 0, w - 1)) * k[i + r];
            out(y, x) = s;
        }
    return out;
}

Mascara lejos_del_borde(const Mascara& m, int margen) {
    if (margen <= 0) return m;
    const int h = m.h, w = m.w;
    // erosión separable con fondo fuera de la imagen: largo de la racha de unos por filas y por columnas
    Mascara v(h, w), out(h, w);
    for (int x = 0; x < w; x++)
        for (int y = 0; y < h; y++) {
            bool ok = y - margen >= 0 && y + margen < h;
            for (int i = -margen; ok && i <= margen; i++) ok = m(y + i, x);
            v(y, x) = ok;
        }
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            bool ok = x - margen >= 0 && x + margen < w;
            for (int i = -margen; ok && i <= margen; i++) ok = v(y, x + i);
            out(y, x) = ok;
        }
    return out;
}

std::pair<Grilla<int>, std::vector<int>> componentes(const Mascara& m) {
    const int h = m.h, w = m.w;
    Grilla<int> et(h, w, 0);
    std::vector<int> tam{0};
    int n = 0;
    std::vector<std::pair<int, int>> pila;
    for (int y0 = 0; y0 < h; y0++)
        for (int x0 = 0; x0 < w; x0++) {
            if (!m(y0, x0) || et(y0, x0)) continue;
            et(y0, x0) = ++n;
            pila.assign({{y0, x0}});
            int t = 0;
            while (!pila.empty()) {
                auto [y, x] = pila.back();
                pila.pop_back();
                t++;
                const int vec[4][2] = {{y + 1, x}, {y - 1, x}, {y, x + 1}, {y, x - 1}};
                for (auto& q : vec)
                    if (q[0] >= 0 && q[0] < h && q[1] >= 0 && q[1] < w && m(q[0], q[1]) && !et(q[0], q[1])) {
                        et(q[0], q[1]) = n;
                        pila.push_back({q[0], q[1]});
                    }
            }
            tam.push_back(t);
        }
    return {et, tam};
}

// np.percentile con interpolación lineal (la de numpy: _lerp); selección en lugar de ordenar todo
static double percentil(std::vector<double> v, double q) {
    double idx = q / 100.0 * double(v.size() - 1);
    size_t lo = size_t(std::floor(idx));
    std::nth_element(v.begin(), v.begin() + lo, v.end());
    double a = v[lo], b = lo + 1 < v.size() ? *std::min_element(v.begin() + lo + 1, v.end()) : a;
    double t = idx - double(lo), d = b - a;
    return t >= 0.5 ? b - d * (1 - t) : a + d * t;
}

// ------------------------------------------------------------------ segmentación
Mascara segmentar(const Mapa& img, int radio, double factor, int suavizado, int bloque) {
    const int h = img.h, w = img.w;
    Mapa cuad(h, w);
    for (size_t k = 0; k < img.size(); k++) cuad.v[k] = img.v[k] * img.v[k];
    Mapa m1 = promedio(img, radio), m2 = promedio(cuad, radio), dev(h, w);
    for (size_t k = 0; k < img.size(); k++) dev.v[k] = std::sqrt(std::max(m2.v[k] - m1.v[k] * m1.v[k], 0.0));
    const double umbral = factor * percentil(dev.v, 95);
    Mascara m(h, w);
    for (size_t k = 0; k < m.size(); k++) m.v[k] = dev.v[k] > umbral;
    Mapa pm = promedio(m, suavizado);
    for (size_t k = 0; k < m.size(); k++) m.v[k] = pm.v[k] > 0.5;
    // región conexa más grande, sobre celdas de `bloque` píxeles
    const int hb = (h + bloque - 1) / bloque, wb = (w + bloque - 1) / bloque;
    Mascara celdas(hb, wb);
    for (int by = 0; by < hb; by++)
        for (int bx = 0; bx < wb; bx++) {
            int c = 0;
            for (int y = by * bloque; y < std::min(h, (by + 1) * bloque); y++)
                for (int x = bx * bloque; x < std::min(w, (bx + 1) * bloque); x++) c += m(y, x);
            celdas(by, bx) = 2 * c > bloque * bloque;
        }
    auto [et, tam] = componentes(celdas);
    if (tam.size() <= 1) return Mascara(h, w);
    const int elegida = int(std::max_element(tam.begin() + 1, tam.end()) - tam.begin());
    Mascara mayor(hb, wb), fuera(hb, wb);
    for (size_t k = 0; k < mayor.size(); k++) mayor.v[k] = et.v[k] == elegida, fuera.v[k] = !mayor.v[k];
    // agujeros: regiones de fondo que no tocan el borde
    auto [fondo, tf] = componentes(fuera);
    std::vector<uint8_t> toca(tf.size(), 0);
    for (int by = 0; by < hb; by++) toca[fondo(by, 0)] = toca[fondo(by, wb - 1)] = 1;
    for (int bx = 0; bx < wb; bx++) toca[fondo(0, bx)] = toca[fondo(hb - 1, bx)] = 1;
    Mascara grande(h, w), agujero(h, w);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            grande(y, x) = mayor(y / bloque, x / bloque);
            int f = fondo(y / bloque, x / bloque);
            agujero(y, x) = f > 0 && !toca[f];
        }
    Mapa cerca = promedio(grande, bloque);
    Mascara final_(h, w);
    for (size_t k = 0; k < final_.size(); k++) final_.v[k] = (m.v[k] && cerca.v[k] > 0) || agujero.v[k];
    Mapa pf = promedio(final_, 3);
    Mascara out(h, w);
    for (size_t k = 0; k < out.size(); k++) out.v[k] = pf.v[k] > 0.5;
    return out;
}

// ------------------------------------------------------------------ normalización
Mapa normalizar(const Mapa& img, const Mascara& masc, int radio) {
    Mapa cuad(img.h, img.w), out(img.h, img.w);
    for (size_t k = 0; k < img.size(); k++) cuad.v[k] = img.v[k] * img.v[k];
    Mapa m = promedio(img, radio), m2 = promedio(cuad, radio);
    for (size_t k = 0; k < img.size(); k++) {
        double s = std::sqrt(std::max(m2.v[k] - m.v[k] * m.v[k], 1e-6));
        out.v[k] = masc.v[k] ? -(img.v[k] - m.v[k]) / s : 0.0;
    }
    return out;
}

// ------------------------------------------------------------------ orientación
static double np_mod(double a, double m) {         // np.mod de floats
    double r = std::fmod(a, m);
    if (r != 0) {
        if ((m < 0) != (r < 0)) r += m;
    } else {
        r = std::copysign(0.0, m);
    }
    return r;
}

void orientacion(const Mapa& norm, const Mascara& masc, Mapa& theta, Mapa& coher, double sigma_gradiente, int radio,
                 int radio_suavizado) {
    const int h = norm.h, w = norm.w;
    Mapa g = gauss(norm, sigma_gradiente), gx(h, w), gy(h, w);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            gy(y, x) = y == 0 ? g(1, x) - g(0, x) : y == h - 1 ? g(h - 1, x) - g(h - 2, x) : (g(y + 1, x) - g(y - 1, x)) / 2;
            gx(y, x) = x == 0 ? g(y, 1) - g(y, 0) : x == w - 1 ? g(y, w - 1) - g(y, w - 2) : (g(y, x + 1) - g(y, x - 1)) / 2;
        }
    Mapa xx(h, w), yy(h, w), xy(h, w);
    for (size_t k = 0; k < g.size(); k++) xx.v[k] = gx.v[k] * gx.v[k], yy.v[k] = gy.v[k] * gy.v[k], xy.v[k] = gx.v[k] * gy.v[k];
    Mapa gxx = promedio(xx, radio), gyy = promedio(yy, radio), gxy = promedio(xy, radio), c(h, w), s(h, w);
    coher = Mapa(h, w);
    for (size_t k = 0; k < g.size(); k++) {
        c.v[k] = gxx.v[k] - gyy.v[k];
        s.v[k] = 2 * gxy.v[k];
        double co = std::sqrt(c.v[k] * c.v[k] + s.v[k] * s.v[k]) / (gxx.v[k] + gyy.v[k] + 1e-9);
        coher.v[k] = std::clamp(co, 0.0, 1.0) * (masc.v[k] ? 1.0 : 0.0);
    }
    c = promedio(c, radio_suavizado), s = promedio(s, radio_suavizado);
    theta = Mapa(h, w);
    for (size_t k = 0; k < g.size(); k++) theta.v[k] = np_mod(0.5 * std::atan2(s.v[k], c.v[k]) + M_PI / 2, M_PI);
}

// ------------------------------------------------------------------ frecuencia
Mapa frecuencia(const Mapa& norm, const Mapa& theta, const Mascara& masc, int bloque, int largo, int ancho, int pmin,
                int pmax, double sigma_interpolacion) {
    const int h = norm.h, w = norm.w;
    std::vector<std::pair<int, int>> centros;
    for (int y = bloque / 2; y < h; y += bloque)
        for (int x = bloque / 2; x < w; x += bloque)
            if (masc(y, x)) centros.push_back({y, x});
    const double medio = (pmin + pmax) / 2.0;
    if (centros.empty()) return Mapa(h, w, medio);
    std::vector<std::pair<int, int>> validos;
    std::vector<double> per;
    std::vector<double> fila(ancho), f(largo), ac(largo);
    for (auto [yc, xc] : centros) {
        double t = theta(yc, xc), ux = std::cos(t), uy = std::sin(t), vx = -std::sin(t), vy = std::cos(t);
        // firma x: promedio a lo largo de la cresta para cada posición sobre la perpendicular
        for (int i = 0; i < largo; i++) {
            double k = i - largo / 2.0;
            for (int j = 0; j < ancho; j++) {
                double d = j - ancho / 2.0;
                int py = int(redondear_par(yc + k * vy + d * uy)), px = int(redondear_par(xc + k * vx + d * ux));
                fila[j] = (py >= 0 && py < h && px >= 0 && px < w) ? norm(py, px) : 0.0;
            }
            f[i] = suma_np(fila.data(), ancho, 1) / ancho;
        }
        double mf = suma_np(f.data(), largo, 1) / largo;
        for (auto& v : f) v -= mf;
        std::vector<double> prod(largo);
        for (int p = 0; p < largo; p++) {
            for (int i = 0; i < largo - p; i++) prod[i] = f[i] * f[i + p];
            ac[p] = suma_np(prod.data(), largo - p, 1);
        }
        bool ok = ac[0] > 1e-9;
        double div = ok ? ac[0] : 1;
        for (auto& v : ac) v /= div;
        double res = NAN, mejor = 0.25;
        for (int p = pmin; p < std::min(pmax, largo - 2); p++)
            if (ac[p] > ac[p - 1] && ac[p] >= ac[p + 1] && ac[p] > mejor && ok) res = p, mejor = ac[p];
        if (!std::isnan(res)) validos.push_back({yc, xc}), per.push_back(res);
    }
    if (per.empty()) return Mapa(h, w, medio);
    std::vector<double> orden = per;
    std::sort(orden.begin(), orden.end());
    size_t n = orden.size();
    double mediana = n % 2 ? orden[n / 2] : (orden[n / 2 - 1] + orden[n / 2]) / 2;
    // interpolación gaussiana sobre una grilla gruesa (paso 4) y después ampliada
    const int gh = (h + 3) / 4, gw = (w + 3) / 4;
    std::vector<double> num(size_t(gh) * gw, 0.0), den(size_t(gh) * gw, 0.0);
    const double s2 = 2 * sigma_interpolacion * sigma_interpolacion;
    // la gaussiana es separable: exp(−(dy² + dx²)/s2) = exp(−dy²/s2)·exp(−dx²/s2)
    std::vector<double> fy(gh), fx(gw);
    for (size_t c = 0; c < validos.size(); c++) {
        auto [yc, xc] = validos[c];
        for (int i = 0; i < gh; i++) fy[i] = std::exp(-double((4 * i - yc) * (4 * i - yc)) / s2);
        for (int j = 0; j < gw; j++) fx[j] = std::exp(-double((4 * j - xc) * (4 * j - xc)) / s2);
        for (int i = 0; i < gh; i++) {
            double* nf = &num[size_t(i) * gw];
            double* df = &den[size_t(i) * gw];
            for (int j = 0; j < gw; j++) {
                double wg = fy[i] * fx[j];
                nf[j] += wg * per[c];
                df[j] += wg;
            }
        }
    }
    Mapa out(h, w);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            size_t k = size_t(y / 4) * gw + x / 4;
            out(y, x) = den[k] > 1e-3 ? num[k] / std::max(den[k], 1e-9) : mediana;
        }
    return out;
}

// ------------------------------------------------------------------ calidad
Mapa calidad(const Mapa& coher, const Mascara& masc, int& global, double& area, double& coherencia_media, int bloque,
             double coherencia_buena) {
    Mapa q = promedio(coher, bloque / 2);
    size_t dentro = 0;
    std::vector<double> qm, cm;
    for (size_t k = 0; k < q.size(); k++) {
        q.v[k] = std::clamp(q.v[k] / coherencia_buena, 0.0, 1.0) * (masc.v[k] ? 1.0 : 0.0);
        if (masc.v[k]) dentro++, qm.push_back(q.v[k]), cm.push_back(coher.v[k]);
    }
    double a = double(dentro) / double(q.size());
    if (dentro == 0) {
        global = 0, area = 0, coherencia_media = 0;
        return q;
    }
    double factor = std::min(1.0, a / 0.4);
    global = int(redondear_par(100 * media_np(qm) * factor));
    area = a, coherencia_media = media_np(cm);     // se redondean a 3 decimales al escribirlos
    return q;
}

// ------------------------------------------------------------------ realce (Gabor)
static std::vector<double> gabor(double theta, double periodo, int tam, double sigma_relativo) {
    std::vector<double> g(size_t(tam) * tam);
    const double s = periodo * sigma_relativo, st = std::sin(theta), ct = std::cos(theta);
    for (int i = 0; i < tam; i++)
        for (int j = 0; j < tam; j++) {
            double X = j - tam / 2, Y = i - tam / 2;
            double a = -X * st + Y * ct;
            g[size_t(i) * tam + j] = std::exp(-(X * X + Y * Y) / (2 * s * s)) * std::cos(2 * M_PI * a / periodo);
        }
    double m = suma_np(g.data(), g.size(), 1) / double(g.size());
    for (auto& v : g) v -= m;
    return g;
}

Mapa realzar(const Mapa& norm, const Mapa& theta, const Mapa& periodo, const Mascara& masc) {
    const int bins = 16, tam = 25, c = tam / 2;
    const std::vector<double> periodos{5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 14.0};
    const double sigma_relativo = 0.45;
    // núcleos invertidos: la convolución queda como correlación hacia adelante
    std::vector<std::vector<double>> banco(periodos.size() * bins);
    for (size_t a = 0; a < periodos.size(); a++)
        for (int k = 0; k < bins; k++) {
            auto g = gabor(k * M_PI / bins, periodos[a], tam, sigma_relativo);
            std::reverse(g.begin(), g.end());
            banco[a * bins + k] = std::move(g);
        }
    const int h = norm.h, w = norm.w, W = w + 2 * c;
    // la imagen con un marco de ceros (como el relleno de la convolución por FFT de Python)
    std::vector<double> P(size_t(h + 2 * c) * W, 0.0);
    for (int y = 0; y < h; y++) std::copy(&norm.v[size_t(y) * w], &norm.v[size_t(y) * w] + w, &P[size_t(y + c) * W + c]);
    Mapa out(h, w);
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            if (!masc(y, x)) continue;
            size_t ip = 0;
            double mejor = INFINITY;
            for (size_t a = 0; a < periodos.size(); a++) {
                double d = std::abs(periodo(y, x) - periodos[a]);
                if (d < mejor) mejor = d, ip = a;
            }
            int it = int(redondear_par(theta(y, x) / M_PI * bins));
            it = ((it % bins) + bins) % bins;
            const double* k = banco[ip * bins + it].data();
            double s = 0;
            for (int i = 0; i < tam; i++) s += producto(&k[size_t(i) * tam], &P[size_t(y + i) * W + x], tam);
            out(y, x) = s;
        }
    return out;
}

Mascara binarizar(const Mapa& realzada, const Mascara& masc) {
    Mascara b(masc.h, masc.w);
    for (size_t k = 0; k < b.size(); k++) b.v[k] = realzada.v[k] > 0 && masc.v[k];
    return b;
}

// ------------------------------------------------------------------ adelgazamiento de Zhang y Suen
Mascara zhang_suen(const Mascara& entrada) {
    Mascara b = entrada;
    const int h = b.h, w = b.w;
    auto P = [&](int y, int x) -> int { return (y >= 0 && y < h && x >= 0 && x < w) ? b(y, x) : 0; };
    std::vector<size_t> borrar;
    bool cambio = true;
    while (cambio) {
        cambio = false;
        for (int paso = 0; paso < 2; paso++) {
            borrar.clear();
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++) {
                    if (!b(y, x)) continue;
                    int p[9] = {P(y - 1, x), P(y - 1, x + 1), P(y, x + 1), P(y + 1, x + 1), P(y + 1, x),
                                P(y + 1, x - 1), P(y, x - 1), P(y - 1, x - 1), P(y - 1, x)};
                    int vecinos = 0, trans = 0;
                    for (int i = 0; i < 8; i++) vecinos += p[i], trans += (p[i] == 0 && p[i + 1] == 1);
                    int p2 = p[0], p4 = p[2], p6 = p[4], p8 = p[6];
                    bool c = paso == 0 ? (p2 * p4 * p6 == 0 && p4 * p6 * p8 == 0) : (p2 * p4 * p8 == 0 && p2 * p6 * p8 == 0);
                    if (vecinos >= 2 && vecinos <= 6 && trans == 1 && c) borrar.push_back(size_t(y) * w + x);
                }
            for (size_t k : borrar) b.v[k] = 0;
            if (!borrar.empty()) cambio = true;
        }
    }
    return b;
}

}  // namespace huellas
