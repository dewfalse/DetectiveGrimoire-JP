@echo off
rem Detective Grimoire Japanese translation mod - uninstall
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1" %*
set ERR=%ERRORLEVEL%
echo.
pause
exit /b %ERR%
