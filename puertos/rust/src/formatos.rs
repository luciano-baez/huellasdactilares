// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

//! Formatos (imagen.py, plantilla.py, docs/formatos.md): PNG, TIFF y PGM de entrada; PNG y .npy de salida;
//! JSON; SHA-256. Sin dependencias: el PNG se descomprime con un inflate propio y se escribe sin comprimir.
use crate::{Error, Grilla, Mapa, Mascara};

fn be32(d: &[u8], p: usize) -> u32 {
    u32::from_be_bytes([d[p], d[p + 1], d[p + 2], d[p + 3]])
}

// gris de PIL a partir de RGB: L = (R·19595 + G·38470 + B·7471 + 0x8000) >> 16
fn gris_rgb(r: u32, g: u32, b: u32) -> f64 {
    ((r * 19595 + g * 38470 + b * 7471 + 0x8000) >> 16) as f64 / 255.0
}

// ------------------------------------------------------------------ inflate (RFC 1951)
struct Bits<'a> {
    d: &'a [u8],
    p: usize,
    b: u32,
    n: u32,
}

impl<'a> Bits<'a> {
    fn bit(&mut self, cuantos: u32) -> Result<u32, Error> {
        while self.n < cuantos {
            let byte = *self.d.get(self.p).ok_or_else(|| Error::from("PNG dañado: datos truncados"))?;
            self.b |= (byte as u32) << self.n;
            self.p += 1;
            self.n += 8;
        }
        let v = self.b & ((1u64 << cuantos) - 1) as u32;
        self.b >>= cuantos;
        self.n -= cuantos;
        Ok(v)
    }
}

struct Huffman {
    cuenta: [u16; 16],
    simbolos: Vec<u16>,
}

impl Huffman {
    fn new(largos: &[u8]) -> Huffman {
        let mut cuenta = [0u16; 16];
        for &l in largos {
            cuenta[l as usize] += 1;
        }
        cuenta[0] = 0;
        let mut offs = [0u16; 16];
        for i in 1..16 {
            offs[i] = offs[i - 1] + cuenta[i - 1];
        }
        let mut simbolos = vec![0u16; largos.len()];
        for (s, &l) in largos.iter().enumerate() {
            if l != 0 {
                simbolos[offs[l as usize] as usize] = s as u16;
                offs[l as usize] += 1;
            }
        }
        Huffman { cuenta, simbolos }
    }

    fn decodificar(&self, b: &mut Bits) -> Result<u16, Error> {
        let (mut codigo, mut primero, mut indice) = (0i32, 0i32, 0i32);
        for l in 1..16 {
            codigo |= b.bit(1)? as i32;
            let c = self.cuenta[l] as i32;
            if codigo - c < primero {
                return Ok(self.simbolos[(indice + codigo - primero) as usize]);
            }
            indice += c;
            primero = (primero + c) << 1;
            codigo <<= 1;
        }
        Err("PNG dañado: código de Huffman inválido".into())
    }
}

const BASE_LARGO: [u16; 29] = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const EXTRA_LARGO: [u8; 29] = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const BASE_DIST: [u16; 30] = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
const EXTRA_DIST: [u8; 30] = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];

