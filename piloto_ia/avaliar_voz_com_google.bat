@echo off
rem ENVIA las grabaciones a Google, el reconocedor que usa XULIA2. Abrirlo es autorizarlo.
cd /d "%~dp0"
.venv\Scripts\python.exe transcribir.py --motores google --permito-google
.venv\Scripts\python.exe comparar.py --voces google
timeout /t 86400
