@echo off
title Karaoke
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe app.py
if errorlevel 1 pause
