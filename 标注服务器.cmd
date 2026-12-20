@echo off
python -I "%~dp0history.py" --label
if errorlevel 1 pause
