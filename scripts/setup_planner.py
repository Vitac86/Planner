"""Install Planner's runtime dependencies in its own virtual environment."""
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CHECK_ENV = (
    "import sys, os; "
    "sys.exit(0 if sys.version_info >= (3, 11) and sys.prefix != sys.base_prefix "
    "and os.path.samefile(sys.prefix, sys.argv[1]) else 1)"
)
CHECK_QT = "from PySide6 import QtQml, QtQuick, QtQuickControls2"


def setup(root: Path = ROOT) -> int:
    if sys.version_info < (3, 11):
        print("Нужен Python 3.11 или новее.")
        return 1
    requirements = root / "requirements.txt"
    if not requirements.is_file() or not (root / "run_desktop.py").is_file():
        print("Нет requirements.txt или run_desktop.py. Распакуйте весь проект.")
        return 1

    env = root / ".venv"
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    repair = (
        "Существующая .venv не подходит. Закройте Planner, переименуйте папку "
        ".venv и повторите установку с Python 3.11 или новее."
    )
    hint = "Проверьте права на запись в папку проекта и наличие модуля venv."
    try:
        if not env.exists() or (env.is_dir() and not any(env.iterdir())):
            print("Создаём окружение проекта .venv…", flush=True)
            subprocess.run([sys.executable, "-I", "-m", "venv", str(env)], check=True)
        elif not (env / "pyvenv.cfg").is_file() or not python.is_file():
            print(repair)
            return 1

        hint = repair
        subprocess.run([str(python), "-I", "-c", CHECK_ENV, str(env)], check=True)
        print("Устанавливаем зависимости в .venv. Для загрузки нужен интернет.", flush=True)
        hint = "Проверьте подключение к интернету, свободное место и сообщения pip выше."
        subprocess.run([
            str(python), "-I", "-m", "pip", "--require-virtualenv",
            "--disable-pip-version-check", "install", "-r", str(requirements),
        ], cwd=root, check=True)
        hint = "Не удалось загрузить модули PySide6. Проверьте сообщение выше."
        subprocess.run([str(python), "-I", "-c", CHECK_QT], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        if isinstance(exc, OSError):
            print(exc)
        print(hint)
        return 1

    launcher = "start_planner.bat" if sys.platform == "win32" else ".venv/bin/python run_desktop.py"
    print(f"Planner готов к работе. Для запуска используйте {launcher}.")
    return 0


if __name__ == "__main__":
    sys.exit(setup())
