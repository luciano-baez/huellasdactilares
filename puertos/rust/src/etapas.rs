// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

//! Filtros (filtros.py) y etapas de la cadena: segmentación, normalización, orientación, frecuencia, calidad,
//! realce, binarización y adelgazamiento. Mismo orden de operaciones que numpy donde decide un umbral.
use crate::{producto, suma_np, Grilla, Mapa, Mascara};
use std::f64::consts::PI;

// ------------------------------------------------------------------ filtros
pub fn promedio(a: &Mapa, r: usize) -> Mapa {
    if r == 0 {
        return a.clone();
    }
    let (h, w) = (a.h, a.w);
    let p = r + 1;
    let (hh, ww, n) = (h + 2 * p, w + 2 * p, 2 * r + 1);
    // columnas de la imagen extendida por los bordes (np.pad mode="edge")
    let col: Vec<usize> = (0..ww).map(|x| (x as isize - p as isize).clamp(0, w as isize - 1) as usize).collect();
    let mut c = vec![0.0; hh * ww];
    for (y, fila) in c.chunks_exact_mut(ww).enumerate() {
        let yy = (y as isize - p as isize).clamp(0, h as isize - 1) as usize;
        let origen = &a.v[yy * w..(yy + 1) * w];
        for (v, &x) in fila.iter_mut().zip(&col) {
            *v = origen[x];
        }
    }
    for y in 1..hh {
        let (antes, resto) = c.split_at_mut(y * ww);
        for (v, &u) in resto[..ww].iter_mut().zip(&antes[(y - 1) * ww..]) {
            *v += u;
        }
    }
    for fila in c.chunks_exact_mut(ww) {
        for x in 1..ww {
            fila[x] += fila[x - 1];
        }
    }
    let nn = (n * n) as f64;
    let mut out = Grilla::new(h, w, 0.0);
    for (y, fila) in out.v.chunks_exact_mut(w).enumerate() {
        let (f0, f1) = (&c[y * ww..(y + 1) * ww], &c[(y + n) * ww..(y + n + 1) * ww]);
        for (x, v) in fila.iter_mut().enumerate() {
            *v = (f1[x + n] - f0[x + n] - f1[x] + f0[x]) / nn;
        }
    }
    out
}

pub fn promedio_m(a: &Mascara, r: usize) -> Mapa {
    promedio(&Grilla { h: a.h, w: a.w, v: a.v.iter().map(|&b| b as u8 as f64).collect() }, r)
}

fn nucleo_gauss(sigma: f64) -> Vec<f64> {
    let r = 1.max((3.0 * sigma).ceil() as i64);
    let mut k: Vec<f64> = (-r..=r).map(|i| (-((i * i) as f64) / (2.0 * sigma * sigma)).exp()).collect();
    let s = suma_np(&k, k.len(), 1);
    k.iter_mut().for_each(|x| *x /= s);
    k
}

pub fn gauss(a: &Mapa, sigma: f64) -> Mapa {
    if sigma <= 0.0 {
        return a.clone();
    }
    let k = nucleo_gauss(sigma);
    let r = (k.len() / 2) as isize;
    let (h, w) = (a.h as isize, a.w as isize);
    let mut v = Grilla::new(a.h, a.w, 0.0);
    let mut out = Grilla::new(a.h, a.w, 0.0);
    for y in 0..h {
        for x in 0..w {
            let mut s = 0.0;
            for i in -r..=r {
                s += a.v[((y + i).clamp(0, h - 1) * w + x) as usize] * k[(i + r) as usize];
            }
            v.v[(y * w + x) as usize] = s;
        }
    }
    for y in 0..h {
        for x in 0..w {
            let mut s = 0.0;
            for i in -r..=r {
                s += v.v[(y * w + (x + i).clamp(0, w - 1)) as usize] * k[(i + r) as usize];
            }
            out.v[(y * w + x) as usize] = s;
        }
    }
    out
}

