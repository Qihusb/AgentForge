@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found at .venv. Create it and install dependencies first.
    exit /b 1
)
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo npm was not found. Install Node.js first.
    exit /b 1
)
if not exist "frontend\node_modules\vite\package.json" (
    echo Frontend dependencies not found. Run npm ci in the frontend directory first.
    exit /b 1
)
start "AgentForge Backend" cmd /k call "%~dp0start_backend.cmd"
start "AgentForge Frontend" /d "%~dp0frontend" cmd /k npm run dev
