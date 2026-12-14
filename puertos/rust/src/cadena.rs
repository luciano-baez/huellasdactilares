// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

//! La cadena completa (cadena.py), la plantilla JSON (plantilla.py) y la carpeta de resultados (cadena.guardar).
use crate::etapas::*;
use crate::formatos::*;
use crate::minucias::{clasificar, extraer, singulares};
use crate::{pymod, redondear, Candidata, Error, Mapa, Mascara, Minucia, Plantilla, Singular, VERSION};
use std::collections::BTreeMap;
use std::f64::consts::PI;
use std::time::Instant;

// parámetros por defecto de la versión de Python (src/huellas/defecto.toml): van en la plantilla
const PARAMETROS: &str = concat!(
    r#"{"imagen": {"ppp": 500}, "segmentacion": {"radio": 8, "factor": 0.35, "suavizado": 10, "bloque": 8}, "#,
    r#""normalizacion": {"radio": 10}, "orientacion": {"sigma_gradiente": 1.0, "radio": 9, "radio_suavizado": 12}, "#,
    r#""frecuencia": {"bloque": 12, "largo": 32, "ancho": 16, "periodo_min": 5, "periodo_max": 18, "sigma_interpolacion": 18.0}, "#,
    r#""calidad": {"bloque": 12, "coherencia_buena": 0.6}, "#,
    r#""realce": {"bins": 16, "periodos": [5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 14.0], "tam": 25, "sigma_relativo": 0.45}, "#,
    r#""minucias": {"metodo": "clasico", "margen": 8, "largo_rama": 12, "largo_direccion": 10, "distancia_corte": 10, "tolerancia_corte": 45, "calidad_zona": 0.0}, "#,
    r#""singulares": {"paso": 6, "distancia_grupo": 20}, "#,
    r#""comparacion": {"fusionar_red": true, "metodo": "mcc"}, "#,
    r#""mcc": {"R": 70.0, "NS": 16, "ND": 6, "sigma_s": 9.333, "min_me": 0.6, "min_np": 4, "max_np": 12}}"#
);

fn num(x: f64) -> Json {
    Json::Num(x, false)
}
fn ent(x: i64) -> Json {
    Json::Num(x as f64, true)
}
fn txt(s: &str) -> Json {
    Json::Texto(s.into())
}
fn obj(l: Vec<(&str, Json)>) -> Json {
    Json::Objeto(l.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
}

pub fn plantilla_a_json(p: &Plantilla, implementacion: &str) -> String {
    let mut mins = p.minucias.clone();
    mins.sort_by(|a, b| (a.y, a.x, &a.tipo).cmp(&(b.y, b.x, &b.tipo)));
    let mut param = leer_json(PARAMETROS).expect("PARAMETROS es JSON");
    if let Json::Objeto(o) = &mut param {
        o.push(("implementacion".into(), txt(implementacion)));
    }
    let sing = p.singulares.iter().map(|s| obj(vec![("tipo", txt(&s.tipo)), ("x", num(redondear(s.x, 1))), ("y", num(redondear(s.y, 1)))])).collect();
    let mins = mins
        .iter()
        .map(|m| {
            obj(vec![
                ("x", ent(m.x)),
                ("y", ent(m.y)),
                ("angulo", num(redondear(m.angulo, 4))),
                ("tipo", txt(&m.tipo)),
                ("calidad", num(redondear(m.calidad, 3))),
            ])
        })
        .collect();
    json_a_texto(&obj(vec![
        ("formato", txt("huellas-plantilla")),
        ("version_formato", ent(1)),
        ("algoritmo", txt(&p.algoritmo)),
        ("parametros", param),
        ("imagen", obj(vec![("ancho", ent(p.ancho as i64)), ("alto", ent(p.alto as i64)), ("ppp", ent(p.ppp)), ("sha256", txt(&p.sha256))])),
        ("calidad", ent(p.calidad)),
        ("clase", txt(&p.clase)),
        ("singulares", Json::Lista(sing)),
        ("minucias", Json::Lista(mins)),
    ]))
}

pub fn plantilla_de_json(texto: &str) -> Result<Plantilla, Error> {
    let d = leer_json(texto)?;
    if d.get("formato").map(|f| f.texto()) != Some("huellas-plantilla") {
        return Err("no es una plantilla de huellas".into());
    }
    let falta = || Error::from("plantilla incompleta");
    let im = d.get("imagen").ok_or_else(falta)?;
    let mut p = Plantilla {
        ancho: im.get("ancho").ok_or_else(falta)?.num() as usize,
        alto: im.get("alto").ok_or_else(falta)?.num() as usize,
        ppp: im.get("ppp").map(|x| x.num() as i64).unwrap_or(500),
        sha256: im.get("sha256").map(|x| x.texto().to_string()).unwrap_or_default(),
        algoritmo: d.get("algoritmo").map(|x| x.texto().to_string()).unwrap_or_default(),
        clase: d.get("clase").map(|x| x.texto().to_string()).unwrap_or_else(|| "desconocida".into()),
        calidad: d.get("calidad").map(|x| x.num() as i64).unwrap_or(0),
        ..Default::default()
    };
    if let Some(Json::Lista(l)) = d.get("minucias") {
        for m in l {
            let campo = |k: &str| m.get(k).ok_or_else(|| Error::from(format!("minucia sin «{k}»")));
            p.minucias.push(Minucia {
                x: campo("x")?.num() as i64,
                y: campo("y")?.num() as i64,
                angulo: pymod(campo("angulo")?.num(), 2.0 * PI),
                tipo: campo("tipo")?.texto().to_string(),
                calidad: m.get("calidad").map(|c| c.num()).unwrap_or(1.0),
            });
        }
    }
    if let Some(Json::Lista(l)) = d.get("singulares") {
        for s in l {
            p.singulares.push(Singular {
                tipo: s.get("tipo").map(|t| t.texto().to_string()).unwrap_or_default(),
                x: s.get("x").map(|t| t.num()).unwrap_or(0.0),
                y: s.get("y").map(|t| t.num()).unwrap_or(0.0),
            });
        }
    }
    Ok(p)
}

pub struct Resultado {
    pub mascara: Mascara,
    pub normalizada: Mapa,
    pub orientacion: Mapa,
    pub coherencia: Mapa,
    pub periodo: Mapa,
    pub calidad: Mapa,
    pub resumen: ResumenCalidad,
    pub realzada: Mapa,
    pub binaria: Mascara,
    pub esqueleto: Mascara,
    pub candidatas: Vec<Candidata>,
    pub singulares: Vec<Singular>,
    pub clase: String,
    pub plantilla: Plantilla,
    pub ms: BTreeMap<&'static str, f64>,
}

pub fn procesar(imagen: &Mapa, sha256: &str) -> Resultado {
    let mut ms = BTreeMap::new();
    let mut t = Instant::now();
    let mut marca = |etapa: &'static str| {
        ms.insert(etapa, t.elapsed().as_secs_f64() * 1000.0);
        t = Instant::now();
    };
    let mascara = segmentar(imagen);
    marca("segmentar");
    let normalizada = normalizar(imagen, &mascara);
    marca("normalizar");
    let (orientacion, coherencia) = orientacion(&normalizada, &mascara);
    marca("orientacion");
    let periodo = frecuencia(&normalizada, &orientacion, &mascara);
    marca("frecuencia");
    let (calidad, resumen) = calidad(&coherencia, &mascara);
    marca("calidad");
    let realzada = realzar(&normalizada, &orientacion, &periodo, &mascara);
    marca("realzar");
    let binaria = binarizar(&realzada, &mascara);
    marca("binarizar");
    let esqueleto = zhang_suen(&binaria);
    marca("adelgazar");
    let (minucias, candidatas) = extraer(&esqueleto, &mascara, &calidad, &orientacion);
    marca("minucias");
    let sing = singulares(&orientacion, &mascara);
    let clase = clasificar(&sing);
    marca("singulares");
    let plantilla = Plantilla {
        ancho: imagen.w,
        alto: imagen.h,
        minucias,
        singulares: sing.clone(),
        clase: clase.clone(),
        calidad: resumen.global,
        ppp: 500,
        sha256: sha256.into(),
        algoritmo: format!("clasico-{VERSION}"),
    };
    Resultado { mascara, normalizada, orientacion, coherencia, periodo, calidad, resumen, realzada, binaria, esqueleto, candidatas, singulares: sing, clase, plantilla, ms }
}

