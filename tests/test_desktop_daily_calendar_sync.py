"""Opt-in weekly publications use the real sync cycle and disposable SQLite."""
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
import re
import sqlite3
from unittest.mock import Mock

import pytest

from planner_desktop.domain.daily_task import DailyTask
from planner_desktop.storage.external_series_repository import SQLiteExternalSeriesRepository
from planner_desktop.storage.sqlite_daily_task_repository import SQLiteDailyTaskRepository
from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository
from planner_desktop.sync.fake_calendar_gateway import FakeCalendarGateway
from planner_desktop.sync.google_calendar_gateway import GoogleCalendarGateway
from planner_desktop.sync.sync_types import (
    CalendarEvent, EventAlreadyExists, EventVersionChanged, NetworkUnavailableError,
)
from planner_desktop.usecases.manual_sync_service import ManualSyncService


@pytest.fixture
def repo(tmp_path):
    with closing(SQLiteDailyTaskRepository(tmp_path / "planner.db")) as database:
        yield database


def _add(repo, **kwargs):
    item = repo.add(DailyTask(title="Утренняя зарядка", google_sync=True,
                              notes="Эту заметку никому не показываем", **kwargs))
    with closing(sqlite3.connect(repo.db_path)) as db, db:
        db.execute("UPDATE desktop_daily_calendar SET start_date=?, timezone=? WHERE daily_uid=?",
                   ("2026-12-27", "Europe/Moscow", item.uid))
    return repo.get_by_uid(item.uid)


def _sync(repo, gateway):
    # A new service and a fresh set of database connections for every retry.
    result = ManualSyncService.for_db_path(repo.db_path, lambda: gateway).run_once()
    assert result.ok, result.error
    return result


def test_opt_in_one_master_profile_time_and_local_marks(repo):
    gateway = FakeCalendarGateway()
    repo.add(DailyTask(title="Локально", show_in_calendar=True))
    repo.add(DailyTask(title="Отключено", enabled=False, google_sync=True))
    assert _sync(repo, gateway).pushed == 0
    item = _add(repo, weekdays_mask=0b0010101, preferred_time="23:45", duration_minutes=45)
    result = _sync(repo, gateway)
    assert result.pending_before == result.daily_pushed == result.pushed == 1
    assert result.pending_after == result.recurring_masters_discovered == 0
    (master,) = gateway.events
    assert re.fullmatch("[0-9a-v]{5,1024}", master.id)
    assert master.summary == item.title and not master.description
    assert master.start_timezone == master.end_timezone == "Europe/Moscow"
    assert master.start == datetime(2026, 12, 28, 23, 45)
    assert master.end == datetime(2026, 12, 29, 0, 30)
    assert master.recurrence_lines == ("RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR",)
    assert item.notes not in repr(master)
    repo.set_completed(item.uid, date(2026, 12, 28), True)
    repo.update(replace(item, notes="Изменённый текст"))
    assert _sync(repo, gateway).pushed == 0
    assert gateway.write_call_count == 1

    repo.update(replace(item, title="Новый заголовок", preferred_time="", weekdays_mask=96))
    assert _sync(repo, gateway).pushed == 1
    (edited,) = gateway.events
    assert edited.id == master.id and edited.etag != master.etag
    assert edited.summary == "Новый заголовок"
    assert edited.recurrence_lines == ("RRULE:FREQ=WEEKLY;BYDAY=SA,SU",)
    assert edited.is_all_day and edited.start == date(2026, 12, 27)
    assert edited.end == date(2026, 12, 28)
    assert repo.is_completed(item.uid, date(2026, 12, 28))


