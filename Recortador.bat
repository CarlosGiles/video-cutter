@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
rem Ruta corta a proposito: Qt no carga el reproductor si la ruta roza los 260 caracteres.
set "VENV=%LOCALAPPDATA%\Recortador\venv"
if not exist "%VENV%\Scripts\pythonw.exe" goto install
"%VENV%\Scripts\python.exe" -c "import PySide6" >nul 2>&1 && goto run

:install
echo Preparando Recortador por primera vez. Puede tardar unos minutos...
where py >nul 2>&1 && (py -3 -m venv "%VENV%") || (python -m venv "%VENV%")
if errorlevel 1 goto failed
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed

:run
start "" "%VENV%\Scripts\pythonw.exe" -m recortador %1
exit /b 0

:failed
echo.
echo No se pudo preparar la aplicacion. Comprueba que Python 3.10 o posterior esta instalado.
pause
exit /b 1
