@echo off
rem Detective Grimoire Japanese translation mod - install
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*
set ERR=%ERRORLEVEL%
echo.
pause
exit /b %ERR%
