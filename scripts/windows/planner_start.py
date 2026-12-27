"""Entry point inside the portable Windows distribution."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import traceback


def configure_qt():
    lib = Path(__file__).resolve().parent
    qt = lib / "PySide6"
    if sys.platform == "win32":
        # Do not mix these binaries with a Qt SDK or a different installed app.
        for key in ("QML2_IMPORT_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                    "QT_QUICK_CONTROLS_STYLE", "QT_QUICK_CONTROLS_CONF"):
            os.environ.pop(key, None)
        os.environ["QT_PLUGIN_PATH"] = str(qt / "plugins")
        os.environ["QML_IMPORT_PATH"] = str(qt / "qml")
        os.environ["QT_QPA_PLATFORM"] = "windows"
        # Keep the returned handles alive for the lifetime of the Qt engine.
        return [os.add_dll_directory(p) for p in (qt, lib / "shiboken6")]
    return []


def smoke_test():
    """Open the real UI and verify offline features in a disposable profile."""
    from zoneinfo import ZoneInfo
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery_cache import get_static_doc
    from googleapiclient.discovery import build_from_document
    from google.auth.credentials import AnonymousCredentials
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle

    if not InstalledAppFlow or not ZoneInfo("Europe/Moscow"):
        raise RuntimeError("Missing OAuth or time zone data")
    # Calendar's bundled discovery document is required for offline startup.
    service = build_from_document(get_static_doc("calendar", "v3"),
                                  credentials=AnonymousCredentials())
    service.events().list(calendarId="primary")  # Build only, never execute.
    service.close()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["PLANNER_DESKTOP_DATA_DIR"] = folder
        os.environ["PLANNER_DESKTOP_DEMO"] = "0"
        from planner_desktop.main_window import MainWindow
        from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository

        QQuickStyle.setStyle("Material")
        app = QGuiApplication([sys.argv[0]])
        window = MainWindow()
        window.show()
        root = window.engine.rootObjects()[0]
        app.aboutToQuit.connect(window.engine.deleteLater)
        QTimer.singleShot(600, app.quit)
        app.processEvents()
        if not root.isVisible() or root.title() != "Planner" or root.grabWindow().isNull():
            raise RuntimeError("Planner window did not render")
        vm = window.today_viewmodel
        tag = vm.createTag("Работа")
        if not tag["ok"] or not vm.addQuick("Задача", 0, [tag["id"]]):
            raise RuntimeError("Cannot add a tagged task")
        if not window.settings_viewmodel.renameTag(tag["id"], "Проект"):
            raise RuntimeError("Cannot rename a tag")
        if sys.platform == "win32":
            from planner_upgrade import notify_when_ready
            if not callable(notify_when_ready) or not window.update_viewmodel.canInstall:
                raise RuntimeError("Portable updater is unavailable")
        for title in ("Лимиты", "Размещение"):
            if not window.daily_viewmodel.save("", title, "", True, 127, ""):
                raise RuntimeError("Cannot add a regular task")
        for row in vm.dailyTasks:
            vm.toggleDaily(row["uid"])
        if vm.dayProgress["done"] != 2 or vm.dayProgress["percent"] != 100:
            raise RuntimeError("Wrong daily progress")
        repo = SQLiteTaskRepository(window.repository.db_path)
        try:
            if [t.tags for t in repo.list_all()] != [("Проект",)]:
                raise RuntimeError("Cannot read back the saved task")
        finally:
            repo.close()
        return app.exec()


def start():
    check = sys.argv[1:] == ["--self-test"]
    # The same renderer works on PCs using basic or remote display drivers.
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
    local = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    log = local / "PlannerDesktop" / "startup.log"
    try:
        handles = configure_qt()
        if check:
            return smoke_test()
        from planner_desktop.app import main
        from planner_upgrade import notify_when_ready
        return main(on_ready=notify_when_ready)
    except Exception:
        details = traceback.format_exc()
        if sys.stderr:
            print(details, file=sys.stderr)
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(details, encoding="utf-8")
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(start())
