@echo off
setlocal
title OPC Agent
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_project.ps1" -OpenBrowser
set "opcExitCode=%errorlevel%"
if not "%opcExitCode%"=="0" (
    echo.
    echo Startup failed. Please check the error above.
)
echo.
pause
exit /b %opcExitCode%
