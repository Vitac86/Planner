"""Exercise actual QML fields across closing, saving and process restarts."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap


ROOT = Path(__file__).resolve().parents[1]
SETUP = '''
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QObject, QMetaObject, QUrl, QEventLoop, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from planner_desktop.domain.task import Task
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.storage.draft_store import DraftStore
from planner_desktop.viewmodels.drafts_viewmodel import DraftsViewModel
from planner_desktop.viewmodels.today_viewmodel import TodayViewModel
from planner_desktop.viewmodels.ui_state import UiStateViewModel

app = QGuiApplication([])
repo = FakeTaskRepository(seed=False)
original = repo.add(Task(uid="existing", title="Original task", notes="Original notes"))
vm = TodayViewModel(repo, now_provider=lambda: datetime(2026, 7, 15, 10))
store = DraftStore(Path(__import__("sys").argv[1]) / "drafts.json")
drafts = DraftsViewModel(store, task_exists=lambda uid: bool(
    repo.get_by_uid(uid) and not repo.get_by_uid(uid).is_deleted))
engine = QQmlEngine()
engine.rootContext().setContextProperty("todayVm", vm)
engine.rootContext().setContextProperty("draftsVm", drafts)
ui = UiStateViewModel()
engine.rootContext().setContextProperty("uiVm", ui)

def wait():
    loop = QEventLoop()
    QTimer.singleShot(200, loop.quit)
    loop.exec()

def invoke(obj, name):
    assert QMetaObject.invokeMethod(obj, name), name
    wait()

def field(obj, name):
    result = obj.findChild(QObject, name)
    assert result is not None, name
    return result
'''


def _run(script, path):
    result = subprocess.run(
        [sys.executable, "-c", SETUP + textwrap.dedent(script), str(path)],
        cwd=ROOT, env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                      "QT_QUICK_BACKEND": "software"},
        capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr


EDITOR = '''
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
import "planner_desktop/qml/components"
ApplicationWindow {
    width: 900; height: 1000; visible: true
    function slotA() { editor.openForCreateScheduled("2026-12-31", "23:30") }
    function slotB() { editor.openForCreateScheduled("2027-01-04", "14:15") }
    function useTemplate() {
        editor.openFromTemplate({exists: true, title: "Template"})
    }
    function createTask() { editor.openForCreate("") }
    function editTask() { editor.openForEdit("existing") }
    TaskEditorDialog { id: editor; objectName: "editor"; vm: todayVm }
}
""", QUrl.fromLocalFile(str(Path("draft_test.qml").resolve())))
window = component.create()
assert window is not None, [error.toString() for error in component.errors()]
editor = field(window, "editor")
'''


def test_editor_drafts_close_restart_validation_success_and_discard(tmp_path):
    _run(EDITOR + textwrap.dedent('''
        invoke(window, "createTask")
        field(editor, "editorTitle").setProperty("text", "New task draft")
        field(editor, "editorNotes").setProperty("text", "Unsaved notes")
        editor.setProperty("schedMode", "timed")
        field(editor, "editorDate").setProperty("dateText", "2026-07-20")
        field(editor, "editorTime").setProperty("timeText", "14:30")
        field(editor, "editorDuration").setProperty("durationText", "45")
        editor.setProperty("recurEnabled", True)
        rule = field(editor, "editorRecurrence")
        rule.setProperty("interval", 3)
        rule.setProperty("currentPreset", "custom")
        rule.setProperty("customVisible", True)
        invoke(rule, "ruleEdited")
        invoke(editor, "close")
        assert store.load("editor:new")["rule"]["interval"] == 3
        assert (Path(__import__("sys").argv[1]) / "drafts.json").exists()

        invoke(window, "editTask")
        field(editor, "editorTitle").setProperty("text", "Edit task draft")
        field(editor, "editorNotes").setProperty("text", "Edit notes")
        invoke(editor, "close")
        assert store.load("editor:task", "existing")["title"] == "Edit task draft"
        assert repo.get_by_uid("existing").title == "Original task"
        assert len(repo.list_all()) == 1
    '''), tmp_path)

    _run(EDITOR + textwrap.dedent('''
        invoke(window, "createTask")
        assert editor.property("draftRestored")
        assert field(editor, "editorTitle").property("text") == "New task draft"
        assert field(editor, "editorNotes").property("text") == "Unsaved notes"
        assert field(editor, "editorDate").property("dateText") == "2026-07-20"
        assert field(editor, "editorTime").property("timeText") == "14:30"
        assert field(editor, "editorDuration").property("durationText") == "45"
        assert editor.property("recurEnabled")
        assert field(editor, "editorRecurrence").property("interval") == 3
        assert field(editor, "editorDraftNotice").property("text") == "Черновик восстановлен"
        invoke(editor, "close")

        invoke(window, "editTask")
        assert field(editor, "editorTitle").property("text") == "Edit task draft"
        assert field(editor, "editorNotes").property("text") == "Edit notes"
        assert not editor.property("recurEnabled")
        field(editor, "editorTitle").setProperty("text", "")
        invoke(editor, "submit")
        assert editor.property("visible"), "Validation failure must keep editor open"
        assert vm.editorError
        invoke(editor, "close")
        assert store.load("editor:task", "existing")["title"] == ""
        assert repo.get_by_uid("existing").title == "Original task"

        invoke(window, "editTask")
        assert field(editor, "editorTitle").property("text") == ""
        field(editor, "editorTitle").setProperty("text", "Saved edit")
        invoke(editor, "submit")
        assert repo.get_by_uid("existing").title == "Saved edit"
        assert store.load("editor:task", "existing") == {}
        assert store.load("editor:new")["title"] == "New task draft"

        invoke(window, "createTask")
        editor.setProperty("recurEnabled", False)
        invoke(editor, "submit")
        assert len(repo.list_all()) == 2
        assert store.load("editor:new") == {}

        invoke(window, "createTask")
        field(editor, "editorTitle").setProperty("text", "Discard me")
        invoke(editor, "close")
        invoke(window, "createTask")
        assert editor.property("draftRestored")
        invoke(editor, "discardDraft")
        assert field(editor, "editorTitle").property("text") == ""
        assert not editor.property("draftRestored")
        invoke(editor, "close")
        assert store.load("editor:new") == {}

        invoke(window, "editTask")
        field(editor, "editorTitle").setProperty("text", "Deleted task draft")
        invoke(editor, "close")
        repo.delete(original.id)
        invoke(window, "editTask")
        assert not editor.property("visible")
        assert store.load("editor:task", "existing") == {}
    '''), tmp_path)


QUICK = '''
component = QQmlComponent(engine, QUrl.fromLocalFile(str(
    Path("planner_desktop/qml/components/QuickAdd.qml").resolve())))
