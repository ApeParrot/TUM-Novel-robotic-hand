@echo off
setlocal
set "PYTHONW=%LOCALAPPDATA%\Programs\Python\Python39\pythonw.exe"
if exist "%~dp0.venv\Scripts\pythonw.exe" set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=pythonw.exe"
start "Digit force signals" /D "%~dp0." "%PYTHONW%" "%~dp0ForceScope.pyw"
