// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

//! Minutia Cylinder-Code (mcc.py): cilindros, similitud local, asignación voraz y relajación LSS-R.
//! Parámetros: los de mcc.DEFECTO con los de [mcc] de la configuración por defecto (sigma_s = 9,333).
use crate::{dphi, producto, Minucia};
use std::f64::consts::PI;
use std::sync::OnceLock;

const R: f64 = 70.0;
const SIGMA_S: f64 = 9.333;
const SIGMA_D: f64 = 2.0 * PI / 9.0;
const MU_PSI: f64 = 0.01;
const TAU_PSI: f64 = 400.0;
const OMEGA: f64 = 50.0;
const MIN_VC: f64 = 0.75;
const MIN_ME: f64 = 0.60;
const DELTA_THETA: f64 = PI / 2.0;
const MU_P: f64 = 20.0;
const TAU_P: f64 = 0.4;
const W_R: f64 = 0.5;
const MU1: f64 = 5.0;
const TAU1: f64 = -8.0 / 5.0;
const MU2: f64 = PI / 12.0;
const TAU2: f64 = -30.0;
const MU3: f64 = PI / 12.0;
const TAU3: f64 = -30.0;
const NS: usize = 16;
const ND: usize = 6;
const MIN_M: usize = 2;
const MIN_NP: usize = 4;
const MAX_NP: usize = 12;
const N_REL: usize = 5;

fn sigmoide(v: f64, mu: f64, tau: f64) -> f64 {
    1.0 / (1.0 + (-tau * (v - mu)).clamp(-60.0, 60.0).exp())
}

/// Abramowitz y Stegun 7.1.26, igual que mcc._erf
fn erf_as(x: f64) -> f64 {
    let s = if x > 0.0 { 1.0 } else if x < 0.0 { -1.0 } else { 0.0 };
    let x = x.abs();
    let t = 1.0 / (1.0 + 0.3275911 * x);
    let y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * (-x * x).exp();
    s * y
}

/// cadena monótona de Andrew
fn envolvente(mut pts: Vec<[f64; 2]>) -> Vec<[f64; 2]> {
    pts.sort_by(|a, b| a.partial_cmp(b).unwrap());
    pts.dedup();
    if pts.len() < 3 {
        return pts;
    }
    let cruz = |o: &[f64; 2], a: &[f64; 2], b: &[f64; 2]| (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    let (mut inf, mut sup): (Vec<[f64; 2]>, Vec<[f64; 2]>) = (vec![], vec![]);
    for p in &pts {
        while inf.len() >= 2 && cruz(&inf[inf.len() - 2], &inf[inf.len() - 1], p) <= 0.0 {
            inf.pop();
        }
        inf.push(*p);
    }
    for p in pts.iter().rev() {
        while sup.len() >= 2 && cruz(&sup[sup.len() - 2], &sup[sup.len() - 1], p) <= 0.0 {
            sup.pop();
        }
        sup.push(*p);
    }
    inf.pop();
    sup.pop();
    inf.extend(sup);
    inf
}

struct Geometria {
    u: Vec<f64>,
    v: Vec<f64>,
    en_circulo: Vec<bool>,
    total: usize,
    phi: [f64; ND],
}

fn geo() -> &'static Geometria {
    static G: OnceLock<Geometria> = OnceLock::new();
    G.get_or_init(|| {
        let ds = 2.0 * R / NS as f64;
        let (mut u, mut v, mut en) = (vec![], vec![], vec![]);
        for i in 0..NS {
            for j in 0..NS {
                let (a, b) = ((i as f64 - (NS - 1) as f64 / 2.0) * ds, (j as f64 - (NS - 1) as f64 / 2.0) * ds);
                u.push(a);
                v.push(b);
                en.push(a.hypot(b) <= R);
            }
        }
        let total = en.iter().filter(|&&b| b).count();
        let mut phi = [0.0; ND];
        for (k, p) in phi.iter_mut().enumerate() {
            *p = -PI + (k as f64 + 0.5) * (2.0 * PI / ND as f64);
        }
        Geometria { u, v, en_circulo: en, total, phi }
    })
}

pub struct Cilindros {
    pub n: usize,
    pub celdas: usize,
    pub valores: Vec<f64>,
    pub validas: Vec<bool>,
    pub valido: Vec<bool>,
    pub minucias: Vec<[f64; 3]>,
    // para comparar rápido: validez de las NS·NS celdas espaciales en bits, la misma validez como 0/1
    // y la suma de los cuadrados de los ND valores de cada celda espacial
    pub bits: Vec<u64>,
    pub valida01: Vec<f64>,
    pub cuad: Vec<f64>,
}

