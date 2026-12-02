"""Arma la página de aprobación (index.html) con la energía del set y los previews de cada clip.

Uso: python -I pagina.py <carpeta_trabajo> [--titulo "Set Fiesta 2026"]

Lee candidatos.json, linea_tiempo.json, preview/clip_XX.mp4 y miniaturas/clip_XX.jpg.
Escribe <carpeta_trabajo>/index.html con rutas relativas, lista para publicarse como
artifact pasando los MP4 y JPG en `files` (ver SKILL.md).
"""
import argparse
import json
import os

PLANTILLA = r"""<title>__TITULO__</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Unbounded:wght@500;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: cabecera con datos del set, mapa de energía del set completo, luego rejilla de clips verticales */
:root {
  --bg: #f1eff6; --panel: #ffffff; --fg: #1d1830; --muted: #625a7a; --line: #d9d4e6;
  --accent: #6a2fd6; --accent-soft: #e6dcfb; --heat: #d9480f; --grave: #6a2fd6;
  --display: "Unbounded", "Arial Black", system-ui, sans-serif;
  --body: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  --mono: "JetBrains Mono", ui-monospace, Consolas, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #120f1c; --panel: #1b1729; --fg: #ece8f7; --muted: #a39cba; --line: #2e2842;
  --accent: #b18cff; --accent-soft: #2c2346; --heat: #ff8a3d; --grave: #b18cff; color-scheme: dark } }
:root[data-theme="dark"] {
  --bg: #120f1c; --panel: #1b1729; --fg: #ece8f7; --muted: #a39cba; --line: #2e2842;
  --accent: #b18cff; --accent-soft: #2c2346; --heat: #ff8a3d; --grave: #b18cff; color-scheme: dark }
body { background: var(--bg); color: var(--fg); font-family: var(--body); font-size: 15px; line-height: 1.5;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.wrap { max-width: 1180px; margin: 0 auto; padding-block: 32px 64px; display: grid; gap: 28px; }
header { display: grid; gap: 10px; }
.eyebrow { font: 600 12px/1 var(--mono); letter-spacing: .12em; text-transform: uppercase; color: var(--muted); }
h1 { font: 700 clamp(26px, 5vw, 42px)/1.1 var(--display); margin: 0; text-wrap: balance; letter-spacing: -.01em; }
.datos { display: flex; flex-wrap: wrap; gap: 8px 20px; font: 400 13px/1.4 var(--mono); color: var(--muted); }
.datos b { color: var(--fg); font-weight: 600; }
.mapa { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; padding: 16px; display: grid; gap: 8px; }
.mapa h2, .clips h2 { font: 600 13px/1 var(--mono); letter-spacing: .1em; text-transform: uppercase; color: var(--muted); margin: 0; }
.svgbox { overflow-x: auto; }
svg { display: block; width: 100%; min-width: 560px; height: auto; }
svg text { font: 11px var(--mono); fill: var(--muted); }
svg .num { font: 600 11px var(--mono); fill: var(--bg); }
svg a { cursor: pointer; }
svg a:focus-visible circle { stroke: var(--fg); stroke-width: 2; }
.nota { font-size: 13px; color: var(--muted); margin: 0; }
.clips { display: grid; gap: 14px; }
.rejilla { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 18px; }
.clip { display: grid; gap: 10px; align-content: start; scroll-margin-top: 16px; }
.clip:target video { outline: 3px solid var(--accent); outline-offset: 3px; }
video { width: 100%; max-width: 100%; aspect-ratio: 9 / 16; background: var(--line); border-radius: 12px; display: block; object-fit: cover; }
.fila { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.id { font: 700 20px/1 var(--display); }
.chip { font: 600 11px/1 var(--mono); text-transform: uppercase; letter-spacing: .08em; padding: 5px 8px; border-radius: 999px;
  background: var(--accent-soft); color: var(--accent); }
.chip.drop { background: var(--heat); color: var(--bg); }
.puntaje { font: 600 13px var(--mono); color: var(--fg); font-variant-numeric: tabular-nums; }
.barra { height: 4px; border-radius: 4px; background: var(--line); overflow: hidden; }
.barra i { display: block; height: 100%; background: var(--accent); }
dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 12px; margin: 0; font: 400 12.5px/1.5 var(--mono); font-variant-numeric: tabular-nums; }
dt { color: var(--muted); } dd { margin: 0; text-align: right; }
@media (max-width: 480px) { .rejilla { grid-template-columns: 1fr 1fr; gap: 12px; } .id { font-size: 16px; } dl { font-size: 11px; } }
@media (prefers-reduced-motion: reduce) { * { scroll-behavior: auto !important; } }
</style>

<div class="wrap">
  <header>
    <span class="eyebrow">Clips del set · para aprobar</span>
    <h1>__TITULO__</h1>
    <div class="datos" id="datos"></div>
  </header>

  <section class="mapa" aria-label="Energía de graves del set">
    <h2>Energía de graves del set</h2>
    <div class="svgbox"><svg id="grafica" viewBox="0 0 1000 200" role="img" aria-label="Energía de graves a lo largo del set con los clips marcados"></svg></div>
    <p class="nota">Cada número marca un drop o entrada propuesta; la franja es lo que dura el clip. Toca un número para ir a su preview.</p>
  </section>

  <section class="clips">
    <h2>Clips propuestos</h2>
    <div class="rejilla" id="rejilla"></div>
  </section>
</div>

<script>
const D = __DATOS__;
const L = __LINEA__;
const mmss = s => { s = Math.max(0, s); const m = Math.floor(s / 60), r = s - m * 60; return (m >= 60 ? Math.floor(m / 60) + ":" + String(m % 60).padStart(2, "0") : m) + ":" + r.toFixed(1).padStart(4, "0"); };
const TIPOS = { drop: "Drop", entrada: "Entrada", pico: "Pico" };

document.getElementById("datos").innerHTML =
  `<span>Duración <b>${mmss(D.info.duracion)}</b></span><span>BPM típico <b>${D.bpm_mediano}</b></span>` +
  `<span>Imagen <b>${D.info.ancho}×${D.info.alto}${D.info.hdr ? " HDR" : ""}</b></span><span>Clips <b>${D.clips.length}</b></span>`;

(function grafica() {
  const svg = document.getElementById("grafica"), NS = "http://www.w3.org/2000/svg";
  const W = 1000, H = 200, ml = 8, mr = 8, mt = 26, mb = 24, dur = D.info.duracion;
  const x = t => ml + (t / dur) * (W - ml - mr);
  const vals = L.graves.slice().sort((a, b) => a - b);
  const lo = vals[Math.floor(vals.length * 0.03)] ?? 0, hi = vals[Math.floor(vals.length * 0.995)] ?? 1;
  const y = v => mt + (1 - Math.min(1, Math.max(0, (v - lo) / ((hi - lo) || 1)))) * (H - mt - mb);
  const el = (n, a) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const paso = dur > 3600 ? 900 : dur > 1200 ? 300 : dur > 300 ? 60 : 30;
  for (let t = 0; t <= dur; t += paso) {
    svg.append(el("line", { x1: x(t), x2: x(t), y1: mt, y2: H - mb, stroke: "var(--line)", "stroke-width": 1 }));
    const tx = el("text", { x: x(t), y: H - 6, "text-anchor": t === 0 ? "start" : "middle" }); tx.textContent = Math.round(t / 60) + " min"; svg.append(tx);
  }
  for (const c of D.clips) svg.append(el("rect", { x: x(c.ini), y: mt, width: Math.max(2, x(c.fin) - x(c.ini)), height: H - mt - mb, fill: "var(--accent-soft)" }));
  let d = "";
  L.t.forEach((t, i) => { d += (i ? "L" : "M") + x(t).toFixed(1) + " " + y(L.graves[i]).toFixed(1); });
  if (L.t.length) {
    svg.append(el("path", { d: d + `L${x(L.t.at(-1)).toFixed(1)} ${H - mb}L${x(L.t[0]).toFixed(1)} ${H - mb}Z`, fill: "var(--grave)", "fill-opacity": 0.18 }));
    svg.append(el("path", { d, fill: "none", stroke: "var(--grave)", "stroke-width": 1.4 }));
  }
  for (const c of D.clips) {
    const a = el("a", { href: "#clip-" + c.id, "aria-label": "Clip " + c.id });
    a.append(el("line", { x1: x(c.drop), x2: x(c.drop), y1: mt, y2: H - mb, stroke: c.tipo === "drop" ? "var(--heat)" : "var(--accent)", "stroke-width": 1.5 }));
    a.append(el("circle", { cx: x(c.drop), cy: 13, r: 10, fill: c.tipo === "drop" ? "var(--heat)" : "var(--accent)" }));
    const n = el("text", { x: x(c.drop), y: 17, "text-anchor": "middle", class: "num" }); n.textContent = c.id; a.append(n);
    svg.append(a);
  }
})();

const rej = document.getElementById("rejilla");
for (const c of D.clips) {
  const k = String(c.id).padStart(2, "0");
  const art = document.createElement("article");
  art.className = "clip"; art.id = "clip-" + c.id;
  art.innerHTML = `
    <video controls playsinline preload="none" poster="miniaturas/clip_${k}.jpg" src="preview/clip_${k}.mp4"></video>
    <div class="fila"><span class="id">#${c.id}</span><span class="chip ${c.tipo}">${TIPOS[c.tipo] || c.tipo}</span><span class="puntaje">${c.puntaje}/100</span></div>
    <div class="barra" aria-hidden="true"><i style="width:${Math.min(100, c.puntaje)}%"></i></div>
    <dl>
      <dt>Drop en el set</dt><dd>${mmss(c.drop)}</dd>
      <dt>Duración</dt><dd>${c.duracion.toFixed(1)} s</dd>
      <dt>Tempo</dt><dd>${c.bpm} BPM</dd>
      <dt>Compases</dt><dd>${c.compases_antes} antes + ${c.compases_despues} después</dd>
      <dt>Salto de graves</dt><dd>${c.detalle.salto_graves_db > 0 ? "+" : ""}${c.detalle.salto_graves_db} dB</dd>
      <dt>Movimiento</dt><dd>${Math.round(c.detalle.movimiento * 100)} %</dd>
    </dl>`;
  rej.append(art);
}
</script>
"""


