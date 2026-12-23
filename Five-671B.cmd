@echo off
cd /d "%~dp0"
call start.cmd serve deepseek --target capture
pause
