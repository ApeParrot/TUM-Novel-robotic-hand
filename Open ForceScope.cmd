@echo off
setlocal
set "PYTHONW=%LOCALAPPDATA%\Programs\Python\Python39\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=pythonw.exe"
start "Digit force signals" /D "%~dp0." "%PYTHONW%" "%~dp0ForceScope.pyw"
