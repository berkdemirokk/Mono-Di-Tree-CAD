@echo off
setlocal
set "PYTHONPATH=%~dp0agent-harness"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
if not defined SARTORIA_PYTHON if exist "%~dp0runtime\python.txt" set /p SARTORIA_PYTHON=<"%~dp0runtime\python.txt"
if not defined SARTORIA_PYTHON set "SARTORIA_PYTHON=python"
"%SARTORIA_PYTHON%" -P -B -X utf8 -m cli_anything.sartoria %*
exit /b %errorlevel%