fn inflar(datos: &[u8]) -> Result<Vec<u8>, Error> {
    let mut b = Bits { d: &datos[2..], p: 0, b: 0, n: 0 }; // se saltea el encabezado zlib
    let mut out: Vec<u8> = Vec::new();
    loop {
        let ultimo = b.bit(1)?;
        match b.bit(2)? {
            0 => {
                b.b = 0;
                b.n = 0;
                let p = b.p;
                let largo = u16::from_le_bytes([b.d[p], b.d[p + 1]]) as usize;
                out.extend_from_slice(&b.d[p + 4..p + 4 + largo]);
                b.p = p + 4 + largo;
            }
            tipo @ (1 | 2) => {
                let (lit, dist) = if tipo == 1 {
                    let mut l = [0u8; 288];
                    for (i, x) in l.iter_mut().enumerate() {
                        *x = if i < 144 { 8 } else if i < 256 { 9 } else if i < 280 { 7 } else { 8 };
                    }
                    (Huffman::new(&l), Huffman::new(&[5u8; 30]))
                } else {
                    let hlit = b.bit(5)? as usize + 257;
                    let hdist = b.bit(5)? as usize + 1;
                    let hclen = b.bit(4)? as usize + 4;
                    const ORDEN: [usize; 19] = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];
                    let mut lc = [0u8; 19];
                    for &o in ORDEN.iter().take(hclen) {
                        lc[o] = b.bit(3)? as u8;
                    }
                    let hc = Huffman::new(&lc);
                    let mut largos = Vec::with_capacity(hlit + hdist);
                    while largos.len() < hlit + hdist {
                        let s = hc.decodificar(&mut b)?;
                        match s {
                            0..=15 => largos.push(s as u8),
                            16 => {
                                let prev = *largos.last().ok_or_else(|| Error::from("PNG dañado"))?;
                                for _ in 0..3 + b.bit(2)? {
                                    largos.push(prev);
                                }
                            }
                            17 => largos.extend(std::iter::repeat(0).take(3 + b.bit(3)? as usize)),
                            _ => largos.extend(std::iter::repeat(0).take(11 + b.bit(7)? as usize)),
                        }
                    }
                    (Huffman::new(&largos[..hlit]), Huffman::new(&largos[hlit..]))
                };
                loop {
                    let s = lit.decodificar(&mut b)? as usize;
                    if s < 256 {
                        out.push(s as u8);
                    } else if s == 256 {
                        break;
                    } else {
                        let s = s - 257;
                        let largo = BASE_LARGO[s] as usize + b.bit(EXTRA_LARGO[s] as u32)? as usize;
                        let ds = dist.decodificar(&mut b)? as usize;
                        let d = BASE_DIST[ds] as usize + b.bit(EXTRA_DIST[ds] as u32)? as usize;
                        if d > out.len() {
                            return Err("PNG dañado: distancia inválida".into());
                        }
                        let ini = out.len() - d;
                        for k in 0..largo {
                            out.push(out[ini + k]);
                        }
                    }
                }
            }
            _ => return Err("PNG dañado: bloque inválido".into()),
        }
        if ultimo == 1 {
            return Ok(out);
        }
    }
}

// ------------------------------------------------------------------ PNG
fn leer_png(d: &[u8]) -> Result<Mapa, Error> {
    let (mut w, mut h, mut prof, mut color, mut entrelazado) = (0usize, 0usize, 0u8, 0u8, 0u8);
    let mut idat = Vec::new();
    let mut paleta: Vec<[u32; 3]> = Vec::new();
    let mut p = 8;
    while p + 8 <= d.len() {
        let largo = be32(d, p) as usize;
        let tipo = &d[p + 4..p + 8];
        let c = &d[p + 8..p + 8 + largo];
        match tipo {
            b"IHDR" => {
                w = be32(c, 0) as usize;
                h = be32(c, 4) as usize;
                prof = c[8];
                color = c[9];
                entrelazado = c[12];
            }
            b"PLTE" => paleta.extend(c.chunks(3).map(|q| [q[0] as u32, q[1] as u32, q[2] as u32])),
            b"IDAT" => idat.extend_from_slice(c),
            b"IEND" => break,
            _ => {}
        }
        p += 12 + largo;
    }
    if entrelazado != 0 {
        return Err("PNG entrelazado: no admitido".into());
    }
    let canales = match color { 0 | 3 => 1, 2 => 3, 4 => 2, _ => 4 };
    if !(prof == 8 || (prof == 16 && color == 0)) {
        return Err("PNG con esta profundidad: no admitido".into());
    }
    let bpp = canales * prof as usize / 8;
    let fila = w * bpp;
    let crudo = inflar(&idat)?;
    if crudo.len() < (fila + 1) * h {
        return Err("PNG dañado".into());
    }
    let mut px = vec![0u8; fila * h];
    for y in 0..h {
        let filtro = crudo[y * (fila + 1)];
        for i in 0..fila {
            let a = if i >= bpp { px[y * fila + i - bpp] as i32 } else { 0 };
            let b = if y > 0 { px[(y - 1) * fila + i] as i32 } else { 0 };
            let c = if y > 0 && i >= bpp { px[(y - 1) * fila + i - bpp] as i32 } else { 0 };
            let mut v = crudo[y * (fila + 1) + 1 + i] as i32;
            v += match filtro {
                1 => a,
                2 => b,
                3 => (a + b) / 2,
                4 => {
                    let pp = a + b - c;
                    let (pa, pb, pc) = ((pp - a).abs(), (pp - b).abs(), (pp - c).abs());
                    if pa <= pb && pa <= pc { a } else if pb <= pc { b } else { c }
                }
                _ => 0,
            };
            px[y * fila + i] = (v & 0xFF) as u8;
        }
    }
    let mut out = Grilla::new(h, w, 0.0);
    if prof == 16 {
        let val = |k: usize| ((px[2 * k] as u32) << 8 | px[2 * k + 1] as u32) as f64;
        let mx = (0..w * h).map(val).fold(0.0, f64::max);
        for k in 0..w * h {
            out.v[k] = val(k) / if mx > 0.0 { mx } else { 1.0 };
        }
        return Ok(out);
    }
    for k in 0..w * h {
        let q = &px[k * canales..];
        out.v[k] = match color {
            0 | 4 => q[0] as f64 / 255.0,
            3 => {
                let c = paleta.get(q[0] as usize).ok_or_else(|| Error::from("PNG dañado: paleta"))?;
                gris_rgb(c[0], c[1], c[2])
            }
            _ => gris_rgb(q[0] as u32, q[1] as u32, q[2] as u32),
        };
    }
    Ok(out)
}