pub fn cilindros(m: &[Minucia]) -> Cilindros {
    let g = geo();
    let (n, nc) = (m.len(), NS * NS);
    let celdas = nc * ND;
    let mut c = Cilindros {
        n,
        celdas,
        valores: vec![0.0; n * celdas],
        validas: vec![false; n * celdas],
        valido: vec![false; n],
        minucias: m.iter().map(|q| [q.x as f64, q.y as f64, q.angulo]).collect(),
        bits: vec![0; n * 4],
        valida01: vec![0.0; n * nc],
        cuad: vec![0.0; n * nc],
    };
    let casco = if n >= 3 { envolvente(c.minucias.iter().map(|q| [q[0], q[1]]).collect()) } else { vec![] };
    // lados del casco: a, b − a y largo, para la distancia con signo
    let lados: Vec<[f64; 5]> = if casco.len() >= 3 {
        (0..casco.len())
            .map(|k| {
                let (a, b) = (casco[k], casco[(k + 1) % casco.len()]);
                let (abx, aby) = (b[0] - a[0], b[1] - a[1]);
                [a[0], a[1], abx, aby, abx.hypot(aby) + 1e-9]
            })
            .collect()
    } else {
        vec![]
    };
    let dd = 2.0 * PI / ND as f64;
    let norm_s = 1.0 / (SIGMA_S * (2.0 * PI).sqrt());
    let kd = 1.0 / (SIGMA_D * 2f64.sqrt());
    let (mut val, mut px, mut py) = (vec![false; nc], vec![0.0; nc], vec![0.0; nc]);
    for mi in 0..n {
        let [x, y, t] = c.minucias[mi];
        let (co, si) = (t.cos(), t.sin());
        let mut validas = 0;
        for q in 0..nc {
            px[q] = x + co * g.u[q] - si * g.v[q];
            py[q] = y + si * g.u[q] + co * g.v[q];
            let ok = g.en_circulo[q] && lados.iter().all(|l| (l[2] * (py[q] - l[1]) - l[3] * (px[q] - l[0])) / l[4] >= -OMEGA);
            val[q] = ok;
            validas += ok as usize;
            for k in 0..ND {
                c.validas[mi * celdas + q * ND + k] = ok;
            }
            if ok {
                c.bits[mi * 4 + q / 64] |= 1u64 << (q % 64);
                c.valida01[mi * nc + q] = 1.0;
            }
        }
        let vec: Vec<usize> = (0..n).filter(|&j| j != mi && (c.minucias[j][0] - x).hypot(c.minucias[j][1] - y) <= R + 3.0 * SIGMA_S).collect();
        if (validas as f64) < MIN_VC * g.total as f64 || vec.len() < MIN_M {
            continue;
        }
        c.valido[mi] = true;
        // contribución direccional de cada vecina en cada celda de dirección
        let mut cd = vec![0.0; vec.len() * ND];
        for (j, &vj) in vec.iter().enumerate() {
            let rel = dphi(t - c.minucias[vj][2]);
            for k in 0..ND {
                let alfa = dphi(g.phi[k] - rel);
                cd[j * ND + k] = 0.5 * (erf_as((alfa + dd / 2.0) * kd) - erf_as((alfa - dd / 2.0) * kd));
            }
        }
        for q in 0..nc {
            if !val[q] {
                continue;
            }
            let mut suma = [0.0; ND];
            for (j, &vj) in vec.iter().enumerate() {
                let d = (px[q] - c.minucias[vj][0]).hypot(py[q] - c.minucias[vj][1]);
                if d > 3.0 * SIGMA_S {
                    continue;
                }
                let cs = norm_s * (-d * d / (2.0 * SIGMA_S * SIGMA_S)).exp();
                for k in 0..ND {
                    suma[k] += cs * cd[j * ND + k];
                }
            }
            let mut cu = 0.0;
            for k in 0..ND {
                let v = sigmoide(suma[k], MU_PSI, TAU_PSI);
                c.valores[mi * celdas + q * ND + k] = v;
                cu += v * v;
            }
            c.cuad[mi * nc + q] = cu;
        }
    }
    c
}

