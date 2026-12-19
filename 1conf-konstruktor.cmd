@echo off
setlocal
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Run setup.ps1 in %~dp0 first. 1>&2
    exit /b 1
)
"%PY%" -X utf8 -I -m konstruktor %*
exit /b %errorlevel%
