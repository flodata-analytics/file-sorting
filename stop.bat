@echo off
REM Stops the PDF sorter that start.bat runs in the background.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop.ps1"
