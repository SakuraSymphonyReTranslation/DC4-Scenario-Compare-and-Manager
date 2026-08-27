@echo off
setlocal
cd /d "%~dp0"
python scenario_compare_manager.py
if errorlevel 1 (
  echo.
  echo Failed to launch Scenario Compare and Manager.
  pause
  exit /b 1
)
exit /b 0

