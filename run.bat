@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
set "VENV_STREAMLIT=%~dp0.venv\Scripts\streamlit.exe"

if not exist "%VENV_PYTHON%" (
    echo Virtual environment Python not found at:
    echo !VENV_PYTHON!
    pause
    exit /b 1
)

if not exist "%VENV_STREAMLIT%" (
    echo Streamlit executable not found at:
    echo !VENV_STREAMLIT!
    pause
    exit /b 1
)

echo Closing old backend/frontend ports if they are already running...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort 8501 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"

echo Starting FastAPI Backend with project virtual environment...
start "NexusTrade Backend" cmd /k ""%VENV_PYTHON%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"

timeout /t 2 /nobreak >nul

echo Starting Streamlit Frontend with project virtual environment...
start "NexusTrade Frontend" cmd /k ""%VENV_STREAMLIT%" run frontend/app.py"

echo.
echo NexusTrade services started.
echo Backend:  http://127.0.0.1:8000/docs
echo Frontend: http://localhost:8501
pause
endlocal