pub fn lejos_del_borde(m: &Mascara, margen: usize) -> Mascara {
    if margen == 0 {
        return m.clone();
    }
    let (h, w) = (m.h, m.w);
    let mut v = Grilla::new(h, w, false);
    let mut out = Grilla::new(h, w, false);
    for x in 0..w {
        for y in 0..h {
            v.v[y * w + x] = y >= margen && y + margen < h && (y - margen..=y + margen).all(|yy| m.v[yy * w + x]);
        }
    }
    for y in 0..h {
        for x in 0..w {
            out.v[y * w + x] = x >= margen && x + margen < w && (x - margen..=x + margen).all(|xx| v.v[y * w + xx]);
        }
    }
    out
}

pub fn componentes(m: &Mascara) -> (Grilla<usize>, Vec<usize>) {
    let (h, w) = (m.h, m.w);
    let mut et = Grilla::new(h, w, 0usize);
    let mut tam = vec![0usize];
    let mut n = 0;
    let mut pila: Vec<(usize, usize)> = Vec::new();
    for y0 in 0..h {
        for x0 in 0..w {
            if !m.v[y0 * w + x0] || et.v[y0 * w + x0] != 0 {
                continue;
            }
            n += 1;
            et.v[y0 * w + x0] = n;
            pila.clear();
            pila.push((y0, x0));
            let mut t = 0;
            while let Some((y, x)) = pila.pop() {
                t += 1;
                let vec = [(y as isize + 1, x as isize), (y as isize - 1, x as isize), (y as isize, x as isize + 1), (y as isize, x as isize - 1)];
                for (yy, xx) in vec {
                    if yy >= 0 && yy < h as isize && xx >= 0 && xx < w as isize {
                        let k = yy as usize * w + xx as usize;
                        if m.v[k] && et.v[k] == 0 {
                            et.v[k] = n;
                            pila.push((yy as usize, xx as usize));
                        }
                    }
                }
            }
            tam.push(t);
        }
    }
    (et, tam)
}

/// np.percentile con interpolación lineal (la de numpy: _lerp); selección en lugar de ordenar todo
fn percentil(v: &[f64], q: f64) -> f64 {
    let mut v = v.to_vec();
    let idx = q / 100.0 * (v.len() - 1) as f64;
    let lo = idx.floor() as usize;
    let (_, &mut a, resto) = v.select_nth_unstable_by(lo, f64::total_cmp);
    let b = resto.iter().copied().fold(f64::INFINITY, f64::min);
    let b = if b.is_finite() { b } else { a };
    let (t, d) = (idx - lo as f64, b - a);
    if t >= 0.5 { b - d * (1.0 - t) } else { a + d * t }
}

