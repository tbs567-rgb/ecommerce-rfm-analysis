@echo off
setlocal
"%~dp0python_runtime\python.exe" "%~dp0ecommerce_rfm\scripts\portable_hdfs.py" stop
if errorlevel 1 goto failed
"%~dp0python_runtime\python.exe" "%~dp0ecommerce_rfm\scripts\portable_mysql.py" stop
if errorlevel 1 goto failed
echo [OK] HDFS and MySQL have stopped.
if not "%~1"=="/quiet" pause
exit /b 0
:failed
echo [ERROR] A service is still running. Do not eject the drive.
if not "%~1"=="/quiet" pause
exit /b 1
