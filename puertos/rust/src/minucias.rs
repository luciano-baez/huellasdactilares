// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

//! Minucias (minucias.py) y puntos singulares con la clasificación (singulares.py).
use crate::etapas::{lejos_del_borde, promedio};
use crate::{pymod, redondear, Candidata, Grilla, Mapa, Mascara, Minucia, Singular};
use std::collections::HashMap;
use std::f64::consts::PI;

type Punto = (i64, i64); // (y, x)
const V8: [(i64, i64); 8] = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)];
const DOS_PI: f64 = 2.0 * PI;

#[derive(PartialEq, Clone, Copy)]
enum Fin {
    Fin,
    Terminacion,
    Bifurcacion,
    Sigue,
}

struct Esqueleto<'a> {
    esq: &'a Mascara,
    cn: Vec<u8>,
}

impl<'a> Esqueleto<'a> {
    fn new(esq: &'a Mascara) -> Self {
        let mut e = Esqueleto { esq, cn: vec![0; esq.v.len()] };
        for y in 0..esq.h as i64 {
            for x in 0..esq.w as i64 {
                if !e.en(y, x) {
                    continue;
                }
                let s: i32 = (0..8)
                    .map(|i| {
                        let (a, b) = (V8[i], V8[(i + 1) % 8]);
                        (e.en(y + a.0, x + a.1) as i32 - e.en(y + b.0, x + b.1) as i32).abs()
                    })
                    .sum();
                e.cn[(y * esq.w as i64 + x) as usize] = (s / 2) as u8;
            }
        }
        e
    }

    fn en(&self, y: i64, x: i64) -> bool {
        y >= 0 && y < self.esq.h as i64 && x >= 0 && x < self.esq.w as i64 && self.esq.v[(y * self.esq.w as i64 + x) as usize]
    }

    fn cn(&self, y: i64, x: i64) -> u8 {
        self.cn[(y * self.esq.w as i64 + x) as usize]
    }

    fn vecinos(&self, y: i64, x: i64) -> Vec<Punto> {
        V8.iter().map(|d| (y + d.0, x + d.1)).filter(|&(yy, xx)| self.en(yy, xx)).collect()
    }

    /// sigue la cresta desde (y, x) hasta `largo` píxeles o hasta otra minucia
    fn trazar(&self, y: i64, x: i64, desde: Option<Punto>, largo: usize) -> (Vec<Punto>, Fin) {
        let mut camino = Vec::new();
        let mut visto: Vec<Punto> = vec![(y, x)];
        fn agregar(v: &mut Vec<Punto>, p: Punto) {
            if !v.contains(&p) {
                v.push(p);
            }
        }
        if let Some(d) = desde {
            camino.push(d);
            agregar(&mut visto, d);
            for p in self.vecinos(d.0, d.1) {
                agregar(&mut visto, p);
            }
        }
        camino.push((y, x));
        let (mut cy, mut cx) = (y, x);
        for _ in 0..largo {
            let mut sig: Vec<Punto> = self.vecinos(cy, cx).into_iter().filter(|p| !visto.contains(p)).collect();
            if sig.is_empty() {
                return (camino, Fin::Fin);
            }
            sig.sort_by_key(|p| (p.0 - cy).abs() + (p.1 - cx).abs()); // estable
            for p in self.vecinos(cy, cx) {
                agregar(&mut visto, p);
            }
            (cy, cx) = sig[0];
            camino.push((cy, cx));
            match self.cn(cy, cx) {
                1 => return (camino, Fin::Terminacion),
                c if c >= 3 => return (camino, Fin::Bifurcacion),
                _ => {}
            }
        }
        (camino, Fin::Sigue)
    }

    fn inicios_de_rama(&self, y: i64, x: i64) -> Vec<Punto> {
        let anillo: Vec<Punto> = V8.iter().map(|d| (y + d.0, x + d.1)).collect();
        let val: Vec<bool> = anillo.iter().map(|&(yy, xx)| self.en(yy, xx)).collect();
        if val.iter().all(|&v| v) || !val.iter().any(|&v| v) {
            return vec![];
        }
        let k0 = val.iter().position(|&v| !v).unwrap();
        let (mut tramos, mut actual): (Vec<Vec<usize>>, Vec<usize>) = (vec![], vec![]);
        for k in 0..8 {
            let i = (k0 + 1 + k) % 8;
            if val[i] {
                actual.push(i);
            } else if !actual.is_empty() {
                tramos.push(std::mem::take(&mut actual));
            }
        }
        if !actual.is_empty() {
            tramos.push(actual);
        }
        tramos.iter().map(|t| anillo[*t.iter().find(|&&i| i % 2 == 0).unwrap_or(&t[0])]).collect()
    }
}