// ------------------------------------------------------------------ segmentación
pub fn segmentar(img: &Mapa) -> Mascara {
    let (radio, factor, suavizado, bloque) = (8, 0.35, 10, 8);
    let (h, w) = (img.h, img.w);
    let cuad = Grilla { h, w, v: img.v.iter().map(|x| x * x).collect() };
    let (m1, m2) = (promedio(img, radio), promedio(&cuad, radio));
    let dev: Vec<f64> = (0..h * w).map(|k| (m2.v[k] - m1.v[k] * m1.v[k]).max(0.0).sqrt()).collect();
    let umbral = factor * percentil(&dev, 95.0);
    let m0 = Grilla { h, w, v: dev.iter().map(|&d| d > umbral).collect() };
    let pm = promedio_m(&m0, suavizado);
    let m = Grilla { h, w, v: pm.v.iter().map(|&x| x > 0.5).collect::<Vec<bool>>() };
    // región conexa más grande, sobre celdas de `bloque` píxeles
    let (hb, wb) = ((h + bloque - 1) / bloque, (w + bloque - 1) / bloque);
    let mut celdas = Grilla::new(hb, wb, false);
    for by in 0..hb {
        for bx in 0..wb {
            let mut c = 0;
            for y in by * bloque..h.min((by + 1) * bloque) {
                for x in bx * bloque..w.min((bx + 1) * bloque) {
                    c += m.v[y * w + x] as usize;
                }
            }
            celdas.v[by * wb + bx] = 2 * c > bloque * bloque;
        }
    }
    let (et, tam) = componentes(&celdas);
    if tam.len() <= 1 {
        return Grilla::new(h, w, false);
    }
    let mut elegida = 1;
    for k in 2..tam.len() {
        if tam[k] > tam[elegida] {
            elegida = k;
        }
    }
    let mayor = Grilla { h: hb, w: wb, v: et.v.iter().map(|&e| e == elegida).collect::<Vec<bool>>() };
    let fuera = Grilla { h: hb, w: wb, v: mayor.v.iter().map(|&b| !b).collect::<Vec<bool>>() };
    // agujeros: regiones de fondo que no tocan el borde
    let (fondo, tf) = componentes(&fuera);
    let mut toca = vec![false; tf.len()];
    for by in 0..hb {
        toca[fondo.v[by * wb]] = true;
        toca[fondo.v[by * wb + wb - 1]] = true;
    }
    for bx in 0..wb {
        toca[fondo.v[bx]] = true;
        toca[fondo.v[(hb - 1) * wb + bx]] = true;
    }
    let mut grande = Grilla::new(h, w, false);
    let mut agujero = Grilla::new(h, w, false);
    for y in 0..h {
        for x in 0..w {
            let k = (y / bloque) * wb + x / bloque;
            grande.v[y * w + x] = mayor.v[k];
            agujero.v[y * w + x] = fondo.v[k] > 0 && !toca[fondo.v[k]];
        }
    }
    let cerca = promedio_m(&grande, bloque);
    let fin = Grilla { h, w, v: (0..h * w).map(|k| (m.v[k] && cerca.v[k] > 0.0) || agujero.v[k]).collect::<Vec<bool>>() };
    let pf = promedio_m(&fin, 3);
    Grilla { h, w, v: pf.v.iter().map(|&x| x > 0.5).collect() }
}

// ------------------------------------------------------------------ normalización
pub fn normalizar(img: &Mapa, masc: &Mascara) -> Mapa {
    let cuad = Grilla { h: img.h, w: img.w, v: img.v.iter().map(|x| x * x).collect() };
    let (m, m2) = (promedio(img, 10), promedio(&cuad, 10));
    let v = (0..img.v.len())
        .map(|k| {
            let s = (m2.v[k] - m.v[k] * m.v[k]).max(1e-6).sqrt();
            if masc.v[k] { -(img.v[k] - m.v[k]) / s } else { 0.0 }
        })
        .collect();
    Grilla { h: img.h, w: img.w, v }
}

// ------------------------------------------------------------------ orientación
fn np_mod(a: f64, m: f64) -> f64 {
    let r = a % m;
    if r != 0.0 {
        if (m < 0.0) != (r < 0.0) { r + m } else { r }
    } else {
        0.0f64.copysign(m)
    }
}

