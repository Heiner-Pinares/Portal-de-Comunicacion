@echo off
setlocal
if "%~1"=="" goto usage
if not "%~2"=="" goto usage
if /I "%~1"=="start" goto run
if /I "%~1"=="stop" goto run
if /I "%~1"=="restart" goto run
if /I "%~1"=="status" goto run
if /I "%~1"=="logs" goto run
goto usage

:run
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0gestionar_portal_windows.ps1" -Action "%~1"
exit /b %ERRORLEVEL%

:usage
echo Uso: portal.cmd start^|stop^|restart^|status^|logs
exit /b 2
