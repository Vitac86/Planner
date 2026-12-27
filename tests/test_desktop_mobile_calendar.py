"""Changes from a phone reach the desktop on periodic pulls alone."""
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal
import pytest

from planner_desktop.domain.task import utc_now
from planner_desktop.storage.calendar_sync_store import CalendarSyncStore
from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository
from planner_desktop.storage.tag_repository import SQLiteTagRepository
from planner_desktop.sync.fake_calendar_gateway import FakeCalendarGateway
from planner_desktop.sync.sync_types import CalendarEvent
from planner_desktop.usecases.manual_sync_service import ManualSyncService
from planner_desktop.usecases.tag_service import TagService
from planner_desktop.usecases.task_service import DesktopTaskService
from planner_desktop.viewmodels.auto_sync import AutoSyncScheduler
from planner_desktop.viewmodels.calendar_viewmodel import CalendarViewModel
from planner_desktop.viewmodels.settings_viewmodel import SettingsViewModel
from planner_desktop.viewmodels.today_viewmodel import TodayViewModel


class PollTimer(QObject):
    """Single-shot timer driven explicitly, without sleeping or a Qt event loop."""
    timeout = Signal()
    delay = None

    def setSingleShot(self, value):
        assert value

    def start(self, delay):
        self.delay = delay

    def stop(self):
        self.delay = None

    def isActive(self):
        return self.delay is not None

    def fire(self):
        assert self.isActive()
        self.stop()
        self.timeout.emit()


START = datetime(2030, 1, 2, 10)


@pytest.fixture
def desktop(tmp_path):
    path = tmp_path / "mobile.db"
    with (closing(SQLiteTaskRepository(path)) as tasks,
          closing(CalendarSyncStore(path)) as queue,
          closing(SQLiteTagRepository(path)) as tag_repo):
        # Google timestamps advance independently of the desktop wall clock.
        phone = FakeCalendarGateway(base_time=utc_now() - timedelta(minutes=5))
        tags = TagService(tag_repo, tasks)
        service = DesktopTaskService(tasks, calendar_queue=queue, tag_service=tags)
        sync = ManualSyncService.for_db_path(path, lambda: phone)
        timer = PollTimer()
        scheduler = AutoSyncScheduler(timer=timer)
        settings = SettingsViewModel(
            service, manual_sync_service=sync, auto_sync_scheduler=scheduler,
            connection_checker=lambda: SimpleNamespace(connected=True),
            executor=SimpleNamespace(submit=lambda job, callback: callback(job())),
        )
        today = TodayViewModel(service=service, now_provider=lambda: START)
        calendar = CalendarViewModel(service=service, now_provider=lambda: START)
        settings.tasksMutated.connect(settings.scheduleAutoSync)
        settings.tasksMutated.connect(today.refresh)
        settings.tasksMutated.connect(calendar.refresh)
        settings.startAutoSync()
        timer.fire()  # Establish the cursor before any phone activity.

        def poll():
            assert timer.delay == scheduler.POLL_INTERVAL_MS
            phone.reset_call_counts()
            timer.fire()
            assert settings.lastSyncError == ""
            assert timer.delay == scheduler.POLL_INTERVAL_MS  # No immediate echo loop.
            assert phone.list_call_count and not phone.write_call_count
            assert queue.count_pending_ops() == 0 and not queue.list_terminal_ops()

        yield SimpleNamespace(phone=phone, tasks=tasks, service=service, tags=tags,
                              today=today, calendar=calendar, poll=poll, sync=sync)
        settings.stopAutoSync()


def test_periodic_pull_imports_moves_and_deletes_without_losing_local_metadata(desktop):
    d = desktop
    event = d.phone.insert_event(CalendarEvent(
        summary="Совещание", description="Офис", start=START, end=START + timedelta(hours=1),
    ))
    d.poll()
    item, = d.tasks.list_all()
    assert d.today.todayTasks[0]["uid"] == item.uid
    assert d.calendar.selectedDayTasks[0]["uid"] == item.uid
    assert not item.track_overdue
    d.tags.set_task_tags(item.uid, [d.tags.create("Только Planner").id])
    assert d.service.complete_task(item.id)
    assert d.service.set_priority(item.uid, 3).ok
    assert d.tasks.set_track_overdue(item.uid, True)
    completed_at = d.tasks.get(item.id).completed_at
    assert completed_at is not None

    tomorrow = START + timedelta(days=1)
    d.phone.patch_event(event.id, {
        "summary": "Перенос", "description": "Онлайн", "start": tomorrow,
        "end": tomorrow + timedelta(minutes=45),
    })
    d.poll()
    moved, = d.tasks.list_all()
    assert moved.uid == item.uid and moved.start == tomorrow and moved.duration_minutes == 45
    assert moved.title == "Перенос" and moved.notes == "Онлайн"
    assert not d.today.todayTasks and not d.calendar.selectedDayTasks
    # A second phone edit has a newer Google revision but a timestamp
    # earlier than this computer's receipt of the first edit.
    remote = d.phone.patch_event(event.id, {"summary": "Обсуждение", "description": ""})
    d.poll()
    current, = d.tasks.list_all()
    assert current.title == remote.summary and current.notes == ""
    assert current.google_calendar_etag == remote.etag
    assert current.completed and current.completed_at == completed_at
    assert current.priority == 3 and current.tags == ("Только Planner",) and current.track_overdue
    d.calendar.nextDay()
    assert d.calendar.selectedDayTasks[0]["uid"] == item.uid
    d.phone.delete_event(event.id)
    d.poll()
    assert not d.tasks.list_all() and not d.calendar.selectedDayTasks
    tombstone = d.tasks.get(item.id)
    assert tombstone.is_deleted and tombstone.tags == current.tags
    assert tombstone.completed_at == completed_at
    d.poll()
    assert not d.tasks.list_all() and d.phone.get_event(event.id).is_cancelled


def test_phone_cleared_title_stays_empty_after_unrelated_desktop_edit(desktop):
    d = desktop
    event = d.phone.insert_event(CalendarEvent(
        summary="Было название", start=START, end=START + timedelta(hours=1),
    ))
    d.poll()
    d.phone.patch_event(event.id, {"summary": ""})
    d.poll()
    task, = d.tasks.list_all()
    assert task.title == "(без названия)"
    task.notes = "Добавлено в Planner"
    d.service.update_task(task)
    assert d.sync.run_once().ok
    assert d.phone.get_event(event.id).summary == ""
    assert d.phone.get_event(event.id).description == task.notes
    d.poll()


def test_missing_snapshot_does_not_authorize_overwriting_an_unqueued_local_edit(desktop):
    d = desktop
    event = d.phone.insert_event(CalendarEvent(
        summary="Встреча", start=START, end=START + timedelta(hours=1),
    ))
    d.poll()
    queue = d.service.calendar_queue
    queue.set_state("ordinary_base:" + event.id, None)  # Older database, ETag only.
    task, = d.tasks.list_all()
    task.title = "Локальная правка"
    d.tasks.update(task)  # Simulate interruption before the queue write.
    d.phone.patch_event(event.id, {"summary": "Правка телефона"})
    d.phone.reset_call_counts()
    assert d.sync.run_once().ok
    assert d.tasks.get(task.id).title == "Локальная правка"
    assert queue.has_pending_op(task.uid)
    assert d.sync.run_once().ok
    assert d.phone.get_event(event.id).summary == "Правка телефона"
    assert d.tasks.get(task.id).title == "Локальная правка"
    assert "412" in queue.list_terminal_ops()[0].last_error