def main():
    import argparse as _a
    ap = _a.ArgumentParser()
    ap.add_argument("trabajo")
    ap.add_argument("--titulo", default="")
    a = ap.parse_args()
    cand = json.load(open(os.path.join(a.trabajo, "candidatos.json"), encoding="utf-8"))
    linea = json.load(open(os.path.join(a.trabajo, "linea_tiempo.json"), encoding="utf-8"))
    cand["clips"] = [c for c in cand["clips"]
                     if os.path.exists(os.path.join(a.trabajo, "preview", f"clip_{c['id']:02d}.mp4"))]
    cand["clips"].sort(key=lambda c: c["id"])
    titulo = a.titulo or os.path.splitext(os.path.basename(cand["video"]))[0]
    seguro = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    html = (PLANTILLA.replace("__TITULO__", titulo.replace("<", "&lt;"))
            .replace("__DATOS__", seguro({k: cand[k] for k in ("info", "bpm_mediano", "clips")}))
            .replace("__LINEA__", seguro(linea)))
    ruta = os.path.join(a.trabajo, "index.html")
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(html)
    archivos = []
    for c in cand["clips"]:
        k = f"{c['id']:02d}"
        archivos += [f"preview/clip_{k}.mp4", f"miniaturas/clip_{k}.jpg"]
    print(ruta)
    print("files para el artifact:", json.dumps(archivos))


if __name__ == "__main__":
    main()
