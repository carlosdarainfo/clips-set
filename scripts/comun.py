"""Funciones compartidas: datos del video, HDR -> SDR y centro automático del encuadre 9:16."""
import json
import subprocess

import numpy as np

TONEMAP = "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
COLOR = "in_color_matrix=bt709:out_color_matrix=bt709:in_range=tv:out_range=tv"


def info(video):
    """Ancho, alto, duración, fps y si es HDR (HLG o PQ), con la rotación ya aplicada."""
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", video],
        capture_output=True, text=True, check=True,
    )
    d = json.loads(p.stdout)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    if abs(rot) % 180 == 90:
        w, h = h, w
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    trc = v.get("color_transfer", "")
    return {
        "ancho": w, "alto": h, "fps": fps,
        "duracion": float(d["format"]["duration"]),
        "hdr": trc in ("arib-std-b67", "smpte2084"),
        "audio": any(s["codec_type"] == "audio" for s in d["streams"]),
    }


def prefiltro(inf):
    """Filtro que deja la imagen en SDR bt709 (tonemap solo si el video es HDR)."""
    return TONEMAP if inf["hdr"] else "format=yuv420p"


def caja_vertical(inf, cx=0.5, cy=0.5):
    """Rectángulo 9:16 más grande que cabe en la fuente, desplazado según cx, cy (0..1)."""
    w, h = inf["ancho"], inf["alto"]
    if w / h > 9 / 16:
        ch = h
        cw = int(round(h * 9 / 16 / 2) * 2)
    else:
        cw = w
        ch = int(round(w * 16 / 9 / 2) * 2)
    x = int(round((w - cw) * min(max(cx, 0), 1)))
    y = int(round((h - ch) * min(max(cy, 0), 1)))
    return cw, ch, x, y


def centro_auto(video, inf, ini, fin, muestras=40):
    """Centro horizontal donde se concentra el movimiento (DJ, manos, público) en el tramo.

    Lee el tramo a baja resolución, suma la diferencia entre fotogramas por columna
    y devuelve el centro ponderado como cx (0..1) para caja_vertical, más un valor de
    confianza. Si casi no hay movimiento devuelve 0.5.
    """
    W, H = 160, max(2, int(round(160 * inf["alto"] / inf["ancho"] / 2) * 2))
    paso = max((fin - ini) / muestras, 0.1)
    vf = f"fps={1 / paso:.4f},{prefiltro(inf)},scale={W}:{H},format=gray"
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{ini:.3f}", "-t", f"{fin - ini:.3f}", "-i", video,
         "-map", "0:v:0", "-vf", vf, "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    )
    f = np.frombuffer(p.stdout, np.uint8)
    n = len(f) // (W * H)
    if n < 3:
        return 0.5, 0.0
    f = f[: n * W * H].reshape(n, H, W).astype(np.float32)
    mov = np.abs(np.diff(f, axis=0)).mean(axis=(0, 1))  # energía de movimiento por columna
    mov = np.convolve(mov, np.ones(9) / 9, mode="same")
    if mov.max() < 1.0:
        return 0.5, 0.0
    peso = np.maximum(mov - np.median(mov), 0) ** 2
    if peso.sum() == 0:
        return 0.5, 0.0
    x = float((peso * np.arange(W)).sum() / peso.sum()) / W  # centro del movimiento, 0..1
    # convertir centro deseado a desplazamiento de la caja 9:16
    cw, _, _, _ = caja_vertical(inf)
    frac = cw / inf["ancho"]
    if frac >= 0.999:
        return 0.5, 0.0
    cx = (x - frac / 2) / (1 - frac)
    conf = float(peso.max() / (peso.mean() + 1e-6))
    return float(min(max(cx, 0), 1)), conf
