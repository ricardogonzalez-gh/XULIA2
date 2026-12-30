@echo off
rem Compara las grabaciones con reconocedores de este ordenador. Nada sale de el.
cd /d "%~dp0"
.venv\Scripts\python.exe transcribir.py --motores parakeet whisper vosk
.venv\Scripts\python.exe comparar.py --voces parakeet whisper vosk
timeout /t 86400
