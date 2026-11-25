"""Separar la voz, sincronizar la letra, cambiar tono, mezclar y exportar video."""
import gc
import json
import os
import re
import subprocess
from pathlib import Path

SR = 44100
# La descarga por xet se quedó colgada sin error (25-nov-2026); por HTTP normal sí baja y sí avisa.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "30")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def _ffmpeg(*args, cwd=None):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if r.returncode:
        raise RuntimeError("ffmpeg: " + (r.stderr.strip()[-400:] or "falló"))


def _a_salida(destino: Path, *args, cwd=None):
    """Escribe a un temporal y renombra, para que nunca quede un archivo a medias."""
    tmp = destino.with_name("tmp_" + destino.name)
    try:
        _ffmpeg(*args, tmp, cwd=cwd)
        tmp.replace(destino)
    finally:
        tmp.unlink(missing_ok=True)


def duracion(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def convertir(origen: Path, carpeta: Path):
    _a_salida(carpeta / "completa.flac", "-i", origen, "-vn", "-map", "0:a:0", "-ar", SR, "-ac", 2)


def separar(carpeta: Path):
    import soundfile as sf
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    audio, _ = sf.read(carpeta / "completa.flac", dtype="float32", always_2d=True)
    wav = torch.from_numpy(audio.T.copy())
    ref = wav.mean(0)
    media, desv = ref.mean(), ref.std() + 1e-8
    modelo = get_model("htdemucs_ft").eval()
    with torch.no_grad():
        partes = apply_model(modelo, ((wav - media) / desv)[None], device=dev, shifts=1, split=True, overlap=0.25)[0]
    voz = partes[modelo.sources.index("vocals")].cpu() * desv + media
    pista = wav - voz
    for nombre, x in (("voz", voz), ("pista", pista)):
        pico = float(x.abs().max())
        if pico > 0.99:
            x = x * (0.99 / pico)
        sf.write(carpeta / f"{nombre}.flac", x.T.numpy(), SR)
    del modelo, partes
    gc.collect()
    if dev == "cuda":
        torch.cuda.empty_cache()


def sincronizar(carpeta: Path, letra: str, idioma: str):
    """Con letra: la alinea a la voz. Sin letra: la transcribe."""
    import torch
    lib = Path(torch.__file__).parent / "lib"
    if str(lib) not in os.environ["PATH"]:
        os.environ["PATH"] = f"{lib};{os.environ['PATH']}"
    import stable_whisper

    gpu = torch.cuda.is_available()
    modelo = stable_whisper.load_faster_whisper("large-v3", device="cuda" if gpu else "cpu",
                                                compute_type="float16" if gpu else "int8")
    voz = _mono16k(carpeta / "voz.flac")
    lineas_txt = limpiar_letra(letra)
    if lineas_txt:
        res = modelo.align(voz, "\n".join(lineas_txt), language=idioma, original_split=True, verbose=None)
        if res is None:
            raise RuntimeError("No pude alinear la letra con la voz. Revisa que sea la letra de esta canción.")
    else:
        res = modelo.transcribe(voz, language=idioma, vad_filter=True, condition_on_previous_text=False, verbose=None)
        res = res.split_by_gap(0.6).split_by_length(max_chars=40)
    lineas = []
    for s in res.segments:
        pal = [{"t": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for w in (s.words or []) if w.word.strip()]
        if pal:
            lineas.append({"palabras": pal})
    del modelo, res
    gc.collect()
    if gpu:
        torch.cuda.empty_cache()
    if not lineas:
        raise RuntimeError("No encontré voz cantada. Pega la letra y vuelve a sincronizar.")
    quitar_silencios(lineas, voz)
    return normalizar(lineas, duracion(carpeta / "pista.flac"))


def _mono16k(p: Path):
    """Con ffmpeg y no con PyAV: la versión nueva de PyAV rompe a faster-whisper."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def quitar_silencios(lineas, voz):
    """Whisper estira una palabra sobre la pausa vecina. Se recorta con la energía de la voz."""
    import numpy as np
    paso = 320  # 20 ms
    n = len(voz) // paso
    rms = np.sqrt((voz[:n * paso].reshape(n, paso) ** 2).mean(1))
    if not n or rms.max() < 1e-4:
        return
    suena = rms > 0.03 * np.percentile(rms[rms > 0.05 * rms.max()], 90)
    for l in lineas:
        for k, w in enumerate(l["palabras"]):
            a, b = int(w["s"] / 0.02), min(n, int(w["e"] / 0.02))
            if k and l["palabras"][k - 1]["e"] < w["s"] - 0.5:
                # Saltó una pausa: si cayó sobre silencio y sí hay voz tras la palabra anterior, va ahí.
                p = int(l["palabras"][k - 1]["e"] / 0.02)
                callada = not suena[a:a + 10].any()
                f = p
                while f < a and suena[f:f + 5].any():
                    f += 1
                if callada and f - p >= 8:
                    w["s"], w["e"] = round(p * 0.02, 3), round(f * 0.02, 3)
                    continue
            if b - a < 40:
                continue
            # pausas de 0.4 s o más dentro de la palabra
            pausas, ini = [], None
            for j in range(a, b + 1):
                if j < b and not suena[j]:
                    ini = j if ini is None else ini
                elif ini is not None:
                    if j - ini >= 20:
                        pausas.append((ini, j))
                    ini = None
            if not pausas:
                continue
            if k == 0 and b - pausas[-1][1] >= 2:
                w["s"] = round(pausas[-1][1] * 0.02, 3)
            elif k == 0:  # la pausa llega hasta el final: entra pegada a la siguiente palabra
                w["s"] = max(w["s"], round(w["e"] - 0.2, 3))
            else:
                pausas[0] = (max(pausas[0][0], a + 8), 0)
                w["e"] = round(pausas[0][0] * 0.02, 3)


def limpiar_letra(t: str):
    out = []
    for l in (t or "").splitlines():
        l = l.strip()
        if l and not re.fullmatch(r"\[.*\]", l):  # [Coro], [Verso 1]...
            out.append(l)
    return out


def normalizar(lineas, dur):
    """Tiempos dentro de la canción, nunca al revés. Marca lo que no quedó confiable."""
    for l in lineas:
        ant = 0.0
        for w in l["palabras"]:
            w["s"] = min(max(ant, float(w["s"])), dur)
            w["e"] = min(max(w["s"], float(w["e"])), dur)
            ant = w["e"]
    fin = 0.0
    for l in lineas:
        p = l["palabras"]
        ceros = sum(1 for w in p if w["e"] - w["s"] < 0.04)
        l["revisar"] = ceros > len(p) / 2 or p[0]["s"] < fin - 0.3 or p[-1]["e"] - p[0]["s"] > 20
        fin = max(fin, p[-1]["e"])
    return lineas


def con_tono(carpeta: Path, n: int, voz=False) -> Path:
    if voz:
        base, destino, n = carpeta / "completa.flac", carpeta / "completa.m4a", 0
    else:
        base, destino = carpeta / "pista.flac", carpeta / f"tono_{n:+d}.m4a"
    if not destino.exists():
        filtro = ["-af", f"rubberband=pitch={2 ** (n / 12):.8f}:pitchq=quality"] if n else []
        _a_salida(destino, "-i", base, *filtro, "-ar", SR, "-c:a", "aac", "-b:a", "224k")
    return destino


def mezclar(pista, voz: Path, destino: Path, retraso_ms: int, vol_voz: float, vol_pista: float, eco: bool):
    """retraso_ms: cuánto llega TARDE la voz (se recorta). Negativo: se atrasa."""
    v = "highpass=f=80,acompressor=threshold=0.1:ratio=3:makeup=2,"
    v += f"atrim=start={retraso_ms / 1000},asetpts=PTS-STARTPTS" if retraso_ms >= 0 else f"adelay={-retraso_ms}:all=1"
    if eco:
        v += ",aecho=0.85:0.6:70|140:0.22|0.12"
    v += f",volume={vol_voz},aresample={SR},aformat=channel_layouts=stereo"
    sal = ["-c:a", "libmp3lame", "-b:a", "256k"]
    if pista is None:
        _a_salida(destino, "-i", voz, "-af", v, *sal)
    else:
        _a_salida(destino, "-i", pista, "-i", voz, "-filter_complex",
                  f"[0:a]volume={vol_pista}[p];[1:a]{v}[v];[p][v]amix=inputs=2:duration=first:normalize=0,"
                  "alimiter=limit=0.95:level=0[o]", "-map", "[o]", *sal)


def _t(s):
    c = max(0, round(s * 100))
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def _esc(t):
    return t.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Letra,Bahnschrift,104,&H0033D6FF,&H00FFFFFF,&H00590E12,&H00000000,-1,0,0,0,100,100,0,0,1,6,0,2,120,120,0,1
Style: Sigue,Bahnschrift,64,&H00F0B9B0,&H00F0B9B0,&H00590E12,&H00000000,0,0,0,0,100,100,0,0,1,3,0,8,120,120,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def video(carpeta: Path, meta: dict, n: int, destino: Path):
    lineas = json.loads((carpeta / "letra.json").read_text("utf-8"))
    dur = meta["duracion"]
    ev = []
    ini = lineas[0]["palabras"][0]["s"] if lineas else dur
    tit = _esc(meta["titulo"])
    if meta.get("artista"):
        tit += r"\N{\fs54\b0}" + _esc(meta["artista"])
    visto = 0.0
    if ini > 2:
        visto = max(1.5, ini - 1.5)
        ev.append(f"Dialogue: 0,{_t(0)},{_t(visto)},Letra,,0,0,0,,{{\\an5\\pos(960,540)\\1c&HFFFFFF&}}{tit}")
    for i, l in enumerate(lineas):
        p = l["palabras"]
        a = max(visto, p[0]["s"] - 1.5)
        b = p[-1]["e"] + 0.25
        if i + 1 < len(lineas):
            b = min(b, max(p[-1]["e"], lineas[i + 1]["palabras"][0]["s"]))
        b = max(b, a + 0.1)
        txt, cur = "", a
        for k, w in enumerate(p):
            if w["s"] > cur:
                txt += f"{{\\k{round((w['s'] - cur) * 100)}}}"
                cur = w["s"]
            txt += f"{{\\kf{max(1, round((w['e'] - cur) * 100))}}}{_esc(w['t'])}{' ' if k < len(p) - 1 else ''}"
            cur = max(cur, w["e"])
        ev.append(f"Dialogue: 0,{_t(a)},{_t(b)},Letra,,0,0,0,,{{\\an2\\pos(960,590)}}{txt}")
        if i + 1 < len(lineas):
            sig = _esc(" ".join(w["t"] for w in lineas[i + 1]["palabras"]))
            ev.append(f"Dialogue: 0,{_t(a)},{_t(b)},Sigue,,0,0,0,,{{\\an8\\pos(960,670)}}{sig}")
        visto = b
    (carpeta / "video.ass").write_text(ASS + "\n".join(ev) + "\n", "utf-8")
    base = ["-f", "lavfi", "-i", f"color=c=0x2430C4:s=1920x1080:r=30:d={dur}", "-i", con_tono(carpeta, n),
            "-vf", "ass=video.ass", "-shortest", "-c:a", "copy", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    try:
        _a_salida(destino, *base, "-c:v", "h264_nvenc", "-cq", "21", "-preset", "p5", cwd=carpeta)
    except RuntimeError:
        _a_salida(destino, *base, "-c:v", "libx264", "-crf", "20", cwd=carpeta)
