@echo off
rem Instala el karaoke en esta carpeta. Se corre una sola vez; despues se abre con Karaoke.cmd.
title Instalar Karaoke
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where python >nul 2>nul || (echo Falta Python. Instalalo desde https://www.python.org y vuelve a correr este archivo. & pause & exit /b 1)
where ffmpeg >nul 2>nul || (echo Falta ffmpeg. Instalalo con:  winget install Gyan.FFmpeg  y vuelve a correr este archivo. & pause & exit /b 1)
where node >nul 2>nul || echo Aviso: sin Node.js no se puede bajar de YouTube. Instalalo con:  winget install OpenJS.NodeJS.LTS

if not exist .boot\Scripts\uv.exe (
  python -m venv .boot || goto :error
  .boot\Scripts\python -m pip install --quiet uv || goto :error
)
if not exist .venv\Scripts\python.exe (
  .boot\Scripts\uv venv --python 3.12 .venv || goto :error
)
echo Instalando PyTorch (la descarga pesa unos 3 GB; solo la primera vez)...
.boot\Scripts\uv pip install --python .venv\Scripts\python.exe torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto :error
echo Instalando lo demas...
.boot\Scripts\uv pip install --python .venv\Scripts\python.exe -r requirements.txt || goto :error
.venv\Scripts\python -c "import torch, demucs, stable_whisper, torchcrepe, fastapi, yt_dlp; print('Tarjeta de video:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no se encontro; va a funcionar, pero mas lento')" || goto :error
echo.
echo Listo. Abre el karaoke con Karaoke.cmd
pause
exit /b 0

:error
echo.
echo La instalacion se detuvo. Copia lo que dice arriba y abre un issue en GitHub.
pause
exit /b 1
