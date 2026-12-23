@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_CMD="
py -3.14 --version >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=py -3.14"
) else (
    python --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=python"
)

if "%PYTHON_CMD%"=="" (
    echo Python was not found. Install Python 3.11+ or the py launcher.
    pause
    exit /b 1
)

echo Starting PunjabiLang Compiler server at http://127.0.0.1:8000 ...
start "" /min %PYTHON_CMD% -m uvicorn ui.server:app --host 127.0.0.1 --port 8000

set "READY="
for /l %%i in (1,1,30) do (
    curl.exe --silent --fail http://127.0.0.1:8000/ >nul 2>&1
    if not errorlevel 1 (
        set "READY=1"
        goto server_ready
    )
    timeout /t 1 /nobreak >nul
)

:server_ready
if not defined READY (
    echo Server did not become ready at http://127.0.0.1:8000
    exit /b 1
)

start "" "http://127.0.0.1:8000"
endlocal
