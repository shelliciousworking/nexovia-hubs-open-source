@echo off
setlocal
set "PY=%~dp0..\.venv\checked\Scripts\python.exe"
if not exist "%PY%" (
  echo De lokale Python-omgeving ontbreekt. Lees Offline-kluis.md.
  pause
  exit /b 1
)
"%PY%" -I "%~dp0offline_vault.py"
if errorlevel 1 pause
