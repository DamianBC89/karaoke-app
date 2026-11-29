# Karaoke personal

App local de Damián. Doble clic en `Karaoke.cmd`; abre http://localhost:8765. Solo escucha en esta computadora.

- `app.py`: servidor (FastAPI) y cola de proceso. `motor.py`: Demucs (quita la voz), Whisper (sincroniza letra), ffmpeg (tono, mezcla, MP4). `web/`: interfaz.
- Carpeta de datos: la que se elige en «Carpeta» (queda en `config.json`; de fábrica, esta misma). Adentro: `biblioteca/<id>/` (original, pista, letra, grabaciones) y `Exportados/` (MP4 y MP3). No va a git: **respaldarla aparte**.
- YouTube: yt-dlp baja el audio a `original.mp3` (usa Node) y sigue el mismo camino que un archivo. Si falla, se actualiza solo y reintenta una vez.
- Tono: torchcrepe saca la nota más grave y aguda de la voz; con las voces guardadas en «Mi voz» la app sugiere cuánto subir o bajar.
- Efectos: `EFECTOS` en `motor.py` (límites) y `FABRICA`/`PRESETS` en `web/app.js`; los nombres van iguales en los dos.
- Pruebas sin tocar la biblioteca: variables `KARAOKE_DIR`, `KARAOKE_PUERTO`, `KARAOKE_SIN_NAVEGADOR`.
- Peso: al terminar, `motor.compactar` deja original, `pista.m4a` (256k), `voz16.flac` y la letra; lo demás se regenera. También adelgaza las canciones viejas al abrir la app.
- CDG a MP4: sección aparte; empareja .cdg y música por nombre (o .zip) y ffmpeg lo pasa a 1080p en «Exportados». Tiene su propia cola, sin GPU.

## Instalar de cero (Windows, ffmpeg en el PATH)

    python -m venv .boot
    .boot\Scripts\python -m pip install uv
    .boot\Scripts\uv venv --python 3.12 .venv
    .boot\Scripts\uv pip install --python .venv\Scripts\python.exe torch torchaudio --index-url https://download.pytorch.org/whl/cu128
    .boot\Scripts\uv pip install --python .venv\Scripts\python.exe -r requirements.txt

## Logo

`web/logo.svg` es la fuente; `logo.png` (1024) y `karaoke.ico` (acceso directo) salen de ahí.
