"""Exercise backups with real SQLite files, including uncheckpointed WAL."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import textwrap
from zipfile import ZipFile

import pytest

from planner_desktop.main_window import _build_services
from planner_desktop.storage import profile_backup
from planner_desktop.storage.paths import DESKTOP_DB_FILENAME as DB
from planner_desktop.storage.schema import create_schema


def test_manual_backup_captures_wal_and_only_profile_data(tmp_path):
    profile = tmp_path / "Мой профиль #1"
    profile.mkdir()
    (profile / "token.json").write_text("oauth")
    (profile / "secrets").mkdir()
    (profile / "secrets/client_secret.json").write_text("secret")
    (profile / "preferences.json").write_bytes(b'{"version":1}')
    (profile / "drafts.json").write_bytes(b'{"drafts":{}}')
    with closing(sqlite3.connect(profile / DB)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE tasks(title TEXT)")
        db.execute("INSERT INTO tasks VALUES ('Latest task')")
        db.commit()
        assert (profile / (DB + "-wal")).exists()
        archive = profile_backup.create_profile_backup(profile)
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert profile_backup.create_profile_backup(profile) != archive

    assert archive.parent == profile / "backups"
    with ZipFile(archive) as zipped:
        assert zipped.testzip() is None
        assert set(zipped.namelist()) == {DB, "preferences.json", "drafts.json"}
        assert zipped.read("preferences.json") == b'{"version":1}'
        assert zipped.read("drafts.json") == b'{"drafts":{}}'
        snapshot = zipped.extract(DB, tmp_path / "restored")
    with closing(sqlite3.connect(snapshot)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("SELECT title FROM tasks").fetchall() == [("Latest task",)]


def _v12(profile, monkeypatch):
    monkeypatch.setenv("PLANNER_DESKTOP_DATA_DIR", str(profile))
    monkeypatch.delenv("PLANNER_DESKTOP_DEMO", raising=False)
    with closing(sqlite3.connect(profile / DB)) as db:
        create_schema(db)
        db.execute("ALTER TABLE tasks DROP COLUMN track_overdue")
        db.execute("PRAGMA user_version=12")
        db.commit()


def test_backup_precedes_migration_and_is_not_repeated(tmp_path, monkeypatch):
    _v12(tmp_path, monkeypatch)
    for _ in range(2):
        tasks, daily = _build_services()
        tasks.repository.close()
        tasks.calendar_queue.close()
        daily.repository.close()
    archives = list((tmp_path / "backups").glob("*.zip"))
    assert len(archives) == 1 and archives[0].name.endswith("-before-v13.zip")
    with ZipFile(archives[0]) as zipped:
        assert zipped.namelist() == [DB]
        snapshot = zipped.extract(DB, tmp_path / "old")
    for database, version in [(snapshot, 12), (tmp_path / DB, 13)]:
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == version
            cols = {r[1] for r in db.execute("PRAGMA table_info(tasks)")}
            assert ("track_overdue" in cols) == (version == 13)


def test_damaged_archive_aborts_upgrade_and_removes_temporary_files(tmp_path, monkeypatch):
    _v12(tmp_path, monkeypatch)
    monkeypatch.setattr(ZipFile, "testzip", lambda _: DB)
    with pytest.raises(RuntimeError, match="Обновление базы отложено"):
        _build_services()
    assert not list((tmp_path / "backups").iterdir())
    with closing(sqlite3.connect(tmp_path / DB)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (12,)


def test_sync_cli_also_preserves_v12_before_opening_repository(tmp_path, monkeypatch):
    from scripts.desktop_calendar_sync_once import _build_default_service

    _v12(tmp_path, monkeypatch)
    _build_default_service()  # assemble only, never authenticate or start a sync
    [archive] = (tmp_path / "backups").glob("*-before-v13.zip")
    with ZipFile(archive) as bundle:
        snapshot = bundle.extract(DB, tmp_path / "old")
    with closing(sqlite3.connect(snapshot)) as database:
        assert database.execute("PRAGMA user_version").fetchone() == (12,)


def test_demo_does_not_open_existing_profile(tmp_path, monkeypatch):
    _v12(tmp_path, monkeypatch)
    monkeypatch.setenv("PLANNER_DESKTOP_DEMO", "1")
    _build_services()
    assert not (tmp_path / "backups").exists()
    with closing(sqlite3.connect(tmp_path / DB)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (12,)


def test_missing_or_wrong_database_does_not_publish_an_archive(tmp_path):
    assert profile_backup.backup_before_migration(tmp_path, 13) is None
    with pytest.raises(OSError):
        profile_backup.create_profile_backup(tmp_path)
    assert not (tmp_path / DB).exists()
    with closing(sqlite3.connect(tmp_path / DB)) as db:
        db.execute("CREATE TABLE unrelated(id INTEGER)")
    with pytest.raises(sqlite3.DatabaseError):
        profile_backup.create_profile_backup(tmp_path)
    assert not list((tmp_path / "backups").iterdir())


def test_settings_panel_creates_and_verifies_backup_in_background(tmp_path):
    script = textwrap.dedent("""
        import time
        from PySide6.QtCore import QObject, QPointF, Qt
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        from planner_desktop.main_window import MainWindow
        import shiboken6

        QQuickStyle.setStyle("Material")
        app = QGuiApplication([])
        window = MainWindow()
        window.show()
        root = window.engine.rootObjects()[0]
        root.requestActivate()
        root.resize(680, 560)
        root.setProperty("currentPage", 3)
        QTest.qWait(180)
        def click(name):
            item = root.findChild(QObject, name)
            assert item.isVisible() and item.isEnabled()
            point = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
            assert 0 < point.x() < root.width() and 0 < point.y() < root.height()
            QTest.mouseClick(root, Qt.LeftButton, Qt.NoModifier, point)
        click("settingsDataTab")
        QTest.qWait(120)
        vm = window.backup_viewmodel
        window.drafts_viewmodel.saveDraft("quick-add", "", {"title":"Unsaved"})
        click("createProfileBackup")
        assert vm.busy
        vm.createBackup()  # Duplicated clicks cannot start a second backup.
        for _ in range(300):
            if not vm.busy:
                break
            time.sleep(0.01)
            app.processEvents()
        assert not vm.busy and not vm.error, vm.message
        assert "проверена" in vm.message
        assert root.findChild(QObject, "backupStatus").property("text") == vm.message
        root.close()
        window.settings_viewmodel.stopAutoSync()
        shiboken6.delete(window.engine)
    """)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
             "PLANNER_DESKTOP_DATA_DIR": str(tmp_path), "PLANNER_DESKTOP_DEMO": "0"},
        capture_output=True, text=True, timeout=25,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TypeError:" not in result.stderr and "ReferenceError:" not in result.stderr
    archives = list((tmp_path / "backups").glob("*.zip"))
    assert len(archives) == 1
    with ZipFile(archives[0]) as zipped:
        assert b"Unsaved" in zipped.read("drafts.json")


def test_backup_reports_unsaved_drafts_and_opens_only_profile_folder(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from PySide6.QtGui import QDesktopServices
    from planner_desktop.viewmodels.backup_viewmodel import BackupViewModel

    drafts = Mock(storageError="Не удалось записать черновик.")
    executor = Mock()
    vm = BackupViewModel(tmp_path, drafts, executor=executor)
    vm.createBackup()
    drafts.flush.assert_called_once()
    executor.submit.assert_not_called()
    assert vm.error and not vm.busy and drafts.storageError in vm.message
    paths = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: paths.append(url) or True)
    vm.openFolder()
    assert len(paths) == 1 and paths[0].isLocalFile()
    assert Path(paths[0].toLocalFile()) == tmp_path / "backups"
