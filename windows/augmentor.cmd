@echo off
setlocal
set "PY=%LOCALAPPDATA%\hermes\tools\python-3.14.9+20261021-win32-x64\python.exe"
if not exist "%PY%" (
  echo Hermes Python changed. Verify the new runtime before updating this launcher.
  exit /b 2
)
"%PY%" -I -B "%~dp0augmentor_lifecycle.py" %*
exit /b %ERRORLEVEL%
