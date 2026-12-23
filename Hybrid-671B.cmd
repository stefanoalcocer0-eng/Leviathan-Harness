@echo off
cd /d "%~dp0"
call start.cmd serve deepseek --peer hybrid
pause