def test_disable_reenable_and_delete_ignore_late_instances(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    _sync(repo, gateway)
    (master,) = gateway.events
    instance = CalendarEvent(
        recurring_event_id=master.id, summary="Изменение на телефоне",
        start=master.start, end=master.end, original_start=master.start, is_all_day=True,
    )
    gateway.insert_event(instance)
    assert _sync(repo, gateway).recurring_instances_pulled == 0
    repo.update(replace(item, enabled=False))
    assert _sync(repo, gateway).daily_pushed == 1
    assert gateway.get_event(master.id).is_cancelled
    repo.update(item)
    gateway.insert_event(instance)
    assert _sync(repo, gateway).daily_pushed == 1
    (other,) = [e for e in gateway.events if e.is_recurring_master and not e.is_cancelled]
    assert other.id != master.id
    assert repo.delete(item.uid)
    assert _sync(repo, gateway).daily_pushed == 1
    assert gateway.get_event(other.id).is_cancelled
    with closing(SQLiteTaskRepository(repo.db_path)) as tasks:
        assert not tasks.list_all()
    with closing(SQLiteExternalSeriesRepository(repo.db_path)) as catalog:
        assert not catalog.list_all()


@pytest.mark.parametrize("first_write", [True, False])
@pytest.mark.parametrize("edit_after_loss", [True, False])
def test_lost_response_survives_restart_and_intervening_edit(repo, first_write, edit_after_loss):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    if not first_write:
        _sync(repo, gateway)
        item = repo.update(replace(item, title="Первая правка"))
    original = gateway.write_daily_master

    def lost(*args, **kwargs):
        original(*args, **kwargs)
        raise NetworkUnavailableError("response lost")

    gateway.write_daily_master = lost
    failure = _sync(repo, gateway)
    assert failure.pending_after == failure.daily_errors == 1
    assert repo.get_by_uid(item.uid).calendar_error
    (first,) = gateway.events
    count = gateway.write_call_count
    if edit_after_loss:
        item = repo.update(replace(item, title="Вторая правка"))
    gateway.write_daily_master = original
    assert _sync(repo, gateway).pending_after == 0
    (saved,) = gateway.events
    assert saved.id == first.id and saved.summary == item.title
    assert gateway.write_call_count == count + int(edit_after_loss)
    assert not repo.get_by_uid(item.uid).calendar_error


def test_disable_before_acknowledging_insert_and_in_flight_local_edit(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    original = gateway.write_daily_master

    def changed(*args, **kwargs):
        remote = original(*args, **kwargs)
        repo.update(replace(item, google_sync=False))
        return remote

    gateway.write_daily_master = changed
    assert _sync(repo, gateway).pending_after == 1
    assert _sync(repo, gateway).pending_after == 0
    assert gateway.events[0].is_cancelled


@pytest.mark.parametrize("foreign", [True, False])
def test_foreign_and_edited_masters_are_never_overwritten_or_deleted(repo, foreign):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    _sync(repo, gateway)
    (master,) = gateway.events
    if foreign:
        gateway.seed_external_recurring_master(replace(
            master, private_extended_properties={"plannerDailyUid": item.uid},
        ))
    else:
        gateway.patch_event(master.id, {"summary": "На телефоне"})
    # A pending local change must never be overwritten during pull.
    repo.update(replace(item, title="Моя версия"))
    unaffected = _add(repo, weekdays_mask=1)
    result = _sync(repo, gateway)
    assert result.daily_errors == 1 and result.daily_pushed == 1
    assert not repo.get_by_uid(unaffected.uid).calendar_error
    assert repo.get_by_uid(item.uid).calendar_error
    assert _sync(repo, gateway).daily_errors == 0  # unchanged error does not loop
    repo.update(replace(item, google_sync=False))
    assert _sync(repo, gateway).daily_detached == 1
    remote = gateway.get_event(master.id)
    assert not remote.is_cancelled and remote.summary != "Моя версия"
    saved = repo.get_by_uid(item.uid)
    assert not saved.google_sync and not saved.calendar_error and not saved.calendar_pending


def test_409_foreign_owner_and_delete_version_race(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    original = gateway.write_daily_master

    def collision(event, **kwargs):
        gateway.seed_external_recurring_master(replace(event, private_extended_properties={}))
        raise EventAlreadyExists("HTTP 409")

    gateway.write_daily_master = collision
    assert _sync(repo, gateway).daily_errors == 1
    repo.update(replace(item, google_sync=False))
    assert _sync(repo, gateway).daily_detached == 1
    gateway.write_daily_master = original
    repo.update(item)
    _sync(repo, gateway)
    assert len(gateway.events) == 2
    gateway.fail_next(EventVersionChanged("HTTP 412"))
    repo.delete(item.uid)
    assert _sync(repo, gateway).daily_detached == 1
    assert all(not e.is_cancelled for e in gateway.events)


def test_real_gateway_offline_conditional_requests_and_no_notes(repo):
    service = Mock()
    api = service.events.return_value
    gateway = GoogleCalendarGateway(service)
    gateway.get_calendar_access = Mock(return_value={"access_role": "owner"})
    api.list.return_value.execute.return_value = {"items": [], "nextSyncToken": "cursor"}
    remote = {}

    def write(call, etag):
        body = deepcopy(call.call_args.kwargs["body"])
        assert "description" not in body
        for key in ("start", "end"):
            body[key] = {k: v for k, v in body[key].items() if v is not None}
        remote.update(body, etag=etag, status="confirmed")
        return deepcopy(remote)

    api.insert.return_value.execute.side_effect = lambda: write(api.insert, '"1"')
    api.patch.return_value.headers = {}
    api.patch.return_value.execute.side_effect = lambda: write(api.patch, '"2"')
    api.delete.return_value.headers = {}
    api.get.return_value.execute.side_effect = lambda: deepcopy(remote)
    item = _add(repo, weekdays_mask=1, preferred_time="10:00")
    assert _sync(repo, gateway).daily_pushed == 1
    assert remote["start"] == {
        "dateTime": "2026-12-28T10:00:00+03:00", "timeZone": "Europe/Moscow",
    }
    assert remote["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]
    assert item.notes not in repr(remote)
    repo.update(replace(item, preferred_time=""))
    assert _sync(repo, gateway).daily_pushed == 1
    assert api.patch.return_value.headers == {"If-Match": '"1"'}
    assert api.patch.call_args.kwargs["body"]["start"] == {
        "date": "2026-12-28", "dateTime": None, "timeZone": None,
    }
    repo.update(replace(item, google_sync=False))
    assert _sync(repo, gateway).daily_pushed == 1
    assert api.delete.return_value.headers == {"If-Match": '"2"'}
    assert api.delete.call_args.kwargs["eventId"] == remote["id"]


def test_lost_delete_then_reenable_allocates_new_id(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    _sync(repo, gateway)
    (master,) = gateway.events
    delete = gateway.delete_event

    def lost(*args, **kwargs):
        delete(*args, **kwargs)
        raise NetworkUnavailableError("DELETE response lost")

    gateway.delete_event = lost
    repo.update(replace(item, google_sync=False))
    assert _sync(repo, gateway).pending_after == 1
    assert gateway.get_event(master.id).is_cancelled
    repo.update(item)
    result = _sync(repo, gateway)
    assert result.daily_pushed == 1 and result.pending_after == 0
    (published,) = [event for event in gateway.events if not event.is_cancelled]
    assert published.id != master.id
    gateway.insert_event(CalendarEvent(
        recurring_event_id=master.id, original_start=master.start,
        start=master.start, end=master.end, is_all_day=True,
    ))
    assert _sync(repo, gateway).recurring_instances_pulled == 0


def test_intervening_phone_change_with_old_markers_is_not_a_write_ack(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    original = gateway.write_daily_master

    def lost(*args, **kwargs):
        created = original(*args, **kwargs)
        gateway.patch_event(created.id, {"summary": "Важное изменение"})
        raise NetworkUnavailableError("response lost")

    gateway.write_daily_master = lost
    assert _sync(repo, gateway).pending_after == 1
    gateway.write_daily_master = original
    result = _sync(repo, gateway)
    assert result.daily_errors == 1 and result.pending_after == 0
    assert repo.get_by_uid(item.uid).calendar_error
    assert gateway.events[0].summary == "Важное изменение"
    repo.delete(item.uid)
    assert _sync(repo, gateway).daily_detached == 1
    assert not gateway.events[0].is_cancelled


def test_no_google_write_when_schedule_changes_during_delete_preflight(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo)
    _sync(repo, gateway)
    original = gateway.get_event

    def reenable(event_id):
        repo.update(replace(item, title="Я передумал"))
        return original(event_id)

    gateway.get_event = reenable
    repo.update(replace(item, google_sync=False))
    assert _sync(repo, gateway).pending_after == 1
    gateway.get_event = original
    assert _sync(repo, gateway).daily_pushed == 1
    (master,) = gateway.events
    assert master.summary == "Я передумал" and not master.is_cancelled


def test_duplicate_insert_reconciles_only_matching_reserved_content(repo):
    gateway = FakeCalendarGateway()
    item = _add(repo, weekdays_mask=5)
    original = gateway.write_daily_master

    def duplicate(event, **kwargs):
        canonicalized = replace(
            event, recurrence_lines=("RRULE:BYDAY=WE,MO;FREQ=WEEKLY;INTERVAL=1;WKST=SU",),
        )
        original(canonicalized, **kwargs)
        raise EventAlreadyExists("HTTP 409")

    gateway.write_daily_master = duplicate
    result = _sync(repo, gateway)
    assert result.daily_pushed == 1 and result.daily_errors == 0
    assert not repo.get_by_uid(item.uid).calendar_pending
    assert _sync(repo, gateway).daily_pushed == 0
    assert len(gateway.events) == gateway.write_call_count == 1


@pytest.mark.parametrize("operation", ["patch", "delete"])
def test_real_gateway_412_after_preflight_is_never_retried_unconditionally(operation):
    service = Mock()
    gateway = GoogleCalendarGateway(service)
    request = getattr(service.events.return_value, operation).return_value
    request.headers = {}
    error = RuntimeError("Precondition failed")
    error.status_code = 412
    request.execute.side_effect = error
    with pytest.raises(EventVersionChanged):
        if operation == "patch":
            gateway.write_daily_master(CalendarEvent(
                id="da109321", summary="Бассейн", is_all_day=True,
                start=date(2026, 12, 28), end=date(2026, 12, 29),
                recurrence_lines=("RRULE:FREQ=WEEKLY;BYDAY=MO",),
            ), expected_etag='"v1"')
        else:
            gateway.delete_event("da109321", expected_etag='"v1"')
    assert request.headers == {"If-Match": '"v1"'}
    request.execute.assert_called_once()


@pytest.fixture
def sync_models(repo):
    from planner_desktop.storage.calendar_sync_store import CalendarSyncStore
    from planner_desktop.usecases.task_service import DesktopTaskService
    from planner_desktop.viewmodels.settings_viewmodel import SettingsViewModel
    from planner_desktop.viewmodels.sync_errors_viewmodel import SyncErrorsViewModel

    with closing(SQLiteTaskRepository(repo.db_path)) as tasks, closing(
        CalendarSyncStore(repo.db_path)
    ) as store:
        service = DesktopTaskService(tasks, calendar_queue=store)
        settings = SettingsViewModel(service, connection_checker=lambda: Mock(connected=True))
        errors = SyncErrorsViewModel(service, busy_provider=lambda: settings.syncBusy)
        settings.syncStateChanged.connect(errors.refresh)
        yield settings, errors


def test_settings_daily_pending_types_and_external_conflict(repo, sync_models):
    settings, errors = sync_models
    gateway = FakeCalendarGateway()
    item = _add(repo)
    assert settings.pendingOpsCount == settings.pendingCreateCount == 1
    assert settings.pendingDeleteCount == settings.pendingUpdateCount == 0
    assert settings.lastLocalChange != "—"
    _sync(repo, gateway)
    repo.update(replace(item, title="Правка заголовка"))
    assert settings.pendingOpsCount == settings.pendingUpdateCount == 1
    _sync(repo, gateway)
    repo.update(replace(item, title="Ещё одна правка"))
    gateway.patch_event(gateway.events[0].id, {"summary": "Изменение на телефоне"})
    _sync(repo, gateway)
    settings.refresh()
    assert "требует внимания" in settings.syncStatusText
    assert settings.terminalOpsCount == 1 and settings.pendingOpsCount == 0
    assert errors.hasErrors and errors.rows[0]["dailyUid"] == item.uid
    assert errors.rows[0]["canOpen"] and not errors.rows[0]["canRetry"]
    assert not errors.retryPublication(item.uid, errors.rows[0]["revision"])
    repo.update(replace(item, google_sync=False))
    settings.refresh()
    assert settings.pendingOpsCount == settings.pendingDeleteCount == 1
    assert settings.terminalOpsCount == 0 and not errors.hasErrors


def test_terminal_delete_of_daily_item_remains_visible_and_retryable(repo, sync_models):
    from planner_desktop.sync.sync_types import TerminalGatewayError

    settings, errors = sync_models
    gateway = FakeCalendarGateway()
    item = _add(repo)
    _sync(repo, gateway)
    repo.delete(item.uid)
    gateway.fail_next(TerminalGatewayError("HTTP 403 token=NOT_FOR_UI"))
    assert _sync(repo, gateway).terminal_ops == 1
    settings.refresh()
    (row,) = errors.rows
    assert row["canRetry"] and not row["canOpen"] and errors.reconnectNeeded
    assert "NOT_FOR_UI" not in repr(row) and item.notes not in repr(row)
    assert not errors.retryPublication(item.uid, row["revision"] - 1)
    assert errors.retryPublication(item.uid, row["revision"])
    assert settings.pendingOpsCount == settings.pendingDeleteCount == 1
    assert _sync(repo, gateway).terminal_ops == 0
    settings.refresh()
    assert not errors.hasErrors and gateway.events[0].is_cancelled


def test_daily_conflict_opens_correct_editor_from_settings(tmp_path):
    """Exercise the actual QML action in an isolated offscreen profile."""
    import os
    from pathlib import Path
    import subprocess
    import sys
    import textwrap

    script = textwrap.dedent('''
        from PySide6.QtCore import QObject, QPointF, Qt
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtTest import QTest
        import shiboken6
        from planner_desktop.main_window import MainWindow
        from planner_desktop.sync.fake_calendar_gateway import FakeCalendarGateway
        from planner_desktop.usecases.manual_sync_service import ManualSyncService
        QQuickStyle.setStyle("Material")
        app = QGuiApplication([])
        window = MainWindow()
        window.show()
        window.settings_viewmodel.stopAutoSync()
        try:
            assert window.daily_viewmodel.save("", "Дело", "Приватно", True, 1, "", True, True, 30)
            gateway = FakeCalendarGateway()
            service = ManualSyncService.for_db_path(window.repository.db_path, lambda: gateway)
            assert service.run_once().daily_pushed == 1
            uid = window.daily_service.list_all()[0].uid
            assert window.daily_viewmodel.save(uid, "Правка Planner", "", True, 1, "", True, True, 30)
            gateway.patch_event(gateway.events[0].id, {"summary": "Отредактировано в Google"})
            assert service.run_once().daily_errors == 1
            window.settings_viewmodel.refresh()
            view = window.engine.rootObjects()[0]
            view.resize(1300, 840)
            view.requestActivate()
            QTest.qWait(150)
            def click(button):
                assert button and button.isVisible() and button.isEnabled()
                pos = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()
                assert 0 < pos.x() < view.width() and 0 < pos.y() < view.height(), pos
                QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, pos)
                QTest.qWait(260)
            click(view.findChild(QObject, "sidebarSync"))
            def by_visual_tree(item, name):
                if item.objectName() == name:
                    return item
                for child in item.childItems():
                    found = by_visual_tree(child, name)
                    if found:
                        return found
            row = window.sync_errors_viewmodel.rows[0]
            button = by_visual_tree(view.contentItem(), "syncOpen_" + str(row["operationId"]))
            click(button)
            editor = view.findChild(QObject, "syncDailyEditor")
            assert editor and editor.property("opened") and editor.property("editUid") == row["dailyUid"]
            assert editor.property("previousError") == row["reason"]
        finally:
            shiboken6.delete(window.engine)
    ''')
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
             "PLANNER_DESKTOP_DATA_DIR": str(tmp_path), "PLANNER_DESKTOP_DEMO": "0"},
        capture_output=True, text=True, timeout=40,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for warning in ("ReferenceError:", "TypeError:", "Binding loop detected"):
        assert warning not in result.stderr, result.stderr


def test_phone_reschedules_regular_series_no_echo_and_local_data_preserved(repo):
    from planner_desktop.usecases.daily_task_service import DailyTaskService
    from planner_desktop.viewmodels.daily_tasks_viewmodel import DailyTasksViewModel

    item = _add(repo, weekdays_mask=4, preferred_time="11:00")
    gateway = FakeCalendarGateway()
    _sync(repo, gateway)
    master, = gateway.events
    editor = DailyTasksViewModel(DailyTaskService(repo))
    stamp = editor.editorDataFor(item.uid)["updatedAt"]
    wednesday = date(2026, 12, 30)
    repo.set_completed(item.uid, wednesday, True)
    gateway.patch_event(master.id, {
        "summary": "Корт созвон", "description": "Только в Google",
        "start": datetime(2026, 12, 30, 12), "end": datetime(2026, 12, 30, 12, 45)})
    result = _sync(repo, gateway)
    assert result.daily_pulled == 1 and result.daily_errors == result.pending_after == 0
    saved = repo.get_by_uid(item.uid)
    assert saved.title == "Корт созвон" and saved.notes == item.notes
    assert saved.preferred_time == "12:00" and saved.duration_minutes == 45
    assert saved.weekdays_mask == 4 and repo.is_completed(item.uid, wednesday)
    assert not editor.save(item.uid, "Старое", "", True, 4, "11:00", True, True, 30, stamp)
    assert "изменилось" in editor.editorError
    assert _sync(repo, gateway).pushed == 0
    repo.update(replace(saved, title="Изменение на ПК"))
    assert _sync(repo, gateway).daily_pushed == 1
    assert len(gateway.events) == 1 and gateway.events[0].id == master.id
    assert gateway.events[0].start == datetime(2026, 12, 30, 12)


def test_change_weekday_on_phone_uses_google_wall_clock_and_preserves_identity(repo):
    from planner_desktop.sync.google_calendar_gateway import payload_to_event
    item = _add(repo, weekdays_mask=4, preferred_time="11:00")
    gateway = FakeCalendarGateway()
    _sync(repo, gateway)
    master, = gateway.events
    payload = {"id": master.id, "etag": '"2"', "summary": "Созвон по четвергам",
               "start": {"dateTime": "2026-12-31T09:00:00Z", "timeZone": "Europe/Moscow"},
               "end": {"dateTime": "2026-12-31T10:00:00Z", "timeZone": "Europe/Moscow"},
               "recurrence": ["RRULE:BYDAY=TH;FREQ=WEEKLY;WKST=MO;INTERVAL=1"],
               "extendedProperties": {"private": master.private_extended_properties}}
    gateway.seed_external_recurring_master(payload_to_event(payload))
    assert _sync(repo, gateway).daily_pulled == 1
    saved = repo.get_by_uid(item.uid)
    assert saved.weekdays_mask == 8 and saved.preferred_time == "12:00"
    assert saved.duration_minutes == 60 and not saved.calendar_pending
    assert _sync(repo, gateway).daily_pulled == 0
    with closing(SQLiteTaskRepository(repo.db_path)) as tasks:
        assert not tasks.list_all()


@pytest.mark.parametrize("rule", ["FREQ=WEEKLY;COUNT=3", "FREQ=WEEKLY;INTERVAL=2",
                                  "FREQ=MONTHLY", "FREQ=WEEKLY;BYDAY=XX"])
def test_unrepresentable_phone_schedule_is_flagged_without_replacing_local_data(repo, rule):
    item = _add(repo, weekdays_mask=4, preferred_time="11:00")
    gateway = FakeCalendarGateway()
    _sync(repo, gateway)
    master, = gateway.events
    gateway.seed_external_recurring_master(replace(
        master, etag='"2"', summary="Новая серия", recurrence_lines=("RRULE:" + rule,)))
    assert _sync(repo, gateway).daily_errors == 1
    saved = repo.get_by_uid(item.uid)
    assert saved.title == item.title and saved.calendar_error
    assert not _sync(repo, gateway).pushed
