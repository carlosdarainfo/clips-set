---
name: clips-set
description: >
  Saca clips verticales 9:16 para TikTok, Reels y Shorts de un video largo de set musical
  (DJ set, live set, fiesta, concierto electrónico). Encuentra los drops y entradas de canción
  analizando el audio (BPM, beats, salto de graves, breakdowns), corta alineado a compases,
  reencuadra a vertical y agrega efectos al ritmo (golpe de zoom y destello en el drop, pulsos
  por beat). Primero muestra previews en un artifact para aprobar; luego renderiza 1080x1920.
  Usar cuando digan "clips del set", "sacar clips de mi set", "drops del set", "clips de DJ",
  "reels del set", "cortar el set", "videos verticales del set musical".
allowed-tools:
  - Bash
  - Read
  - Write
  - Edit
  - Artifact
  - AskUserQuestion
---

# clips-set: clips verticales de un set musical

Un set no tiene diálogo: los mejores momentos se encuentran por la música. El clip ideal
arranca unos compases antes del drop (tensión), cae en el drop (golpe) y termina al cierre
de una frase musical. Todo el corte va alineado a beats y compases, nunca a segundos sueltos.

## Dónde están los scripts
`$S` es la carpeta `scripts/` que está junto a este SKILL.md. Según dónde se instaló, es una de estas:
- en el proyecto: `<proyecto>/.claude/skills/clips-set/scripts`
- global: `~/.claude/skills/clips-set/scripts`

Usar ruta absoluta y con `/` también en Windows.

## Requisitos (revisar la primera vez)
- **FFmpeg** en el PATH, compilado con `zscale` (para videos HDR) y `libass` (para textos).
  Las builds "full" de gyan.dev (Windows) y Homebrew (Mac) ya los traen.
  Revisar con `ffmpeg -hide_banner -filters | grep -E "zscale|ass"`.
- **Python 3.9+** con `numpy` y `Pillow`. Si faltan: `python -m pip install numpy pillow`.
  En Mac y Linux el comando puede ser `python3`. Siempre correr los scripts con `-I`.
- **Fuente Montserrat Black** instalada en el sistema (gratis en Google Fonts) para los textos.
  Si no está, libass usa otra fuente y el clip igual sale.
  También se puede poner el `.ttf` en `clips-set/fonts/` o apuntar la variable `CLIPS_SET_FUENTES` a la carpeta.

## Flujo

### 1. Ubicar el video y la carpeta de trabajo
- Pedir la ruta del video del set si no la dieron. Puede pesar varios GB y durar horas: no copiarlo.
- Carpeta de trabajo: `<proyecto>/clips-set/<nombre-del-set>/` (o junto al video si no hay proyecto).
- Preguntar con AskUserQuestion solo lo que no se sepa: cuántos clips (por defecto 10-12),
  duración objetivo (por defecto ~30 s) y si hay nombre del DJ o del evento para el texto.

### 2. Analizar
```bash
python -I "$S/analizar.py" "<video>" "<trabajo>" --clips 12 --antes 8 --dur 30
```
- `--antes`: segundos aprox. antes del drop (se redondea a 2, 4 u 8 compases).
- `--dur`: duración objetivo (el final se ajusta a 4, 8 o 16 compases después del drop).
- `--min/--max`: límites (15 y 60 s por defecto). `--sin-video` salta la medición de movimiento.
- Tarda poco: el audio de 1 h se analiza en ~1 min y la imagen solo lee fotogramas clave.

Salida: `candidatos.json` (clips ordenados por puntaje, con `beats` relativos), `linea_tiempo.json`
y `miniaturas/`. Mostrar al usuario la tabla que imprime el script: tipo, minuto del drop, duración, BPM, compases y puntaje.

Tipos de momento:
- **drop**: los graves regresan con fuerza tras un breakdown (salto > 6 dB y breakdown > 8 dB). Es el mejor material.
- **entrada**: cambio fuerte de timbre, normalmente una canción nueva que entra en la mezcla.
- **pico**: energía alta sostenida sin un drop marcado. Es común en reggaetón, house o sets sin breakdowns.

Si hay pocos drops (géneros sin breakdown), es normal que dominen los picos y las entradas.
En ese caso conviene bajar `--antes` a 4.

