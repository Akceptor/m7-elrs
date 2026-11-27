@echo off
if exist "%~dp0..\build\python\python.exe" (
    "%~dp0..\build\python\python.exe" "%~dp0m7_joystick.py"
) else (
    python "%~dp0m7_joystick.py"
)
if errorlevel 1 pause
