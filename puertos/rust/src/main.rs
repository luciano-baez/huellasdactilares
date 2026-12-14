// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

//! huellas-rust: misma interfaz que el puerto a C++ y que los subcomandos equivalentes de `huellas` (Python).
//!   huellas-rust procesar IMAGEN [-o CARPETA]     resultados de cada etapa y plantilla.json
//!   huellas-rust comparar A B                     A y B: imágenes o plantillas JSON; puntaje MCC
//!   huellas-rust medir IMAGEN...                  tiempos de extracción y de comparación (todas contra todas)
mod cadena;
mod etapas;
mod formatos;
mod mcc;
mod minucias;

use std::f64::consts::PI;
use std::time::Instant;

pub const VERSION: &str = "0.1.0";

#[derive(Debug)]
pub struct Error(String);
impl From<&str> for Error {
    fn from(s: &str) -> Self {
        Error(s.into())
    }
}
impl From<String> for Error {
    fn from(s: String) -> Self {
        Error(s)
    }
}

#[derive(Clone)]
pub struct Grilla<T> {
    pub h: usize,
    pub w: usize,
    pub v: Vec<T>,
}
impl<T: Clone> Grilla<T> {
    pub fn new(h: usize, w: usize, valor: T) -> Self {
        Grilla { h, w, v: vec![valor; h * w] }
    }
}
pub type Mapa = Grilla<f64>;
pub type Mascara = Grilla<bool>;

#[derive(Clone, Debug)]
pub struct Minucia {
    pub x: i64,
    pub y: i64,
    pub angulo: f64,
    pub tipo: String,
    pub calidad: f64,
}

#[derive(Clone, Debug)]
pub struct Singular {
    pub tipo: String,
    pub x: f64,
    pub y: f64,
}

pub struct Candidata {
    pub x: i64,
    pub y: i64,
    pub tipo: String,
    pub angulo: Option<f64>,
    pub motivo: Option<&'static str>,
    pub calidad: f64,
}

#[derive(Default)]
pub struct Plantilla {
    pub ancho: usize,
    pub alto: usize,
    pub calidad: i64,
    pub ppp: i64,
    pub sha256: String,
    pub clase: String,
    pub algoritmo: String,
    pub minucias: Vec<Minucia>,
    pub singulares: Vec<Singular>,
}

// ------------------------------------------------------------------ aritmética como en Python/numpy
/// a % m de Python (resultado con el signo de m)
pub fn pymod(a: f64, m: f64) -> f64 {
    let r = a % m;
    if r != 0.0 && ((r < 0.0) != (m < 0.0)) { r + m } else { r }
}

pub fn dphi(a: f64) -> f64 {
    pymod(a + PI, 2.0 * PI) - PI
}

/// round(x, n) de Python: el formateo de Rust redondea el valor binario exacto, con empates al par
pub fn redondear(x: f64, n: usize) -> f64 {
    format!("{x:.n$}").parse().unwrap()
}

/// a·b con 8 acumuladores (vectorizable)
#[inline]
pub fn producto(a: &[f64], b: &[f64]) -> f64 {
    let n = a.len().min(b.len());
    let mut s = [0.0f64; 8];
    let (ca, cb) = (a[..n].chunks_exact(8), b[..n].chunks_exact(8));
    let (ra, rb) = (ca.remainder(), cb.remainder());
    for (x, y) in ca.zip(cb) {
        for u in 0..8 {
            s[u] += x[u] * y[u];
        }
    }
    let mut r = ((s[0] + s[1]) + (s[2] + s[3])) + ((s[4] + s[5]) + (s[6] + s[7]));
    for (x, y) in ra.iter().zip(rb) {
        r += x * y;
    }
    r
}

/// suma por pares de numpy (pairwise_sum): así las medias coinciden en el último bit
pub fn suma_np(a: &[f64], n: usize, paso: usize) -> f64 {
    if n < 8 {
        return (0..n).fold(0.0, |r, i| r + a[i * paso]);
    }
    if n <= 128 {
        let mut r = [0.0; 8];
        for j in 0..8 {
            r[j] = a[j * paso];
        }
        let mut i = 8;
        while i < n - (n % 8) {
            for j in 0..8 {
                r[j] += a[(i + j) * paso];
            }
            i += 8;
        }
        let mut res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        while i < n {
            res += a[i * paso];
            i += 1;
        }
        return res;
    }
    let mut n2 = n / 2;
    n2 -= n2 % 8;
    suma_np(a, n2, paso) + suma_np(&a[n2 * paso..], n - n2, paso)
}

