@echo off
REM Starts the PDF sorter hidden in the background and opens the dashboard (http://localhost:5173).
REM To stop it, double-click stop.bat. Claude mode uses your own Claude plan: no API key needed.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1"
if errorlevel 1 pause
