"""Karaoke personal. Solo escucha en esta computadora (127.0.0.1)."""
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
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
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware

import motor

RAIZ = Path(__file__).resolve().parent
BASE = Path(os.environ.get("KARAOKE_DIR", RAIZ)).resolve()  # dónde vive config.json
CONF = BASE / "config.json"
PUERTO = int(os.environ.get("KARAOKE_PUERTO", 8765))
candado = threading.RLock()
moviendo = threading.Event()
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


def config():
    with candado:
        d = json.loads(CONF.read_text("utf-8")) if CONF.exists() else {}
    return {"carpeta": str(BASE), "perfiles": [], **d}


def poner_carpeta(p: Path):
    """BIB: las canciones. SAL: los MP4 y MP3 terminados."""
    global DIR, BIB, SAL
    DIR, BIB, SAL = p, p / "biblioteca", p / "Exportados"
    if p.is_dir():  # si es una USB desconectada no se inventa otra carpeta
        BIB.mkdir(exist_ok=True)
        SAL.mkdir(exist_ok=True)


poner_carpeta(Path(config()["carpeta"]))


def lista_para_guardar():
    if moviendo.is_set():
        raise HTTPException(409, "Estoy moviendo tus canciones. Espera a que termine.")
    if not DIR.is_dir():
        raise HTTPException(409, f"No encuentro la carpeta {DIR}. Conecta el disco o elige otra carpeta.")
    poner_carpeta(DIR)


def libre(nombre, ext):
    """Nombre válido en Windows que no pise un archivo que ya existe."""
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nombre).strip(" .")[:120] or "karaoke"
    p, k = SAL / f"{n}{ext}", 2
    while p.exists():
        p, k = SAL / f"{n} ({k}){ext}", k + 1
    return p


def carpeta(i):
    lista_para_guardar()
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


def compactar(c):
    with render:
        if moviendo.is_set() or not (c / "meta.json").exists():
            return
        try:
            motor.compactar(c)
        except Exception:  # no estorba para cantar; se reintenta al abrir la app
            traceback.print_exc()


def trabajador():
    while True:
        c = cola.get()
        try:
            if not (c / "meta.json").exists():
                continue
            if leer(c).get("estado") == "lista":  # canción de antes: solo adelgazarla
                compactar(c)
                continue
            if not list(c.glob("original.*")):
                cambiar(c, estado="procesando", paso="Bajando el audio de YouTube")
                motor.bajar_youtube(leer(c)["video"], c)
            if not leer(c).get("separada") and not (c / "completa.flac").exists():
                cambiar(c, estado="procesando", paso="Leyendo el audio")
                motor.convertir(next(c.glob("original.*")), c)
            # pista.flac se escribe al final: si existe y la canción quedó medida, la separación terminó
            if not leer(c).get("separada"):
                cambiar(c, estado="procesando", paso="Quitando la voz")
                motor.separar(c)
                cambiar(c, separada=True, duracion=motor.duracion(motor.pista(c)))
            if "rango" not in leer(c):
                cambiar(c, estado="procesando", paso="Reconociendo el tono")
                tono_cancion(c)
            m = cambiar(c, estado="procesando", paso="Sincronizando la letra")
            letra = motor.sincronizar(c, m.get("letra", ""), m["idioma"])
            escribir(c / "letra.json", letra)
            cambiar(c, estado="lista", paso="", error="")
            compactar(c)
        except Exception as e:
            traceback.print_exc()
            if (c / "meta.json").exists():
                cambiar(c, estado="error", error=str(e)[:500])


def tono_cancion(c):
    try:
        r = motor.analizar_tono(c)
    except Exception:  # sin tono también se puede cantar
        traceback.print_exc()
        r = {"lo": None, "hi": None, "tonalidad": None, "menor": False}
    return cambiar(c, rango=r)["rango"]


def encolar(c):
    cambiar(c, estado="procesando", paso="En espera", error="")
    cola.put(c)


