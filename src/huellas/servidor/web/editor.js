// Desarrollado por lucianobaez@outlook.com
// Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"use strict";
// Editor de minucias sobre la imagen, como hace un perito: agregar, mover, girar, cambiar el tipo y borrar.
// Coordenadas en píxeles de la imagen, ángulo en radianes con el eje y hacia abajo (docs/formatos.md).

class EditorMinucias {
  constructor(contenedor, urlImagen, minucias, opciones = {}) {
    this.alCambiar = opciones.alCambiar || (() => {});
    this.original = minucias.map((m) => ({ ...m }));
    this.lista = minucias.map((m) => ({ ...m, estado: "original" }));
    this.quitadas = 0;
    this.deshacer = [];
    this.sel = null;
    this.modo = null;
    this.tipoNuevo = "terminacion";
    this.largo = 12;

    contenedor.innerHTML = `
      <div class="editor">
        <div class="editor-barra">
          <span class="tenue">Nuevas:</span>
          <label><input type="radio" name="tipo-nuevo" value="terminacion" checked> terminación</label>
          <label><input type="radio" name="tipo-nuevo" value="bifurcacion"> bifurcación</label>
          <button type="button" data-a="tipo" title="T">Cambiar tipo</button>
          <button type="button" data-a="borrar" title="Supr">Borrar</button>
          <button type="button" data-a="deshacer" title="Ctrl+Z">Deshacer</button>
          <button type="button" data-a="restaurar">Restaurar</button>
          <span class="editor-cuenta tenue"></span>
        </div>
        <canvas tabindex="0" aria-label="Imagen con las minucias; editable"></canvas>
        <p class="tenue editor-ayuda">Clic en un lugar vacío agrega una minucia (arrastrando se le da la dirección).
          Arrastrá una minucia para moverla y el punto de su extremo para girarla.
          Supr borra, T cambia el tipo, [ y ] giran 5°, Esc deselecciona, Ctrl+Z deshace. En verde, lo cambiado a mano.</p>
      </div>`;
    this.cont = contenedor;
    this.canvas = contenedor.querySelector("canvas");
    this.ctx = this.canvas.getContext("2d");
    this.img = new Image();
    this.img.onload = () => this._listo();
    this.img.src = urlImagen;

    contenedor.querySelectorAll("input[name=tipo-nuevo]").forEach((r) =>
      r.addEventListener("change", () => { this.tipoNuevo = r.value; }));
    contenedor.querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", () => {
      ({ tipo: () => this.cambiarTipo(), borrar: () => this.borrar(), deshacer: () => this.deshacerUno(),
        restaurar: () => this.restaurar() })[b.dataset.a]();
      this.canvas.focus();
    }));
    this.canvas.addEventListener("pointerdown", (e) => this._abajo(e));
    this.canvas.addEventListener("pointermove", (e) => this._mover(e));
    this.canvas.addEventListener("pointerup", (e) => this._arriba(e));
    this.canvas.addEventListener("pointercancel", (e) => this._arriba(e));
    this.canvas.addEventListener("keydown", (e) => this._tecla(e));
  }

  // ---------------------------------------------------------------- datos
  minucias() {
    const dos = 2 * Math.PI;
    return this.lista.map((m) => ({ x: Math.round(m.x), y: Math.round(m.y), angulo: ((m.angulo % dos) + dos) % dos,
      tipo: m.tipo, calidad: m.calidad ?? 1 }));
  }

  cambios() {
    return { agregadas: this.lista.filter((m) => m.estado === "nueva").length,
      modificadas: this.lista.filter((m) => m.estado === "modificada").length, quitadas: this.quitadas };
  }

  hayCambios() { const c = this.cambios(); return c.agregadas + c.modificadas + c.quitadas > 0; }

  _guardarEstado() {
    this.deshacer.push({ lista: this.lista.map((m) => ({ ...m })), quitadas: this.quitadas });
    if (this.deshacer.length > 200) this.deshacer.shift();
  }

  _cambio() { this.dibujar(); this.alCambiar(this); }

  _modificada(m) { if (m.estado === "original") m.estado = "modificada"; }

  cambiarTipo() {
    if (!this.sel) return;
    this._guardarEstado();
    this.sel.tipo = this.sel.tipo === "terminacion" ? "bifurcacion" : "terminacion";
    this._modificada(this.sel);
    this._cambio();
  }

  borrar() {
    if (!this.sel) return;
    this._guardarEstado();
    if (this.sel.estado !== "nueva") this.quitadas++;
    this.lista = this.lista.filter((m) => m !== this.sel);
    this.sel = null;
    this._cambio();
  }

  deshacerUno() {
    const e = this.deshacer.pop();
    if (!e) return;
    this.lista = e.lista;
    this.quitadas = e.quitadas;
    this.sel = null;
    this._cambio();
  }

  restaurar() {
    if (!this.hayCambios()) return;
    this._guardarEstado();
    this.lista = this.original.map((m) => ({ ...m, estado: "original" }));
    this.quitadas = 0;
    this.sel = null;
    this._cambio();
  }

  // ---------------------------------------------------------------- dibujo
  _listo() {
    const w = this.img.naturalWidth, h = this.img.naturalHeight;
    this.escala = Math.max(1, Math.min(3, Math.floor(900 / Math.max(w, h)) || 1));
    this.canvas.width = w * this.escala;
    this.canvas.height = h * this.escala;
    this.canvas.style.maxWidth = `min(100%, ${w * 2}px)`;
    this.dibujar();
  }

  dibujar() {
    const c = this.ctx, k = this.escala;
    if (!k) return;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.imageSmoothingEnabled = false;
    c.drawImage(this.img, 0, 0, this.canvas.width, this.canvas.height);
    c.fillStyle = "rgba(255,255,255,0.35)";
    c.fillRect(0, 0, this.canvas.width, this.canvas.height);
    c.setTransform(k, 0, 0, k, 0, 0);
    for (const m of this.lista) {
      const editada = m.estado !== "original";
      const col = editada ? "#1a7f37" : (m.tipo === "terminacion" ? "#d1242f" : "#0b5cd5");
      c.strokeStyle = col;
      c.lineWidth = 1.2;
      if (m === this.sel) {
        c.fillStyle = "rgba(255, 200, 0, 0.55)";
        c.beginPath(); c.arc(m.x, m.y, 7.5, 0, 2 * Math.PI); c.fill();
      }
      c.beginPath();
      if (m.tipo === "terminacion") c.arc(m.x, m.y, 3.5, 0, 2 * Math.PI);
      else c.rect(m.x - 3.5, m.y - 3.5, 7, 7);
      c.stroke();
      const [px, py] = this._punta(m);
      c.beginPath(); c.moveTo(m.x, m.y); c.lineTo(px, py); c.stroke();
      if (m === this.sel) {
        c.fillStyle = col;
        c.beginPath(); c.arc(px, py, 2.6, 0, 2 * Math.PI); c.fill();
      }
    }
    const t = this.cambios();
    this.cont.querySelector(".editor-cuenta").textContent = `${this.lista.length} minucias` +
      (this.hayCambios() ? ` · ${t.agregadas} agregadas, ${t.modificadas} modificadas, ${t.quitadas} quitadas` : "");
  }

  _punta(m) { return [m.x + this.largo * Math.cos(m.angulo), m.y + this.largo * Math.sin(m.angulo)]; }

  // ---------------------------------------------------------------- interacción
  _pos(e) {
    const r = this.canvas.getBoundingClientRect();
    const w = this.img.naturalWidth, h = this.img.naturalHeight;
    return { x: (e.clientX - r.left) * w / r.width, y: (e.clientY - r.top) * h / r.height, px: w / r.width };
  }

  _cerca(p, x, y, radio) { return Math.hypot(p.x - x, p.y - y) <= radio * Math.max(1, p.px); }

  _abajo(e) {
    if (!this.escala) return;
    e.preventDefault();
    this.canvas.focus();
    this.canvas.setPointerCapture(e.pointerId);
    const p = this._pos(e);
    this.inicio = p;
    this.movido = false;
    if (this.sel && this._cerca(p, ...this._punta(this.sel), 6)) {
      this.modo = "girar";
    } else {
      let mejor = null, dist = Infinity;
      for (const m of this.lista) {
        const d = Math.hypot(p.x - m.x, p.y - m.y);
        if (d < dist) { dist = d; mejor = m; }
      }
      if (mejor && this._cerca(p, mejor.x, mejor.y, 8)) {
        this.sel = mejor;
        this.modo = "mover";
        this.desfase = { x: mejor.x - p.x, y: mejor.y - p.y };
      } else if (p.x >= 0 && p.y >= 0 && p.x < this.img.naturalWidth && p.y < this.img.naturalHeight) {
        this._guardarEstado();
        const m = { x: p.x, y: p.y, angulo: 0, tipo: this.tipoNuevo, calidad: 1, estado: "nueva" };
        this.lista.push(m);
        this.sel = m;
        this.modo = "nueva";
        this._cambio();
        return;
      } else {
        this.sel = null;
        this.modo = null;
      }
    }
    this.dibujar();
  }

  _mover(e) {
    if (!this.modo) return;
    const p = this._pos(e), m = this.sel;
    if (!this.movido) {
      if (Math.hypot(p.x - this.inicio.x, p.y - this.inicio.y) < 2 * Math.max(1, p.px)) return;
      this.movido = true;
      if (this.modo !== "nueva") { this._guardarEstado(); this._modificada(m); }
    }
    if (this.modo === "mover") {
      const w = this.img.naturalWidth, h = this.img.naturalHeight;
      m.x = Math.min(w - 1, Math.max(0, p.x + this.desfase.x));
      m.y = Math.min(h - 1, Math.max(0, p.y + this.desfase.y));
    } else {
      m.angulo = Math.atan2(p.y - m.y, p.x - m.x);
    }
    this.dibujar();
  }

  _arriba(e) {
    if (this.modo && this.movido) this._cambio();
    this.modo = null;
    if (this.canvas.hasPointerCapture(e.pointerId)) this.canvas.releasePointerCapture(e.pointerId);
  }

  _tecla(e) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); this.deshacerUno(); }
    else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); this.borrar(); }
    else if (e.key.toLowerCase() === "t") { this.cambiarTipo(); }
    else if (e.key === "Escape") { this.sel = null; this.dibujar(); }
    else if (this.sel && (e.key === "[" || e.key === "]")) {        // girar de a 5°
      this._guardarEstado(); this._modificada(this.sel);
      this.sel.angulo += (e.key === "]" ? 1 : -1) * Math.PI / 36; this._cambio();
    }
  }
}
