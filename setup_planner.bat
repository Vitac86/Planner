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

rem Setup is explicit. Never run pip against the system interpreter.
set "PY="
if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1 && set "PY=.venv\Scripts\python.exe"
)
if not defined PY (
  py -3 -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  python -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Нужен Python 3.11 или новее. Установите его с https://www.python.org/downloads/
  echo Затем снова откройте setup_planner.bat.
  popd
  pause
  exit /b 1
)

%PY% -I -X utf8 -u "scripts\setup_planner.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo Установка не завершена. Проверьте сообщение выше и повторите setup_planner.bat.
)
popd
pause
endlocal & exit /b %RC%
