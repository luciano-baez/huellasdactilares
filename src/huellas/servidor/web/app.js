// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"use strict";
// Front-end de huellas: llama a la API en /api y muestra los resultados. Sin dependencias.

const DEDOS = ["desconocido", "pulgar derecho", "índice derecho", "medio derecho", "anular derecho", "meñique derecho",
  "pulgar izquierdo", "índice izquierdo", "medio izquierdo", "anular izquierdo", "meñique izquierdo"];
const NOMBRE_ETAPA = { segmentar: "Segmentación", normalizar: "Normalización", orientacion: "Orientación",
  frecuencia: "Frecuencia", calidad: "Calidad", realzar: "Realce", binarizar: "Binarización", adelgazar: "Esqueleto",
  minucias: "Minucias", minucias_red: "Minucias (red)", singulares: "Singulares", plantilla: "Plantilla" };
const DECISION = { coincide: "Coincide", no_coincide: "No coincide", sin_referencias: "Sin referencias de esa persona",
  candidatos_probables: "Hay candidatos probables", sin_candidatos_probables: "Sin candidatos probables" };
const CLASE = { arco: "arco", presilla_interna: "presilla interna", presilla_externa: "presilla externa",
  verticilo: "verticilo", desconocida: "desconocida" };

const $ = (s, r = document) => r.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (x, d = 3) => Number(x).toLocaleString("es-AR", { minimumFractionDigits: d, maximumFractionDigits: d });

let umbrales = { verificacion: 0.022, busqueda: 0.022 };

async function api(ruta, opciones = {}) {
  const enc = new Headers(opciones.headers || {});
  const clave = sessionStorage.getItem("clave");
  if (clave) enc.set("X-Clave", clave);
  const r = await fetch(ruta, { ...opciones, headers: enc });
  if (r.status === 401) { $("#acceso").hidden = false; throw new Error("Hace falta la clave de acceso (arriba a la derecha)."); }
  const tipo = r.headers.get("content-type") || "";
  const datos = tipo.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(datos.detail || datos || r.statusText);
  return datos;
}

// imágenes de la API con la clave en el encabezado (un <img src> no la manda)
async function imagenApi(ruta) {
  const enc = new Headers();
  const clave = sessionStorage.getItem("clave");
  if (clave) enc.set("X-Clave", clave);
  const r = await fetch(ruta, { headers: enc });
  if (!r.ok) throw new Error(r.statusText);
  return URL.createObjectURL(await r.blob());
}

function error(cont, e) { cont.innerHTML = `<div class="error">${esc(e.message || e)}</div>`; }

function resumenHtml(r) {
  return `<div class="tarjetas">
    <div class="tarjeta"><b>${r.calidad}</b><span>calidad (0–100)</span></div>
    <div class="tarjeta"><b>${r.minucias}</b><span>minucias clásicas${r.manual ? `<span class="etiqueta">editadas</span>` : ""}</span></div>
    ${r.minucias_red ? `<div class="tarjeta"><b>${r.minucias_red}</b><span>minucias de la red</span></div>` : ""}
    <div class="tarjeta"><b style="font-size:16px">${esc(CLASE[r.clase] || r.clase)}</b><span>clase</span></div>
    <div class="tarjeta"><b style="font-size:16px">${r.ancho} × ${r.alto}</b><span>píxeles</span></div>
  </div>`;
}

function barra(p, umbral) {
  const escala = Math.max(umbral * 4, p, 0.0001);
  return `<div class="barra-puntaje" title="umbral ${num(umbral)}"><i style="width:${Math.min(100, 100 * p / escala)}%"></i>
    <u style="left:${100 * umbral / escala}%"></u></div>`;
}

