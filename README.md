# clips-set

Skill de Claude Code que saca clips verticales 9:16 para TikTok, Reels y Shorts de un video largo de **set musical**: DJ set, live set, fiesta o concierto electrónico.

- Encuentra los **drops** y las entradas de canción solo con el audio: BPM, beats, salto de graves y breakdowns.
- Corta **alineado a compases**: empieza unos compases antes del drop y termina al cerrar la frase musical.
- Reencuadra a vertical siguiendo el movimiento, o pone el cuadro completo sobre fondo difuminado.
- Agrega efectos al ritmo: empuje en el build, golpe de zoom con destello en el drop y pulsos por beat.
- Convierte HDR de iPhone a SDR y normaliza el audio a −14 LUFS.
- Primero arma una página con previews para aprobar y luego renderiza 1080x1920 a 30 fps.

## Instalación

**En un proyecto** (solo ese proyecto la usa):

```bash
git clone https://github.com/carlosdarainfo/clips-set .claude/skills/clips-set
```

**Global** (todos tus proyectos):

```bash
git clone https://github.com/carlosdarainfo/clips-set ~/.claude/skills/clips-set
```

Reinicia Claude Code o abre una sesión nueva para que aparezca la skill.

### Requisitos
- **FFmpeg** en el PATH, con `zscale` y `libass`. En Windows sirve la build "full" de gyan.dev; en Mac, `brew install ffmpeg`.
- **Python 3.9+** con numpy y Pillow:

  ```bash
  python -m pip install numpy pillow
  ```
- Opcional: fuente **Montserrat Black** (Google Fonts) para los textos.

## Uso

En Claude Code:

> saca clips de mi set: `D:/videos/set-sabado.mp4`

Claude analiza el set y te muestra los mejores momentos con su puntaje. Después arma los previews, tú eliges y ajustas (encuadre, intensidad de efectos, textos) y renderiza los finales en `Final/`.

Los scripts también se pueden correr a mano:

```bash
python -I scripts/analizar.py set.mp4 trabajo --clips 12 --antes 8 --dur 30
python -I scripts/render.py trabajo/candidatos.json --preview
python -I scripts/pagina.py trabajo --titulo "Mi set"
python -I scripts/render.py trabajo/plan.json --salida Final
```

El detalle de cada paso y de los campos de `plan.json` está en [SKILL.md](SKILL.md).
