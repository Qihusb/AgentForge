@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found at .venv. Create it and install dependencies first.
    exit /b 1
)
call ".venv\Scripts\activate.bat"
python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