async function enviar(form, ruta, cont, mostrar) {
  const boton = $("button[type=submit]", form);
  boton.disabled = true;
  cont.innerHTML = `<p class="cargando">Procesando…</p>`;
  try {
    const datos = new FormData(form);
    for (const [k, v] of [...datos.entries()]) if (v === "" && k !== "archivo") datos.delete(k);
    if (form._minucias) datos.set("minucias", JSON.stringify(form._minucias));
    mostrar(await api(ruta, { method: "POST", body: datos }));
  } catch (e) { error(cont, e); } finally { boton.disabled = false; }
}

// ------------------------------------------------------------------ procesar
$("#f-procesar").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const cont = $("#r-procesar");
  enviar(ev.target, "/api/procesar", cont, (d) => {
    const etapas = Object.keys(d.vistas);
    cont.innerHTML = resumenHtml(d.resumen) + `<p class="tenue">${d.ms} ms · ${esc(d.resumen.algoritmo)}</p>
      <div class="etapas">${etapas.map((e) => `<button data-e="${e}">${esc(NOMBRE_ETAPA[e] || e)}</button>`).join("")}</div>
      <div class="lienzo"><img id="img-etapa" alt=""></div>
      <div class="acciones">
        <button type="button" id="editar-minucias">Editar minucias</button>
        <button type="button" id="bajar-plantilla">Descargar plantilla JSON</button>
      </div>
      <div id="editor-procesar"></div>
      <div class="acciones" id="usar-edicion" hidden>
        <span class="tenue">Usar estas minucias para:</span>
        <button type="button" data-usar="buscar">Buscar</button>
        <button type="button" data-usar="verificar">Verificar</button>
        <button type="button" data-usar="enrolar">Enrolar</button>
      </div>`;
    const archivo = ev.target.archivo.files[0];
    let editor = null;
    $("#editar-minucias").addEventListener("click", () => {
      if (editor) return;
      editor = new EditorMinucias($("#editor-procesar"), d.imagen, d.plantilla.minucias, {
        alCambiar: (ed) => { $("#usar-edicion").hidden = !ed.hayCambios(); } });
      $("#editar-minucias").disabled = true;
      $("#editor-procesar").scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    cont.querySelectorAll("[data-usar]").forEach((b) => b.addEventListener("click", () =>
      usarMinucias(b.dataset.usar, archivo, editor.minucias())));
    const elegir = (e) => {
      $("#img-etapa").src = d.vistas[e];
      cont.querySelectorAll(".etapas button").forEach((b) => b.classList.toggle("activa", b.dataset.e === e));
    };
    cont.querySelectorAll(".etapas button").forEach((b) => b.addEventListener("click", () => elegir(b.dataset.e)));
    elegir(etapas.includes("minucias") ? "minucias" : etapas[0]);
    $("#bajar-plantilla").addEventListener("click", () => {
      const a = document.createElement("a");
      const p = { ...d.plantilla };
      if (editor && editor.hayCambios()) {
        p.minucias = editor.minucias();
        p.algoritmo = p.algoritmo.replace(/\+manual$/, "") + "+manual";
        p.parametros = { ...p.parametros, edicion: { ...editor.cambios(), total: p.minucias.length } };
      }
      a.href = URL.createObjectURL(new Blob([JSON.stringify(p, null, 1)], { type: "application/json" }));
      a.download = "plantilla.json";
      a.click();
    });
  });
});

// minucias editadas en Procesar que se usan para enrolar, verificar o buscar con la misma imagen
function usarMinucias(pestana, archivo, minucias) {
  const form = $("#f-" + pestana);
  const dt = new DataTransfer();
  dt.items.add(archivo);
  form.archivo.files = dt.files;
  form._minucias = minucias;
  let aviso = $(".pendiente", form);
  if (!aviso) {
    aviso = document.createElement("div");
    aviso.className = "pendiente";
    form.prepend(aviso);
  }
  aviso.innerHTML = `Se usarán ${minucias.length} minucias editadas a mano para ${esc(archivo.name)}.
    <button type="button">No usarlas</button>`;
  $("button", aviso).addEventListener("click", () => olvidarMinucias(form));
  mostrarPestana(pestana);
}

