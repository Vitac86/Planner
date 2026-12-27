"""Google exceptions modify one checklist day, never the master or user marks."""
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from planner_desktop.storage.daily_calendar_sync_store import DailyCalendarSyncStore
from planner_desktop.storage.sqlite_daily_task_repository import SQLiteDailyTaskRepository
from planner_desktop.sync.daily_exceptions import apply_exception
from planner_desktop.sync.google_calendar_gateway import payload_to_event
from planner_desktop.sync.sync_types import CalendarEvent
from planner_desktop.usecases.daily_task_service import DailyTaskService


DAY = date(2027, 1, 4)


@pytest.fixture
def published(tmp_path):
    with closing(SQLiteDailyTaskRepository(tmp_path / "daily.db")) as repo:
        service = DailyTaskService(repo)
        task = service.create("Серия", preferred_time="01:00", google_sync=True, notes="Личное").task
        with repo._connection as db:
            db.execute("""
                UPDATE desktop_daily_calendar SET start_date='2027-01-01', timezone='Europe/Moscow',
                    synced_revision=revision, remote_id='master', remote_etag='v1', remote_token='owner'
            """)
        event = payload_to_event({
            "recurringEventId": "master", "summary": "Перенос", "updated": "2027-01-01T00:00:00Z",
            "originalStartTime": {"dateTime": "2027-01-03T22:00:00Z"},
            "start": {"dateTime": "2027-01-03T23:00:00Z"},
            "end": {"dateTime": "2027-01-03T23:45:00Z"},
        })
        yield service, task, DailyCalendarSyncStore(db), event


def test_timezone_single_day_and_stable_history(published):
    service, task, store, event = published
    service.set_completed(task.uid, DAY, True)
    assert not apply_exception(store, event)
    assert not apply_exception(store, event)
    assert not apply_exception(store, replace(event, summary="Старое", updated_at=event.updated_at - timedelta(1)))
    with closing(SQLiteDailyTaskRepository(service.repository.db_path)) as fresh:
        occurrence, = DailyTaskService(fresh).occurrences_for(DAY)
        assert occurrence.done and occurrence.task.uid == task.uid
        assert occurrence.task.title == "Перенос" and occurrence.task.notes == "Личное"
        assert occurrence.task.preferred_time == "02:00" and occurrence.task.duration_minutes == 45
    tomorrow, = service.occurrences_for(DAY + timedelta(1))
    assert tomorrow.task.title == service.get(task.uid).title == "Серия"
    assert not tomorrow.done and tomorrow.task.preferred_time == "01:00"
    assert store.pending_count() == 0


def test_cancel_undo_disable_and_retire(published):
    service, task, store, event = published
    cancel = CalendarEvent(recurring_event_id="master", status="cancelled", original_start=event.original_start)
    service.set_completed(task.uid, DAY, True)
    assert not apply_exception(store, cancel)
    assert not service.occurrences_for(DAY)
    assert service.repository.all_completions()[0].daily_uid == task.uid
    assert not apply_exception(store, event)
    assert service.occurrences_for(DAY)[0].done
    service.repository.update(replace(task, google_sync=False))
    assert not apply_exception(store, cancel)
    assert service.occurrences_for(DAY)[0].task.title == task.title
    with store._db as db:
        db.execute("UPDATE desktop_daily_calendar SET remote_id='new', google_sync=1")
    assert not apply_exception(store, cancel)
    assert service.occurrences_for(DAY)[0].task.title == task.title


@pytest.mark.parametrize("change", [
    {"original_start": None}, {"original_start": datetime(2027, 1, 4, 12)},
    {"private_extended_properties": {"plannerDailyOwner": "stranger"}},
    {"summary": ""}, {"end": datetime(2027, 1, 4, 2, 4)},
])
def test_unsupported_conflict_keeps_first_error(published, change):
    service, task, store, event = published
    event = replace(event, raw_payload={}, recurrence_start=None, recurrence_end=None,
                    start=datetime(2027, 1, 4, 2), end=datetime(2027, 1, 4, 3))
    assert apply_exception(store, replace(event, start=datetime(2027, 1, 5, 2)))
    message = service.get(task.uid).calendar_error
    assert "другой день" in message
    assert apply_exception(store, replace(event, **change))
    assert service.get(task.uid).calendar_error == message
    assert not service.repository.exceptions_for(DAY)
    assert service.occurrences_for(DAY)[0].task.title == task.title


def test_all_day_rename_and_cancel(published):
    service, task, store, _ = published
    with store._db as db:
        db.execute("UPDATE desktop_daily_tasks SET preferred_time=''")
    event = CalendarEvent(recurring_event_id="master", summary="Праздник", original_start=DAY,
                          start=DAY, end=DAY + timedelta(days=1), is_all_day=True)
    assert not apply_exception(store, event)
    assert service.occurrences_for(DAY)[0].task.title == "Праздник"
    assert not apply_exception(store, replace(event, status="cancelled"))
    assert not service.occurrences_for(DAY)
    assert service.get(task.uid).title == task.title


def test_phone_change_uses_normal_sync_cycle_without_publishing_again(tmp_path):
    from planner_desktop.sync.fake_calendar_gateway import FakeCalendarGateway
    from planner_desktop.usecases.manual_sync_service import ManualSyncService

    gateway = FakeCalendarGateway()
    with closing(SQLiteDailyTaskRepository(tmp_path / "sync.db")) as repo:
        service = DailyTaskService(repo)
        task = service.create("Звонок", preferred_time="11:00", google_sync=True).task
        sync = ManualSyncService.for_db_path(repo.db_path, lambda: gateway)
        assert sync.run_once().daily_pushed == 1
        master, = gateway.events
        day = master.start.date()
        service.set_completed(task.uid, day, True)
        gateway.insert_event(CalendarEvent(
            recurring_event_id=master.id, original_start=master.start, summary="Позвонить позже",
            start=master.start + timedelta(hours=1), end=master.start + timedelta(hours=2),
        ))
        result = sync.run_once()
        assert result.ok and result.daily_errors == result.pushed == 0
        single, = service.occurrences_for(day)
        assert single.done and single.task.uid == task.uid
        assert single.task.preferred_time == "12:00" and single.task.duration_minutes == 60
        assert single.task.title == "Позвонить позже"
        assert service.get(task.uid).title == "Звонок"
        assert sync.run_once().pushed == 0
