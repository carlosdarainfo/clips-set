"""Renderiza clips verticales 9:16 de un set musical con efectos al ritmo.

Uso:
  python -I render.py <candidatos.json|plan.json> [--preview] [--solo 1,3,5] [--salida CARPETA]
                      [--efectos suave|media|fuerte|ninguno] [--encuadre recorte|difuminado]

Lee la lista "clips" del JSON (la de analizar.py o una editada a mano) y por cada clip:
  - audio: corte exacto en compás, entrada de 20 ms, salida en fade de 1 beat, loudnorm -14 LUFS.
  - imagen: HDR (HLG/PQ) -> SDR bt709, encuadre 9:16 (recorte centrado en el movimiento
    o video completo sobre fondo difuminado), empuje lento durante el build, golpe de zoom
    y destello en el drop, pulsos de zoom en cada beat después del drop, con desenfoque de
    movimiento real (promedio de sub-cuadros).
  - textos opcionales (Montserrat Black) con aparición pop.

--preview: 540x960, rápido y liviano, a <trabajo>/preview/ (para aprobar en un artifact).
Final: 1080x1920 30 fps CRF 18 a --salida (por defecto <trabajo>/Final).

Campos por clip (todos opcionales menos ini/fin/beats/drop_rel):
  "encuadre": "recorte" | "difuminado"     "cx": "auto" | 0..1     "cy": 0..1
  "efectos": "suave" | "media" | "fuerte" | "ninguno"
  "textos": [{"desde": 0, "hasta": 7.4, "texto": "ESPERA EL DROP", "pos": "arriba"|"centro"|"abajo"}]
  "nombre": "clip_01"
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from comun import COLOR, caja_vertical, centro_auto, info, prefiltro  # noqa: E402

def _fuentes():
    """Carpeta de fuentes para libass: CLIPS_SET_FUENTES, fonts/ de la skill o C:/Windows/Fonts.

    En Mac y Linux libass usa las fuentes del sistema (fontconfig), así que puede quedar vacía.
    """
    propia = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")
    for d in (os.environ.get("CLIPS_SET_FUENTES", ""), propia, "C:/Windows/Fonts"):
        if d and os.path.isdir(d):
            return d.replace("\\", "/")
    return ""


FUENTES = _fuentes()
# empuje antes del drop, golpe en el drop, pulso por beat, beats con pulso después del drop
PRESETS = {
    "ninguno": (0.0, 0.0, 0.0, 0),
    "suave": (0.04, 0.06, 0.012, 8),
    "media": (0.06, 0.10, 0.025, 16),
    "fuerte": (0.08, 0.15, 0.04, 32),
}


def audio(video, c, ruta, dur):
    beats = c["beats"]
    fo = min(max(beats[-1] - beats[-2], 0.3), 1.0) if len(beats) > 1 else 0.5
    crudo = ruta + ".crudo.wav"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{c['ini']:.3f}", "-t", f"{dur:.3f}", "-i", video, "-map", "0:a:0",
         "-af", f"afade=t=in:d=0.02,afade=t=out:st={dur - fo:.3f}:d={fo:.3f}", "-ar", "48000", "-ac", "2", crudo],
        check=True,
    )
    m = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", crudo, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True,
    ).stderr
    j = json.loads(m[m.rindex("{"): m.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
          f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", crudo, "-af", f"{ln},aresample=48000", ruta], check=True)
    os.remove(crudo)


def ass(c, W, H, ruta):
    textos = c.get("textos") or []
    if not textos:
        return False
    tam, borde, sombra = round(H * 0.05), max(2, round(H * 0.0045)), max(1, round(H * 0.002))
    cab = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
    )
    estilos = {"arriba": (8, 0.15), "centro": (5, 0.0), "abajo": (2, 0.22)}
    for nom, (al, mv) in estilos.items():
        cab += (f"Style: {nom},Montserrat Black,{tam},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,"
                f"1,0,1,{borde},{sombra},{al},{round(W * 0.08)},{round(W * 0.08)},{round(H * mv)},1\n")
    cab += "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"

    def ts(s):
        s = max(s, 0)
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"

    for t in textos:
        pop = r"{\fad(60,160)\fscx70\fscy70\t(0,150,\fscx100\fscy100)}"
        cab += f"Dialogue: 0,{ts(t['desde'])},{ts(t['hasta'])},{t.get('pos', 'arriba')},,0,0,0,,{pop}{t['texto']}\n"
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(cab)
    return True


def curva_zoom(c, preset):
    empuje, golpe, pulso, nb = PRESETS[preset]
    beats = np.array(c["beats"])
    drop = c["drop_rel"]
    kd = int(np.argmin(np.abs(beats - drop)))
    largo = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.47
    tau = 0.35 * largo
    amp = np.zeros(len(beats))
    for k in range(kd, len(beats)):
        d = k - kd
        if d == 0:
            amp[k] = golpe
        elif d < nb:
            amp[k] = pulso * (1.6 if d % 4 == 0 else 1.0)
        elif preset == "fuerte" and d % 4 == 0:
            amp[k] = pulso
    rng = np.random.default_rng(c.get("id", 0))
    sac = rng.uniform(-1, 1, 2) * (0.012 if preset == "fuerte" else 0.0)

    def z(t):
        base = 1 + empuje * (t / drop) ** 2 if 0 < drop and t < drop else 1.0
        k = np.searchsorted(beats, t, side="right") - 1
        golpe_t = amp[k] * np.exp(-(t - beats[k]) / tau) if k >= 0 else 0.0
        return base + golpe_t

    def centro(t):
        cx, cy = 0.5, 0.45
        if t >= drop and sac.any():
            e = np.exp(-(t - drop) / (2 * tau)) * np.cos(2 * np.pi * (t - drop) / (0.7 * tau))
            cx, cy = cx + sac[0] * e, cy + sac[1] * e
        return cx, cy

    def destello(t):
        return 0.0 if preset == "ninguno" or t < drop else 0.75 * np.exp(-(t - drop) / 0.06)

    return z, centro, destello


def lector(video, inf, c, dur, WS, HS, fps, encuadre, cx, cy):
    pre = prefiltro(inf)
    if encuadre == "difuminado":
        ws, hs = WS // 6 // 2 * 2, HS // 6 // 2 * 2
        fc = (f"[0:v]fps={fps},{pre},split[a][b];"
              f"[a]scale={ws}:{hs}:force_original_aspect_ratio=increase,crop={ws}:{hs},gblur=sigma=5,"
              f"scale={WS}:{HS},eq=brightness=-0.10:saturation=1.15[f];"
              f"[b]scale={WS}:-2:flags=lanczos[p];[f][p]overlay=(W-w)/2:(H-h)/2,scale={COLOR},format=rgb24[o]")
        args = ["-filter_complex", fc, "-map", "[o]"]
    else:
        cw, ch, x, y = caja_vertical(inf, cx, cy)
        args = ["-map", "0:v:0", "-vf",
                f"fps={fps},{pre},crop={cw}:{ch}:{x}:{y},scale={WS}:{HS}:flags=lanczos:{COLOR},format=rgb24"]
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-ss", f"{c['ini']:.3f}", "-t", f"{dur + 0.5:.3f}", "-i", video] + args
        + ["-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    tam = WS * HS * 3
    try:
        while True:
            b = p.stdout.read(tam)
            if len(b) < tam:
                break
            yield Image.frombuffer("RGB", (WS, HS), b, "raw", "RGB", 0, 1)
    finally:
        p.kill()
        p.wait()


def recorte(img, z, cx, cy, W, H, WS, HS):
    w, h = WS / z, HS / z
    x0 = min(max(cx * WS - w / 2, 0), WS - w)
    y0 = min(max(cy * HS - h / 2, 0), HS - h)
    return np.asarray(img.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + w, y0 + h)), dtype=np.float32)


def render_clip(video, inf, c, carpeta, W, H, fps, crf, preset_x264, kbps, defs, nsub=6):
    nombre = c.get("nombre") or f"clip_{c['id']:02d}"
    dur = c["fin"] - c["ini"]
    nfr = int(round(dur * fps))
    encuadre = c.get("encuadre", defs["encuadre"])
    efectos = c.get("efectos", defs["efectos"])
    cx, cy = c.get("cx", "auto"), c.get("cy", 0.5)
    if encuadre == "recorte" and cx == "auto":
        cx, conf = centro_auto(video, inf, c["ini"], c["fin"])
        print(f"  {nombre}: centro automático cx={cx:.2f} (confianza {conf:.1f})", flush=True)
    SS = 1.25
    WS, HS = int(round(W * SS / 2) * 2), int(round(H * SS / 2) * 2)
    tmp = os.path.join(carpeta, f"_{nombre}")
    audio(video, c, tmp + ".wav", dur)
    tiene_ass = ass(c, W, H, tmp + ".ass")

    vf = []
    if tiene_ass:
        vf.append(f"ass='_{nombre}.ass'" + (f":fontsdir='{FUENTES.replace(':', chr(92) + ':')}'" if FUENTES else ""))
    vf.append("format=yuv420p")
    enc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
         "-i", f"_{nombre}.wav", "-map", "0:v", "-map", "1:a", "-vf", ",".join(vf),
         "-c:v", "libx264", "-preset", preset_x264, "-crf", str(crf), "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
         "-c:a", "aac", "-b:a", f"{kbps}k", "-shortest", "-movflags", "+faststart", f"{nombre}.mp4"],
        stdin=subprocess.PIPE, cwd=carpeta,
    )
    z, centro, destello = curva_zoom(c, efectos)
    n, ultimo = 0, None
    for img in lector(video, inf, c, dur, WS, HS, fps, encuadre, cx, cy):
        if n >= nfr:
            break
        t0 = n / fps
        subs = [t0 + (k + 0.5) / (nsub * fps) for k in range(nsub)]
        zs = [z(t) for t in subs]
        ccx, ccy = centro(t0 + 0.5 / fps)
        if max(zs) / min(zs) < 1.004:
            f = recorte(img, zs[nsub // 2], ccx, ccy, W, H, WS, HS)
        else:
            f = sum(recorte(img, zz, ccx, ccy, W, H, WS, HS) for zz in zs) / len(zs)
        fl = destello(t0)
        if fl > 0.01:
            f = f + (255 - f) * fl
        ultimo = np.clip(f + 0.5, 0, 255).astype(np.uint8).tobytes()
        enc.stdin.write(ultimo)
        n += 1
    while n < nfr and ultimo is not None:  # si el video termina antes, repetir el último cuadro
        enc.stdin.write(ultimo)
        n += 1
    enc.stdin.close()
    enc.wait()
    for ext in (".wav", ".ass"):
        if os.path.exists(tmp + ext):
            os.remove(tmp + ext)
    return os.path.join(carpeta, f"{nombre}.mp4")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("json")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--solo", default="")
    ap.add_argument("--salida", default="")
    ap.add_argument("--efectos", default="media", choices=list(PRESETS))
    ap.add_argument("--encuadre", default="recorte", choices=["recorte", "difuminado"])
    a = ap.parse_args()

    plan = json.load(open(a.json, encoding="utf-8"))
    video = plan["video"]
    inf = info(video)
    trabajo = os.path.dirname(os.path.abspath(a.json))
    clips = plan["clips"]
    if a.solo:
        ids = {int(x) for x in a.solo.split(",")}
        clips = [c for c in clips if c["id"] in ids]
    defs = {"efectos": plan.get("efectos", a.efectos), "encuadre": plan.get("encuadre", a.encuadre)}
    fps = plan.get("fps", 30)
    if a.preview:
        W, H, crf, px, kbps = 540, 960, 30, "veryfast", 96
        carpeta = a.salida or os.path.join(trabajo, "preview")
    else:
        W, H = plan.get("ancho", 1080), plan.get("alto", 1920)
        crf, px, kbps = plan.get("crf", 18), "medium", 192
        carpeta = a.salida or plan.get("salida") or os.path.join(trabajo, "Final")
    os.makedirs(carpeta, exist_ok=True)
    for c in clips:
        t = time.time()
        ruta = render_clip(video, inf, c, carpeta, W, H, fps, crf, px, kbps, defs, 3 if a.preview else 6)
        print(f"listo {ruta}  ({c['fin'] - c['ini']:.1f} s en {time.time() - t:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
