@echo off
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"
if not exist "%ROOT%\.venv\Scripts\pythonw.exe" (
    echo [Velo] Missing .venv\Scripts\pythonw.exe
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%ROOT%\.venv\Scripts\pythonw.exe' -ArgumentList 'run.py' -WorkingDirectory '%ROOT%' -Verb RunAs"
if errorlevel 1 (
    echo [Velo] Failed or cancelled.
    pause
    exit /b 1
)
