"""Separar la voz, sincronizar la letra, cambiar tono, mezclar y exportar video."""
import gc
import json
import os
import re
import subprocess
import sys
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


def pista(c: Path) -> Path:
    return c / "pista.m4a" if (c / "pista.m4a").exists() else c / "pista.flac"


def voz_sola(c: Path) -> Path:
    return c / "voz16.flac" if (c / "voz16.flac").exists() else c / "voz.flac"


def _cambiar_por(viejo: Path, nuevo: Path, *args):
    """Convierte, comprueba que dure lo mismo, y solo entonces borra el viejo."""
    if not nuevo.exists():
        _a_salida(nuevo, "-i", viejo, "-map", "0:a:0", "-vn", *args)
    if abs(duracion(nuevo) - duracion(viejo)) > 0.3:
        nuevo.unlink()
        raise RuntimeError(f"{nuevo.name} no quedó completo; se conserva {viejo.name}")
    _borrar(viejo)


def _borrar(p: Path):
    try:
        p.unlink(missing_ok=True)
    except PermissionError:  # se está reproduciendo; se borra la próxima vez
        pass


def compactar(c: Path):
    """Deja solo lo necesario para cantar, cambiar tono y volver a sincronizar."""
    if (c / "pista.flac").exists():
        _cambiar_por(c / "pista.flac", c / "pista.m4a", "-ar", SR, "-c:a", "aac", "-b:a", "256k")
    if (c / "voz.flac").exists():
        _cambiar_por(c / "voz.flac", c / "voz16.flac", "-ac", 1, "-ar", 16000, "-sample_fmt", "s16")
    for p in c.glob("original.*"):
        if p.stat().st_size > 20e6 and p.suffix != ".m4a":
            portada(p, None, c / "portada.jpg") if not (c / "portada.jpg").exists() else None
            _cambiar_por(p, c / "original.m4a", "-ar", SR, "-ac", 2, "-c:a", "aac", "-b:a", "256k")
    for p in (c / "tomas").glob("*.wav"):
        if p.with_suffix(".json").exists():
            _cambiar_por(p, p.with_suffix(".flac"), "-c:a", "flac")
    # Lo demás se vuelve a generar en segundos cuando se pide.
    for p in [c / "completa.flac", c / "completa.m4a", c / "video.ass", *c.glob("tono_*.m4a"), *c.glob("karaoke_*.mp4"), *(c / "tomas").glob("*.mp3")]:
        _borrar(p)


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
    voz = _mono(voz_sola(carpeta))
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
    return normalizar(lineas, duracion(pista(carpeta)))


