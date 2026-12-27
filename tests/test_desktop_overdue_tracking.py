"""Calendar meetings only enter the overdue list when the user opts in."""
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3

import pytest

from planner_desktop.domain.task import Task, utc_now
from planner_desktop.domain.task_search import search_tasks
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.storage.calendar_sync_store import CalendarSyncStore
from planner_desktop.storage.schema import SCHEMA_VERSION, create_schema
from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository
from planner_desktop.sync.calendar_mapper import event_to_new_task
from planner_desktop.sync.calendar_sync_engine import CalendarSyncEngine
from planner_desktop.sync.fake_calendar_gateway import FakeCalendarGateway
from planner_desktop.sync.sync_types import CalendarEvent
from planner_desktop.usecases.task_service import DesktopTaskService
from planner_desktop.viewmodels.calendar_viewmodel import CalendarViewModel
from planner_desktop.viewmodels.day_plan import DayPlan
from planner_desktop.viewmodels.today_viewmodel import TodayViewModel


TODAY = datetime(2026, 12, 28)
YESTERDAY = TODAY - timedelta(hours=12)


def test_v12_migration_preserves_existing_links_and_explicit_preferences(tmp_path):
    db = tmp_path / "before.db"
    stamp = utc_now().isoformat()
    with closing(sqlite3.connect(db)) as con:
        con.executescript("""
            PRAGMA user_version = 12;
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
                notes TEXT DEFAULT '', start TEXT, "end" TEXT, duration_minutes INTEGER,
                is_all_day INTEGER DEFAULT 0, priority INTEGER DEFAULT 0, completed INTEGER DEFAULT 0,
                completed_at TEXT, google_calendar_event_id TEXT, google_calendar_etag TEXT,
                google_calendar_recurring_event_id TEXT, google_calendar_original_start TEXT,
                updated_at TEXT NOT NULL, deleted_at TEXT, series_uid TEXT, occurrence_key TEXT,
                series_revision INTEGER, is_series_exception INTEGER DEFAULT 0
            );
        """)
        con.executemany(
            "INSERT INTO tasks(uid, title, start, updated_at, google_calendar_event_id) "
            "VALUES (?, 'Старая задача', ?, ?, ?)",
            [(uid, YESTERDAY.isoformat(), stamp, event_id)
             for uid, event_id in (("local", None), ("linked", "existing"))],
        )
        create_schema(con)
        assert con.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 13
    with closing(SQLiteTaskRepository(db)) as repo:
        plan = DayPlan(repo.list_all(), TODAY.date(), set())
        assert {task.uid for task in plan.groups["overdue"]} == {"local", "linked"}
        assert repo.set_track_overdue("linked", False)
    with closing(SQLiteTaskRepository(db)) as repo:
        linked = repo.get_by_uid("linked")
        assert not linked.track_overdue and linked.google_calendar_event_id == "existing"
        assert linked.updated_at.isoformat() == stamp
        assert repo.get_by_uid("local").track_overdue


@pytest.mark.parametrize("sqlite", [False, True])
def test_overdue_preference_is_local_and_does_not_hide_calendar_or_search(tmp_path, sqlite):
    repo = SQLiteTaskRepository(tmp_path / "test.db") if sqlite else FakeTaskRepository(seed=False)
    try:
        meeting = repo.add(event_to_new_task(CalendarEvent(
            id="remote", summary="Планёрка", start=YESTERDAY, end=YESTERDAY + timedelta(hours=1),
        )))
        stamp = meeting.updated_at
        assert not meeting.track_overdue
        assert not DayPlan(repo.list_all(), TODAY.date(), set()).groups["overdue"]
        assert search_tasks(repo.list_all(), "Планёрка")[0].task.uid == meeting.uid
        calendar = CalendarViewModel(repo, now_provider=lambda: TODAY)
        calendar.selectDate(YESTERDAY.date().isoformat())
        assert [row["uid"] for row in calendar.selectedDayTasks] == [meeting.uid]
        assert repo.set_track_overdue(meeting.uid, True)
        assert repo.get_by_uid(meeting.uid).updated_at == stamp
        assert DayPlan(repo.list_all(), TODAY.date(), set()).groups["overdue"][0].uid == meeting.uid
        assert repo.set_track_overdue(meeting.uid, False)
        assert repo.delete(meeting.id)
        assert not repo.set_track_overdue(meeting.uid, True)
        assert not repo.set_track_overdue("missing", True)
    finally:
        if sqlite:
            repo.close()


def test_import_filter_applies_only_to_past_linked_events():
    tasks = [
        Task(title="Detached", start=YESTERDAY, track_overdue=False),
        Task(title="Local", start=YESTERDAY, google_calendar_event_id="pushed"),
    ]
    for title, start in (("Overnight", TODAY - timedelta(minutes=15)),
                         ("Today", TODAY), ("Tomorrow", TODAY + timedelta(days=1))):
        tasks.append(event_to_new_task(CalendarEvent(
            id=title, summary=title, start=start, end=start + timedelta(hours=1),
        )))
    grouped = DayPlan(tasks, TODAY.date(), set()).groups
    assert [t.title for t in grouped["overdue"]] == ["Detached", "Local"]
    assert [t.title for t in grouped["today"]] == ["Overnight", "Today"]
    assert [t.title for t in grouped["tomorrow"]] == ["Tomorrow"]


def test_toggle_refreshes_today_clears_hidden_selection_and_survives_undo():
    repo = FakeTaskRepository(seed=False)
    service = DesktopTaskService(repo)
    meeting = repo.add(event_to_new_task(CalendarEvent(
        id="event", summary="Встреча", start=YESTERDAY, end=YESTERDAY + timedelta(hours=1),
    )))
    vm = TodayViewModel(service=service, now_provider=lambda: TODAY)
    assert not vm.agenda
    assert service.set_priority(meeting.uid, 3).ok
    assert vm.setTrackOverdue(meeting.uid, True)
    vm.selectTask(meeting.uid)
    assert vm.selectedTask["trackOverdue"] and vm.agenda[0]["key"] == "overdue"
    assert service.undo_service.undo().ok
    assert meeting.priority == 0 and meeting.track_overdue
    assert vm.setTrackOverdue(meeting.uid, False)
    assert not vm.agenda and not vm.selectedUid


def test_google_pull_keeps_user_choice_and_planner_origin_without_enqueuing(tmp_path):
    db = tmp_path / "sync.db"
    with closing(SQLiteTaskRepository(db)) as repo, closing(CalendarSyncStore(db)) as queue:
        gateway = FakeCalendarGateway(base_time=utc_now() + timedelta(minutes=5))
        engine = CalendarSyncEngine(repo, queue, gateway)
        event = gateway.insert_event(CalendarEvent(
            summary="Встреча", start=YESTERDAY, end=YESTERDAY + timedelta(hours=1),
        ))
        service = DesktopTaskService(repo, calendar_queue=queue)
        local = service.create_task(Task(title="Задача", start=YESTERDAY, duration_minutes=30))
        engine.sync_once()
        imported = repo.get_by_google_event_id(event.id)
        assert not imported.track_overdue
        pushed = repo.get_by_uid(local.uid)
        assert pushed.google_calendar_event_id and pushed.track_overdue
        assert repo.set_track_overdue(imported.uid, True)
        assert queue.count_pending_ops() == 0
        gateway.patch_event(event.id, {"summary": "Новая тема"})
        engine.sync_once()
        updated = repo.get_by_uid(imported.uid)
        assert updated.title == "Новая тема" and updated.track_overdue
        assert queue.count_pending_ops() == 0
