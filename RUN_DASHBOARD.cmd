@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=%LOCALAPPDATA%\venvs\fantasy-helper\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo The project environment is missing.
    echo Run INSTALL.cmd first.
    pause
    exit /b 1
)

"%PYTHON%" -m streamlit run app.py
