@echo off
if exist "%~dp0HitAccuracy.exe" (
    "%~dp0HitAccuracy.exe" --en --label
) else (
    python -B -I "%~dp0history.py" --en --label
)
if errorlevel 1 pause
