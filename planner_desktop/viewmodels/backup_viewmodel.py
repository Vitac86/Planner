"""Local backups run with a dedicated SQLite connection off the UI thread."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Property, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from planner_desktop.storage.profile_backup import backup_directory, create_profile_backup
from planner_desktop.viewmodels.background import QtBackgroundExecutor


class BackupViewModel(QObject):
    changed = Signal()

    def __init__(self, profile: Path | None, drafts, *, executor=None):
        super().__init__()
        self._profile = profile.absolute() if profile is not None else None
        self._drafts = drafts
        self._executor = executor or QtBackgroundExecutor(self)
        self._busy = False
        self._error = False
        self._message = ""

    @Property(str, constant=True)
    def folder(self) -> str:
        return str(self._profile / "backups") if self._profile else ""

    @Property(bool, notify=changed)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=changed)
    def error(self) -> bool:
        return self._error

    @Property(str, notify=changed)
    def message(self) -> str:
        return self._message

    def _finish(self, outcome):
        self._busy = False
        self._error = isinstance(outcome, Exception)
        self._message = (f"Не удалось создать копию. {outcome}" if self._error
                         else f"Копия создана и проверена. {outcome.name}")
        self.changed.emit()

    @Slot()
    def createBackup(self) -> None:
        profile = self._profile
        if profile is None or self._busy:
            return
        self._busy = True
        self._error = False
        self._message = "Сохраняем данные и проверяем архив…"
        self.changed.emit()
        try:
            self._drafts.flush()
            if self._drafts.storageError:
                raise OSError(self._drafts.storageError)
            self._executor.submit(lambda: create_profile_backup(profile), self._finish)
        except Exception as exc:
            self._finish(exc)

    @Slot()
    def openFolder(self) -> None:
        if self._profile is None or self._busy:
            return
        try:
            folder = backup_directory(self._profile)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                return
        except OSError:
            pass
        self._error = True
        self._message = "Не удалось открыть папку. Проверьте путь и права доступа."
        self.changed.emit()
