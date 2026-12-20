@echo off
if exist "%~dp0HitAccuracy.exe" (
    "%~dp0HitAccuracy.exe"
) else (
    python -I "%~dp0history.py"
)
if errorlevel 1 pause
