"""Portable update checks. A built ZIP enables the real Windows host test."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import json
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import textwrap
import time
from zipfile import BadZipFile, ZipFile, ZipInfo

import pytest

from scripts.windows import upgrade as up


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_archive(path, extra=None, omit=None):
    with ZipFile(path, "w") as bundle:
        for name in sorted(up._REQUIRED | {up._README}):
            if name != omit:
                bundle.writestr("Planner/" + name, b"new contents")
        if extra is not None:
            bundle.writestr(extra, b"extra")
    return path


@pytest.fixture
def portable(tmp_path, monkeypatch):
    root = tmp_path / "Планер & личные задачи"
    root.mkdir()
    for name in up._REQUIRED | {up._README, "Мой файл.txt", "lib/extra.txt"}:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"original")
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "app_desktop.db").write_bytes(b"personal")
    monkeypatch.setenv("PLANNER_DESKTOP_DATA_DIR", str(profile))
    return root, _write_archive(tmp_path / "update.zip")


@pytest.mark.parametrize("name", [
    "../outside", "/Planner/lib/extra", "C:/Planner/lib/extra", "Planner/lib/../../test",
    r"Planner/lib/..\test", "Planner/lib/../test", "Planner/lib/CON.txt",
    "Planner/lib/com1.dll", "Planner/lib/aux /x", "Planner/lib/Directory./x",
    "Planner/lib/x:stream", "Planner/lib/a//b", "Planner/lib/PLANNER_START.PY",
    "Planner/lib/TOOL~1.PYD", "Planner/lib/test.", "Planner/profile/app_desktop.db",
    "Planner/Planner.exe/other", "Planner/lib/../Planner.exe", "Another/lib/other",
])
def test_reject_unsafe_or_unexpected_members(portable, name):
    root, archive = portable
    _write_archive(archive, extra=name)
    with pytest.raises(ValueError):
        up.prepare_update(archive, root, _sha(archive))
    assert (root / up._EXE).read_bytes() == b"original"
    assert not list(root.parent.glob("Planner-update-*"))


@pytest.mark.parametrize("attribute", [
    (stat.S_IFLNK | 0o777) << 16, stat.S_IFSOCK << 16, stat.FILE_ATTRIBUTE_REPARSE_POINT,
])
def test_no_link_or_special_files(portable, attribute):
    root, archive = portable
    link = ZipInfo("Planner/lib/file")
    link.external_attr = attribute
    _write_archive(archive, extra=link)
    with pytest.raises(ValueError):
        up.prepare_update(archive, root, _sha(archive))


def test_digest_crc_required_files_and_limits(portable, monkeypatch):
    root, archive = portable
    for invalid in ("", "0" * 64, _sha(archive) + "1"):
        with pytest.raises(ValueError):
            up.prepare_update(archive, root, invalid)
    _write_archive(archive, omit="lib/planner_start.py")
    with pytest.raises(ValueError):
        up.prepare_update(archive, root, _sha(archive))
    _write_archive(archive)
    archive.write_bytes(archive.read_bytes().replace(b"new contents", b"bad contents", 1))
    with pytest.raises(BadZipFile):
        up.prepare_update(archive, root, _sha(archive))
    assert not list(root.parent.glob("Planner-update-*"))
    monkeypatch.setattr(up, "_MIB", 1)
    with pytest.raises(ValueError):
        up.prepare_update(archive, root, _sha(archive))


def test_reject_nested_profile(portable, monkeypatch):
    root, archive = portable
    monkeypatch.setenv("PLANNER_DESKTOP_DATA_DIR", str(root / "lib" / "Мой профиль"))
    with pytest.raises(ValueError, match="профил"):
        up.prepare_update(archive, root, _sha(archive))


def test_discard_only_removes_this_prepared_update(portable):
    root, archive = portable
    first = up.prepare_update(archive, root, _sha(archive))
    second = up.prepare_update(archive, root, _sha(archive))
    up.discard_update(first)
    assert not first.exists() and first not in up._prepared
    assert (second / "Planner" / up._EXE).is_file()
    first.mkdir()
    (first / "notes.txt").write_bytes(b"keep")
    up.discard_update(first)
    up.discard_update(root)
    up.discard_update(second)
    assert not second.exists()
    assert (first / "notes.txt").read_bytes() == b"keep"
    assert (root / "Мой файл.txt").read_bytes() == b"original"
    assert (root.parent / "profile/app_desktop.db").read_bytes() == b"personal"
    assert archive.is_file()


@pytest.mark.parametrize("name", ["previous/notes.txt", "Planner/lib/extra.txt", "Planner/Planner.exe"])
def test_discard_preserves_changed_workspace(portable, name):
    root, archive = portable
    work = up.prepare_update(archive, root, _sha(archive))
    unexpected = work / name
    unexpected.parent.mkdir(parents=True, exist_ok=True)
    unexpected.write_bytes(b"keep")
    up.discard_update(work)
    assert unexpected.read_bytes() == b"keep"
    assert (work / "Planner/lib/python312.dll").is_file()
    assert work not in up._prepared


def test_verified_update_preserves_personal_files_and_rollback(portable, monkeypatch):
    root, archive = portable
    work = up.prepare_update(archive, root, "sha256:" + _sha(archive).upper())
    assert work.parent == root.parent and (root / up._EXE).read_bytes() == b"original"
    calls = []

    def test_host(cmd, **kwargs):
        assert cmd == [str(work / "Planner" / up._EXE), "--self-test"]
        assert Path(kwargs["env"]["PLANNER_DESKTOP_DATA_DIR"]) != root.parent / "profile"
        assert kwargs["check"]
        calls.append("checked")

    monkeypatch.setattr(up.subprocess, "run", test_host)
    monkeypatch.setattr(up, "_start", lambda p: calls.append(p))
    up._apply(work, root, *up._prepared[work][1:])
    assert calls == ["checked", root]
    for name in up._REQUIRED | {up._README}:
        assert (root / name).read_bytes() == b"new contents"
        assert (work / "previous" / name).read_bytes() == b"original"
    assert (root / "Мой файл.txt").read_bytes() == b"original"
    assert (work / "previous/lib/extra.txt").read_bytes() == b"original"
    assert (root.parent / "profile/app_desktop.db").read_bytes() == b"personal"


@pytest.mark.parametrize("stage", ["tampered", "selftest", "replace", "start"])
def test_failures_leave_old_install_and_preserve_foreign_files(portable, monkeypatch, stage):
    root, archive = portable
    work = up.prepare_update(archive, root, _sha(archive))
    original = up._move

    def test_host(*args, **kwargs):
        assert stage != "tampered", "modified files must never be run"
        if stage == "selftest":
            raise OSError("failed smoke test")

    def move(src, dst):
        if stage == "replace" and src == work / "Planner/lib":
            raise PermissionError("locked library")
        original(src, dst)

    def fail_start(_):
        assert stage == "start"
        assert (root / up._EXE).read_bytes() == b"new contents"
        raise OSError("failed startup")

    if stage == "tampered":
        (work / "Planner/lib/extra.dll").write_bytes(b"unexpected")
    monkeypatch.setattr(up.subprocess, "run", test_host)
    monkeypatch.setattr(up, "_move", move)
    monkeypatch.setattr(up, "_start", fail_start)
    with pytest.raises((ValueError, OSError)):
        up._apply(work, root, *up._prepared[work][1:])
    for name in up._REQUIRED | {up._README, "Мой файл.txt", "lib/extra.txt"}:
        assert (root / name).read_bytes() == b"original"
    assert (root.parent / "profile/app_desktop.db").read_bytes() == b"personal"


def test_never_rollback_over_an_unexpected_file(portable):
    root, archive = portable
    work = up.prepare_update(archive, root, _sha(archive))

    def add_file(_):
        (work / "Planner" / up._EXE).write_bytes(b"foreign")
        raise OSError("failed startup")

    with pytest.raises(up._IncompleteRollback):
        up._exchange(work, root, add_file)
    assert (work / "Planner" / up._EXE).read_bytes() == b"foreign"
    assert (work / "previous" / up._EXE).read_bytes() == b"original"
    assert (root / up._EXE).read_bytes() == b"new contents"


def test_live_process_keeps_both_installs(portable):
    root, archive = portable
    work = up.prepare_update(archive, root, _sha(archive))

    def still_running(_):
        raise up._StillRunning("no signal")

    with pytest.raises(up._StillRunning):
        up._exchange(work, root, still_running)
    assert (work / "previous" / up._EXE).read_bytes() == b"original"
    assert (root / up._EXE).read_bytes() == b"new contents"


def test_launcher_copies_the_installed_runtime_and_waits_for_helper(portable, monkeypatch):
    root, archive = portable
    for file in up._HELPER_LIBS:
        (root / "lib" / file).write_bytes(b"installed Python")
    work = up.prepare_update(archive, root, _sha(archive))
    calls = []

    def launch(args, *, cwd, env):
        assert args == [str(work / "updater" / up._EXE)] and cwd == work / "updater"
        assert (cwd / up._EXE).read_bytes() == b"original"
        assert (cwd / "lib/python312.dll").read_bytes() == b"installed Python"
        assert (cwd / "lib/planner_start.py").read_bytes() == Path(up.__file__).read_bytes()
        assert json.loads(env["PLANNER_UPGRADE_JOB"]) == [
            os.getpid(), root.name, up._fingerprint(work / "Planner"), up._installation_id(root)]
        calls.append(args)
        (work / "ready").touch()

    monkeypatch.setattr(up.subprocess, "Popen", launch)
    monkeypatch.setattr(up.sys, "platform", "win32")
    up.launch_update(work, root)
    up.discard_update(work)
    assert (work / "ready").is_file()
    assert (work / "Planner" / up._EXE).is_file()
    with pytest.raises(ValueError):
        up.launch_update(work, root)
    assert len(calls) == 1
    assert not (work / "previous").exists()


def test_delayed_update_cannot_replace_a_different_install(portable, monkeypatch):
    root, archive = portable
    work = up.prepare_update(archive, root, _sha(archive))
    (root / up._EXE).write_bytes(b"other version")
    monkeypatch.setattr(up.sys, "platform", "win32")
    with pytest.raises(ValueError):
        up.launch_update(work, root)
    assert not (work / "updater").exists()
    assert (root / up._EXE).read_bytes() == b"other version"


def _close_test_window(pid: int):
    """Close only the Qt window started by this isolated integration test."""
    import ctypes
    from ctypes import wintypes as win

    user = ctypes.WinDLL("user32", use_last_error=True)
    api = up._kernel()
    handle = api.OpenProcess(0x00100000, False, pid)
    if not handle:
        pytest.fail("The upgraded process has exited")
    user.GetWindowThreadProcessId.argtypes = (win.HWND, ctypes.POINTER(win.DWORD))
    user.PostMessageW.argtypes = (win.HWND, win.UINT, win.WPARAM, win.LPARAM)
    user.IsWindowVisible.argtypes = (win.HWND,)

    @ctypes.WINFUNCTYPE(win.BOOL, win.HWND, win.LPARAM)
    def close(hwnd, _):
        owner = win.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd):
            user.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True

    try:
        user.EnumWindows(close, 0)
        assert api.WaitForSingleObject(handle, 15000) == 0
    finally:
        api.CloseHandle(handle)


@pytest.mark.skipif(sys.platform != "win32" or not os.getenv("PLANNER_UPGRADE_TEST_ZIP"),
                    reason="Windows integration requires PLANNER_UPGRADE_TEST_ZIP")
def test_real_host_updates_after_parent_exit():
    archive = Path(os.environ["PLANNER_UPGRADE_TEST_ZIP"]).resolve(strict=True)
    with TemporaryDirectory(prefix="Тест & Qt ") as temp:
        folder = Path(temp)
        with ZipFile(archive) as bundle:
            up._entries(bundle)
            bundle.extractall(folder)
        install = (folder / "Planner").rename(folder / "Мой Planner")
        (install / "Личное.txt").write_text("keep", encoding="utf-8")
        (install / "lib/before.txt").write_text("old", encoding="utf-8")
        script = textwrap.dedent("""
            from pathlib import Path
            import sys
            root = Path(sys.argv[1])
            sys.path.append(str(root / "lib"))
            from planner_upgrade import prepare_update, launch_update
            work = prepare_update(Path(sys.argv[2]), root, sys.argv[3])
            launch_update(work, root)
            assert (root / "lib/before.txt").exists() and not (work / "previous").exists()
        """)
        profile = folder / "Изолированный профиль"
        subprocess.run([sys.executable, "-I", "-c", script, str(install), str(archive), _sha(archive)],
                       env={**os.environ, "PLANNER_DESKTOP_DATA_DIR": str(profile),
                            "PLANNER_DESKTOP_DEMO": "0", "LOCALAPPDATA": str(folder)},
                       cwd=folder, timeout=120, check=True)
        work, = folder.glob("Planner-update-*")
        log = work / "update.log"
        deadline = time.monotonic() + 270
        while not log.exists() or not log.stat().st_size:
            assert time.monotonic() < deadline, "Update did not finish"
            time.sleep(.25)
        result = log.read_text(encoding="utf-8")
        assert result.startswith("OK "), result
        _close_test_window(int(result.split()[1]))
        assert (profile / "app_desktop.db").is_file()
        assert (install / "Личное.txt").read_text(encoding="utf-8") == "keep"
        assert not (install / "lib/before.txt").exists()
        assert (work / "previous/lib/before.txt").read_text(encoding="utf-8") == "old"
        assert (work / "previous" / up._EXE).is_file()
