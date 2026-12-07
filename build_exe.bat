@echo off
REM Builds "release\Sortify.exe" (the desktop app). Needs Python and Node.js, only on the computer that builds it.
cd /d "%~dp0"
if not exist .venv-build python -m venv .venv-build
.venv-build\Scripts\python -m pip install -q -r backend\requirements.txt -r desktop\requirements.txt || goto :fail
.venv-build\Scripts\python desktop\build.py || goto :fail
pause
exit /b 0
:fail
echo Build failed. See the messages above.
pause
exit /b 1
