"""Real pointer and keyboard interaction with the desktop time grid."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap


def test_grid_slot_editing_and_responsive_layout(tmp_path):
    script = textwrap.dedent("""
        from datetime import datetime, timedelta
        from PySide6.QtCore import QObject, QPointF, Qt
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        import shiboken6

        from planner_desktop.domain.task import Task
        from planner_desktop.main_window import MainWindow
        from planner_desktop.repositories.fake_task_repository import FakeTaskRepository

        QQuickStyle.setStyle("Material")
        app = QGuiApplication([])
        window = MainWindow(repository=FakeTaskRepository(seed=False))
        window.show()
        view = window.engine.rootObjects()[0]
        view.requestActivate()
        view.resize(1240, 800)
        view.setProperty("currentPage", 1)
        vm = window.calendar_viewmodel
        vm.nextWeek()
        QTest.qWait(180)
        assert vm.displayMode == window.preferences_viewmodel.calendarMode == "week"
        page = view.findChild(QObject, "calendarPage")
        grid = view.findChild(QObject, "calendarTimeGrid")
        flick = view.findChild(QObject, "calendarTimedFlick")
        editor = view.findChild(QObject, "calendarEditorDialog")
        day = editor.findChild(QObject, "editorDate")
        time = editor.findChild(QObject, "editorTime")
        agenda = view.findChild(QObject, "calendarAgendaPanel")

        def point(index, hour):
            local = QPointF(grid.property("dayColumnWidth") * (index + .5),
                            grid.property("hourHeight") * (hour - vm.visibleStartHour))
            return flick.mapToScene(local).toPoint()

        def close_editor():
            QTest.keyClick(view, Qt.Key_Escape)
            QTest.qWait(240)
            assert not editor.property("visible")

        flick.setProperty("contentY", 0)
        assert flick.property("contentWidth") <= flick.width() + 1
        QTest.mouseClick(view, Qt.LeftButton, Qt.ShiftModifier, point(0, 7 + 5/60))
        assert page.property("selectedTime") == "07:05"
        QTest.keyClick(view, Qt.Key_Return)
        QTest.qWait(240)
        assert editor.property("visible")
        assert day.property("dateText") == vm.weekStartText
        assert time.property("timeText") == "07:05"
        close_editor()
        assert page.property("selectedTime") == ""

        # First click changes date and rebuilds the columns. The second click
        # must still reach the grid and prefill the new task.
        QTest.mouseDClick(view, Qt.LeftButton, Qt.NoModifier, point(2, 7.5))
        QTest.qWait(240)
        assert editor.property("visible")
        assert day.property("dateText") == vm.visibleDates[2]["dateText"]
        assert time.property("timeText") == "07:30"
        close_editor()
        button = view.findChild(QObject, "calendarTimeAction")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier,
                         button.mapToScene(QPointF(button.width()/2, button.height()/2)).toPoint())
        QTest.qWait(240)
        assert editor.property("visible") and time.property("timeText") == "06:00"
        close_editor()
        assert not window.repository.list_all()

        # At 23:50 the default next hour is on the next day. A deliberately
        # chosen calendar date or explicit time slot still takes precedence.
        vm._now = lambda: datetime(2026, 12, 31, 23, 50)
        for selected, expected in [("2026-12-31", "2027-01-01"),
                                   ("2027-01-05", "2027-01-05")]:
            vm.selectDate(selected)
            QTest.keyClick(view, Qt.Key_N, Qt.ControlModifier | Qt.ShiftModifier)
            QTest.qWait(240)
            assert editor.property("visible")
            assert day.property("dateText") == expected
            assert time.property("timeText") == "00:00"
            close_editor()
        vm.selectDate("2026-12-31")
        flick.setProperty("contentY", 0)
        QTest.qWait(120)
        QTest.mouseDClick(view, Qt.LeftButton, Qt.NoModifier, point(3, 7.5))
        QTest.qWait(240)
        assert editor.property("visible")
        assert day.property("dateText") == "2026-12-31"
        assert time.property("timeText") == "07:30"
        close_editor()

        page.setProperty("agendaExpanded", True)
        for width, height in [(1240, 800), (1060, 660), (680, 560)]:
            view.resize(width, height)
            QTest.qWait(150)
            assert vm.displayMode == window.preferences_viewmodel.calendarMode == "week"
            assert flick.property("contentWidth") <= flick.width() + 1
            assert flick.height() > 0
            assert agenda.mapToScene(QPointF(0, agenda.height())).y() <= height
        # A compact inspector must not be carried over to another page.
        # When the window grows, the same selection belongs in the side rail.
        page.setProperty("agendaExpanded", False)
        start = datetime.fromisoformat(vm.weekStartText).replace(hour=7)
        task = Task(title="Встреча", start=start, end=start + timedelta(hours=1))
        window.repository.add(task)
        vm.refresh()
        QTest.qWait(180)
        flick.setProperty("contentY", 0)
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, point(0, 7.5))
        QTest.qWait(280)
        assert vm.selectedUid == task.uid
        assert view.property("anyDialogOpen")
        QTest.keyClick(view, Qt.Key_1, Qt.ControlModifier)
        assert view.property("currentPage") == 1
        view.resize(1440, 900)
        QTest.qWait(450)
        assert not view.property("anyDialogOpen")
        assert page.property("inspecting") and vm.selectedUid == task.uid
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
    assert "TypeError:" not in result.stderr and "ReferenceError:" not in result.stderr, result.stderr