fn crc32(datos: &[u8]) -> u32 {
    let mut c = 0xFFFF_FFFFu32;
    for &b in datos {
        c ^= b as u32;
        for _ in 0..8 {
            c = if c & 1 != 0 { 0xEDB8_8320 ^ (c >> 1) } else { c >> 1 };
        }
    }
    !c
}

fn escribir_png_bytes(ruta: &str, h: usize, w: usize, px: &[u8]) -> Result<(), Error> {
    // zlib con bloques sin comprimir: válido para cualquier lector de PNG
    let mut crudo = Vec::with_capacity(h * (w + 1));
    for y in 0..h {
        crudo.push(0);
        crudo.extend_from_slice(&px[y * w..(y + 1) * w]);
    }
    let mut z = vec![0x78, 0x01];
    let bloques: Vec<&[u8]> = crudo.chunks(65535).collect();
    for (i, b) in bloques.iter().enumerate() {
        z.push((i + 1 == bloques.len()) as u8);
        z.extend_from_slice(&(b.len() as u16).to_le_bytes());
        z.extend_from_slice(&(!(b.len() as u16)).to_le_bytes());
        z.extend_from_slice(b);
    }
    let (mut s1, mut s2) = (1u32, 0u32);
    for &b in &crudo {
        s1 = (s1 + b as u32) % 65521;
        s2 = (s2 + s1) % 65521;
    }
    z.extend_from_slice(&((s2 << 16) | s1).to_be_bytes());
    let mut out = b"\x89PNG\r\n\x1a\n".to_vec();
    let mut trozo = |tipo: &[u8], datos: &[u8]| {
        out.extend_from_slice(&(datos.len() as u32).to_be_bytes());
        let mut td = tipo.to_vec();
        td.extend_from_slice(datos);
        out.extend_from_slice(&td);
        out.extend_from_slice(&crc32(&td).to_be_bytes());
    };
    let mut ihdr = Vec::new();
    ihdr.extend_from_slice(&(w as u32).to_be_bytes());
    ihdr.extend_from_slice(&(h as u32).to_be_bytes());
    ihdr.extend_from_slice(&[8, 0, 0, 0, 0]);
    trozo(b"IHDR", &ihdr);
    trozo(b"IDAT", &z);
    trozo(b"IEND", &[]);
    std::fs::write(ruta, out).map_err(|e| Error::from(format!("no se puede escribir {ruta}: {e}")))
}

#[allow(dead_code)] // imagen.escribir para campos en gris; la cadena solo escribe máscaras
pub fn escribir_png(ruta: &str, a: &Mapa) -> Result<(), Error> {
    let px: Vec<u8> = a.v.iter().map(|&x| (x.clamp(0.0, 1.0) * 255.0).round_ties_even() as u8).collect();
    escribir_png_bytes(ruta, a.h, a.w, &px)
}

pub fn escribir_png_mascara(ruta: &str, a: &Mascara) -> Result<(), Error> {
    let px: Vec<u8> = a.v.iter().map(|&x| if x { 255 } else { 0 }).collect();
    escribir_png_bytes(ruta, a.h, a.w, &px)
}