### 3. Preview para aprobar (siempre antes del render final)
```bash
python -I "$S/render.py" "<trabajo>/candidatos.json" --preview
python -I "$S/pagina.py" "<trabajo>" --titulo "<nombre del set>"
```
- El preview es 540x960, con los mismos efectos que el final (preset `media`, encuadre `recorte`).
- Publicar `<trabajo>/index.html` con la herramienta Artifact (cargar antes la skill `artifact-design`)
  y pasar en `files` cada `preview/clip_XX.mp4` y `miniaturas/clip_XX.jpg` que imprime `pagina.py`.
  Usar `root` = carpeta de trabajo. Los MP4 van como archivos, nunca como data URI.
- Al republicar después de cambios, usar la misma ruta de archivo para que el link se mantenga.
- Si no está la herramienta Artifact (por ejemplo, Claude Code en la terminal), abrir `<trabajo>/index.html`
  en el navegador: los videos cargan con rutas relativas, sin servidor.

### 4. Ajustar según lo que diga el usuario
Copiar `candidatos.json` a `plan.json`, dejar solo los clips aprobados y editar por clip:

| Campo | Valores | Para qué |
|---|---|---|
| `encuadre` | `recorte` (por defecto) / `difuminado` | `recorte` llena la pantalla siguiendo el movimiento. `difuminado` muestra el cuadro horizontal completo sobre fondo desenfocado, mejor si hay mucha gente o el DJ está a un lado. |
| `cx`, `cy` | `"auto"` / 0..1 | Posición del recorte (0 = izquierda, 1 = derecha). `auto` busca dónde hay más movimiento. |
| `efectos` | `ninguno` / `suave` / `media` / `fuerte` | Intensidad del empuje en el build, el golpe del drop y los pulsos por beat. `fuerte` agrega sacudida. |
| `textos` | lista de `{desde, hasta, texto, pos}` | `pos`: `arriba` / `centro` / `abajo`. Ej.: "ESPERA EL DROP" de 0 a `drop_rel`; nombre del DJ abajo. Usar `\N` para salto de línea. |
| `ini`, `fin` | segundos del set | Mover el inicio o el final **siempre a otro beat**: tomar los tiempos de `beats` (relativos a `ini`) y actualizar `beats` y `drop_rel` para el nuevo `ini`. |
| `nombre` | texto | Nombre del archivo final (sin .mp4). |

También se puede poner `efectos` y `encuadre` en la raíz del plan para todos los clips, o pasar
`--efectos fuerte` o `--encuadre difuminado` al render. Si el usuario quiere ver un cambio,
volver a hacer el preview solo de ese clip con `--solo 3` y republicar.

### 5. Render final
```bash
python -I "$S/render.py" "<trabajo>/plan.json" --salida "<proyecto>/Final"
```
- 1080x1920, 30 fps, H.264 CRF 18, AAC 192 kbps, loudnorm −14 LUFS (TP −1.5).
- HDR de iPhone (HLG) o PQ se convierte a SDR con tonemap hable automáticamente.
- Es lento por el desenfoque de movimiento cuadro a cuadro: unos 4 a 8 minutos por cada minuto de clip en 1080p. El preview tarda unas 2 veces la duración del clip. Correrlo en segundo plano (`run_in_background`) y avisar al usuario cuánto falta.
- Al terminar, verificar uno con `ffprobe` (resolución, duración) y darle al usuario la ruta de la carpeta `Final/`.

## Cómo puntúa (para explicar o ajustar)
Por beat se calcula:
- salto de graves 30-150 Hz: los 4 compases siguientes contra los 4 anteriores.
- cambio en el **peso** de los graves frente al total. Así se distingue un drop de un riser o
  un redoble, que suben la energía pero en agudos.
- profundidad del breakdown previo, nivel de energía después y novedad tímbrica.
- 20 % del puntaje sale del movimiento de la imagen (público y DJ activos).

Los picos quedan separados al menos 16 compases y el drop se ajusta al bombo más fuerte (±2 beats).
El BPM se estima por ventanas de ~24 s y los beats se siguen con programación dinámica.
Así se respetan los cambios de tempo entre canciones (por ejemplo, de 128 a 100 BPM).

## Problemas comunes
- **BPM a la mitad o al doble** (raro, sobre todo en drum & bass ~174): el corte sigue cayendo en beat, solo cambia el número de compases. Ajustar `--antes` y `--dur`.
- **Clip que arranca a mitad de frase**: mover `ini` 4 beats (1 compás) antes o después usando la lista `beats`.
- **El recorte deja al DJ fuera**: fijar `cx` a mano (ver la miniatura) o usar `difuminado`.
- **Audio del set grabado con celular** (saturado o con mucho público): el análisis igual funciona, pero los drops dan saltos de graves más chicos. Confiar más en el orden del puntaje que en el tipo.
