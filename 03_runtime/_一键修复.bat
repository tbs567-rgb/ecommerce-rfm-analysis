@echo off
chcp 936 >nul 2>nul
title 一键修复内置 Python（换电脑后跑一次）
setlocal
call "%~dp0_pyfix.bat"
if errorlevel 1 (
    echo.
    echo [失败] 没找到 python_runtime\python.exe，压缩包可能不完整。
    pause
    exit /b 1
)
"%~dp0python_env\Scripts\python.exe" -c "import sys;print('Python OK:', sys.version.split()[0])"
if errorlevel 1 (
    echo.
    echo [失败] Python 仍然起不来，把上面的报错发给作者。
    pause
    exit /b 1
)
echo.
echo [OK] 修复完成，现在可以双击 3_run_full_etl.bat 了。
pause