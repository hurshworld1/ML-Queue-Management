@echo off
setlocal
title QueueVision
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "LOG=%~dp0start_log.txt"
set "CHECK=import fastapi, uvicorn, sqlalchemy, sklearn, pandas, cv2"
echo QueueVision start log > "%LOG%"
echo.
echo   Starting QueueVision. The first start can take a minute.

call :try "..\venv\Scripts\python.exe"
if defined PY goto run
call :try "venv\Scripts\python.exe"
if defined PY goto run
call :try ".venv\Scripts\python.exe"
if defined PY goto run

echo.
echo   Installing what QueueVision needs. This happens once and needs internet.
echo   It can take 5 to 15 minutes. Please leave this window open.
set "BASE="
py -3 -c "import sys" >nul 2>&1 && set "BASE=py -3"
if not defined BASE python -c "import sys" >nul 2>&1 && set "BASE=python"
if not defined BASE goto nopython
%BASE% -m venv .venv >> "%LOG%" 2>&1
if not exist ".venv\Scripts\python.exe" goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
call :try ".venv\Scripts\python.exe"
if not defined PY goto failed

:run
echo Using %PY% >> "%LOG%"
"%PY%" run.py %*
if errorlevel 1 goto failed
goto done

:try
if not exist "%~1" goto :eof
echo Trying %~1 >> "%LOG%"
"%~1" -c "%CHECK%" >> "%LOG%" 2>&1
if not errorlevel 1 set "PY=%~1"
goto :eof

:nopython
echo.
echo   Python was not found. Install it from https://www.python.org/downloads/
echo   Tick "Add python.exe to PATH" in the installer, then open this file again.
echo Python was not found >> "%LOG%"
goto done

:failed
echo.
echo   QueueVision did not start. The reason is above and in start_log.txt

:done
echo.
pause