form = component.create()
assert form is not None, [error.toString() for error in component.errors()]
'''


def test_quick_add_draft_restart_validation_save_and_discard(tmp_path):
    _run(QUICK + textwrap.dedent('''
        form.setProperty("expanded", True)
        field(form, "quickAddTitle").setProperty("text", "Quick draft")
        field(form, "quickAddNotes").setProperty("text", "Quick notes")
        field(form, "quickAddCalendar").setProperty("checked", True)
        field(form, "quickAddDate").setProperty("dateText", "2026-07-22")
        field(form, "quickAddTime").setProperty("timeText", "11:30")
        field(form, "quickAddDuration").setProperty("durationText", "90")
        form.setProperty("priority", 2)
        form.setProperty("expanded", False)
        drafts.flush()  # The same shutdown flush wired by MainWindow.
        assert len(repo.list_all()) == 1
    '''), tmp_path)

    _run(QUICK + textwrap.dedent('''
        assert form.property("draftRestored")
        assert not form.property("expanded")
        assert field(form, "quickAddTitle").property("text") == "Quick draft"
        assert field(form, "quickAddNotes").property("text") == "Quick notes"
        assert field(form, "quickAddDate").property("dateText") == "2026-07-22"
        assert field(form, "quickAddTime").property("timeText") == "11:30"
        assert field(form, "quickAddDuration").property("durationText") == "90"
        assert form.property("priority") == 2
        field(form, "quickAddTitle").setProperty("text", "")
        invoke(form, "submit")
        assert len(repo.list_all()) == 1
        assert store.load("quick-add")["notes"] == "Quick notes"
        field(form, "quickAddTitle").setProperty("text", "Saved quick")
        invoke(form, "submit")
        assert len(repo.list_all()) == 2
        assert repo.list_all()[1].duration_minutes == 90
        assert store.load("quick-add") == {}
        field(form, "quickAddTitle").setProperty("text", "Discard quick")
        invoke(form, "clearForm")
        assert store.load("quick-add") == {}
        assert field(form, "quickAddTitle").property("text") == ""
        assert not form.property("draftRestored")
        drafts.flush()
    '''), tmp_path)


def test_quick_add_duration_tracks_preferences_until_explicitly_chosen(tmp_path):
    preferences = '''
