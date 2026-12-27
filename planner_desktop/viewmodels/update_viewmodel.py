"""The UI checks for releases and installs only on explicit request."""
from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QCoreApplication, QObject, Property, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from planner_desktop.storage.profile_backup import create_profile_backup
from planner_desktop.usecases.github_releases import download, latest_release, RELEASES
from planner_desktop.version import APP_VERSION
from planner_desktop.viewmodels.background import QtBackgroundExecutor


def _prepare(release, root):
    from planner_upgrade import prepare_update
    with TemporaryDirectory() as folder:
        archive = Path(folder) / "Planner.zip"
        download(release, archive)
        return prepare_update(archive, root, release.digest)


def _apply(staged, root, profile):
    from planner_upgrade import discard_update, launch_update
    try:
        create_profile_backup(profile)
    except Exception:
        discard_update(staged)
        raise
    launch_update(staged, root)


class UpdateViewModel(QObject):
    changed = Signal()

    def __init__(self, profile, drafts, settings, backup, *, executor=None):
        super().__init__()
        self._profile = profile
        self._drafts = drafts
        self._settings = settings
        self._backup = backup
        self._executor = executor or QtBackgroundExecutor(self)
        exe = Path(sys.executable)
        self._root = (exe.parent if sys.platform == "win32" and profile is not None
                      and exe.name.casefold() == "planner.exe" else None)
        self._release = None
        self._busy = self._error = self._installing = False
        self._message = ""

    @Property(str, constant=True)
    def currentVersion(self):
        return APP_VERSION

    @Property(bool, constant=True)
    def canInstall(self):
        return self._root is not None

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @Property(bool, notify=changed)
    def installing(self):
        return self._installing

    @Property(bool, notify=changed)
    def error(self):
        return self._error

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(str, notify=changed)
    def availableVersion(self):
        return self._release.version if self._release else ""

    def _status(self, message, *, busy=False, error=False):
        self._message, self._busy, self._error = message, busy, error
        self.changed.emit()

    def _run(self, fn, callback):
        try:
            self._executor.submit(fn, callback)
        except Exception as exc:
            callback(exc)

    @Slot()
    def checkUpdates(self):
        if self._busy:
            return
        self._release = None
        self._status("Проверяем выпуски на GitHub…", busy=True)
        self._run(latest_release, self._checked)

    def _checked(self, result):
        if isinstance(result, Exception):
            self._status(str(result) if type(result) is ValueError else
                         "Не удалось проверить обновления. Проверьте интернет и повторите позже.",
                         error=True)
            return
        self._release = result
        if not result:
            self._status("На GitHub нет более новой стабильной версии.")
            return
        detail = ("Перед перезапуском сохраним резервную копию данных."
                  if self.canInstall else "Сборку Windows можно скачать со страницы выпусков.")
        self._status(f"Доступна версия {result.version}. {detail}")

    def _ready(self):
        if self._settings.syncBusy or self._backup.busy:
            self._status("Дождитесь завершения синхронизации или резервного копирования.",
                         error=True)
            return False
        self._drafts.flush()
        if self._drafts.storageError:
            self._status("Не удалось сохранить черновик. Проверьте свободное место.", error=True)
            return False
        return True

    @Slot()
    def installUpdate(self):
        if self._busy or not self.canInstall or not self._release or not self._ready():
            return
        self._installing = True
        release, root = self._release, self._root
        self._status("Загружаем и проверяем архив…", busy=True)
        self._run(lambda: _prepare(release, root), self._prepared)

    def _prepared(self, result):
        self._installing = False
        if isinstance(result, Exception):
            self._status(str(result) if type(result) is ValueError else
                         "Не удалось подготовить обновление. Проверьте интернет, место на диске "
                         "и доступ к папке Planner.", error=True)
            return
        if not self._ready():
            from planner_upgrade import discard_update
            self._run(lambda: discard_update(result), lambda _: None)
            return
        self._settings.stopAutoSync()
        self._installing = True
        self._status("Сохраняем копию данных. Planner перезапустится…", busy=True)
        root, profile = self._root, self._profile
        self._run(lambda: _apply(result, root, profile), self._installed)

    def _installed(self, result):
        if isinstance(result, Exception):
            self._installing = False
            self._settings.startAutoSync()
            self._status("Обновление отменено. Не удалось сохранить копию или запустить "
                         "установку. Проверьте место на диске и права записи.", error=True)
        else:
            QCoreApplication.quit()

    @Slot()
    def openReleases(self):
        if not QDesktopServices.openUrl(QUrl(RELEASES)):
            self._status("Откройте в браузере " + RELEASES, error=True)