def test_regular_grid_events_reveal_the_exact_daily_checklist_item(tmp_path):
    script = textwrap.dedent("""
        from datetime import date, datetime
        from PySide6.QtCore import QObject, QPointF, Qt
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        import shiboken6

        from planner_desktop.domain.task import Task
        from planner_desktop.main_window import MainWindow

        QQuickStyle.setStyle("Material")
        app = QGuiApplication([])
        window = MainWindow()
        window.show()
        view = window.engine.rootObjects()[0]
        view.requestActivate()
        view.resize(1240, 800)
        view.setProperty("currentPage", 1)
        vm, daily = window.calendar_viewmodel, window.daily_service
        vm.nextWeek()
        vm.selectDay(0)
        monday = datetime.fromisoformat(vm.weekStartText)
        ordinary = window.repository.add(Task(title="Встреча", start=monday.replace(hour=11)))
        for i in range(8):
            daily.create(f"В списке {i}", preferred_time="6:10")
        exercise = daily.create("Зарядка", preferred_time="9:00", show_in_calendar=True).task
        reminder = daily.create("Полить", show_in_calendar=True).task
        vm.refresh()
        vm.selectEvent(ordinary.uid)
        QTest.qWait(200)
        agenda = view.findChild(QObject, "calendarAgendaPanel")
        checklist = view.findChild(QObject, "calendarDailyList")
        flick = view.findChild(QObject, "calendarTimedFlick")
        flick.setProperty("contentY", 0)
        QTest.qWait(60)

        def visual(name, item=None):
            item = item or view.contentItem()
            if item.objectName() == name:
                return item
            for child in item.childItems():
                found = visual(name, child)
                if found is not None:
                    return found

        def center(name):
            item = visual(name)
            assert item and item.isVisible(), name
            return item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()

        def click(name):
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, center(name))
            QTest.qWait(170)

        tuesday, wednesday = vm.gridDays[1:3]
        timed = "calendarEvent_" + tuesday["timedEvents"][0]["uid"]
        start = center(timed)
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(view, start + QPointF(0, 45).toPoint(), 40)
        assert not vm.dragging and not vm.resizing
        QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, start + QPointF(0, 45).toPoint())
        flick.setProperty("contentY", 0)
        QTest.qWait(150)
        click(timed)
        assert agenda.isVisible() and checklist.isVisible()
        assert vm.filterMode == "daily" and vm.selectedDateText == tuesday["dateText"]
        assert checklist.property("currentIndex") == 8
        assert not vm.selectedUid and not view.property("anyDialogOpen")
        QTest.keyClick(view, Qt.Key_Delete)
        assert not view.property("anyDialogOpen")
        QTest.keyClick(view, Qt.Key_Space)
        QTest.qWait(160)
        assert daily.is_completed(exercise.uid, date.fromisoformat(tuesday["dateText"]))
        assert vm.gridDays[1]["timedEvents"][0]["completed"]
        assert not vm.gridDays[2]["timedEvents"][0]["completed"]

        view.resize(680, 560)
        QTest.qWait(220)
        assert view.findChild(QObject, "calendarPage").property("compact")
        click("calendarAllDayEvent_" + wednesday["allDayEvents"][0]["uid"])
        assert vm.selectedDateText == wednesday["dateText"]
        assert checklist.property("currentIndex") == 9
        click("calendarDaily_" + reminder.uid)
        assert daily.is_completed(reminder.uid, date.fromisoformat(wednesday["dateText"]))
        assert vm.gridDays[2]["allDayEvents"][0]["completed"]
        assert not vm.selectedUid and not view.property("anyDialogOpen")
        assert [task.uid for task in window.repository.all()] == [ordinary.uid]
        assert not window.service.pending_task_uids()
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
    for warning in ("ReferenceError:", "TypeError:", "Binding loop", "Unable to assign"):
        assert warning not in result.stderr, result.stderr