// ------------------------------------------------------------------ TIFF (sin comprimir, gris de 8 bits)
fn leer_tiff(d: &[u8]) -> Result<Mapa, Error> {
    let le = &d[..2] == b"II";
    let u16_ = |p: usize| if le { u16::from_le_bytes([d[p], d[p + 1]]) as u32 } else { u16::from_be_bytes([d[p], d[p + 1]]) as u32 };
    let u32_ = |p: usize| if le { u32::from_le_bytes([d[p], d[p + 1], d[p + 2], d[p + 3]]) } else { be32(d, p) };
    let ifd = u32_(4) as usize;
    let n = u16_(ifd) as usize;
    let (mut w, mut h, mut bits, mut comp, mut foto, mut muestras) = (0usize, 0usize, 8u32, 1u32, 1u32, 1u32);
    let (mut offs, mut cuentas) = (Vec::new(), Vec::new());
    for k in 0..n {
        let e = ifd + 2 + 12 * k;
        let (tag, tipo, cnt) = (u16_(e), u16_(e + 2), u32_(e + 4) as usize);
        let tam = if tipo == 3 { 2 } else { 4 };
        let base = if cnt * tam > 4 { u32_(e + 8) as usize } else { e + 8 };
        let valor = |i: usize| if tam == 2 { u16_(base + 2 * i) } else { u32_(base + 4 * i) };
        match tag {
            256 => w = valor(0) as usize,
            257 => h = valor(0) as usize,
            258 => bits = valor(0),
            259 => comp = valor(0),
            262 => foto = valor(0),
            277 => muestras = valor(0),
            273 => offs = (0..cnt).map(valor).collect(),
            279 => cuentas = (0..cnt).map(valor).collect(),
            _ => {}
        }
    }
    if bits != 8 || comp != 1 || muestras != 1 || foto > 1 {
        return Err("TIFF no admitido (solo gris de 8 bits sin comprimir)".into());
    }
    let mut px = Vec::new();
    for (o, c) in offs.iter().zip(cuentas.iter()) {
        px.extend_from_slice(&d[*o as usize..(*o + *c) as usize]);
    }
    if px.len() < w * h {
        return Err("TIFF truncado".into());
    }
    let mut out = Grilla::new(h, w, 0.0);
    for k in 0..w * h {
        let v = px[k] as f64;
        out.v[k] = (if foto == 0 { 255.0 - v } else { v }) / 255.0;
    }
    Ok(out)
}

// ------------------------------------------------------------------ PGM (P5)
fn leer_pgm(d: &[u8]) -> Result<Mapa, Error> {
    let mut p = 2;
    let mut num = || -> Result<usize, Error> {
        loop {
            while p < d.len() && d[p].is_ascii_whitespace() {
                p += 1;
            }
            if p < d.len() && d[p] == b'#' {
                while p < d.len() && d[p] != b'\n' {
                    p += 1;
                }
                continue;
            }
            let ini = p;
            while p < d.len() && d[p].is_ascii_digit() {
                p += 1;
            }
            return std::str::from_utf8(&d[ini..p]).ok().and_then(|s| s.parse().ok()).ok_or_else(|| "PGM dañado".into());
        }
    };
    let (w, h, mx) = (num()?, num()?, num()?);
    if mx > 255 {
        return Err("PGM no admitido (solo P5 de 8 bits)".into());
    }
    let ini = p + 1;
    let mut out = Grilla::new(h, w, 0.0);
    for k in 0..w * h {
        out.v[k] = d[ini + k] as f64 / 255.0;
    }
    Ok(out)
}

pub fn leer_imagen(ruta: &str) -> Result<Mapa, Error> {
    let d = std::fs::read(ruta).map_err(|e| Error::from(format!("no se puede leer {ruta}: {e}")))?;
    if d.starts_with(b"\x89PNG") {
        leer_png(&d)
    } else if d.starts_with(b"II") || d.starts_with(b"MM") {
        leer_tiff(&d)
    } else if d.starts_with(b"P5") {
        leer_pgm(&d)
    } else {
        Err(format!("formato de imagen no admitido: {ruta}").into())
    }
}

// ------------------------------------------------------------------ .npy (float32, por filas)
pub fn escribir_npy(ruta: &str, a: &Mapa) -> Result<(), Error> {
    let mut cab = format!("{{'descr': '<f4', 'fortran_order': False, 'shape': ({}, {}), }}", a.h, a.w);
    while (10 + cab.len() + 1) % 64 != 0 {
        cab.push(' ');
    }
    cab.push('\n');
    let mut s = b"\x93NUMPY\x01\x00".to_vec();
    s.extend_from_slice(&(cab.len() as u16).to_le_bytes());
    s.extend_from_slice(cab.as_bytes());
    for &x in &a.v {
        s.extend_from_slice(&(x as f32).to_le_bytes());
    }
    std::fs::write(ruta, s).map_err(|e| Error::from(format!("no se puede escribir {ruta}: {e}")))
}