pub fn guardar(r: &Resultado, carpeta: &str, implementacion: &str) -> Result<(), Error> {
    std::fs::create_dir_all(carpeta).map_err(|e| Error::from(format!("no se puede crear {carpeta}: {e}")))?;
    let ruta = |n: &str| format!("{carpeta}/{n}");
    let texto = |n: &str, s: String| std::fs::write(ruta(n), s).map_err(|e| Error::from(format!("no se puede escribir {n}: {e}")));
    escribir_png_mascara(&ruta("01_mascara.png"), &r.mascara)?;
    escribir_npy(&ruta("02_normalizada.npy"), &r.normalizada)?;
    escribir_npy(&ruta("03_orientacion.npy"), &r.orientacion)?;
    escribir_npy(&ruta("03_coherencia.npy"), &r.coherencia)?;
    escribir_npy(&ruta("04_periodo.npy"), &r.periodo)?;
    escribir_npy(&ruta("05_calidad.npy"), &r.calidad)?;
    texto(
        "05_calidad.json",
        json_a_texto(&obj(vec![
            ("global", ent(r.resumen.global)),
            ("area", num(redondear(r.resumen.area, 3))),
            ("coherencia_media", num(redondear(r.resumen.coherencia_media, 3))),
        ])),
    )?;
    escribir_npy(&ruta("06_realzada.npy"), &r.realzada)?;
    escribir_png_mascara(&ruta("07_binaria.png"), &r.binaria)?;
    escribir_png_mascara(&ruta("08_esqueleto.png"), &r.esqueleto)?;
    let cand = r
        .candidatas
        .iter()
        .map(|c| {
            obj(vec![
                ("x", ent(c.x)),
                ("y", ent(c.y)),
                ("tipo", txt(&c.tipo)),
                ("angulo", c.angulo.map(num).unwrap_or(Json::Nulo)),
                ("motivo", c.motivo.map(txt).unwrap_or(Json::Nulo)),
                ("calidad", num(c.calidad)),
            ])
        })
        .collect();
    texto("09_candidatas.json", json_a_texto(&Json::Lista(cand)))?;
    let sing = r.singulares.iter().map(|s| obj(vec![("tipo", txt(&s.tipo)), ("x", num(s.x)), ("y", num(s.y))])).collect();
    texto("10_singulares.json", json_a_texto(&obj(vec![("clase", txt(&r.clase)), ("singulares", Json::Lista(sing))])))?;
    texto("plantilla.json", plantilla_a_json(&r.plantilla, implementacion))
}