/// Devuelve (theta en [0, π), coherencia en [0, 1]).
pub fn orientacion(norm: &Mapa, masc: &Mascara) -> (Mapa, Mapa) {
    let (h, w) = (norm.h, norm.w);
    let g = gauss(norm, 1.0);
    let at = |y: usize, x: usize| g.v[y * w + x];
    let mut gx = Grilla::new(h, w, 0.0);
    let mut gy = Grilla::new(h, w, 0.0);
    for y in 0..h {
        for x in 0..w {
            gy.v[y * w + x] = if y == 0 { at(1, x) - at(0, x) } else if y == h - 1 { at(h - 1, x) - at(h - 2, x) } else { (at(y + 1, x) - at(y - 1, x)) / 2.0 };
            gx.v[y * w + x] = if x == 0 { at(y, 1) - at(y, 0) } else if x == w - 1 { at(y, w - 1) - at(y, w - 2) } else { (at(y, x + 1) - at(y, x - 1)) / 2.0 };
        }
    }
    let n = h * w;
    let prod = |f: &dyn Fn(usize) -> f64| Grilla { h, w, v: (0..n).map(f).collect::<Vec<f64>>() };
    let gxx = promedio(&prod(&|k| gx.v[k] * gx.v[k]), 9);
    let gyy = promedio(&prod(&|k| gy.v[k] * gy.v[k]), 9);
    let gxy = promedio(&prod(&|k| gx.v[k] * gy.v[k]), 9);
    let c = prod(&|k| gxx.v[k] - gyy.v[k]);
    let s = prod(&|k| 2.0 * gxy.v[k]);
    let coher = prod(&|k| {
        let co = (c.v[k] * c.v[k] + s.v[k] * s.v[k]).sqrt() / (gxx.v[k] + gyy.v[k] + 1e-9);
        co.clamp(0.0, 1.0) * if masc.v[k] { 1.0 } else { 0.0 }
    });
    let (c, s) = (promedio(&c, 12), promedio(&s, 12));
    let theta = prod(&|k| np_mod(0.5 * s.v[k].atan2(c.v[k]) + PI / 2.0, PI));
    (theta, coher)
}

// ------------------------------------------------------------------ frecuencia
pub fn frecuencia(norm: &Mapa, theta: &Mapa, masc: &Mascara) -> Mapa {
    let (bloque, largo, ancho, pmin, pmax, sigma) = (12usize, 32usize, 16usize, 5usize, 18usize, 18.0f64);
    let (h, w) = (norm.h, norm.w);
    let mut centros = Vec::new();
    for y in (bloque / 2..h).step_by(bloque) {
        for x in (bloque / 2..w).step_by(bloque) {
            if masc.v[y * w + x] {
                centros.push((y, x));
            }
        }
    }
    let medio = (pmin + pmax) as f64 / 2.0;
    if centros.is_empty() {
        return Grilla::new(h, w, medio);
    }
    let (mut validos, mut per) = (Vec::new(), Vec::new());
    let (mut fila, mut f, mut ac, mut prod) = (vec![0.0; ancho], vec![0.0; largo], vec![0.0; largo], vec![0.0; largo]);
    for &(yc, xc) in &centros {
        let t = theta.v[yc * w + xc];
        let (ux, uy, vx, vy) = (t.cos(), t.sin(), -t.sin(), t.cos());
        // firma x: promedio a lo largo de la cresta para cada posición sobre la perpendicular
        for i in 0..largo {
            let k = i as f64 - largo as f64 / 2.0;
            for j in 0..ancho {
                let d = j as f64 - ancho as f64 / 2.0;
                let py = (yc as f64 + k * vy + d * uy).round_ties_even() as i64;
                let px = (xc as f64 + k * vx + d * ux).round_ties_even() as i64;
                fila[j] = if py >= 0 && py < h as i64 && px >= 0 && px < w as i64 { norm.v[py as usize * w + px as usize] } else { 0.0 };
            }
            f[i] = suma_np(&fila, ancho, 1) / ancho as f64;
        }
        let mf = suma_np(&f, largo, 1) / largo as f64;
        f.iter_mut().for_each(|v| *v -= mf);
        for p in 0..largo {
            for i in 0..largo - p {
                prod[i] = f[i] * f[i + p];
            }
            ac[p] = suma_np(&prod, largo - p, 1);
        }
        let ok = ac[0] > 1e-9;
        let div = if ok { ac[0] } else { 1.0 };
        ac.iter_mut().for_each(|v| *v /= div);
        let (mut res, mut mejor) = (f64::NAN, 0.25);
        for p in pmin..pmax.min(largo - 2) {
            if ac[p] > ac[p - 1] && ac[p] >= ac[p + 1] && ac[p] > mejor && ok {
                res = p as f64;
                mejor = ac[p];
            }
        }
        if !res.is_nan() {
            validos.push((yc, xc));
            per.push(res);
        }
    }
    if per.is_empty() {
        return Grilla::new(h, w, medio);
    }
    let mut orden = per.clone();
    orden.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let n = orden.len();
    let mediana = if n % 2 == 1 { orden[n / 2] } else { (orden[n / 2 - 1] + orden[n / 2]) / 2.0 };
    // interpolación gaussiana sobre una grilla gruesa (paso 4) y después ampliada
    let (gh, gw) = ((h + 3) / 4, (w + 3) / 4);
    let (mut num, mut den) = (vec![0.0; gh * gw], vec![0.0; gh * gw]);
    let s2 = 2.0 * sigma * sigma;
    // la gaussiana es separable: exp(−(dy² + dx²)/s2) = exp(−dy²/s2)·exp(−dx²/s2)
    let (mut fy, mut fx) = (vec![0.0; gh], vec![0.0; gw]);
    for (c, &(yc, xc)) in validos.iter().enumerate() {
        for (i, f) in fy.iter_mut().enumerate() {
            let d = 4.0 * i as f64 - yc as f64;
            *f = (-(d * d) / s2).exp();
        }
        for (j, f) in fx.iter_mut().enumerate() {
            let d = 4.0 * j as f64 - xc as f64;
            *f = (-(d * d) / s2).exp();
        }
        for i in 0..gh {
            let (nf, df) = (&mut num[i * gw..(i + 1) * gw], &mut den[i * gw..(i + 1) * gw]);
            for j in 0..gw {
                let wg = fy[i] * fx[j];
                nf[j] += wg * per[c];
                df[j] += wg;
            }
        }
    }
    let mut out = Grilla::new(h, w, 0.0);
    for y in 0..h {
        for x in 0..w {
            let k = (y / 4) * gw + x / 4;
            out.v[y * w + x] = if den[k] > 1e-3 { num[k] / den[k].max(1e-9) } else { mediana };
        }
    }
    out
}

