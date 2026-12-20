@echo off
python -I "%~dp0history.py"
if errorlevel 1 pause
