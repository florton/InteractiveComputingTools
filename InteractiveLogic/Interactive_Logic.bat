@echo off
rem Runs Interactive Logic. Uses the project's .venv if it exists.
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" InteractiveLogic.py
) else (
    python InteractiveLogic.py
)
if errorlevel 1 pause
