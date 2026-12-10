@echo off
setlocal
"%~dp0python_runtime\python.exe" "%~dp0ecommerce_rfm\scripts\portable_mysql.py" start
set "RC=%ERRORLEVEL%"
if not "%~1"=="/quiet" pause
exit /b %RC%
