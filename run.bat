@echo off
set VENV_PYTHON=.\.venv\Scripts\python.exe
set VENV_STREAMLIT=.\.venv\Scripts\streamlit.exe

echo Starting FastAPI Backend...
start cmd /k "%VENV_PYTHON% -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"

echo Starting Streamlit Frontend...
start cmd /k "%VENV_STREAMLIT% run frontend/app.py"

echo TradeX AI Trading Assistant services started!
pause
