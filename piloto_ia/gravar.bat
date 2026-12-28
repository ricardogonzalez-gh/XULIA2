@echo off
rem Abre el grabador; todo lo demas es con la voz.
cd /d "%~dp0"
.venv\Scripts\python.exe grabar.py --persona p01 --idioma pt
if errorlevel 1 pause
