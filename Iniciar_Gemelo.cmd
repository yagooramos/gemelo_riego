@echo off
setlocal
title Gemelo de riego - no cierres esta ventana mientras lo uses
cd /d "%~dp0"
set "RIEGO_PYTHON=.venv\Scripts\python.exe"
if not exist "%RIEGO_PYTHON%" goto preparar
"%RIEGO_PYTHON%" -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" >nul 2>&1
if errorlevel 1 goto entorno_danado
goto dependencias

:preparar
echo Preparando Python 3.12 para el gemelo (solo la primera vez)...
where py >nul 2>&1
if errorlevel 1 goto python_directo
py -3.12 -m venv .venv
if errorlevel 1 goto python_directo
goto dependencias

:python_directo
python -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" >nul 2>&1
if errorlevel 1 goto python_faltante
python -m venv .venv
if errorlevel 1 goto error

:dependencias
rem Las dependencias se comprueban solo si cambia requirements-lock.txt (marcador en .venv).
for /f "skip=1 delims=" %%h in ('certutil -hashfile requirements-lock.txt SHA256 2^>nul') do if not defined RIEGO_HASH set "RIEGO_HASH=%%h"
set "RIEGO_MARCA="
if exist ".venv\.dependencias_ok" set /p RIEGO_MARCA=<".venv\.dependencias_ok"
if defined RIEGO_HASH if "%RIEGO_MARCA%"=="%RIEGO_HASH%" goto arrancar
"%RIEGO_PYTHON%" -c "import wntr, rasterio, pyproj, PIL, six" >nul 2>&1
if errorlevel 1 (
  echo Instalando las dependencias del proyecto. Hace falta conexion a Internet...
  "%RIEGO_PYTHON%" -m pip install -r requirements-lock.txt
  if errorlevel 1 (
    echo No se pudieron instalar las dependencias. Comprueba la conexion a Internet y vuelve a abrir Iniciar_Gemelo.cmd.
    goto error
  )
)
if defined RIEGO_HASH (echo %RIEGO_HASH%)>".venv\.dependencias_ok"

:arrancar
"%RIEGO_PYTHON%" -B arranque.py %*
if errorlevel 1 goto error
exit /b 0

:entorno_danado
echo El entorno .venv se creo con otra version de Python. Renombra la carpeta .venv a .venv_anterior y vuelve a abrir Iniciar_Gemelo.cmd.
goto error

:python_faltante
echo No se encuentra Python 3.12.
echo Instalalo desde https://www.python.org/downloads/ o con:  winget install Python.Python.3.12
echo y vuelve a abrir Iniciar_Gemelo.cmd.

:error
echo.
echo El gemelo no se ha iniciado. El motivo aparece arriba.
pause
exit /b 1
