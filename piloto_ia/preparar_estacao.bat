@echo off
rem Deja la estacion lista para la IA de XULIA2. Solo hay que abrirlo: no pregunta nada.
rem Si se descargo este archivo suelto, primero trae el resto del programa.
setlocal
set "RAMA=claude/project-thread-1qua2s"
set "DESTINO=%LOCALAPPDATA%\Xulia2\programa"
cd /d "%~dp0"

if not exist "preparar.py" if not exist "%DESTINO%\piloto_ia\preparar.py" (
  echo Baixando o XULIA 2 / Descargando XULIA 2...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $t=Join-Path $env:TEMP 'xulia2_piloto'; Remove-Item $t -Recurse -Force -ErrorAction SilentlyContinue; New-Item $t -ItemType Directory | Out-Null; Invoke-WebRequest ('https://github.com/ricardogonzalez-gh/XULIA2/archive/refs/heads/' + $env:RAMA + '.zip') -OutFile (Join-Path $t 'x.zip') -UseBasicParsing; Expand-Archive (Join-Path $t 'x.zip') $t; New-Item (Split-Path $env:DESTINO) -ItemType Directory -Force | Out-Null; Move-Item (Get-ChildItem $t -Directory)[0].FullName $env:DESTINO; Remove-Item $t -Recurse -Force"
)
if not exist "preparar.py" cd /d "%DESTINO%\piloto_ia"
if not exist "preparar.py" (
  echo Sem internet? Abra de novo mais tarde. / Sin internet? Abrelo de nuevo mas tarde.
  timeout /t 60
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  py -3.12 -c "import tkinter" >nul 2>nul || winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  py -3.12 -m venv .venv 2>nul || "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo Nao consegui instalar o Python 3.12. / No pude instalar Python 3.12.
  timeout /t 60
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" preparar.py %*