function olvidarMinucias(form) {
  form._minucias = null;
  $(".pendiente", form)?.remove();
}

document.querySelectorAll("form input[type=file]").forEach((i) =>
  i.addEventListener("change", () => olvidarMinucias(i.form)));

// ------------------------------------------------------------------ enrolar
$("#f-enrolar").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const persona = encodeURIComponent(f.persona.value.trim());
  const cont = $("#r-enrolar");
  enviar(f, `/api/personas/${persona}/impresiones`, cont, (d) => {
    cont.innerHTML = `<p><span class="decision coincide">Enrolada</span> impresión ${d.impresion} de
      <b>${esc(d.persona)}</b></p>` + resumenHtml(d.resumen);
    f.archivo.value = "";
    olvidarMinucias(f);
  });
});

// ------------------------------------------------------------------ verificar
$("#f-verificar").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const cont = $("#r-verificar");
  enviar(ev.target, "/api/verificar", cont, (d) => {
    const filas = d.candidatos.map((c) => `<tr><td>${c.impresion}</td><td>${esc(DEDOS[c.dedo] || c.dedo)}</td>
      <td>${num(c.puntaje, 4)}</td><td>${barra(c.puntaje, d.umbral)}</td></tr>`).join("");
    cont.innerHTML = `<p><span class="decision ${d.decision}">${esc(DECISION[d.decision] || d.decision)}</span>
      <span class="tenue">umbral ${num(d.umbral)} · búsqueda n.º ${d.busqueda}</span></p>
      ${resumenHtml(d.resumen)}
      ${filas ? `<table><tr><th>Impresión</th><th>Dedo</th><th>Puntaje</th><th></th></tr>${filas}</table>` : ""}
      ${d.vista ? `<div class="comparaciones"><figure><img src="${d.vista}" alt="Comparación">
        <figcaption>Consulta (izquierda) y la impresión guardada más parecida (derecha); en naranja, las minucias emparejadas.</figcaption></figure></div>` : ""}`;
  });
});

// ------------------------------------------------------------------ buscar
$("#f-buscar").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const cont = $("#r-buscar");
  enviar(ev.target, "/api/buscar", cont, (d) => {
    const filas = d.candidatos.map((c, i) => `<tr class="${c.probable ? "probable" : ""}">
      <td>${i + 1}</td><td><a href="#" data-imp="${c.impresion}">${esc(c.persona)}</a></td>
      <td>${esc(DEDOS[c.dedo] || c.dedo)}</td><td>${num(c.puntaje, 4)}</td><td>${barra(c.puntaje, d.umbral)}</td>
      <td>${c.probable ? "probable" : ""}</td></tr>`).join("");
    const figs = d.candidatos.filter((c) => c.vista).map((c, i) => `<figure><img src="${c.vista}" alt="">
      <figcaption>${i + 1}. ${esc(c.persona)} · puntaje ${num(c.puntaje, 4)}</figcaption></figure>`).join("");
    cont.innerHTML = `<p><span class="decision ${d.decision}">${esc(DECISION[d.decision] || d.decision)}</span>
      <span class="tenue">galería de ${d.galeria} impresiones · ${d.ms_busqueda} ms · umbral ${num(d.umbral)} ·
      búsqueda n.º ${d.busqueda}</span></p>
      ${resumenHtml(d.resumen)}
      <table><tr><th>#</th><th>Persona</th><th>Dedo</th><th>Puntaje</th><th></th><th></th></tr>${filas}</table>
      <div class="comparaciones">${figs}</div>
      <p class="tenue">La lista es para revisión: un candidato probable no es una identificación hasta que lo confirma una persona.</p>`;
    cont.querySelectorAll("[data-imp]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); detalle(a.dataset.imp); }));
  });
});

