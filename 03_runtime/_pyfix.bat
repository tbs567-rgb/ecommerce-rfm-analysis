@echo off
rem ============================================================
rem  pyvenv.cfg self-heal
rem  A Windows venv stores the ABSOLUTE path of its base python in
rem  python_env\pyvenv.cfg. When the package is copied to another
rem  machine / drive / folder, that path is gone and python.exe dies
rem  with: did not find executable at ...\python_runtime\python.exe
rem  This script rewrites the file to wherever the package lives now.
rem  Every launcher calls it before python is used. Costs a few ms.
rem ============================================================
setlocal
set "ROOT=%~dp0"
set "BASEPY=%ROOT%python_runtime"
set "CFG=%ROOT%python_env\pyvenv.cfg"

if not exist "%ROOT%python_env\Scripts\python.exe" exit /b 0
if not exist "%BASEPY%\python.exe" (
    echo [py] cannot find python_runtime\python.exe
    echo      the package is incomplete. Re-extract the whole zip.
    exit /b 1
)

> "%CFG%" echo home = %BASEPY%
>> "%CFG%" echo include-system-site-packages = false
>> "%CFG%" echo version = 3.13.14
>> "%CFG%" echo executable = %BASEPY%\python.exe
>> "%CFG%" echo command = %BASEPY%\python.exe -m venv %ROOT%python_env
exit /b 0