// ------------------------------------------------------------------ calidad
pub struct ResumenCalidad {
    pub global: i64,
    pub area: f64,
    pub coherencia_media: f64,
}

pub fn calidad(coher: &Mapa, masc: &Mascara) -> (Mapa, ResumenCalidad) {
    let mut q = promedio(coher, 6);
    let (mut qm, mut cm) = (Vec::new(), Vec::new());
    for k in 0..q.v.len() {
        q.v[k] = (q.v[k] / 0.6).clamp(0.0, 1.0) * if masc.v[k] { 1.0 } else { 0.0 };
        if masc.v[k] {
            qm.push(q.v[k]);
            cm.push(coher.v[k]);
        }
    }
    if qm.is_empty() {
        return (q, ResumenCalidad { global: 0, area: 0.0, coherencia_media: 0.0 });
    }
    let area = qm.len() as f64 / q.v.len() as f64;
    let media = |v: &[f64]| suma_np(v, v.len(), 1) / v.len() as f64;
    let global = (100.0 * media(&qm) * (area / 0.4).min(1.0)).round_ties_even() as i64;
    (q, ResumenCalidad { global, area, coherencia_media: media(&cm) })
}

// ------------------------------------------------------------------ realce (Gabor)
fn gabor(theta: f64, periodo: f64, tam: usize, sigma_relativo: f64) -> Vec<f64> {
    let s = periodo * sigma_relativo;
    let (st, ct) = (theta.sin(), theta.cos());
    let c = (tam / 2) as f64;
    let mut g = Vec::with_capacity(tam * tam);
    for i in 0..tam {
        for j in 0..tam {
            let (x, y) = (j as f64 - c, i as f64 - c);
            let a = -x * st + y * ct;
            g.push((-(x * x + y * y) / (2.0 * s * s)).exp() * (2.0 * PI * a / periodo).cos());
        }
    }
    let m = suma_np(&g, g.len(), 1) / g.len() as f64;
    g.iter_mut().for_each(|v| *v -= m);
    g
}

