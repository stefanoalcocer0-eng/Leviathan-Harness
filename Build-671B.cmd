@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
 python experimental\build.py
) else (
 py -3 experimental\build.py
)
pause
