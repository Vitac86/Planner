"""Check the settings page and template editor with a real, isolated QML window."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap


def test_settings_navigation_and_template_editor(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = textwrap.dedent('''
        import os
        from pathlib import Path
        from PySide6.QtCore import QObject, QMetaObject, Q_ARG, QPointF, Qt
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        import shiboken6
        from planner_desktop.main_window import MainWindow

        QQuickStyle.setStyle("Material")
        app = QGuiApplication([])
        window = MainWindow()
        window.show()
        vm = window.settings_viewmodel
        view = window.engine.rootObjects()[0]
        view.requestActivate()
        view.resize(680, 560)
        QTest.qWait(100)

        def widget(name):
            found = view.findChild(QObject, name)
            assert found is not None, name
            return found

        def visible(name):
            return widget(name).property("visible")

        def wait_for(predicate, description):
            for _ in range(100):
                if predicate():
                    return
                QTest.qWait(20)
            raise AssertionError(description)

        def click(name):
            obj = widget(name)
            assert obj.isVisible() and obj.isEnabled(), name
            pos = obj.mapToScene(QPointF(obj.width() / 2, obj.height() / 2)).toPoint()
            assert 0 < pos.x() < view.width() and 0 < pos.y() < view.height(), (name, pos)
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, pos)
            QTest.qWait(60)

        # Sidebar opens the connection page directly without authenticating.
        page = widget("settingsPage")
        click("sidebarSync")
        assert visible("settingsSyncPanel") and not visible("settingsDiagnosticsPanel")
        click("checkGoogleFileButton")
        assert visible("googleFileCheckResult")
        click("copyGooglePathButton")
        assert app.clipboard().text() == vm.clientSecretPath
        path = Path(vm.clientSecretPath)
        assert Path(os.environ["PLANNER_DESKTOP_DATA_DIR"]) in path.parents
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf8")
        click("checkGoogleFileButton")
        assert visible("connectGoogleButton") and not visible("googleFileCheckResult")
        assert not vm.googleConnected and not vm.syncBusy

        click("settingsSeriesTab")
        assert visible("settingsGoogleSeriesCatalog") and not visible("settingsRemoteSplits")
        click("seriesDetailsButton")
        assert visible("settingsRemoteSplits")
        click("settingsDataTab")
        assert visible("settingsDiagnosticsPanel") and not visible("settingsRemoteSplits")

        # Ensure the template shortcut waits for the tag list to lay out.
        for index in range(8):
            assert vm.createTag(f"Тег {index}")
        assert QMetaObject.invokeMethod(page, "scrollToTemplates")
        wait_for(lambda: widget("createTemplateButton").mapToScene(QPointF()).y()
                         < view.height() - widget("createTemplateButton").height()
                         and visible("settingsTemplateManagement"), "Template shortcut")
        assert visible("settingsTemplateManagement") and not visible("settingsSyncPanel")
        click("createTemplateButton")
        editor = widget("settingsTemplateEditor")
        wait_for(lambda: editor.property("opened"), "New template dialog")
        assert view.property("anyDialogOpen")
        click("templateSubmitButton")
        assert vm.templateCount == 0 and visible("templateErrorLabel")
        widget("templateNameInput").setProperty("text", "Обзор дня")
        widget("templateTitleInput").setProperty("text", "Проверить план")
        assert QMetaObject.invokeMethod(widget("templateKindChoice"), "selected",
                                        Q_ARG(str, "recurring"))
        QTest.qWait(60)
        assert editor.property("scheduleMode") == "allday"
        assert not visible("templateErrorLabel")
        click("templateSubmitButton")
        wait_for(lambda: not view.property("anyDialogOpen"), "Save new template")
        assert vm.templateCount == 1, vm.templateError
        uid = vm.templates[0]["uid"]
        assert vm.templateDataFor(uid)["kind"] == "recurring"
        assert QMetaObject.invokeMethod(editor, "openForEdit", Q_ARG("QVariant", uid))
        wait_for(lambda: editor.property("opened"), "Edit template dialog")
        assert widget("templateTitleInput").property("text") == "Проверить план"
        widget("templateTitleInput").setProperty("text", "Обновить план")
        QTest.keyClick(view, Qt.Key_S, Qt.ControlModifier)
        wait_for(lambda: not view.property("anyDialogOpen"), "Save template changes")
        assert vm.templateCount == 1 and vm.templateDataFor(uid)["title"] == "Обновить план"

        # Opening another section resets the scroll position, even after resize.
        view.resize(1240, 800)
        QTest.qWait(90)
        click("settingsGeneralTab")
        assert visible("preferencesPanel") and not visible("settingsTemplateManagement")
        assert widget("settingsScroll").property("contentItem").property("contentY") == 0
        assert QMetaObject.invokeMethod(page, "scrollToGoogleSeries")
        wait_for(lambda: visible("settingsGoogleSeriesCatalog")
                         and widget("settingsGoogleSeriesCatalog").mapToScene(QPointF()).y()
                         < view.height(), "Google series shortcut")
        click("sidebarSync")
        assert visible("settingsSyncPanel") and not visible("settingsGoogleSeriesCatalog")
        assert widget("settingsScroll").property("contentItem").property("contentY") == 0
        window.settings_viewmodel.stopAutoSync()
        view.close()
        shiboken6.delete(window.engine)
    ''')
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=root,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
             "PLANNER_DESKTOP_DATA_DIR": str(tmp_path), "PLANNER_DESKTOP_DEMO": "0"},
        capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for warning in ("ReferenceError:", "TypeError:", "Binding loop detected"):
        assert warning not in result.stderr, result.stderr