// ------------------------------------------------------------------ SHA-256
pub fn sha256_archivo(ruta: &str) -> Result<String, Error> {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
        0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
        0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
        0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
        0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
        0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut hh: [u32; 8] = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let mut m = std::fs::read(ruta).map_err(|e| Error::from(format!("no se puede leer {ruta}: {e}")))?;
    let bits = (m.len() as u64) * 8;
    m.push(0x80);
    while m.len() % 64 != 56 {
        m.push(0);
    }
    m.extend_from_slice(&bits.to_be_bytes());
    for b in m.chunks(64) {
        let mut w = [0u32; 64];
        for t in 0..16 {
            w[t] = be32(b, 4 * t);
        }
        for t in 16..64 {
            let s0 = w[t - 15].rotate_right(7) ^ w[t - 15].rotate_right(18) ^ (w[t - 15] >> 3);
            let s1 = w[t - 2].rotate_right(17) ^ w[t - 2].rotate_right(19) ^ (w[t - 2] >> 10);
            w[t] = w[t - 16].wrapping_add(s0).wrapping_add(w[t - 7]).wrapping_add(s1);
        }
        let mut v = hh;
        for t in 0..64 {
            let e = v[4];
            let t1 = v[7]
                .wrapping_add(e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25))
                .wrapping_add((e & v[5]) ^ (!e & v[6]))
                .wrapping_add(K[t])
                .wrapping_add(w[t]);
            let a = v[0];
            let t2 = (a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22)).wrapping_add((a & v[1]) ^ (a & v[2]) ^ (v[1] & v[2]));
            v = [t1.wrapping_add(t2), v[0], v[1], v[2], v[3].wrapping_add(t1), v[4], v[5], v[6]];
        }
        for i in 0..8 {
            hh[i] = hh[i].wrapping_add(v[i]);
        }
    }
    Ok(hh.iter().map(|x| format!("{x:08x}")).collect())
}

// ------------------------------------------------------------------ JSON
#[derive(Clone, Debug)]
pub enum Json {
    Nulo,
    Bool(bool),
    Num(f64, bool), // valor, entero
    Texto(String),
    Lista(Vec<Json>),
    Objeto(Vec<(String, Json)>), // conserva el orden de las claves
}

impl Json {
    pub fn get(&self, k: &str) -> Option<&Json> {
        match self {
            Json::Objeto(o) => o.iter().find(|(c, _)| c == k).map(|(_, v)| v),
            _ => None,
        }
    }
    pub fn num(&self) -> f64 {
        if let Json::Num(n, _) = self { *n } else { 0.0 }
    }
    pub fn texto(&self) -> &str {
        if let Json::Texto(s) = self { s } else { "" }
    }
}

struct Lector<'a> {
    s: &'a [u8],
    p: usize,
}

impl<'a> Lector<'a> {
    fn blancos(&mut self) {
        while self.p < self.s.len() && self.s[self.p].is_ascii_whitespace() {
            self.p += 1;
        }
    }
    fn cadena(&mut self) -> Result<String, Error> {
        let mut out: Vec<u8> = Vec::new();
        self.p += 1;
        while self.s[self.p] != b'"' {
            if self.s[self.p] == b'\\' {
                self.p += 1;
                let c = self.s[self.p];
                if c == b'u' {
                    let h = std::str::from_utf8(&self.s[self.p + 1..self.p + 5]).map_err(|_| Error::from("JSON dañado"))?;
                    let cp = u32::from_str_radix(h, 16).map_err(|_| Error::from("JSON dañado"))?;
                    out.extend_from_slice(char::from_u32(cp).unwrap_or('?').to_string().as_bytes());
                    self.p += 4;
                } else {
                    out.push(match c { b'n' => b'\n', b't' => b'\t', b'r' => b'\r', b'b' => 8, b'f' => 12, x => x });
                }
                self.p += 1;
            } else {
                out.push(self.s[self.p]);
                self.p += 1;
            }
        }
        self.p += 1;
        String::from_utf8(out).map_err(|_| "JSON dañado: UTF-8".into())
    }
    fn valor(&mut self) -> Result<Json, Error> {
        self.blancos();
        let c = *self.s.get(self.p).ok_or_else(|| Error::from("JSON truncado"))?;
        Ok(match c {
            b'{' => {
                self.p += 1;
                let mut o = Vec::new();
                self.blancos();
                if self.s[self.p] == b'}' {
                    self.p += 1;
                    return Ok(Json::Objeto(o));
                }
                loop {
                    self.blancos();
                    let k = self.cadena()?;
                    self.blancos();
                    self.p += 1;
                    o.push((k, self.valor()?));
                    self.blancos();
                    self.p += 1;
                    if self.s[self.p - 1] == b'}' {
                        break;
                    }
                }
                Json::Objeto(o)
            }
            b'[' => {
                self.p += 1;
                let mut l = Vec::new();
                self.blancos();
                if self.s[self.p] == b']' {
                    self.p += 1;
                    return Ok(Json::Lista(l));
                }
                loop {
                    l.push(self.valor()?);
                    self.blancos();
                    self.p += 1;
                    if self.s[self.p - 1] == b']' {
                        break;
                    }
                }
                Json::Lista(l)
            }
            b'"' => Json::Texto(self.cadena()?),
            b't' => {
                self.p += 4;
                Json::Bool(true)
            }
            b'f' => {
                self.p += 5;
                Json::Bool(false)
            }
            b'n' => {
                self.p += 4;
                Json::Nulo
            }
            _ => {
                let ini = self.p;
                while self.p < self.s.len() && (self.s[self.p].is_ascii_digit() || b"+-.eE".contains(&self.s[self.p])) {
                    self.p += 1;
                }
                let t = std::str::from_utf8(&self.s[ini..self.p]).unwrap_or("");
                let n: f64 = t.parse().map_err(|_| Error::from(format!("JSON dañado: número «{t}»")))?;
                Json::Num(n, !t.contains(['.', 'e', 'E']))
            }
        })
    }
}

