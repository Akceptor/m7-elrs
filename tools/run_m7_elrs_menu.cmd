@echo off
if exist "%~dp0..\build\python\python.exe" (
    "%~dp0..\build\python\python.exe" "%~dp0m7_elrs_menu.py"
) else (
    python "%~dp0m7_elrs_menu.py"
)
if errorlevel 1 pause
