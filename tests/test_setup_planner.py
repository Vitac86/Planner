"""Offline checks for the explicit installer and the read-only Windows launcher."""
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from scripts import setup_planner as installer


LAUNCHERS = ("setup_planner.bat", "start_planner.bat")


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "Мой Planner & задачи"
    root.mkdir()
    (root / "requirements.txt").write_text("PySide6\n", encoding="utf-8")
    (root / "run_desktop.py").touch()
    return root


def python_in(env: Path) -> Path:
    return env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


@pytest.mark.parametrize("existing", [False, True])
def test_setup_installs_only_into_project_venv(project, existing, monkeypatch):
    env = project / ".venv"
    python = python_in(env)
    if existing:
        python.parent.mkdir(parents=True)
        python.touch()
        (env / "pyvenv.cfg").touch()
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)

    assert installer.setup(project) == 0
    calls = [call.args[0] for call in run.call_args_list]
    if not existing:
        assert calls.pop(0) == [sys.executable, "-I", "-m", "venv", str(env)]
    probe, install, qt = calls
    assert probe == [str(python), "-I", "-c", installer.CHECK_ENV, str(env)]
    assert install[:4] == [str(python), "-I", "-m", "pip"]
    assert "--require-virtualenv" in install
    assert install[-3:] == ["install", "-r", str(project / "requirements.txt")]
    assert qt == [str(python), "-I", "-c", installer.CHECK_QT]
    assert all(call.kwargs["check"] for call in run.call_args_list)


def test_setup_rejects_incomplete_project_old_python_and_foreign_folder(
    project, monkeypatch, capsys
):
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    with monkeypatch.context() as patch:
        patch.setattr(sys, "version_info", (3, 10, 0))
        assert installer.setup(project) != 0
        assert "3.11" in capsys.readouterr().out

    saved = project / ".venv" / "notes.txt"
    saved.parent.mkdir()
    saved.write_text("personal", encoding="utf-8")
    assert installer.setup(project) != 0
    assert ".venv" in capsys.readouterr().out
    assert saved.read_text(encoding="utf-8") == "personal"
    (project / "requirements.txt").unlink()
    assert installer.setup(project) != 0
    assert "requirements.txt" in capsys.readouterr().out
    run.assert_not_called()


@pytest.mark.parametrize("failure_at", [0, 1, 2, 3])
def test_setup_stops_immediately_on_failure(project, monkeypatch, failure_at, capsys):
    errors = [PermissionError("read-only")] + [
        subprocess.CalledProcessError(1, [name]) for name in ("probe", "pip", "PySide6")
    ]
    run = Mock(side_effect=[None] * failure_at + [errors[failure_at]])
    monkeypatch.setattr(subprocess, "run", run)
    assert installer.setup(project) != 0
    assert run.call_count == failure_at + 1
    assert "готов к работе" not in capsys.readouterr().out


def test_environment_probe_in_real_temporary_venv_without_pip(project):
    env = project / ".venv"
    subprocess.run(
        [sys.executable, "-I", "-m", "venv", "--without-pip", str(env)], check=True
    )
    probe = [str(python_in(env)), "-I", "-c", installer.CHECK_ENV]
    assert subprocess.run([*probe, str(env)]).returncode == 0
    assert subprocess.run([*probe, str(project)]).returncode != 0


def test_windows_launcher_does_not_install_dependencies():
    start = (installer.ROOT / "start_planner.bat").read_text(encoding="utf-8")
    setup = (installer.ROOT / "setup_planner.bat").read_text(encoding="utf-8")
    assert "setup_planner.bat" in start
    assert "setup_planner.py" not in start
    assert "-m pip" not in start and "-m venv" not in start
    assert 'pushd "%~dp0"' in start and 'pushd "%~dp0"' in setup
    assert r".venv\Scripts\python.exe" in start
    assert r"scripts\setup_planner.py" in setup


@pytest.mark.parametrize("name", LAUNCHERS)
def test_cmd_files_are_ascii_without_bom_and_only_use_crlf(name):
    payload = (installer.ROOT / name).read_bytes()
    assert payload.isascii() and payload.startswith(b"@echo off\r\n")
    assert payload.endswith(b"\r\n")
    lines = payload.split(b"\r\n")
    assert all(b"\n" not in line and b"\r" not in line for line in lines)


@pytest.mark.skipif(shutil.which("git") is None, reason="Needs a local Git executable")
@pytest.mark.parametrize("autocrlf", ["true", "false", "input"])
def test_batch_files_keep_exact_crlf_in_git_blobs_and_source_zip(tmp_path, autocrlf):
    # A checkout with eol=crlf can mask LF-only blobs in a downloaded source ZIP.
    # Stage into an isolated throwaway repository without touching the real index.
    for name in (".gitattributes", *LAUNCHERS):
        shutil.copyfile(installer.ROOT / name, tmp_path / name)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", f"core.autocrlf={autocrlf}", *args], cwd=tmp_path, env=env,
        )

    git("init", "--quiet")
    git("add", "--", ".gitattributes", *LAUNCHERS)
    tree = git("write-tree").decode("ascii").strip()
    with ZipFile(BytesIO(git("archive", "--format=zip", tree))) as archive:
        for name in LAUNCHERS:
            expected = (installer.ROOT / name).read_bytes()
            assert git("cat-file", "blob", f"{tree}:{name}") == expected
            assert archive.read(name) == expected


@pytest.mark.skipif(sys.platform != "win32", reason="Requires cmd.exe")
def test_real_cmd_launchers_in_cyrillic_path_with_spaces_and_ampersand(project):
    # Use the real Python interpreter, with local stand-ins for the installer
    # and UI. No pip, network connections, or access to the user's profile.
    for name in LAUNCHERS:
        shutil.copyfile(installer.ROOT / name, project / name)
    env = project / ".venv"
    subprocess.run(
        [sys.executable, "-I", "-m", "venv", "--without-pip", str(env)], check=True,
    )
    (env / "Lib" / "site-packages" / "PySide6.py").write_text(
        "QtQml = QtQuick = QtQuickControls2 = object()\n", encoding="ascii",
    )
    (project / "scripts").mkdir()
    check = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "assert os.path.samefile(sys.prefix, Path.cwd() / '.venv')\n"
        "assert sys.flags.utf8_mode\n"
    )
    (project / "scripts" / "setup_planner.py").write_text(
        check + "assert sys.flags.isolated\nPath('setup-ok').touch()\n", encoding="ascii",
    )
    (project / "run_desktop.py").write_text(
        check + "assert sys.argv[1:] == ['two words']\nPath('start-ok').touch()\n",
        encoding="ascii",
    )

    def run(name, args=""):
        result = subprocess.run(
            f'cmd.exe /d /v:off /s /c ""{project / name}"{args}"',
            cwd=project.parent, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    run("setup_planner.bat")
    assert (project / "setup-ok").exists()
    run("start_planner.bat", ' "two words"')
    assert (project / "start-ok").exists()
