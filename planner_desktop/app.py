"""Точка входа PySide6/QML десктопа Planner.

Запускается только через run_desktop.py в корне репозитория
(или start_planner.bat на Windows).
"""
from __future__ import annotations

import sys

from PySide6.QtGui import QGuiApplication
from PySide6.QtQuickControls2 import QQuickStyle

from planner_desktop.main_window import MainWindow
from planner_desktop.version import APP_VERSION


def main(on_ready=None) -> int:
    QQuickStyle.setStyle("Material")  # светлая тема задаётся в Main.qml
    app = QGuiApplication(sys.argv)
    app.setApplicationName("Planner Desktop (experimental)")
    app.setApplicationVersion(APP_VERSION)
    app.setApplicationDisplayName("Planner")
    app.setOrganizationName("Planner")

    window = MainWindow()
    window.show()
    # Release QML bindings after auto-sync stops and drafts are flushed,
    # while their Python context objects are still alive.
    app.aboutToQuit.connect(window.engine.deleteLater)
    if on_ready is not None:
        on_ready()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
