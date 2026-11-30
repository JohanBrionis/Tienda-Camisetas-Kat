@echo off
cd /d "%~dp0"
"%~dp0python\python.exe" "%~dp0app\arrancar_demo.py" --personal
if errorlevel 1 pause
