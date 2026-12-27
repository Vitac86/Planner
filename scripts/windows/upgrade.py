"""Verified updates for the portable x64 release. No shell, admin rights or pip.

The running application stages a sibling directory. A separate copy of the
*current* embedded host then waits for that process to exit. Only the three
distribution entries are exchanged. All rollback moves are non-overwriting.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

_EXE = "Planner.exe"
_README = "Прочти меня.txt"
_REQUIRED = {
    _EXE, "lib/python312.dll", "lib/python312.zip", "lib/python312._pth",
    "lib/planner_start.py", "lib/planner_upgrade.py", "lib/_sqlite3.pyd",
    "lib/PySide6/plugins/platforms/qwindows.dll", "lib/planner_desktop/qml/Main.qml",
}
# Bounds on both the download and the uncompressed payload. The current package
# has about 3,600 entries, 61 MiB compressed and 160 MiB unpacked.
_MIB = 1024 * 1024
_FORBIDDEN = re.compile(r'[<>:"\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"CON|AUX|PRN|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.I)
# Do not trust a digest or an install destination read back from the staging area.
_prepared: dict[Path, tuple[Path, str, str]] = {}
_HELPER_LIBS = (
    "python312.dll", "python312.zip", "python312._pth", "python3.dll",
    "vcruntime140.dll", "vcruntime140_1.dll", "_ctypes.pyd", "libffi-8.dll",
    "_hashlib.pyd", "libcrypto-3.dll", "_bz2.pyd", "_lzma.pyd",
)


def _ordinary(path: Path, directory: bool = False) -> None:
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or (not directory and info.st_nlink > 1)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"Недопустимая ссылка или тип файла. {path.name}")


def _installation(path: Path) -> Path:
    _ordinary(path, directory=True)
    root = path.resolve(strict=True)
    if root == root.parent:
        raise ValueError("Установите Planner в отдельную папку.")
    _ordinary(root / _EXE)
    _ordinary(root / "lib", directory=True)
    for name in ("planner_start.py", "python312.dll"):
        _ordinary(root / "lib" / name)
    if os.path.lexists(root / _README):
        _ordinary(root / _README)
    profiles = [Path(os.environ["APPDATA"]) / "PlannerDesktop"] if os.getenv("APPDATA") else []
    if os.getenv("PLANNER_DESKTOP_DATA_DIR"):
        profiles.append(Path(os.environ["PLANNER_DESKTOP_DATA_DIR"]).expanduser())
    for profile in profiles:
        resolved = profile.resolve()
        if resolved.is_relative_to(root) or root.is_relative_to(resolved):
            raise ValueError("Для обновления каталог приложения должен быть отдельным от профиля.")
    return root


def _entries(bundle: ZipFile):
    members = bundle.infolist()
    if not 1 <= len(members) <= 15000:
        raise ValueError("Неожиданное количество файлов в архиве Planner.")
    names, required, total = set(), set(_REQUIRED), 0
    for member in members:
        raw = member.orig_filename
        name = raw.removesuffix("/")
        parts = name.split("/")
        mode = stat.S_IFMT(member.external_attr >> 16)
        folder = member.is_dir()
        if (raw != member.filename or _FORBIDDEN.search(raw)
                or len(name) > 220 or len(parts) > 32
                or any(not part or part.endswith((" ", ".")) or "~" in part
                       or _RESERVED.fullmatch(part.split(".", 1)[0].rstrip()) for part in parts)
                or member.flag_bits & 1 or member.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or mode not in (0, stat.S_IFDIR if folder else stat.S_IFREG)
                or member.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
            raise ValueError("Архив содержит недопустимый путь, ссылку или тип файла.")
        if not (name == "Planner" and folder or name == "Planner/lib" and folder
                or name.startswith("Planner/lib/")
                or name in ("Planner/" + _EXE, "Planner/" + _README) and not folder):
            raise ValueError("Неизвестная структура архива Planner.")
        if name.casefold() in names:
            raise ValueError("В архиве есть повторяющиеся имена файлов.")
        names.add(name.casefold())
        total += member.file_size
        if (member.file_size > 128 * _MIB or total > 768 * _MIB
                or member.file_size > 500 * max(member.compress_size, 1)):
            raise ValueError("Превышены ограничения размера распакованного обновления.")
        if not folder and member.file_size:
            required.discard(name.removeprefix("Planner/"))
    if required:
        raise ValueError(f"Неполная сборка Planner. Отсутствует {min(required)}.")
    return members, total


def _digest(stream) -> str:
    hasher = sha256()
    for chunk in iter(lambda: stream.read(_MIB), b""):
        hasher.update(chunk)
    return hasher.hexdigest()


def _installation_id(root: Path) -> str:
    """Reject a delayed request if another instance already exchanged the release."""
    hasher = sha256()
    for path in (root / _EXE, root / "lib/planner_start.py", root / "lib" / "python312.dll"):
        info = path.stat()
        hasher.update(f"{info.st_dev}:{info.st_ino}:{info.st_mtime_ns}:".encode())
        with path.open("rb") as stream:
            hasher.update(_digest(stream).encode())
    return hasher.hexdigest()


def _manifest(files: dict[str, str]) -> str:
    hasher = sha256()
    for name, digest in sorted(files.items()):
        hasher.update(name.encode("utf-8") + b"\0" + digest.encode("ascii"))
    return hasher.hexdigest()


def _release_files(folder: Path) -> dict[str, str]:
    _ordinary(folder, directory=True)
    files = {}
    for entry in sorted(folder.rglob("*")):
        if entry.is_dir():
            _ordinary(entry, directory=True)
            continue
        _ordinary(entry)
        with entry.open("rb") as stream:
            files[entry.relative_to(folder).as_posix()] = _digest(stream)
    return files


def _fingerprint(folder: Path) -> str:
    """Bind all executable content, including filenames, to the verified ZIP."""
    return _manifest(_release_files(folder))


def prepare_update(archive: Path, install_dir: Path, expected_sha256: str) -> Path:
    """Return a unique sibling workspace. Only this process can launch it."""
    root = _installation(install_dir)
    installed = _installation_id(root)
    expected = expected_sha256.lower().removeprefix("sha256:")
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Некорректная контрольная сумма обновления.")
    if archive.stat().st_size > 256 * _MIB:
        raise ValueError("Слишком большой архив обновления.")
    with archive.open("rb") as source:
        if _digest(source) != expected:
            raise ValueError("Контрольная сумма обновления не совпадает.")
        with ZipFile(source) as bundle:
            members, total = _entries(bundle)
            if shutil.disk_usage(root.parent).free < total + 64 * _MIB:
                raise OSError("Недостаточно свободного места для обновления.")
            work = Path(tempfile.mkdtemp(prefix="Planner-update-", dir=root.parent))
            try:
                files = {}
                for entry in members:
                    if entry.is_dir():
                        continue
                    target = work / entry.filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(entry) as src, target.open("xb") as dst:
                        digest = sha256()
                        for chunk in iter(lambda: src.read(_MIB), b""):
                            digest.update(chunk)
                            dst.write(chunk)
                        if dst.tell() != entry.file_size:
                            raise BadZipFile("Размер файла не совпадает с содержимым архива.")
                        files[entry.filename.removeprefix("Planner/")] = digest.hexdigest()
                source.seek(0)
                if _digest(source) != expected:
                    raise ValueError("Архив изменился во время установки.")
                _prepared[work] = root, _manifest(files), installed
                return work
            except Exception:
                # Only the workspace just created by this invocation.
                shutil.rmtree(work, ignore_errors=True)
                raise


def discard_update(staged: Path) -> None:
    """Best-effort cancellation. Never touch unknown or already launched jobs."""
    prepared = _prepared.pop(staged, None)
    if prepared is None:
        return
    root, expected, _ = prepared
    release = staged / "Planner"
    try:
        _ordinary(staged, directory=True)
        if (staged.parent != root.parent or staged.resolve(strict=True) != staged
                or list(staged.iterdir()) != [release]):
            return
        files = _release_files(release)
        if _manifest(files) != expected:
            return
        # Remove only the verified paths. Any later additions or unrelated
        # empty directories survive because rmdir refuses nonempty directories.
        directories = set()
        for name in files:
            (release / name).unlink()
            directories.update(Path(name).parents)
        for folder in sorted(directories, key=lambda p: len(p.parts), reverse=True):
            (release / folder).rmdir()
        staged.rmdir()
    except (OSError, ValueError):
        # A locked, missing or modified workspace is safer to leave in place.
        return


def _move(source: Path, target: Path) -> None:
    # Windows can briefly hold closed DLLs, e.g. during system indexing.
    for attempt in range(26):
        if os.path.lexists(target):
            raise FileExistsError(target)
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == 25:
                raise
            time.sleep(.2)


class _StillRunning(Exception):
    """Preserve the previous version, but never move files under a live app."""


class _IncompleteRollback(Exception):
    """The app directory is no longer safe to run without manual recovery."""


def _exchange(work: Path, root: Path, start) -> int:
    """Move the old launcher away first, publish the new launcher last."""
    release, previous = work / "Planner", work / "previous"
    previous.mkdir()
    moves = []
    try:
        entries = [_EXE, "lib"]
        if (release / _README).exists():
            entries.append(_README)
        for name in entries:
            if (root / name).exists():
                _move(root / name, previous / name)
                moves.append((previous / name, root / name))
        for name in reversed(entries):
            _move(release / name, root / name)
            moves.append((root / name, release / name))
        return start(root)
    except _StillRunning:
        raise
    except Exception:
        # On a locked target, never delete or replace either version. Keep
        # attempting independent moves in case another file can be restored.
        failures = []
        for source, target in reversed(moves):
            try:
                _move(source, target)
            except OSError as exc:
                failures.append(str(exc))
        if failures:
            raise _IncompleteRollback(f"Нужен ручной откат. Проверьте {previous}. " + " ".join(failures))
        raise


# Win32 event and process handles are pointer-sized on x64.
def _kernel():
    import ctypes
    from ctypes import wintypes as win

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, args in {
        "OpenProcess": (win.DWORD, win.BOOL, win.DWORD),
        "CreateEventW": (win.LPVOID, win.BOOL, win.BOOL, win.LPCWSTR),
        "OpenEventW": (win.DWORD, win.BOOL, win.LPCWSTR),
    }.items():
        function = getattr(api, name)
        function.argtypes = args
        function.restype = win.HANDLE
    api.WaitForSingleObject.argtypes = (win.HANDLE, win.DWORD)
    api.WaitForSingleObject.restype = win.DWORD
    api.CloseHandle.argtypes = api.SetEvent.argtypes = (win.HANDLE,)
    return api


def notify_when_ready() -> None:
    """Called after MainWindow.show(), only the new process gets this event."""
    name = os.environ.pop("PLANNER_UPGRADE_EVENT", "")
    if sys.platform != "win32" or not re.fullmatch(r"PlannerReady-[a-f0-9]{32}", name):
        return
    from PySide6.QtCore import QTimer

    def notify():
        api = _kernel()
        event = api.OpenEventW(0x0002, False, name)  # EVENT_MODIFY_STATE
        if event:
            api.SetEvent(event)
            api.CloseHandle(event)

    QTimer.singleShot(0, notify)


def _start(root: Path) -> int:
    api = _kernel()
    name = "PlannerReady-" + uuid4().hex
    event = api.CreateEventW(None, True, False, name)
    if not event:
        raise OSError("Не удалось проверить запуск Planner.")
    try:
        process = subprocess.Popen([str(root / _EXE)], cwd=root,
                                   env={**os.environ, "PLANNER_UPGRADE_EVENT": name})
        deadline = time.monotonic() + 120
        while api.WaitForSingleObject(event, 150) != 0:
            if process.poll() is not None:
                raise RuntimeError("Новая версия закрылась при запуске.")
            if time.monotonic() >= deadline:
                # Never move binaries out from under a live application.
                raise _StillRunning("Planner запущен, но не подтвердил готовность окна.")
        return process.pid
    finally:
        api.CloseHandle(event)


def _apply(work: Path, root: Path, fingerprint: str, installed: str) -> int:
    release = work / "Planner"
    if _fingerprint(release) != fingerprint:
        raise ValueError("Подготовленные файлы изменились.")
    # The release's offline startup test uses a disposable profile.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        subprocess.run([str(release / _EXE), "--self-test"], cwd=release, check=True,
                       timeout=120, env={**os.environ, "PLANNER_DESKTOP_DATA_DIR": profile,
                                         "APPDATA": profile, "LOCALAPPDATA": profile})
    if _fingerprint(release) != fingerprint:
        raise ValueError("Содержимое обновления изменилось при проверке.")
    if _installation_id(_installation(root)) != installed:
        raise _IncompleteRollback("За время проверки папка Planner изменилась. Обновление отменено.")
    return _exchange(work, root, _start)


def _worker() -> None:
    import ctypes
    api = _kernel()
    work = Path(__file__).resolve().parents[2]
    root = None
    exited = False
    try:
        pid, install_name, fingerprint, installed = json.loads(os.environ.pop("PLANNER_UPGRADE_JOB"))
        if (not work.name.startswith("Planner-update-")
                or install_name != Path(install_name).name or install_name in ("", ".", "..")):
            raise ValueError("Некорректное расположение обновления.")
        root = _installation(work.parent / install_name)
        handle = api.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            raise RuntimeError("Не удалось дождаться закрытия Planner.")
        try:
            (work / "ready").touch(exist_ok=False)
            exited = api.WaitForSingleObject(handle, 180000) == 0
        finally:
            api.CloseHandle(handle)
        if not exited:
            raise RuntimeError("Текущая версия Planner всё ещё работает.")
        _installation(root)
        new_pid = _apply(work, root, fingerprint, installed)
    except Exception as exc:
        message = f"Не удалось обновить Planner. {exc}\n\nФайлы обновления: {work}"
        if (exited and root and not isinstance(exc, (_StillRunning, _IncompleteRollback))
                and (root / _EXE).is_file()):
            subprocess.Popen([str(root / _EXE)], cwd=root)
        with (work / "update.log").open("x", encoding="utf-8") as log:
            log.write(message)
        ctypes.windll.user32.MessageBoxW(None, message, "Planner", 0x10)
        return
    with (work / "update.log").open("x", encoding="utf-8") as log:
        log.write(f"OK {new_pid}")


def launch_update(staged: Path, install_dir: Path) -> None:
    """Return once the helper has a handle to this process. Caller then quits."""
    root = _installation(install_dir)
    if sys.platform != "win32":
        raise OSError("Обновление portable-версии доступно только в Windows.")
    prepared = _prepared.pop(staged, None)
    if (not prepared or prepared[0] != root or staged.parent != root.parent
            or prepared[2] != _installation_id(root)):
        raise ValueError("Подготовьте обновление для этой установки Planner заново.")
    _ordinary(staged, directory=True)
    runner = staged / "updater"
    runner.mkdir()
    lib = runner / "lib"
    lib.mkdir()
    # Run only the already installed host and standard library. No external
    # interpreter, shell, third-party import path or execution policy changes.
    shutil.copyfile(root / _EXE, runner / _EXE)
    for name in _HELPER_LIBS:
        _ordinary(root / "lib" / name)
        shutil.copyfile(root / "lib" / name, lib / name)
    shutil.copyfile(__file__, lib / "planner_start.py")
    job = json.dumps([os.getpid(), root.name, prepared[1], prepared[2]])
    environment = {**os.environ, "PLANNER_UPGRADE_JOB": job}
    if environment.get("PLANNER_DESKTOP_DATA_DIR"):
        environment["PLANNER_DESKTOP_DATA_DIR"] = str(
            Path(environment["PLANNER_DESKTOP_DATA_DIR"]).expanduser().resolve())
    helper = subprocess.Popen([str(runner / _EXE)], cwd=runner, env=environment)
    deadline = time.monotonic() + 15
    while not (staged / "ready").is_file():
        if helper.poll() is not None or time.monotonic() > deadline:
            if helper.poll() is None:
                helper.terminate()
                helper.wait(timeout=5)
            raise RuntimeError(f"Не удалось запустить мастер обновления. Проверьте {staged}.")
        time.sleep(.05)


if __name__ == "__main__" and "PLANNER_UPGRADE_JOB" in os.environ:
    _worker()
