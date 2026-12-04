@echo off
REM One-time setup: installs the backend (Python) and frontend (Node) dependencies.
cd /d "%~dp0backend"
if not exist .venv (
  echo Creating Python environment...
  python -m venv .venv || (echo Python not found. Install it from python.org and tick "Add python.exe to PATH". & pause & exit /b 1)
)
.venv\Scripts\python -m pip install -q -r requirements.txt || (pause & exit /b 1)
cd /d "%~dp0frontend"
call npm install || (echo Node.js not found. Install it from nodejs.org. & pause & exit /b 1)
echo.
echo Setup complete. Double-click start.bat to open the dashboard.
pause
