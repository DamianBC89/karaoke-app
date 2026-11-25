"""Karaoke personal. Solo escucha en esta computadora (127.0.0.1)."""
import json
import os
import queue
import re
import shutil
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

import motor

RAIZ = Path(__file__).resolve().parent
BIB = Path(os.environ.get("KARAOKE_BIB", RAIZ / "biblioteca")).resolve()
BIB.mkdir(exist_ok=True)
PUERTO = int(os.environ.get("KARAOKE_PUERTO", 8765))
candado = threading.RLock()
render = threading.Lock()
cola: queue.Queue = queue.Queue()
app = FastAPI()
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def mismo_origen(req: Request, sig):
    o = req.headers.get("origin")
    if req.method != "GET" and o and o not in (f"http://localhost:{PUERTO}", f"http://127.0.0.1:{PUERTO}"):
        return JSONResponse({"detail": "Origen no permitido"}, 403)
    r = await sig(req)
    r.headers["Cache-Control"] = "no-cache"
    return r


def carpeta(i):
    if not re.fullmatch(r"[0-9a-f]{12}", i) or not (BIB / i / "meta.json").exists():
        raise HTTPException(404, "Esa canción ya no está en la biblioteca.")
    return BIB / i


def leer(c):
    with candado:
        return json.loads((c / "meta.json").read_text("utf-8"))


def escribir(p, d):
    with candado:
        t = p.with_suffix(".tmp")
        t.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
        t.replace(p)


def cambiar(c, **kw):
    with candado:
        m = leer(c)
        m.update(kw)
        escribir(c / "meta.json", m)
        return m


def trabajador():
    while True:
        c = cola.get()
        try:
            if not (c / "meta.json").exists():
                continue
            if not (c / "completa.flac").exists():
                cambiar(c, estado="procesando", paso="Leyendo el audio")
                motor.convertir(next(c.glob("original.*")), c)
            # pista.flac se escribe al final: si existe y la canción quedó medida, la separación terminó
            if not leer(c).get("separada"):
                cambiar(c, estado="procesando", paso="Quitando la voz")
                motor.separar(c)
                cambiar(c, separada=True, duracion=motor.duracion(c / "pista.flac"))
            m = cambiar(c, estado="procesando", paso="Sincronizando la letra")
            letra = motor.sincronizar(c, m.get("letra", ""), m["idioma"])
            escribir(c / "letra.json", letra)
            cambiar(c, estado="lista", paso="", error="")
        except Exception as e:
            traceback.print_exc()
            if (c / "meta.json").exists():
                cambiar(c, estado="error", error=str(e)[:500])


def encolar(c):
    cambiar(c, estado="procesando", paso="En espera", error="")
    cola.put(c)


@app.get("/api/canciones")
def lista():
    out = [leer(p.parent) for p in BIB.glob("*/meta.json")]
    return sorted(out, key=lambda m: -m["creada"])


@app.get("/api/canciones/{i}")
def una(i: str):
    c = carpeta(i)
    m = leer(c)
    f = c / "letra.json"
    m["lineas"] = json.loads(f.read_text("utf-8")) if f.exists() else []
    m["tomas"] = sorted((json.loads(p.read_text("utf-8")) for p in (c / "tomas").glob("*.json")),
                        key=lambda t: -t["creada"])
    return m


@app.post("/api/canciones")
def agregar(archivo: UploadFile = File(...), titulo: str = Form(...), artista: str = Form(""),
            letra: str = Form(""), idioma: str = Form("es")):
    if idioma not in ("es", "en", "pt", "it", "fr"):
        raise HTTPException(400, "Idioma no soportado.")
    i = uuid.uuid4().hex[:12]
    c = BIB / i
    c.mkdir()
    ext = re.sub(r"[^a-z0-9.]", "", Path(archivo.filename or "").suffix.lower()) or ".bin"
    with open(c / f"original{ext}", "wb") as f:
        shutil.copyfileobj(archivo.file, f)
    escribir(c / "meta.json", dict(id=i, tipo="archivo", titulo=titulo.strip() or "Sin título",
                                   artista=artista.strip(), letra=letra, idioma=idioma, creada=time.time()))
    encolar(c)
    return leer(c)


