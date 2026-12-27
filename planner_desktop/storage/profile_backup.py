"""Verified, local snapshots of the Planner profile. Never restore in-place."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from planner_desktop.storage.paths import DESKTOP_DB_FILENAME

# Allow-list only. The profile also contains OAuth credentials and other files
# that must never be enumerated or added to the archive.
_OPTIONAL = ("preferences.json", "drafts.json")


def backup_directory(profile: Path) -> Path:
    folder = profile / "backups"
    if folder.is_symlink():
        raise OSError("Папка резервных копий не должна быть символической ссылкой.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def _read_only(database: Path) -> sqlite3.Connection:
    if database.is_symlink() or not database.is_file():
        raise OSError("Файл базы Planner недоступен.")
    return sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True)


def _snapshot(source: Path, target: Path) -> None:
    # sqlite3.backup retries busy locks indefinitely by default.
    started = monotonic()

    def check_progress(status, _remaining, _total):
        if status != sqlite3.SQLITE_DONE and monotonic() - started > 90:
            raise TimeoutError("Не удалось получить снимок базы за 90 секунд.")

    with closing(_read_only(source)) as db, closing(sqlite3.connect(target)) as snapshot:
        db.backup(snapshot, pages=256, progress=check_progress)
        # A standalone SQLite file, even when the source uses WAL.
        snapshot.execute("PRAGMA journal_mode = DELETE")
        if snapshot.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise sqlite3.DatabaseError("Копия базы не прошла проверку целостности.")
        if not snapshot.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'"
        ).fetchone():
            raise sqlite3.DatabaseError("В копии отсутствует таблица задач.")


def create_profile_backup(profile: Path, *, before_v13: bool = False) -> Path:
    folder = backup_directory(profile)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    suffix = "-before-v13" if before_v13 else ""
    destination = folder / f"Planner-{stamp}-{uuid4().hex[:8]}{suffix}.zip"
    # Temp files stay on the same volume so publication is atomic.
    with TemporaryDirectory(prefix=".planner-", dir=folder) as workspace:
        database = Path(workspace) / DESKTOP_DB_FILENAME
        _snapshot(profile / DESKTOP_DB_FILENAME, database)
        archive = Path(workspace) / "snapshot.zip"
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as bundle:
            bundle.write(database, database.name)
            for name in _OPTIONAL:
                path = profile / name
                if path.is_symlink():
                    raise OSError(f"Нельзя добавлять символические ссылки в копию ({name}).")
                if path.exists():
                    # Read from one open handle, even during an atomic settings save.
                    bundle.writestr(name, path.read_bytes())
        with ZipFile(archive) as bundle:
            if bundle.testzip() is not None:
                raise OSError("Архив не прошёл проверку целостности.")
        archive.chmod(0o600)
        with archive.open("rb+") as output:
            os.fsync(output.fileno())
        os.replace(archive, destination)
    return destination


def backup_before_migration(profile: Path, target_version: int) -> Path | None:
    """Called before the first repository opens the profile and runs migrations."""
    database = profile / DESKTOP_DB_FILENAME
    if target_version < 13 or not database.exists():
        return None
    with closing(_read_only(database)) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
    if version != 12:
        return None
    try:
        return create_profile_backup(profile, before_v13=True)
    except Exception as exc:
        # Do not start the upgrade if the original data cannot be preserved.
        raise RuntimeError(
            f"Обновление базы отложено. Не удалось создать резервную копию в "
            f"{profile / 'backups'}. Проверьте свободное место и права на запись. {exc}"
        ) from exc
