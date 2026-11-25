# Karaoke personal

App local de Damián. Doble clic en `Karaoke.cmd`; abre http://localhost:8765. Solo escucha en esta computadora.

- `app.py`: servidor (FastAPI) y cola de proceso. `motor.py`: Demucs (quita la voz), Whisper (sincroniza letra), ffmpeg (tono, mezcla, MP4). `web/`: interfaz.
- `biblioteca/<id>/`: cada canción con su original, pista, letra y grabaciones. No va a git: **respaldarla aparte**.
- YouTube solo se reproduce incrustado, no se descarga: ahí no hay cambio de tono ni MP4, y se graba solo la voz.
- Pruebas sin tocar la biblioteca: variables `KARAOKE_BIB`, `KARAOKE_PUERTO`, `KARAOKE_SIN_NAVEGADOR`.

## Instalar de cero (Windows, ffmpeg en el PATH)

    python -m venv .boot
    .boot\Scripts\python -m pip install uv
    .boot\Scripts\uv venv --python 3.12 .venv
    .boot\Scripts\uv pip install --python .venv\Scripts\python.exe torch torchaudio --index-url https://download.pytorch.org/whl/cu128
    .boot\Scripts\uv pip install --python .venv\Scripts\python.exe -r requirements.txt
