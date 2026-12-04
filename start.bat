@echo off
REM Starts the backend (port 8000) and the dashboard (port 5173), then opens the browser.
REM Claude mode uses Claude Code on your own Claude plan: no API key needed.
cd /d "%~dp0"
if not exist backend\.venv ( echo Run setup.bat first. & pause & exit /b 1 )
where claude >nul 2>nul || echo Note: Claude Code was not found. Claude mode needs it (claude.com/claude-code); Keywords mode works without it.
start "PDF Sorter - backend" cmd /k "cd /d %~dp0backend && .venv\Scripts\python -m uvicorn app.main:app --port 8000"
start "PDF Sorter - dashboard" cmd /k "cd /d %~dp0frontend && npm run dev"
timeout /t 4 /nobreak >nul
start "" http://localhost:5173
