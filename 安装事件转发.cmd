@echo off
echo Event relay installation is disabled in the stable version.
echo Running a read-only check. No game scripts will be changed.
python -I "%~dp0build_damage_bridge.py" check
pause