// ------------------------------------------------------------------ base
let desde = 0;
const POR_PAGINA = 20;

async function cargarEstado() {
  try {
    const e = await api("/api/estado");
    umbrales = { verificacion: e.umbral_verificacion, busqueda: e.umbral_busqueda };
    $("#version").textContent = "v" + e.version;
    $("#estado").innerHTML = [
      [e.personas, "personas"], [e.impresiones, "impresiones"], [e.busquedas, "búsquedas"],
      [e.plantillas_desactualizadas, "plantillas desactualizadas"], [e.plantillas_manuales, "editadas a mano"],
      [e.red_en_plantilla ? "clásico + red" : "clásico", "extracción"], [e.comparacion.toUpperCase(), "comparación"],
      [e.cifrado ? (e.plantillas_sin_cifrar ? `parcial (${e.plantillas_sin_cifrar} en claro)` : "AES-256-GCM") : "sin cifrar",
        "plantillas e imágenes"],
    ].map(([v, t]) => `<div class="tarjeta"><b style="${typeof v === "string" ? "font-size:16px" : ""}">${esc(v)}</b><span>${t}</span></div>`).join("");
  } catch (err) { error($("#estado"), err); }
}

async function cargarPersonas() {
  const cont = $("#personas");
  try {
    const texto = $("#filtro").value.trim();
    const d = await api(`/api/personas?desde=${desde}&cantidad=${POR_PAGINA}` + (texto ? `&texto=${encodeURIComponent(texto)}` : ""));
    $("#paginas").innerHTML = `<span class="tenue">${d.total ? desde + 1 : 0}–${Math.min(desde + POR_PAGINA, d.total)} de ${d.total}</span>
      <button class="boton secundario" id="ant" ${desde === 0 ? "disabled" : ""}>‹</button>
      <button class="boton secundario" id="sig" ${desde + POR_PAGINA >= d.total ? "disabled" : ""}>›</button>`;
    $("#ant").onclick = () => { desde = Math.max(0, desde - POR_PAGINA); cargarPersonas(); };
    $("#sig").onclick = () => { desde += POR_PAGINA; cargarPersonas(); };
    cont.innerHTML = d.personas.map((p) => `<div class="persona">
      <div class="id"><b>${esc(p.persona)}</b><br><span class="tenue">${esc(p.nombre || "")}</span></div>
      <div class="miniaturas">${p.impresiones.map((i) => `<img data-imp="${i.id}" alt="impresión ${i.id}" title="impresión ${i.id} · ${esc(DEDOS[i.dedo])} · calidad ${i.calidad}">`).join("")}</div>
      <button class="boton secundario" data-baja="${esc(p.persona)}">Dar de baja</button></div>`).join("") || `<p class="tenue">La base está vacía.</p>`;
    cont.querySelectorAll("img[data-imp]").forEach(async (img) => {
      img.addEventListener("click", () => detalle(img.dataset.imp));
      try { img.src = await imagenApi(`/api/impresiones/${img.dataset.imp}/imagen.png`); } catch { /* sin miniatura */ }
    });
    cont.querySelectorAll("[data-baja]").forEach((b) => b.addEventListener("click", async () => {
      if (!confirm(`¿Dar de baja a ${b.dataset.baja} con todas sus impresiones? No se puede deshacer.`)) return;
      try { await api(`/api/personas/${encodeURIComponent(b.dataset.baja)}`, { method: "DELETE" }); cargarPersonas(); cargarEstado(); }
      catch (e) { alert(e.message); }
    }));
  } catch (e) { error(cont, e); }
}

const ACCION = { enrolamiento: "enrolamiento", enrolamiento_rechazado: "enrolamiento rechazado", baja: "baja",
  verificacion: "verificación", identificacion: "búsqueda 1:N", edicion_minucias: "edición de minucias",
  restauracion_plantilla: "vuelta a una plantilla", reprocesamiento: "reprocesamiento", cifrado: "cifrado",
  consulta_impresion: "consulta de impresión", consulta_imagen: "consulta de imagen", exportacion_iso: "exportación ISO",
  listado_personas: "listado de personas" };

