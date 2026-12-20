@echo off
if exist "%~dp0HitAccuracy.exe" (
    "%~dp0HitAccuracy.exe" --label
) else (
    python -I "%~dp0history.py" --label
)
if errorlevel 1 pause
