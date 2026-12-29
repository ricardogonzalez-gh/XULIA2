@echo off
rem Prepara la IA de XULIA2 y abre ese XULIA2. Solo hay que abrirlo: no pregunta nada.
rem Suelto (en Descargas), trae el programa completo a su propia carpeta, o lo actualiza si cambio. No toca ninguna otra.
setlocal
set "RAMA=claude/project-thread-1qua2s"
set "DESTINO=%LOCALAPPDATA%\Xulia2\programa"
cd /d "%~dp0"
if exist "preparar.py" goto preparar

echo Buscando a versao mais nova do XULIA 2 com IA / Buscando la version mas nueva de XULIA 2 con IA...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $r='ricardogonzalez-gh/XULIA2'; $v=(Invoke-RestMethod ('https://api.github.com/repos/' + $r + '/commits/' + $env:RAMA) -UseBasicParsing).sha; $m=Join-Path $env:DESTINO 'versao.txt'; if ((Test-Path $m) -and ((Get-Content $m) -eq $v)) { exit 0 }; Write-Host 'Baixando / Descargando...'; $t=Join-Path $env:TEMP 'xulia2_piloto'; Remove-Item $t -Recurse -Force -ErrorAction SilentlyContinue; New-Item $t -ItemType Directory | Out-Null; $z=Join-Path $t 'x.zip'; Invoke-WebRequest ('https://github.com/' + $r + '/archive/' + $v + '.zip') -OutFile $z -UseBasicParsing; Expand-Archive $z $t; robocopy (Get-ChildItem $t -Directory)[0].FullName $env:DESTINO /MIR /XD .venv /R:2 /W:2 /NFL /NDL /NJH /NJS /NP | Out-Null; if ($LASTEXITCODE -ge 8) { throw 'copia incompleta' }; Set-Content $m $v; Remove-Item $t -Recurse -Force; exit 0"
if errorlevel 1 echo Nao consegui atualizar: sigo com o que ja estava aqui. / No pude actualizar: sigo con lo que ya estaba.
cd /d "%DESTINO%\piloto_ia" 2>nul
if not exist "preparar.py" (
  echo Sem internet? Abra de novo mais tarde. / Sin internet? Abrelo de nuevo mas tarde.
  timeout /t 60
  exit /b 1
)

:preparar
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