pub fn realzar(norm: &Mapa, theta: &Mapa, periodo: &Mapa, masc: &Mascara) -> Mapa {
    const BINS: usize = 16;
    const TAM: usize = 25;
    const PERIODOS: [f64; 9] = [5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 14.0];
    // núcleos invertidos: la convolución queda como correlación hacia adelante
    let banco: Vec<Vec<f64>> = PERIODOS
        .iter()
        .flat_map(|&p| {
            (0..BINS).map(move |k| {
                let mut g = gabor(k as f64 * PI / BINS as f64, p, TAM, 0.45);
                g.reverse();
                g
            })
        })
        .collect();
    let (h, w, c) = (norm.h, norm.w, TAM / 2);
    let ww = w + 2 * c;
    // la imagen con un marco de ceros (como el relleno de la convolución por FFT de Python)
    let mut pad = vec![0.0; (h + 2 * c) * ww];
    for y in 0..h {
        pad[(y + c) * ww + c..(y + c) * ww + c + w].copy_from_slice(&norm.v[y * w..(y + 1) * w]);
    }
    let mut out = Grilla::new(h, w, 0.0);
    for y in 0..h {
        for x in 0..w {
            let k0 = y * w + x;
            if !masc.v[k0] {
                continue;
            }
            let mut ip = 0;
            let mut mejor = f64::INFINITY;
            for (a, &p) in PERIODOS.iter().enumerate() {
                let d = (periodo.v[k0] - p).abs();
                if d < mejor {
                    mejor = d;
                    ip = a;
                }
            }
            let it = ((theta.v[k0] / PI * BINS as f64).round_ties_even() as i64).rem_euclid(BINS as i64) as usize;
            let k = &banco[ip * BINS + it];
            out.v[k0] = (0..TAM).map(|i| producto(&k[i * TAM..(i + 1) * TAM], &pad[(y + i) * ww + x..(y + i) * ww + x + TAM])).sum();
        }
    }
    out
}

pub fn binarizar(realzada: &Mapa, masc: &Mascara) -> Mascara {
    Grilla { h: masc.h, w: masc.w, v: (0..masc.v.len()).map(|k| realzada.v[k] > 0.0 && masc.v[k]).collect() }
}

// ------------------------------------------------------------------ adelgazamiento de Zhang y Suen
pub fn zhang_suen(entrada: &Mascara) -> Mascara {
    let mut b = entrada.clone();
    let (h, w) = (b.h as isize, b.w as isize);
    let mut borrar = Vec::new();
    loop {
        let mut cambio = false;
        for paso in 0..2 {
            borrar.clear();
            {
                let p = |y: isize, x: isize| -> i32 { (y >= 0 && y < h && x >= 0 && x < w && b.v[(y * w + x) as usize]) as i32 };
                for y in 0..h {
                    for x in 0..w {
                        if !b.v[(y * w + x) as usize] {
                            continue;
                        }
                        let q = [p(y - 1, x), p(y - 1, x + 1), p(y, x + 1), p(y + 1, x + 1), p(y + 1, x), p(y + 1, x - 1), p(y, x - 1), p(y - 1, x - 1), p(y - 1, x)];
                        let vecinos: i32 = q[..8].iter().sum();
                        let trans = (0..8).filter(|&i| q[i] == 0 && q[i + 1] == 1).count();
                        let (p2, p4, p6, p8) = (q[0], q[2], q[4], q[6]);
                        let c = if paso == 0 { p2 * p4 * p6 == 0 && p4 * p6 * p8 == 0 } else { p2 * p4 * p8 == 0 && p2 * p6 * p8 == 0 };
                        if (2..=6).contains(&vecinos) && trans == 1 && c {
                            borrar.push((y * w + x) as usize);
                        }
                    }
                }
            }
            for &k in &borrar {
                b.v[k] = false;
            }
            if !borrar.is_empty() {
                cambio = true;
            }
        }
        if !cambio {
            return b;
        }
    }
}
