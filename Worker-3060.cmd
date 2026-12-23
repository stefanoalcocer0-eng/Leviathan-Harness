@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python peer.py worker) else (py -3 peer.py worker)
pause
