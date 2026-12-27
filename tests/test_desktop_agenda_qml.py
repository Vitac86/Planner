"""Real Qt interactions on an isolated SQLite profile, including software rendering."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap


def _run_interactions(tmp_path, steps):
    script = textwrap.dedent("""
        from datetime import date, timedelta
        from PySide6.QtCore import QObject, QPointF, Qt
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        import shiboken6

        from planner_desktop.main_window import MainWindow

        QQuickStyle.setStyle("Material")
        app = QGuiApplication([])
        window = MainWindow()
        window.show()
        view = window.engine.rootObjects()[0]
        view.requestActivate()
        vm = window.today_viewmodel

        def find(name):
            item = view.findChild(QObject, name)
            assert item is not None, name
            return item

        def visual(name, item=None):
            item = item or view.contentItem()
            if item.objectName() == name:
                return item
            for child in item.childItems():
                found = visual(name, child)
                if found is not None:
                    return found

        def wait_closed(dialog):
            for _ in range(100):
                if not dialog.property("visible"):
                    return
                QTest.qWait(15)
            raise AssertionError(dialog.objectName() + " is still open")

        def press(key, modifiers=Qt.NoModifier):
            QTest.keyClick(view, key, modifiers)
            QTest.qWait(220)

        def click(item):
            assert item.isVisible() and item.isEnabled(), item
            center = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
            assert 0 < center.x() < view.width() and 0 < center.y() < view.height(), center
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, center)
            QTest.qWait(180)

    """) + textwrap.dedent(steps) + textwrap.dedent("""
        view.close()
        window.settings_viewmodel.stopAutoSync()
        shiboken6.delete(window.engine)
    """)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
             "PLANNER_DESKTOP_DATA_DIR": str(tmp_path), "PLANNER_DESKTOP_DEMO": "0"},
        capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for warning in ("ReferenceError:", "TypeError:", "Binding loop", "ambiguous"):
        assert warning not in result.stderr, result.stderr


def test_desktop_daily_workflow(tmp_path):
    _run_interactions(tmp_path, """
        view.resize(1240, 800)
        QTest.qWait(220)
        click(find("addDailyHabit"))
        habit = find("dailyHabitTitle")
        assert habit.hasActiveFocus()
        habit.setProperty("text", "Прогулка")
        press(Qt.Key_Return)
        assert vm.dailyTotalCount == 1
        uid = vm.dailyTasks[0]["uid"]
        click(visual("removeHabit_" + uid))
        assert find("confirmDeleteHabit").property("visible")
        press(Qt.Key_Escape)
        wait_closed(find("confirmDeleteHabit"))
        assert vm.dailyTotalCount == 1 and find("dailyTasksDialog").property("visible")
        press(Qt.Key_Escape)
        wait_closed(find("dailyTasksDialog"))
        timer = find("focusTimer")
        click(find("focusToggle"))
        assert timer.property("started") and timer.property("running")
        for key, page in [(Qt.Key_2, 1), (Qt.Key_3, 2), (Qt.Key_4, 3), (Qt.Key_1, 0)]:
            press(key, Qt.ControlModifier)
            assert view.property("currentPage") == page
        assert timer.property("running")
        click(find("focusToggle"))
        assert not timer.property("running") and timer.property("started")
        click(find("focusToggle"))
        finished = []
        timer.finished.connect(lambda: finished.append(True))
        timer.setProperty("deadline", 1.0)
        QTest.qWait(650)
        assert finished == [True] and not timer.property("started")

        view.resize(680, 560)
        QTest.qWait(150)
        assert find("sidebarToday").width() < 70
        press(Qt.Key_F1)
        assert find("shortcutsDialog").property("visible")
        press(Qt.Key_Escape)
        wait_closed(find("shortcutsDialog"))
        press(Qt.Key_K, Qt.ControlModifier)
        field = find("quickAddTitle")
        assert field.hasActiveFocus()
        field.setProperty("text", "Обсудить план завтра в 15:45")
        QTest.qWait(160)
        assert "15:45" in find("quickAddPreview").property("text")
        click(find("quickAddDetails"))
        assert field.property("text") == "Обсудить план"
        assert find("quickAddDate").property("dateText") == (date.today()+timedelta(days=1)).isoformat()
        assert find("quickAddTime").property("timeText") == "15:45"
        assert field.mapToScene(QPointF(0, 0)).y() >= find("todayList").mapToScene(QPointF(0, 0)).y()
        click(find("quickAddSubmit"))
        assert len(window.repository.list_all()) == 1
        task = window.repository.list_all()[0]
        assert task.title == "Обсудить план" and task.start.hour == 15
        assert vm.agenda[0]["key"] == "tomorrow" and vm.agenda[0]["collapsed"]

        press(Qt.Key_N, Qt.ControlModifier)
        editor = find("todayEditorDialog")
        assert editor.property("visible")
        assert editor.findChild(QObject, "editorDate").property("dateText") == vm.todayIso
        press(Qt.Key_F, Qt.ControlModifier)
        assert not window.search_viewmodel.isOpen
        press(Qt.Key_Escape)
        wait_closed(editor)

        click(find("sidebarSearch"))
        assert window.search_viewmodel.isOpen
        assert find("globalSearchField").hasActiveFocus()
        press(Qt.Key_Down)
        assert window.search_viewmodel.selectedUid == task.uid
        press(Qt.Key_Return)
        assert find("globalSearchEditorDialog").property("visible")
        press(Qt.Key_Escape)
        wait_closed(find("globalSearchEditorDialog"))
        assert window.search_viewmodel.isOpen
        window.search_viewmodel.closeSearch()
        QTest.qWait(220)
        vm.toggleSection("tomorrow")
        QTest.qWait(180)
        click(visual("toggleTask_" + task.uid))
        assert not vm.selectedUids and not view.property("anyDialogOpen")
        assert window.repository.get_by_uid(task.uid).completed
        assert find("appToast").property("message") == "Задача выполнена"
        assert find("appToast").property("actionText") == "Отменить"
        press(Qt.Key_Z, Qt.ControlModifier)
        assert not window.repository.get_by_uid(task.uid).completed
    """)


def test_tag_controls_through_quick_add_editor_and_search(tmp_path):
    _run_interactions(tmp_path, """
        view.resize(680, 560)
        QTest.qWait(240)
        find("quickAddTitle").setProperty("text", "Разобрать почту")
        click(find("quickAddDetails"))
        picker = find("quickAddTags")
        field = picker.findChild(QObject, "newTagName")
        for name in ("Работа", "Архив", "работа"):
            field.setProperty("text", name)
            field.forceActiveFocus()
            press(Qt.Key_Return)
        assert len(vm.availableTags) == 2
        click(visual("removeTagButton", visual("selectedTag_2", picker)))
        assert not picker.property("editing")
        click(find("quickAddDetails"))
        click(find("quickAddSubmit"))
        [task] = window.repository.list_all()
        assert task.tags == ("Работа",)

        click(visual("taskMore", visual("todayCard_" + task.uid)))
        click(visual("taskTagsAction"))
        editor = find("todayEditorDialog")
        assert editor.property("visible")
        picker = editor.findChild(QObject, "editorTags")
        click(visual("selectedTag_1", picker))
        rename = picker.findChild(QObject, "renameTagInput")
        assert rename.hasActiveFocus()
        rename.setProperty("text", "Архив")
        press(Qt.Key_Return)
        assert "уже существует" in picker.property("validationError")
        rename.setProperty("text", "Проект")
        press(Qt.Key_Return)
        assert window.repository.get_by_uid(task.uid).tags == ("Проект",)
        picker.findChild(QObject, "newTagName").setProperty("text", "Брокер")
        press(Qt.Key_S, Qt.ControlModifier)
        wait_closed(editor)
        assert window.repository.get_by_uid(task.uid).tags == ("Брокер", "Проект")

        press(Qt.Key_F, Qt.ControlModifier)
        combo = find("searchTagPicker")
        assert combo.property("count") == 3
        click(combo)
        press(Qt.Key_Home)
        press(Qt.Key_Return)
        assert window.search_viewmodel.tagFilters == ["Архив"]
        assert window.search_viewmodel.resultCount == 0
        window.search_viewmodel.clearFilters()
        QTest.qWait(230)
        click(visual("taskMore", visual("searchCard_" + task.uid)))
        click(visual("taskTagsAction"))
        editor = find("globalSearchEditorDialog")
        assert editor.property("visible")
        picker = editor.findChild(QObject, "editorTags")
        click(visual("removeTagButton", visual("selectedTag_1", picker)))
        press(Qt.Key_S, Qt.ControlModifier)
        wait_closed(editor)
        assert window.repository.get_by_uid(task.uid).tags == ("Брокер",)
        assert window.search_viewmodel.resultCount == 1
    """)


def test_create_a_tag_on_a_multi_selection_without_any_existing_tags(tmp_path):
    _run_interactions(tmp_path, """
        view.resize(680, 560)
        QTest.qWait(180)
        assert vm.addQuick("Согласовать сроки", 0)
        assert vm.addQuick("Обновить договор", 0)
        vm.selectAllVisible()
        QTest.qWait(250)
        assert vm.selectedCount == 2 and not vm.availableTags
        toolbar = find("todayBulkToolbar")
        click(visual("bulkOptions", toolbar))
        click(visual("bulkNewTagAction"))
        field = visual("bulkNewTagName", toolbar)
        # Material restores focus after closing the animated menu.
        for _ in range(50):
            if field.hasActiveFocus():
                break
            QTest.qWait(15)
        assert field.hasActiveFocus()
        field.setProperty("text", "я" * 33)
        press(Qt.Key_Return)
        assert field.hasActiveFocus() and not vm.availableTags
        field.setProperty("text", "Клиент")
        press(Qt.Key_Return)
        assert not toolbar.property("addingTag")
        assert not view.property("anyDialogOpen")
        assert all(t.tags == ("Клиент",) for t in window.repository.list_all())

        # Failed renames in settings must keep the active field and its text.
        press(Qt.Key_4, Qt.ControlModifier)
        click(find("settingsTasksTab"))
        new = find("settingsCreateTagField")
        new.forceActiveFocus()
        new.setProperty("text", "Партнёр")
        press(Qt.Key_Return)
        original = visual("settingsTagName_1")
        original.forceActiveFocus()
        original.setProperty("text", "Партнёр")
        press(Qt.Key_Return)
        assert window.settings_viewmodel.tagError and original.hasActiveFocus()
        assert original.property("text") == "Партнёр"
        original.setProperty("text", "Заказчик")
        press(Qt.Key_Return)
        assert not window.settings_viewmodel.tagError
        assert all(t.tags == ("Заказчик",) for t in window.repository.list_all())
    """)


def test_entry_point_closes_without_invalid_qml_bindings(tmp_path):
    # Exercise the real event loop, including the aboutToQuit cleanup.
    script = textwrap.dedent("""
        import runpy
        from PySide6.QtCore import QTimer
        from planner_desktop import app

        class TestApplication(app.QGuiApplication):
            def exec(self):
                def stop():
                    windows = [w for w in self.topLevelWindows() if w.isVisible()]
                    if len(windows) != 1 or windows[0].title() != "Planner":
                        self.exit(2)
                    else:
                        windows[0].close()

                QTimer.singleShot(250, stop)
                return super().exec()

        app.QGuiApplication = TestApplication
        runpy.run_path("run_desktop.py", run_name="__main__")
    """)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
             "PLANNER_DESKTOP_DATA_DIR": str(tmp_path), "PLANNER_DESKTOP_DEMO": "0"},
        capture_output=True, text=True, timeout=25,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "app_desktop.db").is_file()
    assert "TypeError:" not in result.stderr and "ReferenceError:" not in result.stderr, result.stderr


def test_day_progress_next_item_and_compact_regular_editor(tmp_path):
    _run_interactions(tmp_path, """
        from datetime import datetime
        from planner_desktop.domain.task import Task

        view.resize(1360, 900)
        QTest.qWait(200)
        now = datetime(2026, 7, 14, 8, 30)  # Tuesday
        vm._now = lambda: now
        calendar = window.calendar_viewmodel
        calendar._now = lambda: now
        calendar.goToToday()
        monitor = window.date_rollover_monitor
        monitor._today = lambda: now.date()
        monitor.checkDate()
        for title in ("Входящее 1", "Входящее 2"):
            window.repository.add(Task(title=title))
        vm.refresh()
        manager = window.daily_viewmodel
        assert manager.save("", "Лимиты", "", True, 31, "")
        assert manager.save("", "Размещение", "", True, 127, "")
        assert manager.save("", "Корт созвон", "", True, 4, "11:00")
        call = next(row for row in manager.items if row["weekdaysMask"] == 4)
        for item in vm.dailyTasks:
            assert vm.toggleDaily(item["uid"])
        QTest.qWait(100)
        caption = find("dayProgressCaption")
        assert caption.isVisible() and caption.property("text") == "Выполнено 2 из 2"
        assert find("dayProgressPercent").property("text") == "100%"
        assert vm.undatedCount == 2
        click(find("manageDaily"))
        QTest.qWait(100)
        click(visual("regularEdit_" + call["uid"]))
        view.resize(680, 560)
        QTest.qWait(250)
        assert find("todayPage").property("compact")
        click(find("regularGoogle"))
        assert find("regularGoogle").property("checked")
        assert find("regularCalendar").property("checked")
        assert find("regularDuration").isVisible()
        click(find("regularCalendar"))
        assert not find("regularGoogle").property("checked")
        click(find("regularCalendar"))
        find("regularDuration").setProperty("text", "45")
        click(find("regularSubmit"))
        assert not find("dailyTasksDialog").property("editing")
        saved = manager.editorDataFor(call["uid"])
        assert saved["showInCalendar"] and not saved["googleSync"]
        assert saved["durationMinutes"] == 45 and saved["weekdaysMask"] == 4
        segment, = calendar.gridDays[2]["timedEvents"]
        assert segment["dailyUid"] == call["uid"] and segment["gridTimeLabel"] == "11:00–11:45"
        assert vm.dayProgress["total"] == 2
        press(Qt.Key_Escape)
        wait_closed(find("dailyTasksDialog"))
        view.resize(1360, 900)
        QTest.qWait(200)

        # Simulate a resumed window on Wednesday. Compare ordinary, regular,
        # completed and past events using the same clock in the QML summary.
        now += timedelta(days=1)
        assert manager.save("", "Зарядка", "", True, 4, "9:00")
        meeting = window.repository.add(Task(title="Встреча", start=now.replace(hour=10, minute=0)))
        window.repository.add(Task(title="Ранний звонок", start=now.replace(hour=8, minute=0)))
        monitor.checkDate()
        QTest.qWait(120)
        assert caption.property("text") == "Выполнено 0 из 6"
        assert find("dayProgressPercent").property("text") == "0%"
        summary = caption.parentItem()
        while summary.property("now") is None:
            summary = summary.parentItem()

        def next_item():
            value = summary.property("next")
            return value.toVariant() if hasattr(value, "toVariant") else value

        summary.setProperty("now", "08:30")
        assert next_item()["title"] == "Зарядка" and next_item()["timeLabel"] == "09:00"
        first_uid = next_item()["uid"]
        click(next(obj for obj in summary.findChildren(QObject) if obj.property("text") == "Зарядка"))
        assert find("dailyTasksDialog").property("editUid") == first_uid
        press(Qt.Key_Escape)
        wait_closed(find("dailyTasksDialog"))
        assert vm.toggleDaily(first_uid)
        assert next_item()["uid"] == meeting.uid
        click(next(obj for obj in summary.findChildren(QObject) if obj.property("text") == "Встреча"))
        assert find("todayEditorDialog").property("taskUid") == meeting.uid
        press(Qt.Key_Escape)
        wait_closed(find("todayEditorDialog"))
        summary.setProperty("now", "10:01")
        assert next_item()["uid"] == call["uid"]
        calendar.selectDay(2)
        assert calendar.toggleDailyCompleted(call["uid"])
        assert not next_item()
        assert caption.property("text") == "Выполнено 2 из 6"
        assert find("dayProgressPercent").property("text") == "33%"
        summary.setProperty("showStats", False)
        summary.setProperty("now", "23:59")
        assert not summary.isVisible()
        now += timedelta(days=1)
        assert manager.save("", "Четверг", "", True, 8, "23:59")
        monitor.checkDate()
        QTest.qWait(80)
        assert summary.isVisible() and next_item()["title"] == "Четверг"
    """)