fn plantilla_de(ruta: &str) -> Result<Plantilla, Error> {
    if ruta.ends_with(".json") {
        let t = std::fs::read_to_string(ruta).map_err(|e| Error::from(format!("no se puede leer {ruta}: {e}")))?;
        return cadena::plantilla_de_json(&t);
    }
    Ok(cadena::procesar(&formatos::leer_imagen(ruta)?, &formatos::sha256_archivo(ruta)?).plantilla)
}

fn ms(t: Instant) -> f64 {
    t.elapsed().as_secs_f64() * 1000.0
}

fn correr(args: &[String]) -> Result<(), Error> {
    match (args.first().map(String::as_str), args.len()) {
        (Some("version"), _) => println!("{{\"version\": \"{VERSION}\", \"implementacion\": \"rust\"}}"),
        (Some("procesar"), n) if n >= 2 => {
            let entrada = &args[1];
            let salida = args.windows(2).find(|w| w[0] == "-o" || w[0] == "--salida").map(|w| w[1].clone());
            let t = Instant::now();
            let r = cadena::procesar(&formatos::leer_imagen(entrada)?, &formatos::sha256_archivo(entrada)?);
            let dt = ms(t);
            if let Some(s) = salida {
                cadena::guardar(&r, &s, "rust")?;
            }
            let etapas: Vec<String> = r.ms.iter().map(|(k, v)| format!("\"{k}\": {}", redondear(*v, 2))).collect();
            println!(
                "{{\"minucias\": {}, \"clase\": {}, \"calidad\": {}, \"ms\": {}, \"etapas_ms\": {{{}}}}}",
                r.plantilla.minucias.len(),
                formatos::texto_json(&r.clase),
                r.resumen.global,
                redondear(dt, 1),
                etapas.join(", ")
            );
        }
        (Some("comparar"), 3) => {
            let (a, b) = (plantilla_de(&args[1])?, plantilla_de(&args[2])?);
            let t = Instant::now();
            let (p, emp) = mcc::comparar_minucias(&a.minucias, &b.minucias);
            let dt = ms(t);
            println!(
                "{{\"puntaje\": {}, \"puntaje_exacto\": {}, \"emparejadas\": {}, \"ms\": {}}}",
                formatos::numero_json(redondear(p, 4)),
                formatos::numero_json(p),
                emp,
                redondear(dt, 2)
            );
        }
        (Some("medir"), n) if n >= 2 => {
            let mut ps = Vec::new();
            let mut etapas: std::collections::BTreeMap<&str, f64> = Default::default();
            let (mut ms_ext, mut minucias) = (0.0, 0usize);
            for ruta in &args[1..] {
                let img = formatos::leer_imagen(ruta)?;
                let t = Instant::now();
                let r = cadena::procesar(&img, "");
                ms_ext += ms(t);
                for (k, v) in &r.ms {
                    *etapas.entry(k).or_default() += v;
                }
                minucias += r.plantilla.minucias.len();
                ps.push(r.plantilla);
            }
            let t = Instant::now();
            let cs: Vec<mcc::Cilindros> = ps.iter().map(|p| mcc::cilindros(&p.minucias)).collect();
            let ms_cil = ms(t);
            let t = Instant::now();
            let (mut n, mut control) = (0usize, 0.0);
            for i in 0..cs.len() {
                for j in 0..cs.len() {
                    if i != j {
                        control += mcc::comparar(&cs[i], &cs[j]).0;
                        n += 1;
                    }
                }
            }
            let ms_cmp = ms(t);
            println!(
                "{{\"implementacion\": \"rust\", \"imagenes\": {}, \"extraccion_ms\": {}, \"cilindros_ms\": {}, \"comparaciones\": {}, \"comparacion_us\": {}, \"suma_puntajes\": {}, \"minucias\": {}, \"etapas_ms\": {{{}}}}}",
                ps.len(),
                redondear(ms_ext / ps.len() as f64, 2),
                redondear(ms_cil / ps.len() as f64, 3),
                n,
                redondear(1000.0 * ms_cmp / n.max(1) as f64, 2),
                formatos::numero_json(redondear(control, 6)),
                minucias,
                etapas.iter().map(|(k, v)| format!("\"{k}\": {}", redondear(v / ps.len() as f64, 3))).collect::<Vec<_>>().join(", ")
            );
        }
        _ => {
            eprintln!("uso: huellas-rust procesar IMAGEN [-o CARPETA] | comparar A B | medir IMAGEN... | version");
            std::process::exit(2);
        }
    }
    Ok(())
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if let Err(Error(e)) = correr(&args) {
        eprintln!("error: {e}");
        std::process::exit(1);
    }
}
