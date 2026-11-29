@echo off
cd /d "%~dp0"
if "%~1"=="" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0truepov_launcher.py"
) else (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0truepov_launcher.py" "%~1"
)