/// Puntaje global LSS-R y cantidad de pares elegidos.
pub fn comparar(a: &Cilindros, b: &Cilindros) -> (f64, usize) {
    if a.n < 3 || b.n < 3 {
        return (0.0, 0);
    }
    let na = a.valido.iter().filter(|&&v| v).count();
    let nb = b.valido.iter().filter(|&&v| v).count();
    if na == 0 || nb == 0 {
        return (0.0, 0);
    }
    // matriz Γ de similitud local. Los valores son 0 en las celdas no válidas, así que ‖a‖² restringido a las
    // celdas comunes es Σ cuad_a · válida_b, y a·b no necesita máscara.
    let (celdas, nc) = (a.celdas, NS * NS);
    let minimo = MIN_ME * (geo().total * ND) as f64;
    let mut gm = vec![0.0; a.n * b.n];
    for i in 0..a.n {
        if !a.valido[i] {
            continue;
        }
        let sa = &a.valores[i * celdas..(i + 1) * celdas];
        let (ca, va, ba) = (&a.cuad[i * nc..(i + 1) * nc], &a.valida01[i * nc..(i + 1) * nc], &a.bits[i * 4..i * 4 + 4]);
        for j in 0..b.n {
            if !b.valido[j] || dphi(a.minucias[i][2] - b.minucias[j][2]).abs() > DELTA_THETA {
                continue;
            }
            let bb = &b.bits[j * 4..j * 4 + 4];
            let comunes: u32 = (0..4).map(|w| (ba[w] & bb[w]).count_ones()).sum();
            if ((comunes as usize * ND) as f64) < minimo {
                continue;
            }
            let sb = &b.valores[j * celdas..(j + 1) * celdas];
            let (cb, vb) = (&b.cuad[j * nc..(j + 1) * nc], &b.valida01[j * nc..(j + 1) * nc]);
            let (na2, nb2, ab) = (producto(ca, vb), producto(va, cb), producto(sa, sb));
            let dif = (na2 + nb2 - 2.0 * ab).max(0.0).sqrt();
            let suma = na2.sqrt() + nb2.sqrt();
            gm[i * b.n + j] = if suma > 0.0 { 1.0 - dif / suma } else { 0.0 };
        }
    }
    // asignación voraz uno a uno
    let mut orden: Vec<usize> = (0..gm.len()).filter(|&k| gm[k] > 0.0).collect();
    orden.sort_by(|&x, &y| gm[y].partial_cmp(&gm[x]).unwrap()); // estable
    let (mut usa, mut usb) = (vec![false; a.n], vec![false; b.n]);
    let mut pares: Vec<(usize, usize)> = Vec::new();
    let limite = na.min(nb);
    for k in orden {
        if pares.len() >= limite {
            break;
        }
        let (i, j) = (k / b.n, k % b.n);
        if !usa[i] && !usb[j] {
            usa[i] = true;
            usb[j] = true;
            pares.push((i, j));
        }
    }
    if pares.is_empty() {
        return (0.0, 0);
    }
    let n_p = MIN_NP + (sigmoide(na.min(nb) as f64, MU_P, TAU_P) * (MAX_NP - MIN_NP) as f64).round_ties_even() as usize;
    let nr = pares.len();
    let lam0: Vec<f64> = pares.iter().map(|&(i, j)| gm[i * b.n + j]).collect();
    let mut lam = lam0.clone();
    if nr > 1 {
        // relajación: compatibilidad geométrica entre cada dos pares
        let geom = |p: &[f64; 3], q: &[f64; 3]| {
            let (dx, dy) = (q[0] - p[0], q[1] - p[1]);
            (dx.hypot(dy), dphi(p[2] - q[2]), dphi(p[2] - dy.atan2(dx)))
        };
        let mut rho = vec![0.0; nr * nr];
        for r in 0..nr {
            for c in 0..nr {
                if r == c {
                    continue;
                }
                let (da, ta, ra) = geom(&a.minucias[pares[r].0], &a.minucias[pares[c].0]);
                let (db, tb, rb) = geom(&b.minucias[pares[r].1], &b.minucias[pares[c].1]);
                rho[r * nr + c] = sigmoide((da - db).abs(), MU1, TAU1) * sigmoide(dphi(ta - tb).abs(), MU2, TAU2) * sigmoide(dphi(ra - rb).abs(), MU3, TAU3);
            }
        }
        for _ in 0..N_REL {
            lam = (0..nr)
                .map(|r| {
                    let s: f64 = (0..nr).map(|c| rho[r * nr + c] * lam[c]).sum();
                    W_R * lam[r] + (1.0 - W_R) * s / (nr - 1) as f64
                })
                .collect();
        }
    }
    let ef: Vec<f64> = (0..nr).map(|k| lam[k] / lam0[k].max(1e-12)).collect();
    let mut idx: Vec<usize> = (0..nr).collect();
    idx.sort_by(|&x, &y| ef[y].partial_cmp(&ef[x]).unwrap());
    let tomar = nr.min(n_p);
    let s: f64 = idx[..tomar].iter().map(|&k| lam[k]).sum();
    (s / tomar as f64, tomar)
}

pub fn comparar_minucias(a: &[Minucia], b: &[Minucia]) -> (f64, usize) {
    if a.len() < 3 || b.len() < 3 {
        return (0.0, 0);
    }
    comparar(&cilindros(a), &cilindros(b))
}
