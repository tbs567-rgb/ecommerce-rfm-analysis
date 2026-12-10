@echo off
setlocal
call "%~dp0_pyfix.bat"
if errorlevel 1 exit /b 1
"%~dp0python_env\Scripts\python.exe" "%~dp0ecommerce_rfm\scripts\portable_hdfs.py" smoke
set "RC=%ERRORLEVEL%"
if not "%~1"=="/quiet" pause
exit /b %RC%
