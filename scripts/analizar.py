"""Analiza un set musical (DJ set, live set) y propone los mejores clips verticales.

Uso:
  python -I analizar.py <video> <carpeta_trabajo> [--clips 12] [--antes 8] [--dur 30]
                        [--min 15] [--max 60] [--sin-video]

Qué hace (solo numpy + ffmpeg, sin librosa):
  1. Extrae el audio a 22 050 Hz mono y calcula bandas de energía (graves 30-150 Hz,
     agudos 4-11 kHz, 24 bandas logarítmicas) y la curva de ataques (spectral flux).
  2. Estima el BPM por ventanas de ~24 s (autocorrelación con preferencia por 70-180 BPM)
     y sigue los beats con programación dinámica (Ellis 2007), así respeta cambios de tempo
     entre canciones.
  3. Para cada beat calcula el "salto de graves" (los 4 compases siguientes contra los
     4 anteriores), la profundidad del breakdown previo, el nivel de energía y la novedad
     tímbrica. Los máximos son drops o entradas de canción.
  4. Mide el movimiento de la imagen (fotogramas clave a 1 fps) para premiar momentos con
     público/DJ activos.
  5. Arma cada clip alineado a compases: empieza N compases antes del drop (por defecto
     ~8 s) y termina en un final de frase (4, 8 o 16 compases después).

Salida en <carpeta_trabajo>:
  candidatos.json  - clips ordenados por puntaje, con beats relativos para el render.
  linea_tiempo.json - energía por compás de todo el set (para la gráfica del preview).
  miniaturas/clip_XX.jpg - fotograma justo después del drop.
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from comun import info, prefiltro  # noqa: E402

SR, HOP, NFFT = 22050, 512, 2048
FR = SR / HOP  # cuadros de análisis por segundo (~43)
T0 = NFFT / 2 / SR  # centro de la primera ventana


# ---------------------------------------------------------------- audio
def rasgos(video):
    f = np.fft.rfftfreq(NFFT, 1 / SR)
    bordes = np.geomspace(30, 11000, 25)
    M = np.zeros((24, len(f)), np.float32)
    for i, (a, b) in enumerate(zip(bordes[:-1], bordes[1:])):
        M[i, (f >= a) & (f < b)] = 1
    bajo = ((f >= 30) & (f < 150)).astype(np.float32)
    agudo = ((f >= 4000) & (f < 11000)).astype(np.float32)
    ven = np.hanning(NFFT).astype(np.float32)

    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", video, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
        stdout=subprocess.PIPE,
    )
    resto = np.zeros(0, np.float32)
    trozos = []
    while True:
        b = p.stdout.read(SR * 2 * 30)
        if not b:
            break
        if len(b) % 2:
            b = b[:-1]
        x = np.concatenate([resto, np.frombuffer(b, np.int16).astype(np.float32) / 32768])
        n = (len(x) - NFFT) // HOP + 1
        if n <= 0:
            resto = x
            continue
        cuadros = np.lib.stride_tricks.sliding_window_view(x, NFFT)[::HOP][:n]
        S = np.abs(np.fft.rfft(cuadros * ven, axis=1)) ** 2
        trozos.append(np.column_stack([S @ M.T, S @ bajo, S @ agudo, S.sum(1)]).astype(np.float32))
        resto = x[n * HOP:]
    p.wait()
    if not trozos:
        sys.exit("El video no tiene audio que analizar.")
    R = np.concatenate(trozos)
    db = 10 * np.log10(R + 1e-10)
    return {"bandas": db[:, :24], "graves": db[:, 24], "agudos": db[:, 25], "total": db[:, 26]}


def suavizar(x, n):
    n = max(1, int(n))
    return np.convolve(x, np.ones(n) / n, mode="same")


def ataques(bandas):
    d = np.diff(bandas, axis=0, prepend=bandas[:1])
    o = np.maximum(d, 0).sum(1)
    o = o - suavizar(o, FR)  # quitar la tendencia lenta
    o = np.maximum(o, 0)
    return o / (o.std() + 1e-9)


def tempo_local(o, ventana=1024, paso=256, bpm_min=70, bpm_max=180):
    """BPM por ventana; devuelve el periodo (en cuadros) para cada cuadro."""
    lmin, lmax = int(60 * FR / bpm_max), int(np.ceil(60 * FR / bpm_min))
    centros, periodos = [], []
    for a in range(0, max(1, len(o) - ventana + 1), paso):
        s = o[a:a + ventana]
        s = s - s.mean()
        F = np.fft.rfft(s, 2 * len(s))
        ac = np.fft.irfft(F * np.conj(F))[: len(s)]
        if ac[0] <= 0:
            continue
        ac /= ac[0]
        lags = np.arange(lmin, lmax + 1)
        dobles = np.minimum(2 * lags, len(ac) - 1)
        bpm = 60 * FR / lags
        prior = np.exp(-0.5 * (np.log2(bpm / 120) / 0.6) ** 2)
        punt = (ac[lags] + 0.5 * ac[dobles]) * prior
        k = int(np.argmax(punt))
        l = float(lags[k])
        if 0 < k < len(lags) - 1:  # interpolación parabólica para afinar el periodo
            y0, y1, y2 = punt[k - 1], punt[k], punt[k + 1]
            den = y0 - 2 * y1 + y2
            if den != 0:
                l += 0.5 * (y0 - y2) / den
        centros.append(a + ventana / 2)
        periodos.append(l)
    if not periodos:
        return np.full(len(o), 60 * FR / 120)
    per = np.array(periodos)
    if len(per) >= 5:  # mediana móvil para que un error suelto no cambie el tempo
        pad = np.pad(per, 2, mode="edge")
        per = np.array([np.median(pad[i:i + 5]) for i in range(len(per))])
    return np.interp(np.arange(len(o)), centros, per)


def seguir_beats(o, periodo, rigidez=100.0):
    n = len(o)
    punt = o.astype(np.float64).copy()
    atras = -np.ones(n, np.int64)
    for t in range(n):
        p = periodo[t]
        lo, hi = int(t - 2 * p), int(t - p / 2)
        if hi <= 0:
            continue
        lo = max(lo, 0)
        prev = np.arange(lo, hi)
        cand = punt[lo:hi] - rigidez * np.log((t - prev) / p) ** 2
        k = int(np.argmax(cand))
        punt[t] = o[t] + cand[k]
        atras[t] = lo + k
    fin = n - int(periodo[-1])
    t = fin + int(np.argmax(punt[fin:]))
    beats = [t]
    while atras[t] >= 0:
        t = int(atras[t])
        beats.append(t)
    return np.array(beats[::-1])


# ---------------------------------------------------------------- video
def movimiento(video, inf):
    """Movimiento por segundo usando solo fotogramas clave (rápido incluso en 4K)."""
    W, H = 64, 36
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-skip_frame", "nokey", "-i", video, "-map", "0:v:0",
         "-vf", f"fps=1,scale={W}:{H},format=gray", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    tam, ant, mov = W * H, None, []
    while True:
        b = p.stdout.read(tam)
        if len(b) < tam:
            break
        f = np.frombuffer(b, np.uint8).astype(np.float32)
        mov.append(0.0 if ant is None else float(np.abs(f - ant).mean()))
        ant = f
    p.wait()
    m = np.array(mov)
    if len(m) == 0:
        return m
    # los fotogramas repetidos dan 0: tomar el máximo en una ventana de 3 s
    pad = np.pad(m, 1, mode="edge")
    return np.maximum(np.maximum(pad[:-2], pad[1:-1]), pad[2:])


# ---------------------------------------------------------------- clips
def por_beat(x, B):
    lim = np.append(B, B[-1] + (B[-1] - B[-2] if len(B) > 1 else 20))
    return np.array([x[a:max(a + 1, b)].mean(axis=0) for a, b in zip(lim[:-1], lim[1:])])


def media_ventana(x, i, a, b):
    s = x[max(i + a, 0):max(i + b, 0)]
    return s.mean(axis=0) if len(s) else np.nan


def normal(x):
    x = np.nan_to_num(x, nan=0.0)
    esc = np.percentile(x[x > 0], 95) if np.any(x > 0) else 1.0
    return np.clip(x / (esc + 1e-9), 0, 1)


def elegir_compases(seg_compas, objetivo, opciones):
    return min(opciones, key=lambda n: abs(n * seg_compas - objetivo))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("trabajo")
    ap.add_argument("--clips", type=int, default=12)
    ap.add_argument("--antes", type=float, default=8.0, help="segundos aprox. antes del drop")
    ap.add_argument("--dur", type=float, default=30.0, help="duración objetivo del clip")
    ap.add_argument("--min", type=float, default=15.0)
    ap.add_argument("--max", type=float, default=60.0)
    ap.add_argument("--sin-video", action="store_true", help="no medir movimiento de la imagen")
    a = ap.parse_args()

    os.makedirs(os.path.join(a.trabajo, "miniaturas"), exist_ok=True)
    t_ini = time.time()
    inf = info(a.video)
    print(f"video: {inf['ancho']}x{inf['alto']} {inf['fps']:.2f} fps, {inf['duracion'] / 60:.1f} min, "
          f"{'HDR' if inf['hdr'] else 'SDR'}", flush=True)
    if not inf["audio"]:
        sys.exit("El video no tiene pista de audio.")

    R = rasgos(a.video)
    o = ataques(R["bandas"])
    periodo = tempo_local(o)
    B = seguir_beats(o, periodo)
    tb = B / FR + T0  # tiempo de cada beat (s)
    print(f"audio analizado: {len(B)} beats en {time.time() - t_ini:.0f} s", flush=True)

    graves = por_beat(R["graves"], B)
    total = por_beat(R["total"], B)
    agudos = por_beat(R["agudos"], B)
    bandas = por_beat(R["bandas"], B)
    bz = (bandas - bandas.mean(0)) / (bandas.std(0) + 1e-6)
    bpm_beat = 60 / np.gradient(tb)
    n = len(B)

    # peso de graves: cuánto del sonido está en 30-150 Hz. Un riser o redoble sube la energía
    # pero con agudos; el drop es cuando el bombo y el bajo vuelven a dominar.
    peso = graves - total
    salto = np.array([media_ventana(graves, i, 0, 16) - media_ventana(graves, i, -16, 0) for i in range(n)])
    peso_desp = np.array([media_ventana(peso, i, 0, 16) for i in range(n)])
    salto_peso = peso_desp - np.array([media_ventana(peso, i, -8, 0) for i in range(n)])
    # el salto solo cuenta si lo que viene después de verdad tiene graves dominantes (no un riser)
    rango_peso = np.argsort(np.argsort(np.nan_to_num(peso_desp, nan=-1e9))) / max(n - 1, 1)
    salto_peso = salto_peso * rango_peso ** 2
    g8 = suavizar(graves, 8)
    prof = np.array([media_ventana(graves, i, 0, 16) - (g8[max(i - 32, 0):i].min() if i > 0 else np.nan)
                     for i in range(n)])
    despues = np.array([media_ventana(total, i, 0, 32) for i in range(n)])
    orden = np.argsort(np.argsort(np.nan_to_num(despues, nan=-1e9)))
    nivel = orden / max(n - 1, 1)
    novedad = np.array([np.linalg.norm(media_ventana(bz, i, 0, 16) - media_ventana(bz, i, -16, 0))
                        if 16 <= i <= n - 16 else 0.0 for i in range(n)])
    golpe = np.diff(graves, prepend=graves[:1])  # el drop cae sobre un bombo fuerte

    punt_audio = 0.15 * normal(salto) + 0.25 * normal(salto_peso) + 0.20 * normal(prof) + 0.25 * nivel + 0.15 * normal(novedad)
    punt_audio[:16] = 0
    punt_audio[-16:] = 0

    mov_beat = np.zeros(n)
    if not a.sin_video:
        m = movimiento(a.video, inf)
        if len(m):
            seg = np.clip(tb.astype(int), 0, len(m) - 1)
            mov_beat = m[seg]
            print(f"movimiento medido: {len(m)} s de imagen", flush=True)
    mov_desp = np.array([media_ventana(mov_beat, i, 0, 32) for i in range(n)])
    mov_rank = np.argsort(np.argsort(np.nan_to_num(mov_desp))) / max(n - 1, 1) if mov_beat.any() else np.zeros(n)
    punt = 0.8 * punt_audio + 0.2 * mov_rank

    # elegir picos separados al menos 16 compases
    elegidos = []
    for i in np.argsort(-punt):
        if punt[i] <= 0 or len(elegidos) >= a.clips:
            break
        if any(abs(i - j) < 64 for j in elegidos):
            continue
        # afinar al beat con el golpe de graves más fuerte (±2 beats)
        lo, hi = max(i - 2, 16), min(i + 3, n - 16)
        if hi > lo:
            i = lo + int(np.argmax(golpe[lo:hi]))
        elegidos.append(int(i))

    clips = []
    for k, i in enumerate(elegidos, 1):
        a0, a1 = max(i - 16, 0), min(i + 16, n - 1)
        bpm = 60 * (a1 - a0) / float(tb[a1] - tb[a0])  # promedio sobre 32 beats: más fino que beat a beat
        compas = 4 * 60 / bpm
        npre = elegir_compases(compas, a.antes, [2, 4, 8])
        npost = elegir_compases(compas, a.dur - npre * compas, [4, 8, 16])
        while (npre + npost) * compas > a.max and npost > 4:
            npost //= 2
        while (npre + npost) * compas < a.min and npost < 32:
            npost *= 2
        ib = max(i - 4 * npre, 0)
        fb = min(i + 4 * npost, n - 1)
        ini, fin = float(tb[ib]), float(tb[fb])
        tipo = "drop" if salto[i] > 6 and prof[i] > 8 else ("entrada" if novedad[i] > np.percentile(novedad, 80) else "pico")
        clips.append({
            "id": k,
            "tipo": tipo,
            "ini": round(ini, 3),
            "fin": round(fin, 3),
            "drop": round(float(tb[i]), 3),
            "drop_rel": round(float(tb[i]) - ini, 3),
            "duracion": round(fin - ini, 2),
            "bpm": round(bpm, 1),
            "compases_antes": int((i - ib) // 4),
            "compases_despues": int((fb - i) // 4),
            "puntaje": int(round(100 * punt[i])),
            "detalle": {
                "salto_graves_db": round(float(salto[i]), 1),
                "breakdown_db": round(float(np.nan_to_num(prof[i])), 1),
                "nivel_energia": round(float(nivel[i]), 2),
                "novedad": round(float(novedad[i]), 2),
                "movimiento": round(float(mov_rank[i]), 2),
            },
            "beats": [round(float(t - ini), 3) for t in tb[ib:fb + 1]],
            "texto_sugerido": "ESPERA EL DROP" if tipo == "drop" else "",
        })

    for c in clips:
        t = min(c["drop"] + 0.5, inf["duracion"] - 0.1)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", a.video, "-frames:v", "1",
             "-vf", f"{prefiltro(inf)},scale=480:-2", "-q:v", "4",
             os.path.join(a.trabajo, "miniaturas", f"clip_{c['id']:02d}.jpg")],
            check=False,
        )

    # línea de tiempo por compás (para la gráfica)
    paso = 4
    linea = {
        "t": [round(float(x), 2) for x in tb[::paso]],
        "graves": [round(float(x), 1) for x in suavizar(graves, 4)[::paso]],
        "total": [round(float(x), 1) for x in suavizar(total, 4)[::paso]],
        "agudos": [round(float(x), 1) for x in suavizar(agudos, 4)[::paso]],
        "bpm": [round(float(x), 1) for x in suavizar(bpm_beat, 16)[::paso]],
    }
    salida = {
        "video": os.path.abspath(a.video),
        "info": inf,
        "bpm_mediano": round(float(np.median(60 * 32 / (tb[32:] - tb[:-32]))) if n > 32 else float(np.median(bpm_beat)), 1),
        "clips": clips,
    }
    with open(os.path.join(a.trabajo, "candidatos.json"), "w", encoding="utf-8") as fh:
        json.dump(salida, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(a.trabajo, "linea_tiempo.json"), "w", encoding="utf-8") as fh:
        json.dump(linea, fh)

    print(f"BPM mediano: {salida['bpm_mediano']}  |  {len(clips)} candidatos  |  {time.time() - t_ini:.0f} s")
    for c in clips:
        mm, ss = divmod(c["drop"], 60)
        print(f"  #{c['id']:>2} {c['tipo']:<8} drop {int(mm):02d}:{ss:05.2f}  {c['duracion']:5.1f} s  "
              f"{c['bpm']:5.1f} BPM  {c['compases_antes']}+{c['compases_despues']} compases  puntaje {c['puntaje']}")


if __name__ == "__main__":
    main()