async function cargarAuditoria() {
  try {
    const filas = await api("/api/auditoria?cantidad=15");
    $("#auditoria").innerHTML = `<table><tr><th>#</th><th>Fecha (UTC)</th><th>Usuario</th><th>Acción</th><th>Detalle</th></tr>
      ${filas.map((r) => `<tr><td>${r.id}</td><td>${esc(r.fecha.replace("T", " "))}</td><td>${esc(r.usuario)}</td>
        <td>${esc(ACCION[r.accion] || r.accion)}</td><td class="tenue">${esc(JSON.stringify(r.detalle)).slice(0, 120)}</td></tr>`).join("")}</table>`;
  } catch (e) { error($("#auditoria"), e); }
}

$("#verificar-auditoria").addEventListener("click", async () => {
  const r = $("#r-auditoria");
  r.textContent = "Verificando…";
  try {
    const v = await api("/api/auditoria/verificacion");
    r.innerHTML = v.integra
      ? `<span class="decision coincide">Íntegra</span> <span class="tenue">${v.registros} registros, ${v.verificados} sellos comprobados${v.sin_clave ? `, ${v.sin_clave} con una clave anterior no disponible` : ""}${v.sellados_sin_clave ? `, ${v.sellados_sin_clave} sellados sin clave` : ""}</span>`
      : `<span class="decision no_coincide">Alterada</span> <span class="tenue">${v.total_errores} problema(s); el primero, registro ${v.errores[0].id}: ${esc(v.errores[0].motivo)}</span>`;
  } catch (e) { r.textContent = e.message; }
});