@app.post("/api/youtube")
def youtube(d: dict):
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/embed/|/live/)([\w-]{11})(?![\w-])", str(d.get("url", "")))
    if not m:
        raise HTTPException(400, "Esa liga no parece de un video de YouTube.")
    vid, titulo, artista = m[1], "Video de YouTube", ""
    try:
        q = urllib.parse.urlencode({"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?{q}", timeout=8) as r:
            o = json.load(r)
            titulo, artista = o["title"], o.get("author_name", "")
    except Exception:
        pass  # sin título; el video se puede reproducir igual
    i = uuid.uuid4().hex[:12]
    (BIB / i).mkdir()
    meta = dict(id=i, tipo="youtube", video=vid, titulo=titulo, artista=artista, estado="lista", creada=time.time())
    escribir(BIB / i / "meta.json", meta)
    return meta


@app.post("/api/canciones/{i}/sincronizar")
def resincronizar(i: str, d: dict):
    c = carpeta(i)
    m = leer(c)
    if m["tipo"] != "archivo" or m["estado"] == "procesando":
        raise HTTPException(409, "Esta canción no se puede sincronizar en este momento.")
    if "letra" in d:
        cambiar(c, letra=str(d["letra"]))
    encolar(c)
    return leer(c)


@app.put("/api/canciones/{i}/letra")
def guardar_letra(i: str, lineas: list[dict]):
    c = carpeta(i)
    m = leer(c)
    if m.get("estado") == "procesando":
        raise HTTPException(409, "Espera a que termine de sincronizar.")
    try:
        l = [{"palabras": [{"t": str(w["t"]), "s": float(w["s"]), "e": float(w["e"])} for w in x["palabras"]]}
             for x in lineas if x["palabras"]]
        l.sort(key=lambda x: x["palabras"][0]["s"])
        l = motor.normalizar(l, m["duracion"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "Hay un tiempo mal escrito.")
    escribir(c / "letra.json", l)
    cambiar(c, letra="\n".join(" ".join(w["t"] for w in x["palabras"]) for x in l))
    return l


@app.delete("/api/canciones/{i}")
def borrar(i: str):
    c = carpeta(i)
    if leer(c).get("estado") == "procesando":
        raise HTTPException(409, "Espera a que termine de procesar.")
    shutil.rmtree(c)
    return {}


def con_pista(i):
    c = carpeta(i)
    if not leer(c).get("separada"):
        raise HTTPException(409, "La pista todavía no está lista.")
    return c


def tono_ok(n):
    if not -7 <= n <= 7:
        raise HTTPException(400, "El tono va de -7 a +7.")


@app.get("/api/canciones/{i}/audio")
def audio(i: str, tono: int = 0, voz: bool = False):
    tono_ok(tono)
    c = con_pista(i)
    with render:
        return FileResponse(motor.con_tono(c, tono, voz), media_type="audio/mp4")


@app.get("/api/canciones/{i}/video")
def video(i: str, tono: int = 0):
    tono_ok(tono)
    c = con_pista(i)
    if not (c / "letra.json").exists():
        raise HTTPException(409, "Primero sincroniza la letra.")
    d = c / f"karaoke_{tono:+d}.mp4"
    with render:
        motor.video(c, leer(c), tono, d)
    return FileResponse(d, media_type="video/mp4")


@app.post("/api/canciones/{i}/tomas")
def nueva_toma(i: str, audio: UploadFile = File(...), tono: int = Form(0), retraso: int = Form(0)):
    c = carpeta(i)
    tono_ok(tono)
    t = uuid.uuid4().hex[:8]
    d = c / "tomas"
    d.mkdir(exist_ok=True)
    with open(d / f"{t}.wav", "wb") as f:
        shutil.copyfileobj(audio.file, f)
    meta = dict(id=t, tono=tono, creada=time.time(), retraso=retraso, duracion=motor.duracion(d / f"{t}.wav"))
    escribir(d / f"{t}.json", meta)
    return meta


def toma(i, t):
    c = carpeta(i)
    if not re.fullmatch(r"[0-9a-f]{8}", t) or not (c / "tomas" / f"{t}.json").exists():
        raise HTTPException(404, "Esa grabación ya no existe.")
    return c, c / "tomas" / f"{t}.json"


@app.get("/api/canciones/{i}/tomas/{t}/mezcla")
def mezcla(i: str, t: str, retraso: int = 0, voz: float = 1, pista: float = 0.8, eco: bool = False):
    c, j = toma(i, t)
    if not (-2000 <= retraso <= 2000 and 0 <= voz <= 4 and 0 <= pista <= 2):
        raise HTTPException(400, "Ajuste fuera de rango.")
    d = json.loads(j.read_text("utf-8"))
    sal = j.with_suffix(".mp3")
    with render:
        base = motor.con_tono(c, d["tono"]) if leer(c)["tipo"] == "archivo" else None
        motor.mezclar(base, j.with_suffix(".wav"), sal, retraso, voz, pista, eco)
        d["retraso"] = retraso
        escribir(j, d)
    return FileResponse(sal, media_type="audio/mpeg")


@app.delete("/api/canciones/{i}/tomas/{t}")
def borrar_toma(i: str, t: str):
    _, j = toma(i, t)
    for e in (".json", ".wav", ".mp3"):
        j.with_suffix(e).unlink(missing_ok=True)
    return {}


app.mount("/", StaticFiles(directory=RAIZ / "web", html=True))

if __name__ == "__main__":
    import socket
    import webbrowser
    import uvicorn
    url = f"http://localhost:{PUERTO}"
    with socket.socket() as s:
        s.settimeout(1)
        ocupado = s.connect_ex(("127.0.0.1", PUERTO)) == 0
    abrir = not os.environ.get("KARAOKE_SIN_NAVEGADOR")
    if ocupado:
        print("El karaoke ya estaba abierto:", url)
        if abrir:
            webbrowser.open(url)
        time.sleep(2)
    else:
        # Lo que quedó a medias al cerrar la app se retoma solo.
        for p in BIB.glob("*/meta.json"):
            if leer(p.parent).get("estado") == "procesando":
                encolar(p.parent)
        threading.Thread(target=trabajador, daemon=True).start()
        if abrir:
            threading.Timer(1.5, webbrowser.open, [url]).start()
        print("Karaoke abierto en", url, "\nCierra esta ventana para apagarlo.")
        uvicorn.run(app, host="127.0.0.1", port=PUERTO, log_level="warning")
