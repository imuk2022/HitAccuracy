@echo off
cd /d "%~dp0"
python -I "%~dp0build_damage_bridge.py" restore
if errorlevel 1 (echo Failed. Check the messages above.) else (echo Done. Restart R5 to apply.)
pause
