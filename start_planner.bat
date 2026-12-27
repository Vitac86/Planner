@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

pushd "%~dp0" || (
  echo Не удалось открыть папку Planner. Распакуйте проект в доступную папку.
  pause
  exit /b 1
)

if not exist "run_desktop.py" (
  echo Рядом с этим файлом нет run_desktop.py. Распакуйте весь проект.
  goto :failed
)

rem Prefer the project environment. Never install packages during startup.
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
if not defined PY (
  py -3 -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  python -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1 && set "PY=python"
)

if not defined PY goto :needPython
%PY% -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto :needPython

%PY% -c "from PySide6 import QtQml, QtQuick, QtQuickControls2" >nul 2>&1
if errorlevel 1 (
  echo Не удалось загрузить PySide6. Для установки зависимостей откройте setup_planner.bat.
  goto :failed
)

%PY% -u "run_desktop.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo Planner завершился с кодом %RC%. Если отсутствуют зависимости, откройте setup_planner.bat.
  pause
)
popd
endlocal & exit /b %RC%

:needPython
echo Нужен Python 3.11 или новее. Установите его с https://www.python.org/downloads/
echo Затем откройте setup_planner.bat.

:failed
popd
pause
exit /b 1
