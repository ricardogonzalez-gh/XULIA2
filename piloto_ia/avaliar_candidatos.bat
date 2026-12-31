@echo off
rem Compara las grabaciones con los reconocedores candidatos, en este ordenador. Nada sale de el. No cambia XULIA2.
cd /d "%~dp0"
.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements-candidatos.txt
.venv\Scripts\python.exe transcribir.py --motores local cohere-nano parakeet-ultra parakeet-ultra-comandos gigaam tinyasr cohere-grande
.venv\Scripts\python.exe comparar.py --voces local cohere-nano parakeet-ultra parakeet-ultra-comandos gigaam tinyasr cohere-grande
timeout /t 86400
