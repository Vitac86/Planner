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