pub fn leer_json(texto: &str) -> Result<Json, Error> {
    Lector { s: texto.as_bytes(), p: 0 }.valor()
}

/// repr() de Python: los dígitos más cortos que vuelven al mismo f64
pub fn numero_json(x: f64) -> String {
    if x.is_nan() {
        return "NaN".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "Infinity".into() } else { "-Infinity".into() };
    }
    let e = format!("{:e}", x.abs());
    let (mant, exp) = e.split_once('e').unwrap();
    let exp: i32 = exp.parse().unwrap();
    let dig: String = mant.chars().filter(|c| *c != '.').collect();
    let out = if (-4..16).contains(&exp) {
        if exp < 0 {
            format!("0.{}{}", "0".repeat((-exp - 1) as usize), dig)
        } else if dig.len() as i32 <= exp + 1 {
            format!("{}{}.0", dig, "0".repeat((exp + 1) as usize - dig.len()))
        } else {
            format!("{}.{}", &dig[..(exp + 1) as usize], &dig[(exp + 1) as usize..])
        }
    } else {
        let m = if dig.len() > 1 { format!("{}.{}", &dig[..1], &dig[1..]) } else { dig.clone() };
        format!("{}e{}{:02}", m, if exp < 0 { '-' } else { '+' }, exp.abs())
    };
    if x.is_sign_negative() { format!("-{out}") } else { out }
}

pub fn texto_json(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn escribir_valor(o: &mut String, j: &Json, nivel: usize) {
    let sangria = |o: &mut String, n: usize| {
        o.push('\n');
        o.push_str(&" ".repeat(n));
    };
    match j {
        Json::Nulo => o.push_str("null"),
        Json::Bool(b) => o.push_str(if *b { "true" } else { "false" }),
        Json::Num(n, true) => o.push_str(&format!("{}", *n as i64)),
        Json::Num(n, false) => o.push_str(&numero_json(*n)),
        Json::Texto(s) => o.push_str(&texto_json(s)),
        Json::Lista(l) if l.is_empty() => o.push_str("[]"),
        Json::Objeto(l) if l.is_empty() => o.push_str("{}"),
        Json::Lista(l) => {
            o.push('[');
            for (i, v) in l.iter().enumerate() {
                if i > 0 {
                    o.push(',');
                }
                sangria(o, nivel + 1);
                escribir_valor(o, v, nivel + 1);
            }
            sangria(o, nivel);
            o.push(']');
        }
        Json::Objeto(l) => {
            o.push('{');
            for (i, (k, v)) in l.iter().enumerate() {
                if i > 0 {
                    o.push(',');
                }
                sangria(o, nivel + 1);
                o.push_str(&texto_json(k));
                o.push_str(": ");
                escribir_valor(o, v, nivel + 1);
            }
            sangria(o, nivel);
            o.push('}');
        }
    }
}

/// como json.dumps(indent=1)
pub fn json_a_texto(j: &Json) -> String {
    let mut o = String::new();
    escribir_valor(&mut o, j, 0);
    o
}