from planner_desktop.viewmodels.preferences_viewmodel import PreferencesViewModel
prefs = PreferencesViewModel()
engine.rootContext().setContextProperty("prefsVm", prefs)
'''
    _run(preferences + QUICK + textwrap.dedent('''
        duration = field(form, "quickAddDuration")
        assert duration.property("durationText") == "60"
        prefs.setDefaultDurationMinutes(90)
        assert duration.property("durationText") == "90"
        assert store.load("quick-add") == {}, "Defaults alone are not a draft"
        field(form, "quickAddTitle").setProperty("text", "Duration draft")
        prefs.setDefaultDurationMinutes(120)
        assert duration.property("durationText") == "120"
        duration.setProperty("durationText", "45")
        prefs.setDefaultDurationMinutes(30)
        assert duration.property("durationText") == "45"
        drafts.flush()
    '''), tmp_path)
    _run(preferences + QUICK + textwrap.dedent('''
        duration = field(form, "quickAddDuration")
        assert form.property("draftRestored")
        assert duration.property("durationText") == "45"
        prefs.setDefaultDurationMinutes(90)
        assert duration.property("durationText") == "45"
        invoke(form, "clearForm")
        assert duration.property("durationText") == "90"
        prefs.setDefaultDurationMinutes(30)
        assert duration.property("durationText") == "30"
    '''), tmp_path)


def test_calendar_slot_draft_and_editor_keyboard_at_minimum_size(tmp_path):
    _run("from PySide6.QtQuick import QQuickWindow\n" + EDITOR + textwrap.dedent('''
        from PySide6.QtCore import Qt, QPointF
        from PySide6.QtTest import QTest

        window.resize(680, 560)
        window.requestActivate()
        invoke(window, "slotA")
        title = field(editor, "editorTitle")
        start = field(editor, "editorTime")
        day = field(editor, "editorDate")
        submit = field(editor, "editorSubmit")
        assert start.property("timeText") == "23:30"
        assert day.property("dateText") == "2026-12-31"
        assert field(editor, "editorEndTime").property("text") == "до 00:30 (+1 день)"
        assert not store.load("editor:new")
        title.setProperty("text", "New year")
        invoke(editor, "close")
        invoke(window, "slotB")
        assert editor.property("draftRestored")
        assert title.property("text") == "New year"
        assert day.property("dateText") == "2026-12-31"
        assert start.property("timeText") == "23:30"
        assert field(editor, "editorApplySlot").property("visible")
        invoke(editor, "applyRequestedSlot")
        assert not field(editor, "editorApplySlot").property("visible")
        assert day.property("dateText") == "2027-01-04"
        assert start.property("timeText") == "14:15"
        assert title.property("text") == "New year"

        # No silent replacement by a template, even with Ctrl+S.
        invoke(window, "useTemplate")
        confirm = field(editor, "editorReplaceDraft")
        assert confirm.property("visible")
        QTest.keyClick(window, Qt.Key_S, Qt.ControlModifier)
        wait()
        assert len(repo.list_all()) == 1 and editor.property("visible")
        invoke(confirm, "close")
        assert store.load("editor:new")["title"] == "New year"

        # PageDown clamps Jan 31 to Feb 28; Enter takes the visible month.
        day.setProperty("dateText", "2027-01-31")
        invoke(day, "openPicker")
        QTest.keyClick(window, Qt.Key_PageDown)
        QTest.keyClick(window, Qt.Key_Return)
        # Material keeps Popup.visible true during the exit transition.
        for _ in range(50):
            if not day.property("pickerOpen"):
                break
            QTest.qWait(20)
        assert day.property("dateText") == "2027-02-28"
        assert not day.property("pickerOpen")
        assert editor.property("visible")

        # Tab exits notes and scrolls down to fields in a long recurring form.
        editor.setProperty("recurEnabled", True)
        notes = field(editor, "editorNotes")
        invoke(notes, "forceActiveFocus")
        QTest.keyClick(window, Qt.Key_Tab)
        assert not notes.property("activeFocus") and not notes.property("text")
        tags = field(editor, "newTagName")
        invoke(tags, "forceActiveFocus")
        scroll = field(editor, "editorFormScroll")
        def inside(item, container):
            y = item.mapToItem(container, QPointF(0, 0)).y()
            return 0 <= y and y + item.height() <= container.height()
        assert inside(tags, scroll)
        assert inside(submit, window.contentItem())

        # Validation is pinned outside the scrollable area and focuses title.
        editor.setProperty("recurEnabled", False)
        title.setProperty("text", "")
        invoke(editor, "submit")
        error = field(editor, "editorValidationError")
        assert error.property("visible") and title.property("activeFocus")
        assert inside(error, window.contentItem()) and inside(title, scroll)
        title.setProperty("text", "February")
        start.setProperty("timeText", "14:1")
        invoke(editor, "submit")
        assert error.property("visible") and editor.property("visible")
        assert len(repo.list_all()) == 1
        start.setProperty("timeText", "14:15")
        wait()
        assert not error.property("visible")
        QTest.keyClick(window, Qt.Key_S, Qt.ControlModifier)
        wait()
        assert not editor.property("visible") and not store.load("editor:new")
        saved = next(task for task in repo.list_all() if task.title == "February")
        assert saved.start == datetime(2027, 2, 28, 14, 15)
        assert saved.end == datetime(2027, 2, 28, 15, 15)
    '''), tmp_path)


def test_editor_tag_creation_and_recurring_draft_round_trip(tmp_path):
    with_tags = '''
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from planner_desktop.repositories.tag_repository import InMemoryTagRepository
from planner_desktop.usecases.tag_service import TagService
from planner_desktop.usecases.task_service import DesktopTaskService
service = DesktopTaskService(repo)
service.tag_service = TagService(InMemoryTagRepository(), repo)
service.tag_service.create("Office")
vm = TodayViewModel(service=service)
engine.rootContext().setContextProperty("todayVm", vm)
'''
    _run(with_tags + EDITOR + textwrap.dedent('''
        window.requestActivate()
        invoke(window, "slotA")
        picker = field(editor, "editorTags")
        options = field(editor, "availableTagPicker")
        new_tag = field(editor, "newTagName")
        assert options.property("count") == 1
        new_tag.setProperty("text", "Travel")
        invoke(new_tag, "forceActiveFocus")
        QTest.keyClick(window, Qt.Key_Return)
        wait()
        # A fresh tag appears immediately among available tags, while the
        # dropdown only offers those that aren't assigned to the task yet.
        assert len(picker.property("availableTags")) == 2
        assert options.property("count") == 1
        assert new_tag.property("text") == ""
        invoke(options, "forceActiveFocus")
        QTest.keyClick(window, Qt.Key_Space)
        wait()
        QTest.keyClick(window, Qt.Key_Return)
        wait()
        assert not options.property("visible")
        assert len(store.load("editor:new")["tagIds"]) == 2

        editor.setProperty("recurEnabled", True)
        rule = field(editor, "editorRecurrence")
        rule.setProperty("frequency", "yearly")
        rule.setProperty("yearlyMonth", 2)
        rule.setProperty("yearlyDay", 29)
        invoke(rule, "ruleEdited")
        invoke(editor, "close")
        invoke(window, "createTask")
        assert rule.property("yearlyMonth") == 2 and rule.property("yearlyDay") == 29
        editor.setProperty("recurEnabled", False)
        field(editor, "editorTitle").setProperty("text", "Trip")
        invoke(editor, "submit")
        task = next(t for t in repo.list_all() if t.title == "Trip")
        assert {tag.name for tag in service.tag_service.tags_for_task(task.uid)} == {"Travel", "Office"}
    '''), tmp_path)


def test_saved_and_open_edit_preserve_newer_schedule_completion_and_tags(tmp_path):
    with_tags = '''
