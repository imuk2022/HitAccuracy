@echo off
python -B -I "%~dp0history.py" --en
if errorlevel 1 pause