fn angulo(hacia: Punto, desde: Punto) -> f64 {
    pymod(((hacia.0 - desde.0) as f64).atan2((hacia.1 - desde.1) as f64), DOS_PI)
}

fn direccion(e: &Esqueleto, c: &Candidata, largo: usize, theta: &Mapa) -> Option<f64> {
    let (y, x) = (c.y, c.x);
    let mut bruta = None;
    let mut votos = Vec::new();
    if c.tipo == "terminacion" {
        let (cam, _) = e.trazar(y, x, None, largo);
        if cam.len() <= 2 {
            return None;
        }
        bruta = Some(angulo((y, x), *cam.last().unwrap()));
    } else {
        let ramas: Vec<f64> = e
            .inicios_de_rama(y, x)
            .into_iter()
            .map(|p| angulo(*e.trazar(p.0, p.1, Some((y, x)), largo).0.last().unwrap(), (y, x)))
            .collect();
        if ramas.len() != 3 {
            return None;
        }
        let sx: f64 = ramas.iter().map(|a| a.cos()).sum();
        let sy: f64 = ramas.iter().map(|a| a.sin()).sum();
        if sx.hypot(sy) >= 0.2 {
            bruta = Some(pymod(sy.atan2(sx), DOS_PI));
        }
        votos = ramas;
    }
    let eje = theta.v[(y * theta.w as i64 + x) as usize];
    let op = [pymod(eje, DOS_PI), pymod(eje + PI, DOS_PI)];
    if !votos.is_empty() {
        let lado: Vec<usize> = op.iter().map(|o| votos.iter().filter(|r| (*r - o).cos() > 0.0).count()).collect();
        if lado[0] != lado[1] {
            return Some(if lado[0] > lado[1] { op[0] } else { op[1] });
        }
    }
    let b = bruta?;
    let dif: Vec<f64> = op.iter().map(|o| (pymod(b - o + PI, DOS_PI) - PI).abs()).collect();
    Some(if dif[0] <= dif[1] { op[0] } else { op[1] })
}

pub fn extraer(esq: &Mascara, masc: &Mascara, calidad: &Mapa, theta: &Mapa) -> (Vec<Minucia>, Vec<Candidata>) {
    let (margen, largo_rama, largo_direccion, distancia_corte, tolerancia_corte) = (8, 12, 10, 10.0, 45.0f64);
    let e = Esqueleto::new(esq);
    let mut cand: Vec<Candidata> = Vec::new();
    for (tipo, cn) in [("terminacion", 1), ("bifurcacion", 3)] {
        for y in 0..esq.h as i64 {
            for x in 0..esq.w as i64 {
                if e.en(y, x) && e.cn(y, x) == cn {
                    cand.push(Candidata { x, y, tipo: tipo.into(), angulo: None, motivo: None, calidad: 1.0 });
                }
            }
        }
    }
    cand.sort_by_key(|c| (c.y, c.x));
    for k in 0..cand.len() {
        cand[k].angulo = direccion(&e, &cand[k], largo_direccion, theta);
    }
    // limpieza (calidad_zona = 0: la zona útil es la máscara)
    let lejos = lejos_del_borde(masc, margen);
    let pos: HashMap<Punto, usize> = cand.iter().enumerate().map(|(k, c)| ((c.y, c.x), k)).collect();
    for c in cand.iter_mut() {
        c.motivo = if lejos.v[(c.y * esq.w as i64 + c.x) as usize] { None } else { Some("borde") };
        if c.motivo.is_none() && c.angulo.is_none() {
            c.motivo = Some("sin_direccion");
        }
    }
    for k in 0..cand.len() {
        // espolones e islotes
        if cand[k].motivo.is_some() || cand[k].tipo != "terminacion" {
            continue;
        }
        let (cam, fin) = e.trazar(cand[k].y, cand[k].x, None, largo_rama);
        if let (Fin::Bifurcacion | Fin::Terminacion, Some(&o)) = (fin, pos.get(cam.last().unwrap())) {
            let motivo = if fin == Fin::Bifurcacion { "espolon" } else { "islote" };
            cand[k].motivo = Some(motivo);
            if cand[o].motivo.is_none() {
                cand[o].motivo = Some(motivo);
            }
        }
    }
    for k in 0..cand.len() {
        // puentes
        if cand[k].motivo.is_some() || cand[k].tipo != "bifurcacion" {
            continue;
        }
        let yo = (cand[k].y, cand[k].x);
        for p in e.vecinos(yo.0, yo.1) {
            let (cam, fin) = e.trazar(p.0, p.1, Some(yo), largo_rama);
            let ultimo = *cam.last().unwrap();
            if fin == Fin::Bifurcacion && ultimo != yo {
                if let Some(&o) = pos.get(&ultimo) {
                    if cand[o].motivo.is_none() {
                        cand[k].motivo = Some("puente");
                        cand[o].motivo = Some("puente");
                        break;
                    }
                }
            }
        }
    }
    // cortes: dos terminaciones cercanas y enfrentadas
    let term: Vec<usize> = (0..cand.len()).filter(|&k| cand[k].motivo.is_none() && cand[k].tipo == "terminacion").collect();
    let tol = tolerancia_corte.to_radians();
    for (i, &a) in term.iter().enumerate() {
        for &b in &term[i + 1..] {
            if cand[a].motivo.is_some() || cand[b].motivo.is_some() {
                continue;
            }
            if ((cand[a].y - cand[b].y) as f64).hypot((cand[a].x - cand[b].x) as f64) > distancia_corte {
                continue;
            }
            if (pymod(cand[a].angulo.unwrap() - cand[b].angulo.unwrap(), DOS_PI) - PI).abs() < tol {
                cand[a].motivo = Some("corte");
                cand[b].motivo = Some("corte");
            }
        }
    }
    let mut finales = Vec::new();
    for c in cand.iter_mut() {
        c.calidad = redondear(calidad.v[(c.y * esq.w as i64 + c.x) as usize], 3);
        if c.motivo.is_none() {
            finales.push(Minucia { x: c.x, y: c.y, angulo: pymod(c.angulo.unwrap(), DOS_PI), tipo: c.tipo.clone(), calidad: c.calidad });
        }
    }
    (finales, cand)
}

