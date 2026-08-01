@echo off
setlocal
cd /d "%~dp0"

set "VENV_DIR=%LOCALAPPDATA%\venvs\fantasy-helper"
set "PYTHON=%VENV_DIR%\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo Creating local Python environment...
    py -3.12 -m venv "%VENV_DIR%"
)

echo Installing required packages...
"%PYTHON%" -m pip install --upgrade pip
"%PYTHON%" -m pip install -r requirements.txt

echo.
echo Installation complete.
echo Environment: %VENV_DIR%
pause