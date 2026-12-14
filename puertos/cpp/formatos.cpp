// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

// Formatos (imagen.py, plantilla.py, docs/formatos.md): PNG, TIFF y PGM de entrada; PNG y .npy de salida;
// JSON; SHA-256. Sin dependencias salvo la zlib del sistema.
#include <zlib.h>

#include <algorithm>
#include <charconv>
#include <cstring>
#include <fstream>
#include <sstream>
#include <stdexcept>

#include "huellas.hpp"

namespace huellas {

static std::string leer_archivo(const std::string& ruta) {
    std::ifstream f(ruta, std::ios::binary);
    if (!f) throw std::runtime_error("no se puede leer " + ruta);
    std::ostringstream s;
    s << f.rdbuf();
    return s.str();
}

static void escribir_archivo(const std::string& ruta, const std::string& datos) {
    std::ofstream f(ruta, std::ios::binary);
    if (!f) throw std::runtime_error("no se puede escribir " + ruta);
    f.write(datos.data(), std::streamsize(datos.size()));
}

static uint32_t be32(const unsigned char* p) { return uint32_t(p[0]) << 24 | uint32_t(p[1]) << 16 | uint32_t(p[2]) << 8 | p[3]; }

// gris de PIL a partir de RGB: L = (R·19595 + G·38470 + B·7471 + 0x8000) >> 16
static double gris_rgb(int r, int g, int b) { return double((r * 19595 + g * 38470 + b * 7471 + 0x8000) >> 16) / 255.0; }

// ------------------------------------------------------------------ PNG
static Mapa leer_png(const std::string& d) {
    const auto* u = reinterpret_cast<const unsigned char*>(d.data());
    if (d.size() < 8 || std::memcmp(u, "\x89PNG\r\n\x1a\n", 8) != 0) throw std::runtime_error("no es PNG");
    size_t p = 8;
    int w = 0, h = 0, prof = 0, color = 0, entrelazado = 0;
    std::string idat;
    std::vector<std::array<int, 3>> paleta;
    while (p + 8 <= d.size()) {
        uint32_t largo = be32(u + p);
        std::string tipo(d, p + 4, 4);
        const unsigned char* c = u + p + 8;
        if (tipo == "IHDR") {
            w = int(be32(c)), h = int(be32(c + 4)), prof = c[8], color = c[9], entrelazado = c[12];
        } else if (tipo == "PLTE") {
            for (uint32_t k = 0; k + 2 < largo; k += 3) paleta.push_back({c[k], c[k + 1], c[k + 2]});
        } else if (tipo == "IDAT") {
            idat.append(d, p + 8, largo);
        } else if (tipo == "IEND") {
            break;
        }
        p += 12 + largo;
    }
    if (entrelazado) throw std::runtime_error("PNG entrelazado: no admitido");
    int canales = color == 0 ? 1 : color == 2 ? 3 : color == 3 ? 1 : color == 4 ? 2 : 4;
    if (!((prof == 8) || (prof == 16 && (color == 0)))) throw std::runtime_error("PNG con esta profundidad: no admitido");
    int bpp = canales * prof / 8;
    size_t fila = size_t(w) * bpp;
    std::vector<unsigned char> crudo((fila + 1) * h);
    uLongf largo_crudo = crudo.size();
    if (uncompress(crudo.data(), &largo_crudo, reinterpret_cast<const Bytef*>(idat.data()), idat.size()) != Z_OK)
        throw std::runtime_error("PNG dañado");
    std::vector<unsigned char> px(fila * h);
    for (int y = 0; y < h; y++) {
        unsigned char filtro = crudo[y * (fila + 1)];
        const unsigned char* src = &crudo[y * (fila + 1) + 1];
        unsigned char* dst = &px[y * fila];
        const unsigned char* arriba = y ? &px[(y - 1) * fila] : nullptr;
        for (size_t i = 0; i < fila; i++) {
            int a = i >= size_t(bpp) ? dst[i - bpp] : 0, b = arriba ? arriba[i] : 0,
                c = (arriba && i >= size_t(bpp)) ? arriba[i - bpp] : 0, val = src[i];
            switch (filtro) {
                case 1: val += a; break;
                case 2: val += b; break;
                case 3: val += (a + b) / 2; break;
                case 4: {
                    int pp = a + b - c, pa = std::abs(pp - a), pb = std::abs(pp - b), pc = std::abs(pp - c);
                    val += (pa <= pb && pa <= pc) ? a : (pb <= pc ? b : c);
                } break;
            }
            dst[i] = static_cast<unsigned char>(val & 0xFF);
        }
    }
    Mapa out(h, w);
    if (prof == 16) {                         // PIL lo abre como «I;16»: imagen.leer divide por el máximo
        double mx = 0;
        for (size_t k = 0; k < out.size(); k++) mx = std::max(mx, double(px[2 * k] << 8 | px[2 * k + 1]));
        for (size_t k = 0; k < out.size(); k++) out.v[k] = double(px[2 * k] << 8 | px[2 * k + 1]) / (mx > 0 ? mx : 1);
        return out;
    }
    for (size_t k = 0; k < out.size(); k++) {
        const unsigned char* q = &px[k * canales];
        if (color == 0 || color == 4) out.v[k] = q[0] / 255.0;
        else if (color == 3) out.v[k] = gris_rgb(paleta.at(q[0])[0], paleta.at(q[0])[1], paleta.at(q[0])[2]);
        else out.v[k] = gris_rgb(q[0], q[1], q[2]);
    }
    return out;
}

static std::string trozo(const std::string& tipo, const std::string& datos) {
    std::string s;
    uint32_t n = uint32_t(datos.size());
    for (int k = 3; k >= 0; k--) s += char((n >> (8 * k)) & 0xFF);
    std::string td = tipo + datos;
    s += td;
    uint32_t crc = uint32_t(crc32(0, reinterpret_cast<const Bytef*>(td.data()), uInt(td.size())));
    for (int k = 3; k >= 0; k--) s += char((crc >> (8 * k)) & 0xFF);
    return s;
}

static void escribir_png_bytes(const std::string& ruta, int h, int w, const std::vector<unsigned char>& px) {
    std::string crudo;
    crudo.reserve(size_t(h) * (w + 1));
    for (int y = 0; y < h; y++) {
        crudo += '\0';
        crudo.append(reinterpret_cast<const char*>(&px[size_t(y) * w]), w);
    }
    uLongf n = compressBound(crudo.size());
    std::string z(n, '\0');
    compress2(reinterpret_cast<Bytef*>(z.data()), &n, reinterpret_cast<const Bytef*>(crudo.data()), crudo.size(), 6);
    z.resize(n);
    std::string ihdr;
    for (uint32_t v : {uint32_t(w), uint32_t(h)})
        for (int k = 3; k >= 0; k--) ihdr += char((v >> (8 * k)) & 0xFF);
    ihdr += std::string("\x08\x00\x00\x00\x00", 5);
    escribir_archivo(ruta, std::string("\x89PNG\r\n\x1a\n", 8) + trozo("IHDR", ihdr) + trozo("IDAT", z) + trozo("IEND", ""));
}

void escribir_png(const std::string& ruta, const Mapa& a) {
    std::vector<unsigned char> px(a.size());
    for (size_t k = 0; k < a.size(); k++) px[k] = static_cast<unsigned char>(redondear_par(std::clamp(a.v[k], 0.0, 1.0) * 255));
    escribir_png_bytes(ruta, a.h, a.w, px);
}

void escribir_png(const std::string& ruta, const Mascara& a) {
    std::vector<unsigned char> px(a.size());
    for (size_t k = 0; k < a.size(); k++) px[k] = a.v[k] ? 255 : 0;
    escribir_png_bytes(ruta, a.h, a.w, px);
}

// ------------------------------------------------------------------ TIFF (sin comprimir, gris de 8 bits)
static Mapa leer_tiff(const std::string& d) {
    const auto* u = reinterpret_cast<const unsigned char*>(d.data());
    bool le = d.compare(0, 2, "II") == 0;
    auto u16 = [&](size_t p) { return le ? uint32_t(u[p] | u[p + 1] << 8) : uint32_t(u[p] << 8 | u[p + 1]); };
    auto u32 = [&](size_t p) { return le ? uint32_t(u[p] | u[p + 1] << 8 | u[p + 2] << 16 | uint32_t(u[p + 3]) << 24) : be32(u + p); };
    size_t ifd = u32(4);
    uint32_t n = u16(ifd);
    int w = 0, h = 0, bits = 8, comp = 1, foto = 1, muestras = 1;
    std::vector<uint32_t> offs, cuentas;
    for (uint32_t k = 0; k < n; k++) {
        size_t e = ifd + 2 + 12 * k;
        uint32_t tag = u16(e), tipo = u16(e + 2), cnt = u32(e + 4);
        size_t tam = tipo == 3 ? 2 : 4;
        size_t base = cnt * tam > 4 ? u32(e + 8) : e + 8;
        auto valor = [&](uint32_t i) { return tam == 2 ? u16(base + 2 * i) : u32(base + 4 * i); };
        if (tag == 256) w = int(valor(0));
        else if (tag == 257) h = int(valor(0));
        else if (tag == 258) bits = int(valor(0));
        else if (tag == 259) comp = int(valor(0));
        else if (tag == 262) foto = int(valor(0));
        else if (tag == 277) muestras = int(valor(0));
        else if (tag == 273) for (uint32_t i = 0; i < cnt; i++) offs.push_back(valor(i));
        else if (tag == 279) for (uint32_t i = 0; i < cnt; i++) cuentas.push_back(valor(i));
    }
    if (bits != 8 || comp != 1 || muestras != 1 || foto > 1) throw std::runtime_error("TIFF no admitido (solo gris de 8 bits sin comprimir)");
    std::string px;
    for (size_t i = 0; i < offs.size(); i++) px.append(d, offs[i], cuentas.at(i));
    if (px.size() < size_t(w) * h) throw std::runtime_error("TIFF truncado");
    Mapa out(h, w);
    for (size_t k = 0; k < out.size(); k++) {
        int v = static_cast<unsigned char>(px[k]);
        out.v[k] = (foto == 0 ? 255 - v : v) / 255.0;
    }
    return out;
}

// ------------------------------------------------------------------ PGM (P5)
static Mapa leer_pgm(const std::string& d) {
    std::istringstream s(d);
    std::string magia;
    int w, h, mx;
    s >> magia;
    auto num = [&]() { std::string t; while (s >> t) { if (t[0] == '#') { std::getline(s, t); continue; } return std::stoi(t); } throw std::runtime_error("PGM dañado"); };
    w = num(), h = num(), mx = num();
    s.get();
    if (magia != "P5" || mx > 255) throw std::runtime_error("PGM no admitido (solo P5 de 8 bits)");
    size_t p = size_t(s.tellg());
    Mapa out(h, w);
    for (size_t k = 0; k < out.size(); k++) out.v[k] = static_cast<unsigned char>(d[p + k]) / 255.0;
    return out;
}

Mapa leer_imagen(const std::string& ruta) {
    std::string d = leer_archivo(ruta);
    if (d.compare(0, 4, "\x89PNG") == 0) return leer_png(d);
    if (d.compare(0, 2, "II") == 0 || d.compare(0, 2, "MM") == 0) return leer_tiff(d);
    if (d.compare(0, 2, "P5") == 0) return leer_pgm(d);
    throw std::runtime_error("formato de imagen no admitido: " + ruta);
}

// ------------------------------------------------------------------ .npy (float32, por filas)
void escribir_npy(const std::string& ruta, const Mapa& a) {
    std::string cab = "{'descr': '<f4', 'fortran_order': False, 'shape': (" + std::to_string(a.h) + ", " +
                      std::to_string(a.w) + "), }";
    while ((10 + cab.size() + 1) % 64) cab += ' ';
    cab += '\n';
    std::string s("\x93NUMPY\x01\x00", 8);
    s += char(cab.size() & 0xFF);
    s += char(cab.size() >> 8);
    s += cab;
    std::string datos(a.size() * 4, '\0');
    for (size_t k = 0; k < a.size(); k++) {
        float f = float(a.v[k]);
        std::memcpy(&datos[4 * k], &f, 4);              // la Mac y las PC son little-endian
    }
    escribir_archivo(ruta, s + datos);
}

// ------------------------------------------------------------------ SHA-256
std::string sha256_archivo(const std::string& ruta) {
    static const uint32_t K[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
        0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
        0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
        0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
        0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
        0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
    uint32_t H[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    std::string m = leer_archivo(ruta);
    uint64_t bits = uint64_t(m.size()) * 8;
    m += char(0x80);
    while (m.size() % 64 != 56) m += '\0';
    for (int k = 7; k >= 0; k--) m += char((bits >> (8 * k)) & 0xFF);
    auto rot = [](uint32_t x, int n) { return (x >> n) | (x << (32 - n)); };
    for (size_t b = 0; b < m.size(); b += 64) {
        uint32_t W[64];
        for (int t = 0; t < 16; t++) W[t] = be32(reinterpret_cast<const unsigned char*>(&m[b + 4 * t]));
        for (int t = 16; t < 64; t++) {
            uint32_t s0 = rot(W[t - 15], 7) ^ rot(W[t - 15], 18) ^ (W[t - 15] >> 3);
            uint32_t s1 = rot(W[t - 2], 17) ^ rot(W[t - 2], 19) ^ (W[t - 2] >> 10);
            W[t] = W[t - 16] + s0 + W[t - 7] + s1;
        }
        uint32_t a = H[0], bb = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], hh = H[7];
        for (int t = 0; t < 64; t++) {
            uint32_t t1 = hh + (rot(e, 6) ^ rot(e, 11) ^ rot(e, 25)) + ((e & f) ^ (~e & g)) + K[t] + W[t];
            uint32_t t2 = (rot(a, 2) ^ rot(a, 13) ^ rot(a, 22)) + ((a & bb) ^ (a & c) ^ (bb & c));
            hh = g, g = f, f = e, e = d + t1, d = c, c = bb, bb = a, a = t1 + t2;
        }
        H[0] += a, H[1] += bb, H[2] += c, H[3] += d, H[4] += e, H[5] += f, H[6] += g, H[7] += hh;
    }
    char hex[65];
    for (int k = 0; k < 8; k++) std::snprintf(hex + 8 * k, 9, "%08x", H[k]);
    return std::string(hex, 64);
}

// ------------------------------------------------------------------ JSON
const Json& Json::operator[](const std::string& k) const {
    for (auto& [c, v] : objeto)
        if (c == k) return v;
    throw std::runtime_error("falta la clave " + k);
}
bool Json::tiene(const std::string& k) const {
    for (auto& [c, v] : objeto)
        if (c == k) return true;
    return false;
}

namespace {
struct Lector {
    const std::string& s;
    size_t p = 0;
    void blancos() { while (p < s.size() && std::isspace(static_cast<unsigned char>(s[p]))) p++; }
    std::string cadena() {
        std::string out;
        p++;
        while (s[p] != '"') {
            if (s[p] == '\\') {
                char c = s[++p];
                if (c == 'u') {
                    unsigned cp = std::stoul(s.substr(p + 1, 4), nullptr, 16);
                    p += 4;
                    if (cp < 0x80) out += char(cp);
                    else if (cp < 0x800) out += char(0xC0 | cp >> 6), out += char(0x80 | (cp & 0x3F));
                    else out += char(0xE0 | cp >> 12), out += char(0x80 | ((cp >> 6) & 0x3F)), out += char(0x80 | (cp & 0x3F));
                } else {
                    out += c == 'n' ? '\n' : c == 't' ? '\t' : c == 'r' ? '\r' : c == 'b' ? '\b' : c == 'f' ? '\f' : c;
                }
                p++;
            } else {
                out += s[p++];
            }
        }
        p++;
        return out;
    }
    Json valor() {
        blancos();
        Json j;
        char c = s[p];
        if (c == '{') {
            j.tipo = Json::OBJETO;
            p++;
            blancos();
            if (s[p] == '}') { p++; return j; }
            while (true) {
                blancos();
                std::string k = cadena();
                blancos();
                p++;  // ':'
                j.objeto.emplace_back(k, valor());
                blancos();
                if (s[p++] == '}') break;
            }
        } else if (c == '[') {
            j.tipo = Json::LISTA;
            p++;
            blancos();
            if (s[p] == ']') { p++; return j; }
            while (true) {
                j.lista.push_back(valor());
                blancos();
                if (s[p++] == ']') break;
            }
        } else if (c == '"') {
            j.tipo = Json::TEXTO, j.s = cadena();
        } else if (s.compare(p, 4, "true") == 0) {
            j.tipo = Json::BOOL, j.b = true, p += 4;
        } else if (s.compare(p, 5, "false") == 0) {
            j.tipo = Json::BOOL, p += 5;
        } else if (s.compare(p, 4, "null") == 0) {
            p += 4;
        } else {
            size_t q = p;
            while (q < s.size() && (std::isdigit(static_cast<unsigned char>(s[q])) || std::strchr("+-.eE", s[q]))) q++;
            std::string t = s.substr(p, q - p);
            j.tipo = Json::NUM, j.n = std::stod(t), p = q;
            j.entero = t.find_first_of(".eE") == std::string::npos;
        }
        return j;
    }
};
}  // namespace

Json leer_json(const std::string& texto) {
    Lector l{texto};
    return l.valor();
}

std::string numero_json(double x) {
    if (std::isnan(x)) return "NaN";
    if (std::isinf(x)) return x > 0 ? "Infinity" : "-Infinity";
    // los dígitos más cortos que vuelven al mismo double, con el formato de repr() de Python
    char buf[64];
    auto [fin, ec] = std::to_chars(buf, buf + sizeof buf, x, std::chars_format::scientific);
    std::string e(buf, fin);
    size_t pe = e.find('e');
    std::string mant = e.substr(0, pe);
    int exp = std::stoi(e.substr(pe + 1));
    bool neg = mant[0] == '-';
    if (neg) mant.erase(0, 1);
    std::string dig;
    for (char c : mant)
        if (c != '.') dig += c;
    std::string out;
    if (exp >= -4 && exp < 16) {          // repr usa notación fija si -4 <= exponente < 16
        if (exp < 0) {
            out = "0." + std::string(-exp - 1, '0') + dig;
        } else if (int(dig.size()) <= exp + 1) {
            out = dig + std::string(exp + 1 - dig.size(), '0') + ".0";
        } else {
            out = dig.substr(0, exp + 1) + "." + dig.substr(exp + 1);
        }
    } else {
        out = dig.substr(0, 1) + (dig.size() > 1 ? "." + dig.substr(1) : "");
        char ex[8];
        std::snprintf(ex, sizeof ex, "e%c%02d", exp < 0 ? '-' : '+', std::abs(exp));
        out += ex;
    }
    return (neg ? "-" : "") + out;
}

std::string texto_json(const std::string& s) {
    std::string o = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\') o += '\\', o += c;
        else if (c == '\n') o += "\\n";
        else o += c;
    }
    return o + "\"";
}

}  // namespace huellas