// ------------------------------------------------------------------ puntos singulares
pub fn singulares(theta: &Mapa, masc: &Mascara) -> Vec<Singular> {
    let (paso, distancia) = (6usize, 20.0f64);
    let (h, w) = (theta.h, theta.w);
    let c2 = Grilla { h, w, v: theta.v.iter().map(|t| (2.0 * t).cos()).collect() };
    let s2 = Grilla { h, w, v: theta.v.iter().map(|t| (2.0 * t).sin()).collect() };
    let (c, s) = (promedio(&c2, paso / 2), promedio(&s2, paso / 2));
    let th: Vec<f64> = (0..h * w)
        .map(|k| {
            let a = (0.5 * s.v[k].atan2(c.v[k])) % PI;
            if a < 0.0 { a + PI } else { a }
        })
        .collect();
    let dentro = lejos_del_borde(masc, 2 * paso);
    const ANILLO: [(i64, i64); 8] = [(-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1)];
    let mut pc: Vec<(i64, i64, i64)> = Vec::new();
    let p = paso as i64;
    let mut y = 2 * p;
    while y < h as i64 - 2 * p {
        let mut x = 2 * p;
        while x < w as i64 - 2 * p {
            if dentro.v[(y * w as i64 + x) as usize] {
                let angs: Vec<f64> = ANILLO.iter().map(|d| th[((y + d.0 * p) * w as i64 + x + d.1 * p) as usize]).collect();
                let mut tot = 0.0;
                for k in 0..8 {
                    tot += pymod(angs[(k + 1) % 8] - angs[k] + PI / 2.0, PI) - PI / 2.0;
                }
                pc.push((y, x, (tot * (180.0 / PI)).round_ties_even() as i64));
            }
            x += p;
        }
        y += p;
    }
    let agrupar = |valor: i64| -> Vec<(f64, f64)> {
        let mut grupos: Vec<[f64; 3]> = Vec::new();
        for &(y, x, v) in &pc {
            if (v - valor).abs() >= 30 {
                continue;
            }
            let (y, x) = (y as f64, x as f64);
            match grupos.iter_mut().find(|g| (g[0] / g[2] - y).hypot(g[1] / g[2] - x) < distancia) {
                Some(g) => {
                    g[0] += y;
                    g[1] += x;
                    g[2] += 1.0;
                }
                None => grupos.push([y, x, 1.0]),
            }
        }
        grupos.iter().filter(|g| g[2] >= 2.0).map(|g| (g[0] / g[2], g[1] / g[2])).collect()
    };
    let mut res: Vec<Singular> = agrupar(180).into_iter().map(|(y, x)| Singular { tipo: "nucleo".into(), x, y }).collect();
    res.extend(agrupar(-180).into_iter().map(|(y, x)| Singular { tipo: "delta".into(), x, y }));
    res
}

pub fn clasificar(sing: &[Singular]) -> String {
    let nuc: Vec<&Singular> = sing.iter().filter(|s| s.tipo == "nucleo").collect();
    let del: Vec<&Singular> = sing.iter().filter(|s| s.tipo != "nucleo").collect();
    if nuc.len() >= 2 || del.len() >= 2 {
        "verticilo"
    } else if nuc.len() == 1 && del.len() == 1 {
        if del[0].x > nuc[0].x { "presilla_interna" } else { "presilla_externa" }
    } else if nuc.is_empty() && del.is_empty() {
        "arco"
    } else {
        "desconocida"
    }
    .into()
}
