// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// Minutia Cylinder-Code (mcc.py): cilindros, similitud local, asignación voraz y relajación LSS-R.
// Parámetros: los de mcc.DEFECTO con los de [mcc] de la configuración por defecto (sigma_s = 9,333).
#include <numeric>

#include "huellas.hpp"

namespace huellas {

namespace {
const double R = 70.0, SIGMA_S = 9.333, SIGMA_D = 2 * M_PI / 9, MU_PSI = 0.01, TAU_PSI = 400.0, OMEGA = 50.0;
const double MIN_VC = 0.75, MIN_ME = 0.60, DELTA_THETA = M_PI / 2, MU_P = 20.0, TAU_P = 0.4, W_R = 0.5;
const double MU1 = 5.0, TAU1 = -8.0 / 5, MU2 = M_PI / 12, TAU2 = -30.0, MU3 = M_PI / 12, TAU3 = -30.0;
const int NS = 16, ND = 6, MIN_M = 2, MIN_NP = 4, MAX_NP = 12, N_REL = 5;

double sigmoide(double v, double mu, double tau) { return 1.0 / (1.0 + std::exp(std::clamp(-tau * (v - mu), -60.0, 60.0))); }

double erf_as(double x) {           // Abramowitz y Stegun 7.1.26, igual que mcc._erf
    double s = x > 0 ? 1 : x < 0 ? -1 : 0;
    x = std::abs(x);
    double t = 1.0 / (1.0 + 0.3275911 * x);
    double y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * std::exp(-x * x);
    return s * y;
}

using P2 = std::array<double, 2>;

std::vector<P2> envolvente(std::vector<P2> pts) {     // cadena monótona de Andrew
    std::sort(pts.begin(), pts.end());
    pts.erase(std::unique(pts.begin(), pts.end()), pts.end());
    if (pts.size() < 3) return pts;
    auto cruz = [](const P2& o, const P2& a, const P2& b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); };
    std::vector<P2> inf, sup;
    for (auto& p : pts) {
        while (inf.size() >= 2 && cruz(inf[inf.size() - 2], inf.back(), p) <= 0) inf.pop_back();
        inf.push_back(p);
    }
    for (auto it = pts.rbegin(); it != pts.rend(); ++it) {
        while (sup.size() >= 2 && cruz(sup[sup.size() - 2], sup.back(), *it) <= 0) sup.pop_back();
        sup.push_back(*it);
    }
    inf.pop_back();
    sup.pop_back();
    inf.insert(inf.end(), sup.begin(), sup.end());
    return inf;
}

struct Geometria {            // celdas del cilindro en coordenadas propias
    std::vector<double> u, v;
    std::vector<uint8_t> en_circulo;
    int total = 0;
    double phi[ND];
    Geometria() {
        const double ds = 2 * R / NS;
        for (int i = 0; i < NS; i++)
            for (int j = 0; j < NS; j++) {
                double a = (i - (NS - 1) / 2.0) * ds, b = (j - (NS - 1) / 2.0) * ds;
                u.push_back(a), v.push_back(b);
                en_circulo.push_back(std::hypot(a, b) <= R);
                total += en_circulo.back();
            }
        for (int k = 0; k < ND; k++) phi[k] = -M_PI + (k + 0.5) * (2 * M_PI / ND);
    }
};
const Geometria& geo() {
    static Geometria g;
    return g;
}
}  // namespace

