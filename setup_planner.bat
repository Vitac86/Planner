@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0" || goto :badFolder

if not exist "scripts\setup_planner.py" goto :incomplete
if not exist "requirements.txt" goto :incomplete
if not exist "run_desktop.py" goto :incomplete

rem The setup script installs packages only inside this project's .venv.
set "CHECK_VERSION=import sys; sys.exit(sys.version_info < (3, 11))"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto :systemPython
%PY% -I -c "%CHECK_VERSION%" >nul 2>&1 && goto :install
echo This project's .venv is unusable. Close Planner, rename .venv and retry.
goto :failed

:systemPython
set "PY=py -3"
%PY% -I -c "%CHECK_VERSION%" >nul 2>&1 && goto :install
set "PY=python"
%PY% -I -c "%CHECK_VERSION%" >nul 2>&1 && goto :install
echo Install Python 3.11 or newer from https://www.python.org/downloads/
echo Then run setup_planner.bat again.
goto :failed

:install
%PY% -I -X utf8 -u "scripts\setup_planner.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Setup failed. Check the error above and retry.
popd
pause
endlocal & exit /b %RC%

:incomplete
echo Missing Planner files. Extract the entire ZIP before running setup.
:failed
popd
pause
exit /b 1

:badFolder
echo Cannot open the Planner folder. Extract the ZIP to a writable location.
pause
exit /b 1