async function detalle(id) {
  const dlg = $("#detalle");
  const cont = $("#detalle-contenido");
  cont.innerHTML = `<p class="cargando">Cargando…</p>`;
  dlg.showModal();
  try {
    const d = await api(`/api/impresiones/${id}`);
    const p = d.plantilla || {};
    cont.innerHTML = `<h2>Impresión ${d.id} · ${esc(d.persona)}</h2><div class="dos">
      <div class="lienzo"><img id="det-img" alt=""></div>
      <div><dl>
        <dt>Dedo</dt><dd>${esc(DEDOS[d.dedo] || d.dedo)}</dd>
        <dt>Sensor</dt><dd>${esc(d.sensor || "—")}</dd>
        <dt>Calidad</dt><dd>${d.calidad}</dd>
        <dt>Clase</dt><dd>${esc(CLASE[p.clase] || p.clase || "—")}</dd>
        <dt>Minucias</dt><dd>${(p.minucias || []).length} clásicas${p.minucias_red ? ` · ${p.minucias_red.length} de la red` : ""}</dd>
        <dt>Imagen</dt><dd>${d.imagen.ancho} × ${d.imagen.alto} · ${esc(d.imagen.formato)}</dd>
        <dt>SHA-256</dt><dd style="font-family:monospace;font-size:11px;word-break:break-all">${esc(d.imagen.sha256)}</dd>
        <dt>Enrolada</dt><dd>${esc(d.fecha)}</dd>
        <dt>Plantillas</dt><dd class="historial">${d.historial.slice().reverse().map((h) => `${esc(h.algoritmo)} · ${h.minucias}
          ${h.edicion ? `(+${h.edicion.agregadas} −${h.edicion.quitadas}${h.edicion.editor ? `, ${esc(h.edicion.editor)}` : ""})` : ""}
          ${h.vigente ? "<b>vigente</b>" : `<button type="button" data-vigente="${h.id}">volver a esta</button>`}`).join("<br>")}</dd>
      </dl>
      <div class="acciones"><button type="button" id="det-editar">Editar minucias</button>
        <button type="button" id="det-iso">Descargar ISO 19794-2</button></div></div></div>
      <div id="det-editor"></div>
      <div class="acciones" id="det-guardar" hidden>
        <button type="submit" class="boton" id="det-ok">Guardar como plantilla nueva</button>
        <button type="button" id="det-cancelar">Cancelar</button>
        <span class="tenue">La plantilla actual queda en el historial.</span>
      </div>`;
    $("#det-img").src = await imagenApi(`/api/impresiones/${id}/imagen.png?minucias=true`);
    cont.querySelectorAll("[data-vigente]").forEach((b) => b.addEventListener("click", async () => {
      try {
        await api(`/api/impresiones/${id}/plantillas/${b.dataset.vigente}/vigente`, { method: "POST" });
        detalle(id); cargarEstado();
      } catch (e) { alert(e.message); }
    }));
    $("#det-iso").addEventListener("click", async () => {
      try {
        const a = document.createElement("a");
        a.href = await imagenApi(`/api/impresiones/${id}/plantilla.fmr`);
        a.download = `impresion_${id}.fmr`;
        a.click();
      } catch (e) { alert(e.message); }
    });
    $("#det-editar").addEventListener("click", async () => {
      $("#det-editar").disabled = true;
      const url = await imagenApi(`/api/impresiones/${id}/imagen.png`);
      const ed = new EditorMinucias($("#det-editor"), url, p.minucias || [], {
        alCambiar: (e) => { $("#det-ok").disabled = !e.hayCambios(); } });
      $("#det-guardar").hidden = false;
      $("#det-ok").disabled = true;
      $("#det-cancelar").onclick = () => { $("#det-editor").innerHTML = ""; $("#det-guardar").hidden = true; $("#det-editar").disabled = false; };
      $("#det-ok").onclick = async () => {
        $("#det-ok").disabled = true;
        try {
          await api(`/api/impresiones/${id}/minucias`, { method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ minucias: ed.minucias() }) });
          detalle(id); cargarEstado();
        } catch (e) { alert(e.message); $("#det-ok").disabled = false; }
      };
    });
  } catch (e) { error(cont, e); }
}

$("#filtro").addEventListener("input", () => { desde = 0; clearTimeout(window._f); window._f = setTimeout(cargarPersonas, 250); });

// ------------------------------------------------------------------ general
document.querySelectorAll(".dedos").forEach((s) => {
  s.innerHTML = (s.dataset.cualquiera ? `<option value="">cualquiera</option>` : "") +
    DEDOS.map((n, i) => `<option value="${i}">${i ? i + " · " : ""}${n}</option>`).join("");
});

function mostrarPestana(p) {
  document.querySelectorAll("#pestanas button").forEach((b) => b.classList.toggle("activa", b.dataset.p === p));
  document.querySelectorAll(".panel").forEach((s) => s.classList.toggle("activo", s.id === "p-" + p));
  if (p === "base") { cargarEstado(); cargarPersonas(); cargarAuditoria(); }
  history.replaceState(null, "", "#" + p);
}
document.querySelectorAll("#pestanas button").forEach((b) => b.addEventListener("click", () => mostrarPestana(b.dataset.p)));

// arrastrar y soltar sobre los campos de archivo
document.querySelectorAll(".soltar").forEach((z) => {
  z.addEventListener("dragover", (e) => { e.preventDefault(); z.classList.add("encima"); });
  z.addEventListener("dragleave", () => z.classList.remove("encima"));
  z.addEventListener("drop", (e) => {
    e.preventDefault(); z.classList.remove("encima");
    if (e.dataTransfer.files.length) $("input[type=file]", z).files = e.dataTransfer.files;
  });
});

$("#clave").addEventListener("change", (e) => { sessionStorage.setItem("clave", e.target.value); cargarEstado(); });
mostrarPestana(location.hash.slice(1) || "procesar");
cargarEstado();