Cilindros cilindros(const std::vector<Minucia>& M) {
    const Geometria& G = geo();
    const int n = int(M.size()), NC = NS * NS;
    Cilindros C;
    C.n = n, C.celdas = NC * ND;
    C.valores.assign(size_t(n) * C.celdas, 0.0);
    C.validas.assign(size_t(n) * C.celdas, 0);
    C.valido.assign(n, 0);
    C.bits.assign(size_t(n) * 4, 0);
    C.valida01.assign(size_t(n) * NC, 0.0);
    C.cuad.assign(size_t(n) * NC, 0.0);
    for (auto& m : M) C.minucias.push_back({double(m.x), double(m.y), m.angulo});
    std::vector<P2> casco;
    if (n >= 3) {
        std::vector<P2> pts;
        for (auto& m : C.minucias) pts.push_back({m[0], m[1]});
        casco = envolvente(pts);
    }
    // lados del casco: a, b − a y largo, para la distancia con signo
    std::vector<std::array<double, 5>> lados;
    if (casco.size() >= 3)
        for (size_t k = 0; k < casco.size(); k++) {
            auto a = casco[k], b = casco[(k + 1) % casco.size()];
            double abx = b[0] - a[0], aby = b[1] - a[1];
            lados.push_back({a[0], a[1], abx, aby, std::hypot(abx, aby) + 1e-9});
        }
    const double dd = 2 * M_PI / ND, norm_s = 1.0 / (SIGMA_S * std::sqrt(2 * M_PI)), kd = 1.0 / (SIGMA_D * std::sqrt(2.0));
    std::vector<uint8_t> val(NC);
    std::vector<double> px(NC), py(NC);
    for (int m = 0; m < n; m++) {
        const double x = C.minucias[m][0], y = C.minucias[m][1], t = C.minucias[m][2], c = std::cos(t), s = std::sin(t);
        int validas = 0;
        for (int q = 0; q < NC; q++) {
            px[q] = x + c * G.u[q] - s * G.v[q];
            py[q] = y + s * G.u[q] + c * G.v[q];
            bool ok = G.en_circulo[q];
            for (size_t l = 0; ok && l < lados.size(); l++) {
                auto& L = lados[l];
                ok = (L[2] * (py[q] - L[1]) - L[3] * (px[q] - L[0])) / L[4] >= -OMEGA;
            }
            val[q] = ok;
            validas += ok;
            for (int k = 0; k < ND; k++) C.validas[size_t(m) * C.celdas + q * ND + k] = ok;
            if (ok) C.bits[size_t(m) * 4 + q / 64] |= uint64_t(1) << (q % 64), C.valida01[size_t(m) * NC + q] = 1.0;
        }
        std::vector<int> vec;
        for (int j = 0; j < n; j++)
            if (j != m && std::hypot(C.minucias[j][0] - x, C.minucias[j][1] - y) <= R + 3 * SIGMA_S) vec.push_back(j);
        if (validas < MIN_VC * G.total || int(vec.size()) < MIN_M) continue;
        C.valido[m] = 1;
        // contribución direccional de cada vecina en cada celda de dirección
        std::vector<double> cd(vec.size() * ND);
        for (size_t j = 0; j < vec.size(); j++) {
            double rel = dphi(t - C.minucias[vec[j]][2]);
            for (int k = 0; k < ND; k++) {
                double alfa = dphi(G.phi[k] - rel);
                cd[j * ND + k] = 0.5 * (erf_as((alfa + dd / 2) * kd) - erf_as((alfa - dd / 2) * kd));
            }
        }
        for (int q = 0; q < NC; q++) {
            if (!val[q]) continue;
            double suma[ND] = {0, 0, 0, 0, 0, 0};
            for (size_t j = 0; j < vec.size(); j++) {
                double d = std::hypot(px[q] - C.minucias[vec[j]][0], py[q] - C.minucias[vec[j]][1]);
                if (d > 3 * SIGMA_S) continue;
                double cs = norm_s * std::exp(-d * d / (2 * SIGMA_S * SIGMA_S));
                for (int k = 0; k < ND; k++) suma[k] += cs * cd[j * ND + k];
            }
            double cu = 0;
            for (int k = 0; k < ND; k++) {
                double v = sigmoide(suma[k], MU_PSI, TAU_PSI);
                C.valores[size_t(m) * C.celdas + q * ND + k] = v;
                cu += v * v;
            }
            C.cuad[size_t(m) * NC + q] = cu;
        }
    }
    return C;
}

