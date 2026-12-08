@echo off
cd /d "%~dp0"
runtime\python.exe -I -X utf8 -u -B web_server.py %*
pause
