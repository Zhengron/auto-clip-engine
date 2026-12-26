@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    py web_app.py
    goto :eof
)

where python >nul 2>nul
if %errorlevel%==0 (
    python web_app.py
    goto :eof
)

echo Python was not found. Install Python 3.10+ and run this file again.
pause
