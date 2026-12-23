@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=python"
if exist "C:\Users\faiza\AppData\Local\Python\bin\python.exe" (
    set "PYTHON_EXE=C:\Users\faiza\AppData\Local\Python\bin\python.exe"
)

echo Starting PunjabiLang Compiler server at http://127.0.0.1:8000 ...
start "" /min "%PYTHON_EXE%" -m uvicorn ui.server:app --host 127.0.0.1 --port 8000
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8000"
endlocal