def _mono(p: Path, sr=16000):
    """Con ffmpeg y no con PyAV: la versión nueva de PyAV rompe a faster-whisper."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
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
        base, destino, n = next(carpeta.glob("original.*")), carpeta / "completa.m4a", 0
    else:
        base, destino = pista(carpeta), carpeta / f"tono_{n:+d}.m4a"
        if n == 0 and base.suffix == ".m4a":
            return base
    if not destino.exists():
        filtro = ["-af", f"rubberband=pitch={2 ** (n / 12):.8f}:pitchq=quality"] if n else []
        for p in carpeta.glob("tono_*.m4a"):  # solo se guarda el último tono usado
            _borrar(p)
        _a_salida(destino, "-i", base, "-map", "0:a:0", "-vn", *filtro, "-ar", SR, "-c:a", "aac", "-b:a", "224k")
    return destino


# nombre: (mínimo, máximo, de fábrica). Todo en 0 = voz limpia.
EFECTOS = dict(ruido=(0, 100, 0), graves=(-10, 10, 0), agudos=(-10, 10, 0), cuerpo=(0, 100, 40),
               coro=(0, 100, 0), eco=(0, 100, 0), eco_ms=(80, 600, 220), reverb=(0, 100, 0), salon=(0, 100, 40))


def _impulso(destino: Path, salon: float):
    """Respuesta de un salón inventado: ruido estéreo que se apaga. salon 0-100 = de 0.4 a 3 s."""
    import numpy as np
    import soundfile as sf
    n = int((0.4 + 2.6 * salon / 100) * SR)
    x = np.random.default_rng(7).standard_normal((n, 2)) * (10 ** (-3 * np.arange(n) / n))[:, None]
    f = np.fft.rfft(x, axis=0)
    hz = np.fft.rfftfreq(n, 1 / SR)[:, None]
    x = np.fft.irfft(f * (hz > 200) / (1 + (hz / 5000) ** 2), n, axis=0)
    x[:int(0.004 * SR)] = 0
    x *= 1 / np.sqrt((x ** 2).sum(0))  # misma energía para cualquier tamaño
    sf.write(destino, x, SR, subtype="FLOAT")


def mezclar(pista, voz: Path, destino: Path, retraso_ms: int, vol_voz: float, vol_pista: float, ef: dict):
    """retraso_ms: cuánto llega TARDE la voz (se recorta). Negativo: se atrasa."""
    ef = {k: min(max(float(ef.get(k, d)), a), b) for k, (a, b, d) in EFECTOS.items()}
    v = [f"aresample={SR},aformat=sample_fmts=fltp:channel_layouts=stereo,highpass=f=80"]
    if ef["ruido"]:
        v.append(f"afftdn=nr={0.3 * ef['ruido']:.2f}:nf=-45:tn=1")
    if ef["graves"]:
        v.append(f"bass=g={ef['graves']}:f=180")
    if ef["agudos"]:
        v.append(f"treble=g={ef['agudos']}:f=4500")
    if ef["cuerpo"]:
        c = ef["cuerpo"] / 100
        v.append(f"acompressor=threshold=0.1:ratio={1 + 5 * c}:makeup={1 + 2.5 * c}")
    v.append(f"atrim=start={retraso_ms / 1000},asetpts=PTS-STARTPTS" if retraso_ms >= 0 else f"adelay={-retraso_ms}:all=1")
    v.append("apad=pad_dur=3")
    g = f"[0:a]{','.join(v)}[v0]"
    n = 0
    ent = ["-i", voz]
    if ef["coro"]:
        k = ef["coro"] / 100
        g += (f";[v0]asplit=3[c0][c1][c2];[c1]adelay=18:all=1,vibrato=f=0.7:d=0.3,volume={0.8 * k}[c3];"
              f"[c2]adelay=31:all=1,vibrato=f=1.1:d=0.25,volume={0.7 * k}[c4];[c0][c3][c4]amix=inputs=3:duration=first:normalize=0[v1]")
        n = 1
    if ef["eco"]:
        d, ms = 0.6 * ef["eco"] / 100, round(ef["eco_ms"])
        g += f";[v{n}]aecho=1:1:{ms}|{2 * ms}|{3 * ms}:{d:.4f}|{d * d:.4f}|{max(d ** 3, 0.0001):.4f}[v{n + 1}]"
        n += 1
    imp = destino.with_name("impulso_" + destino.stem + ".wav")
    try:
        if ef["reverb"]:
            _impulso(imp, ef["salon"])
            ent += ["-i", imp]
            g += (f";[v{n}]asplit[r0][r1];[r1][1:a]afir=dry=1:wet=1:gtype=none:irnorm=-1,volume={0.7 * ef['reverb'] / 100}[r2];"
                  f"[r0][r2]amix=inputs=2:duration=first:normalize=0[v{n + 1}]")
            n += 1
        g += f";[v{n}]volume={vol_voz}[v]"
        fin = "[v]"
        if pista is not None:
            g += f";[{len(ent) // 2}:a]volume={vol_pista}[p];[p][v]amix=inputs=2:duration=first:normalize=0[m]"
            ent += ["-i", pista]
            fin = "[m]"
        g += f";{fin}alimiter=limit=0.95:level=0[o]"
        _a_salida(destino, *ent, "-filter_complex", g, "-map", "[o]", "-c:a", "libmp3lame", "-b:a", "256k")
    finally:
        imp.unlink(missing_ok=True)


def analizar_tono(carpeta: Path) -> dict:
    """Nota más grave y más aguda de la melodía (MIDI) y tonalidad aproximada de la pista."""
    import librosa
    import numpy as np
    import torch
    import torchcrepe
    gpu = torch.cuda.is_available()
    voz = torch.from_numpy(_mono(voz_sola(carpeta)))[None]
    f, per = torchcrepe.predict(voz, 16000, 160, 60, 1100, "full" if gpu else "tiny", batch_size=512,
                                device="cuda" if gpu else "cpu", return_periodicity=True,
                                decoder=torchcrepe.decode.weighted_argmax)
    midi = 69 + 12 * np.log2(f[0].cpu().numpy() / 440)
    ok = per[0].cpu().numpy() > 0.8
    # Solo notas sostenidas 120 ms: los saltos sueltos son errores del detector o respiraciones.
    notas, ini = [], 0
    for j in range(1, len(midi) + 1):
        if j == len(midi) or not ok[j] or not ok[j - 1] or abs(midi[j] - midi[j - 1]) > 0.6:
            if ok[ini] and j - ini >= 12:
                notas.extend(midi[ini:j])
            ini = j
    if gpu:
        torch.cuda.empty_cache()
    r = {"lo": None, "hi": None, "tonalidad": None, "menor": False}
    if len(notas) > 200:
        r["lo"], r["hi"] = (int(round(float(x))) for x in np.percentile(notas, [2, 98]))
    y, sr = _mono(pista(carpeta), 22050), 22050
    c = librosa.feature.chroma_cqt(y=y, sr=sr).mean(1)
    may = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
    men = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
    if c.std() > 1e-6:
        _, r["tonalidad"], r["menor"] = max((float(np.corrcoef(c, np.roll(p, k))[0, 1]), k, m)
                                            for p, m in ((may, False), (men, True)) for k in range(12))
    return r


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


def _ytdlp(*args):
    cmd = [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist", "--no-warnings", "--js-runtimes", "node",
           "--encoding", "utf-8", *map(str, args)]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200)


def bajar_youtube(video: str, carpeta: Path, max_min=20):
    """Deja original.mp3 en la carpeta. Si YouTube cambió algo, actualiza yt-dlp y reintenta una vez."""
    for intento in (1, 2):
        r = _ytdlp("-f", "bestaudio/best", "-x", "--audio-format", "mp3", "--audio-quality", "0", "--match-filters",
                   f"!is_live & duration<={max_min * 60}", "-o", carpeta / "bajada.%(ext)s",
                   f"https://www.youtube.com/watch?v={video}")
        mp3 = carpeta / "bajada.mp3"
        if r.returncode == 0 and mp3.exists():
            mp3.replace(carpeta / "original.mp3")
            return
        for p in carpeta.glob("bajada.*"):
            p.unlink()
        if r.returncode == 0:
            raise RuntimeError(f"Ese video es en vivo o dura más de {max_min} minutos.")
        if intento == 2 or re.search(r"private|unavailable|not available|removed|confirm your age", r.stderr, re.I):
            break
        uv = Path(__file__).resolve().parent / ".boot/Scripts/uv.exe"
        if uv.exists():
            subprocess.run([str(uv), "pip", "install", "-U", "--python", sys.executable, "yt-dlp[default]"],
                           capture_output=True, timeout=180)
    det = next((l for l in r.stderr.splitlines() if l.startswith("ERROR")), "sin detalle")
    raise RuntimeError("No pude bajar el audio de YouTube. " + det[:250])


def portada(original, video, destino: Path):
    import urllib.request
    try:
        if video:
            for t in ("maxresdefault", "hqdefault"):
                try:
                    with urllib.request.urlopen(f"https://i.ytimg.com/vi/{video}/{t}.jpg", timeout=8) as r:
                        destino.write_bytes(r.read())
                    return
                except OSError:
                    pass
        # Solo portada incrustada: de un video se toma un cuadro a los 10 s.
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream_disposition=attached_pic",
                            "-of", "csv=p=0", str(original)], capture_output=True, text=True)
        if r.stdout.strip():
            desde = [] if r.stdout.strip().startswith("1") else ["-ss", 10]
            _a_salida(destino, *desde, "-i", original, "-map", "0:v:0", "-frames:v", 1, "-vf", "scale='min(960,iw)':-2", "-q:v", 3)
    except (RuntimeError, OSError):
        pass


def cdg_a_mp4(cdg: Path, audio: Path, destino: Path):
    """CD+G (300x216, 300 paquetes por segundo) a 1080p. Escala exacta x5 sin suavizar, para que los pixeles se vean nítidos."""
    if not duracion_ok(audio):
        raise RuntimeError("No pude leer la música de ese karaoke.")
    v = ("[0:v]fps=30,scale=1500:1080:flags=neighbor,pad=1920:1080:210:0:black,"
         "tpad=stop_mode=clone:stop=-1,format=yuv420p[v]")
    base = ["-f", "cdg", "-i", cdg, "-i", audio, "-filter_complex", v, "-map", "[v]", "-map", "1:a:0",
            "-shortest", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]
    try:
        _a_salida(destino, *base, "-c:v", "h264_nvenc", "-cq", "20", "-preset", "p5")
    except RuntimeError:
        _a_salida(destino, *base, "-c:v", "libx264", "-crf", "18", "-preset", "fast")


def duracion_ok(p: Path) -> bool:
    try:
        return duracion(p) > 1
    except ValueError:
        return False
