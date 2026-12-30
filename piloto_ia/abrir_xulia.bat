@echo off
rem Abre XULIA2 con el entorno que dejo preparar_estacao.bat.
cd /d "%~dp0.."
.venv\Scripts\python.exe "%CD%\xulia2.py"
if errorlevel 1 timeout /t 60
