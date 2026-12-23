@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python agent-link.py --key) else (py -3 agent-link.py --key)