@app.get("/api/canciones")
def lista():
    lista_para_guardar()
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
    lista_para_guardar()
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
    if d.get("idioma") not in ("es", "en", "pt", "it", "fr"):
        raise HTTPException(400, "Idioma no soportado.")
    lista_para_guardar()
    vid, titulo, artista = m[1], str(d.get("titulo", "")).strip(), str(d.get("artista", "")).strip()
    if not titulo:
        titulo = "Video de YouTube"
        try:
            q = urllib.parse.urlencode({"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
            with urllib.request.urlopen(f"https://www.youtube.com/oembed?{q}", timeout=8) as r:
                o = json.load(r)
            t = re.sub(r"\s*[(\[][^)\]]*(?:official|oficial|video|lyric|letra|audio|hd|4k)[^)\]]*[)\]]", "", o["title"], flags=re.I).strip()
            titulo = t or o["title"]
            p = re.match(r"(.+?) [-–] (.+)", titulo)
            if p and not artista:
                artista, titulo = p[1], p[2]
        except Exception:
            pass  # si el video no existe, la descarga lo dice
    i = uuid.uuid4().hex[:12]
    c = BIB / i
    c.mkdir()
    escribir(c / "meta.json", dict(id=i, tipo="archivo", video=vid, titulo=titulo, artista=artista,
                                   letra=str(d.get("letra", "")), idioma=d["idioma"], creada=time.time()))
    encolar(c)
    return leer(c)


@app.post("/api/canciones/{i}/tono")
def tono_de(i: str):
    c = con_pista(i)
    with render:
        return leer(c).get("rango") or tono_cancion(c)


cdg_trabajos: dict = {}
cdg_cola: queue.Queue = queue.Queue()


def trabajador_cdg():
    """Aparte de la cola de canciones: un CDG no necesita la GPU y no debe esperar a una separación."""
    while True:
        t, d = cdg_cola.get()
        try:
            cdg_trabajos[t]["estado"] = "trabajando"
            destino = libre(cdg_trabajos[t]["nombre"], ".mp4")
            motor.cdg_a_mp4(next(d.glob("*.cdg")), next(p for p in d.iterdir() if p.suffix != ".cdg"), destino)
            cdg_trabajos[t].update(estado="hecho", archivo=destino.name)
        except Exception as e:
            traceback.print_exc()
            cdg_trabajos[t].update(estado="error", error=str(e)[:300])
        finally:
            shutil.rmtree(d, ignore_errors=True)


@app.post("/api/cdg")
def nuevo_cdg(nombre: str = Form(...), cdg: UploadFile | None = File(None), audio: UploadFile | None = File(None),
              zip: UploadFile | None = File(None)):
    lista_para_guardar()
    t = uuid.uuid4().hex[:10]
    d = DIR / "cdg_temporal" / t
    d.mkdir(parents=True)
    try:
        if zip is not None:
            import zipfile
            with zipfile.ZipFile(zip.file) as z:
                miembros = [m for m in z.infolist() if not m.is_dir()]
                c = [m for m in miembros if m.filename.lower().endswith(".cdg")]
                a = [m for m in miembros if m.filename.lower().endswith((".mp3", ".wav", ".ogg", ".m4a"))]
                if len(c) != 1 or len(a) != 1:
                    raise HTTPException(400, "Ese .zip debe traer un .cdg y su música, y nada más.")
                for m, ext in ((c[0], ".cdg"), (a[0], Path(a[0].filename).suffix.lower())):
                    with z.open(m) as o, open(d / f"pista{ext}", "wb") as f:
                        shutil.copyfileobj(o, f)
        elif cdg is not None and audio is not None:
            ext = Path(audio.filename or "").suffix.lower()
            if ext not in (".mp3", ".wav", ".ogg", ".m4a") or not (cdg.filename or "").lower().endswith(".cdg"):
                raise HTTPException(400, "Necesito un archivo .cdg y su música en .mp3.")
            for up, nom in ((cdg, "pista.cdg"), (audio, "pista" + ext)):
                with open(d / nom, "wb") as f:
                    shutil.copyfileobj(up.file, f)
        else:
            raise HTTPException(400, "Necesito el .cdg y su .mp3, o un .zip con los dos.")
        if (d / "pista.cdg").stat().st_size < 24 * 300:
            raise HTTPException(400, "Ese .cdg está vacío o incompleto.")
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    cdg_trabajos[t] = {"nombre": str(nombre).strip()[:120] or "karaoke", "estado": "cola"}
    cdg_cola.put((t, d))
    return {"id": t}


@app.get("/api/cdg")
def ver_cdg():
    return cdg_trabajos


@app.get("/api/config")
def ver_config():
    return {**config(), "existe": DIR.is_dir(), "exportados": str(SAL)}


@app.put("/api/perfiles")
def guardar_perfiles(d: list[dict]):
    try:
        ps = [{"nombre": str(p["nombre"]).strip()[:40], "lo": int(p["lo"]), "hi": int(p["hi"])} for p in d]
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "Falta un dato de la voz.")
    for p in ps:
        if not p["nombre"] or not 24 <= p["lo"] < p["hi"] <= 96:
            raise HTTPException(400, "Escribe un nombre, y revisa que la nota aguda sea más alta que la grave.")
    with candado:
        escribir(CONF, {**config(), "perfiles": ps})
    return ps


@app.post("/api/elegir-carpeta")
def elegir_carpeta():
    """Abre la ventana de Windows para escoger carpeta."""
    cod = ("import sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',1);"
           "sys.stdout.buffer.write(str(f.askdirectory(parent=r,initialdir=sys.argv[1],title='Carpeta de tus karaokes') or '').encode())")
    r = subprocess.run([sys.executable, "-c", cod, str(DIR)], capture_output=True)
    if r.returncode:
        raise HTTPException(500, "No pude abrir la ventana. Escribe la ruta a mano.")
    return {"carpeta": r.stdout.decode().replace("/", "\\")}


@app.put("/api/carpeta")
def cambiar_carpeta(d: dict):
    txt = str(d.get("carpeta", "")).strip().strip('"')
    if not txt or not Path(txt).is_absolute():
        raise HTTPException(400, "Escribe la ruta completa, por ejemplo D:\\Karaokes.")
    p = Path(txt).resolve()
    if p == DIR:
        return ver_config()
    if p.is_relative_to(BIB) or p.is_relative_to(SAL):
        raise HTTPException(400, "Elige una carpeta que no esté dentro de «biblioteca» ni de «Exportados».")
    try:
        p.mkdir(parents=True, exist_ok=True)
        (p / ".prueba_karaoke").write_text("x")
        (p / ".prueba_karaoke").unlink()
    except OSError:
        raise HTTPException(400, "No puedo escribir en esa carpeta. Elige otra.")
    with render:
        with candado:
            if moviendo.is_set() or (BIB.is_dir() and any(leer(q.parent).get("estado") == "procesando" for q in BIB.glob("*/meta.json"))):
                raise HTTPException(409, "Espera a que terminen las canciones que se están procesando.")
            moviendo.set()
        try:
            viejas = juntar(p) if d.get("mover") else []
            copiar(viejas)
            escribir(CONF, {**config(), "carpeta": str(p)})
            poner_carpeta(p)
            for x, _ in viejas:
                shutil.rmtree(x, ignore_errors=True) if x.is_dir() else x.unlink(missing_ok=True)
            return ver_config()
        finally:
            moviendo.clear()


def juntar(p):
    if not DIR.is_dir():
        raise HTTPException(409, f"No encuentro la carpeta actual ({DIR}), así que no puedo mover lo que tiene.")
    out = []
    for nom, orig in (("biblioteca", BIB), ("Exportados", SAL)):
        for x in orig.iterdir() if orig.is_dir() else []:
            if (p / nom / x.name).exists():
                raise HTTPException(409, f"En esa carpeta ya hay «{nom}\\{x.name}». Elige otra.")
            out.append((x, p / nom / x.name))
    return out


def copiar(pares):
    """Copia y comprueba todo antes de que se borre nada. Si falla, deja el destino como estaba."""
    hechas = []
    try:
        for x, dst in pares:
            dst.parent.mkdir(exist_ok=True)
            hechas.append(dst)
            shutil.copytree(x, dst) if x.is_dir() else shutil.copy2(x, dst)
            for f in ([x] if x.is_file() else x.rglob("*")):
                g = dst if x.is_file() else dst / f.relative_to(x)
                if f.is_file() and f.stat().st_size != g.stat().st_size:
                    raise OSError(f"{g.name} quedó incompleto")
    except OSError as e:
        for dst in hechas:
            shutil.rmtree(dst, ignore_errors=True) if dst.is_dir() else dst.unlink(missing_ok=True)
        raise HTTPException(500, f"No pude copiar todo ({str(e)[:200]}). Tus canciones siguen donde estaban.")


@app.post("/api/abrir-carpeta")
def abrir_carpeta():
    lista_para_guardar()
    os.startfile(SAL)
    return {}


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


@app.get("/api/canciones/{i}/portada")
def portada(i: str):
    """Portada del archivo, o la miniatura del video. Se busca una sola vez."""
    c = carpeta(i)
    p = c / "portada.jpg"
    m = leer(c)
    if not p.exists() and not m.get("sin_portada"):
        with render:
            if not p.exists():
                motor.portada(next(c.glob("original.*"), None), m.get("video"), p)
        if not p.exists():
            cambiar(c, sin_portada=True)
    if not p.exists():
        raise HTTPException(404, "Sin portada.")
    return FileResponse(p, media_type="image/jpeg")


@app.delete("/api/canciones/{i}")
def borrar(i: str):
    c = carpeta(i)
    if leer(c).get("estado") == "procesando":
        raise HTTPException(409, "Espera a que termine de procesar.")
    shutil.rmtree(c)
    return {}


def nombre(m):
    return " - ".join(x for x in (m.get("artista"), m["titulo"]) if x)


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


@app.post("/api/canciones/{i}/video")
def video(i: str, tono: int = 0):
    tono_ok(tono)
    c = con_pista(i)
    if not (c / "letra.json").exists():
        raise HTTPException(409, "Primero sincroniza la letra.")
    m = leer(c)
    with render:
        d = libre(nombre(m) + (f" (tono {tono:+d})" if tono else ""), ".mp4")
        motor.video(c, m, tono, d)
    return {"archivo": d.name}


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
    with render:
        try:
            motor._cambiar_por(d / f"{t}.wav", d / f"{t}.flac", "-c:a", "flac")
        except RuntimeError:
            traceback.print_exc()  # se queda el WAV
    return meta


def toma(i, t):
    c = carpeta(i)
    if not re.fullmatch(r"[0-9a-f]{8}", t) or not (c / "tomas" / f"{t}.json").exists():
        raise HTTPException(404, "Esa grabación ya no existe.")
    return c, c / "tomas" / f"{t}.json"


@app.post("/api/canciones/{i}/tomas/{t}/mezcla")
def mezcla(i: str, t: str, a: dict, exportar: bool = False):
    c, j = toma(i, t)
    try:
        retraso, voz, pista = int(a.get("retraso", 0)), float(a.get("voz", 1)), float(a.get("pista", 0.8))
        ef = {k: float(v) for k, v in (a.get("efectos") or {}).items() if k in motor.EFECTOS}
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(400, "Ajuste mal escrito.")
    if not (-2000 <= retraso <= 2000 and 0 <= voz <= 4 and 0 <= pista <= 2 and all(math.isfinite(x) for x in ef.values())):
        raise HTTPException(400, "Ajuste fuera de rango.")
    d = json.loads(j.read_text("utf-8"))
    sal = j.with_suffix(".mp3")
    m = leer(c)
    with render:
        base = motor.con_tono(c, d["tono"]) if m.get("separada") else None
        motor.mezclar(base, next(p for p in (j.with_suffix(".flac"), j.with_suffix(".wav")) if p.exists()), sal, retraso, voz, pista, ef)
        d.update(retraso=retraso, voz=voz, pista=pista, efectos=ef)
        escribir(j, d)
        if exportar:
            p = libre(f"{nombre(m)} - mi voz", ".mp3")
            sal.replace(p) if sal.drive == p.drive else shutil.copy2(sal, p)
            return {"archivo": p.name}
    return FileResponse(sal, media_type="audio/mpeg", background=BackgroundTask(motor._borrar, sal))


@app.delete("/api/canciones/{i}/tomas/{t}")
def borrar_toma(i: str, t: str):
    _, j = toma(i, t)
    for e in (".json", ".wav", ".flac", ".mp3"):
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
            if leer(p.parent)["tipo"] == "youtube":  # antes era un reproductor incrustado
                cambiar(p.parent, tipo="archivo", idioma="es", estado="error",
                        error="Este video todavía no es karaoke. Pulsa Reintentar para convertirlo.")
            if leer(p.parent).get("estado") == "procesando":
                encolar(p.parent)
            elif leer(p.parent).get("estado") == "lista":
                cola.put(p.parent)
        threading.Thread(target=trabajador, daemon=True).start()
        threading.Thread(target=trabajador_cdg, daemon=True).start()
        shutil.rmtree(DIR / "cdg_temporal", ignore_errors=True)
        if abrir:
            threading.Timer(1.5, webbrowser.open, [url]).start()
        print("Karaoke abierto en", url, "\nCierra esta ventana para apagarlo.")
        uvicorn.run(app, host="127.0.0.1", port=PUERTO, log_level="warning")