double comparar_mcc(const Cilindros& A, const Cilindros& B, int* emparejadas) {
    if (emparejadas) *emparejadas = 0;
    if (A.n < 3 || B.n < 3) return 0.0;
    int nA = 0, nB = 0;
    for (auto v : A.valido) nA += v;
    for (auto v : B.valido) nB += v;
    if (nA == 0 || nB == 0) return 0.0;
    // matriz Γ de similitud local. Los valores son 0 en las celdas no válidas, así que ‖a‖² restringido a las
    // celdas comunes es Σ cuad_a · válida_b, y a·b no necesita máscara.
    const int celdas = A.celdas, NC = NS * NS;
    const double minimo = MIN_ME * geo().total * ND;
    std::vector<double> G(size_t(A.n) * B.n, 0.0);
    for (int i = 0; i < A.n; i++) {
        if (!A.valido[i]) continue;
        const double* a = &A.valores[size_t(i) * celdas];
        const double *ca = &A.cuad[size_t(i) * NC], *va = &A.valida01[size_t(i) * NC];
        const uint64_t* ba = &A.bits[size_t(i) * 4];
        for (int j = 0; j < B.n; j++) {
            if (!B.valido[j] || std::abs(dphi(A.minucias[i][2] - B.minucias[j][2])) > DELTA_THETA) continue;
            const uint64_t* bb = &B.bits[size_t(j) * 4];
            int comunes = 0;
            for (int w = 0; w < 4; w++) comunes += __builtin_popcountll(ba[w] & bb[w]);
            if (comunes * ND < minimo) continue;
            const double* b = &B.valores[size_t(j) * celdas];
            const double *cb = &B.cuad[size_t(j) * NC], *vb = &B.valida01[size_t(j) * NC];
            double na2 = producto(ca, vb, NC), nb2 = producto(va, cb, NC), ab = producto(a, b, celdas);
            double dif = std::sqrt(std::max(na2 + nb2 - 2 * ab, 0.0)), suma = std::sqrt(na2) + std::sqrt(nb2);
            G[size_t(i) * B.n + j] = suma > 0 ? 1 - dif / suma : 0.0;
        }
    }
    // asignación voraz uno a uno
    std::vector<size_t> orden;
    for (size_t k = 0; k < G.size(); k++)
        if (G[k] > 0) orden.push_back(k);
    std::stable_sort(orden.begin(), orden.end(), [&](size_t x, size_t y) { return G[x] > G[y]; });
    std::vector<uint8_t> usa(A.n, 0), usb(B.n, 0);
    std::vector<std::pair<int, int>> pares;
    const size_t limite = size_t(std::min(nA, nB));
    for (size_t k : orden) {
        if (pares.size() >= limite) break;
        int i = int(k / B.n), j = int(k % B.n);
        if (!usa[i] && !usb[j]) usa[i] = usb[j] = 1, pares.push_back({i, j});
    }
    if (pares.empty()) return 0.0;
    const int n_p = MIN_NP + int(redondear_par(sigmoide(std::min(nA, nB), MU_P, TAU_P) * (MAX_NP - MIN_NP)));
    const size_t nr = pares.size();
    std::vector<double> lam0(nr), lam(nr);
    for (size_t k = 0; k < nr; k++) lam0[k] = lam[k] = G[size_t(pares[k].first) * B.n + pares[k].second];
    if (nr > 1) {
        // relajación: compatibilidad geométrica entre cada dos pares
        std::vector<double> rho(nr * nr, 0.0);
        auto geom = [](const std::array<double, 3>& p, const std::array<double, 3>& q, double& d, double& dt, double& dr) {
            double dx = q[0] - p[0], dy = q[1] - p[1];
            d = std::hypot(dx, dy);
            dt = dphi(p[2] - q[2]);
            dr = dphi(p[2] - std::atan2(dy, dx));
        };
        for (size_t r = 0; r < nr; r++)
            for (size_t c = 0; c < nr; c++) {
                if (r == c) continue;
                double da, ta, ra, db, tb, rb;
                geom(A.minucias[pares[r].first], A.minucias[pares[c].first], da, ta, ra);
                geom(B.minucias[pares[r].second], B.minucias[pares[c].second], db, tb, rb);
                rho[r * nr + c] = sigmoide(std::abs(da - db), MU1, TAU1) * sigmoide(std::abs(dphi(ta - tb)), MU2, TAU2) *
                                  sigmoide(std::abs(dphi(ra - rb)), MU3, TAU3);
            }
        std::vector<double> sig(nr);
        for (int it = 0; it < N_REL; it++) {
            for (size_t r = 0; r < nr; r++) {
                double s = 0;
                for (size_t c = 0; c < nr; c++) s += rho[r * nr + c] * lam[c];
                sig[r] = W_R * lam[r] + (1 - W_R) * s / double(nr - 1);
            }
            lam.swap(sig);
        }
    }
    std::vector<size_t> idx(nr);
    std::iota(idx.begin(), idx.end(), 0);
    std::vector<double> ef(nr);
    for (size_t k = 0; k < nr; k++) ef[k] = lam[k] / std::max(lam0[k], 1e-12);
    std::stable_sort(idx.begin(), idx.end(), [&](size_t x, size_t y) { return ef[x] > ef[y]; });
    const size_t tomar = std::min(nr, size_t(n_p));
    double s = 0;
    for (size_t k = 0; k < tomar; k++) s += lam[idx[k]];
    if (emparejadas) *emparejadas = int(tomar);
    return s / double(tomar);
}

double comparar_mcc(const std::vector<Minucia>& a, const std::vector<Minucia>& b, int* emparejadas) {
    if (a.size() < 3 || b.size() < 3) {
        if (emparejadas) *emparejadas = 0;
        return 0.0;
    }
    return comparar_mcc(cilindros(a), cilindros(b), emparejadas);
}

}  // namespace huellas