from planner_desktop.repositories.tag_repository import InMemoryTagRepository
from planner_desktop.usecases.tag_service import TagService
from planner_desktop.usecases.task_service import DesktopTaskService
service = DesktopTaskService(repo)
service.tag_service = TagService(InMemoryTagRepository(), repo)
office = service.tag_service.create("Office")
home = service.tag_service.create("Home")
vm = TodayViewModel(service=service)
engine.rootContext().setContextProperty("todayVm", vm)
'''
    _run(with_tags + EDITOR + textwrap.dedent('''
        invoke(window, "editTask")
        field(editor, "editorNotes").setProperty("text", "My notes")
        invoke(editor, "close")
        assert store.load("editor:task", "existing") == {
            "notes": "My notes", "_base": {"notes": "Original notes"}}
        original.start = datetime(2027, 1, 5, 13)
        original.duration_minutes = 30
        original.set_completed(True)
        repo.update(original)
        service.tag_service.set_task_tags("existing", [office.id])
        invoke(window, "editTask")
        assert field(editor, "editorDate").property("dateText") == "2027-01-05"
        assert field(editor, "editorTime").property("timeText") == "13:00"
        assert field(editor, "editorCompleted").property("checked")
        assert field(editor, "editorNotes").property("text") == "My notes"
        # More changes after the dialog has been opened.
        original.title = "Synced title"
        repo.update(original)
        service.tag_service.set_task_tags("existing", [home.id])
        invoke(editor, "submit")
        assert not editor.property("visible")
        saved = repo.get_by_uid("existing")
        assert saved.completed and saved.start == datetime(2027, 1, 5, 13)
        assert saved.duration_minutes == 30 and saved.title == "Synced title"
        assert saved.notes == "My notes"
        assert [tag.id for tag in service.tag_service.tags_for_task("existing")] == [home.id]
        assert store.load("editor:task", "existing") == {}
    '''), tmp_path)


def test_legacy_draft_conflicts_and_revalidation_while_editor_open(tmp_path):
    _run("from PySide6.QtQuick import QQuickWindow\n" + EDITOR + textwrap.dedent('''
        from PySide6.QtCore import Qt, QPointF
        from PySide6.QtTest import QTest
        window.resize(680, 560)
        window.requestActivate()
        store.save("editor:task", "existing", {"title": "Mine", "notes": "My notes",
                                                "completed": False, "mode": "none"})
        invoke(window, "editTask")
        popup = field(editor, "editorDraftComparison")
        assert field(editor, "editorCompareDraft").property("visible")
        invoke(editor, "submit")
        assert popup.property("visible") and original.title == "Original task"
        QTest.keyClick(window, Qt.Key_S, Qt.ControlModifier)
        wait()
        assert popup.property("visible") and original.notes == "Original notes"
        invoke(popup, "close")
        invoke(editor, "close")
        invoke(window, "editTask")
        invoke(editor, "submit")
        assert popup.property("visible")

        def choose(name):
            item = field(editor, name)
            pos = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
            assert 0 < pos.x() < window.width() and 0 < pos.y() < window.height()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, pos)
            wait()

        choose("draftUseCurrent")
        assert popup.property("visible")
        assert field(editor, "editorTitle").property("text") == "Original task"
        choose("draftUseMine")
        assert not popup.property("visible")
        assert original.notes == "Original notes", "Resolving must not save immediately"
        original.notes = "Changed externally"
        repo.update(original)
        invoke(editor, "submit")
        assert popup.property("visible") and original.notes == "Changed externally"
        choose("draftUseMine")
        invoke(editor, "submit")
        assert not editor.property("visible")
        assert repo.get_by_uid("existing").notes == "My notes"
        assert not store.load("editor:task", "existing")
    '''), tmp_path)
