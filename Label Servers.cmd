@echo off
python -B -I "%~dp0history.py" --en --label
if errorlevel 1 pause
