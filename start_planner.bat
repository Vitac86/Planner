@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0" || goto :badFolder

if not exist "run_desktop.py" goto :incomplete

rem Prefer the local environment. Never install packages during startup.
set "CHECK_VERSION=import sys; sys.exit(sys.version_info < (3, 11))"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto :localPython
set "PY=venv\Scripts\python.exe"
if exist "%PY%" goto :localPython
set "PY=py -3"
%PY% -I -c "%CHECK_VERSION%" >nul 2>&1 && goto :checkQt
set "PY=python"
%PY% -I -c "%CHECK_VERSION%" >nul 2>&1 && goto :checkQt
echo Install Python 3.11 or newer from https://www.python.org/downloads/
echo Then run setup_planner.bat.
goto :failed

:localPython
%PY% -I -c "%CHECK_VERSION%" >nul 2>&1 && goto :checkQt
echo This project's Python environment is unusable or older than 3.11.
echo Close Planner, rename the old environment and run setup_planner.bat.
goto :failed

:checkQt
%PY% -c "from PySide6 import QtQml, QtQuick, QtQuickControls2" >nul 2>&1
if errorlevel 1 goto :missingQt

%PY% -X utf8 -u "run_desktop.py" %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" goto :done
echo Planner exited with code %RC%. Check the error above.
pause
:done
popd
endlocal & exit /b %RC%

:missingQt
echo Cannot load PySide6. Run setup_planner.bat and try again.
goto :failed
:incomplete
echo Missing run_desktop.py. Extract the entire ZIP before starting Planner.
:failed
popd
pause
exit /b 1

:badFolder
echo Cannot open the Planner folder. Extract the ZIP to a writable location.
pause
exit /b 1
