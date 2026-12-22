@echo off
if exist "%~dp0HitAccuracy.exe" (
    "%~dp0HitAccuracy.exe" --en
) else (
    python -B -I "%~dp0history.py" --en
)
if errorlevel 1 pause
