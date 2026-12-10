@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"
if /I "%CI%"=="1" set "NO_PAUSE=1"

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Ambiente virtual .venv nao encontrado em "%cd%\.venv".
    echo Crie o ambiente e instale as dependencias com:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

if not exist "main.py" (
    echo [ERRO] Arquivo main.py nao encontrado em "%cd%".
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

".venv\Scripts\python.exe" main.py
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERRO] O jogo encerrou com codigo %EXIT_CODE%.
    if "%NO_PAUSE%"=="0" pause
    exit /b %EXIT_CODE%
)

exit /b 0
