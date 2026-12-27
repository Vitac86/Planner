"""Ordinary-event conflicts and unacknowledged writes, without Google credentials."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from planner_desktop.domain.task import Task, utc_now
from planner_desktop.storage.calendar_sync_store import CalendarSyncStore
from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository
from planner_desktop.sync.calendar_sync_engine import CalendarSyncEngine
from planner_desktop.sync.fake_calendar_gateway import FakeCalendarGateway
from planner_desktop.sync.google_calendar_gateway import GoogleCalendarGateway
from planner_desktop.sync.sync_types import (
    CalendarEvent, EventAlreadyExists, EventVersionChanged, NetworkUnavailableError,
)
from planner_desktop.usecases.task_service import DesktopTaskService
from planner_desktop.viewmodels.sync_errors_viewmodel import SyncErrorsViewModel


@pytest.fixture
def stack(tmp_path):
    path = tmp_path / "ordinary.db"
    state = SimpleNamespace(now=utc_now(), path=path)
    state.repo = SQLiteTaskRepository(path)
    state.queue = CalendarSyncStore(path, clock=lambda: state.now)
    state.gateway = FakeCalendarGateway(base_time=state.now + timedelta(minutes=5))
    state.engine = CalendarSyncEngine(state.repo, state.queue, state.gateway)
    state.service = DesktopTaskService(state.repo, state.queue)
    state.vm = SyncErrorsViewModel(state.service)
    state.start = datetime(2030, 1, 2, 10)
    state.task = state.service.create_task(Task(
        title="Встреча", notes="Описание", start=state.start,
        end=state.start + timedelta(hours=1), duration_minutes=60,
    ))
    yield state
    state.queue.close()
    state.repo.close()


def local(stack):
    return stack.repo.get(stack.task.id)


def edit(stack, **changes):
    task = local(stack)
    for name, value in changes.items():
        setattr(task, name, value)
    stack.service.update_task(task)


def lose_reply(stack, monkeypatch, method="insert_event"):
    original = getattr(stack.gateway, method)

    def send(*args, **kwargs):
        original(*args, **kwargs)
        raise NetworkUnavailableError("Ответ потерян после принятия события")

    with monkeypatch.context() as patch:
        patch.setattr(stack.gateway, method, send)
        stack.engine.push_pending()
    assert len(stack.repo.list_all()) == len(stack.gateway.events) == 1
    assert stack.queue.count_pending_ops() == 1
    stack.now += timedelta(hours=1)


@pytest.mark.parametrize("edit_during_retry", [False, True])
def test_lost_insert_ack_restarts_with_one_event_and_one_task(stack, monkeypatch, edit_during_retry):
    lose_reply(stack, monkeypatch)
    before, = stack.gateway.events
    assert len(before.id) == 32 and int(before.id, 16) > 0
    if edit_during_retry:
        edit(stack, title="Изменённое название")
    # The next cycle uses fresh worker connections to the actual SQLite file.
    repo = SQLiteTaskRepository(stack.path)
    queue = CalendarSyncStore(stack.path, clock=lambda: stack.now)
    try:
        worker = CalendarSyncEngine(repo, queue, stack.gateway)
        worker.sync_once()
        worker.sync_once()
    finally:
        repo.close()
        queue.close()
    event, = stack.gateway.events
    task, = stack.repo.list_all()
    assert event.id == before.id == task.google_calendar_event_id
    assert task.title == event.summary == ("Изменённое название" if edit_during_retry else "Встреча")
    assert not stack.queue.has_unsynced_op(task.uid)


def test_retry_does_not_claim_an_unrelated_resource(stack, monkeypatch):
    lose_reply(stack, monkeypatch)
    # Simulate an ID collision with another owner's event.
    event, = stack.gateway.events
    stack.gateway._events[event.id].private_extended_properties.clear()
    stack.engine.sync_once()
    assert local(stack).google_calendar_event_id is None
    assert "409" in stack.queue.list_terminal_ops()[0].last_error
    assert len(stack.gateway.events) == 1


def test_unacknowledged_insert_and_phone_edit_merge_while_locally_renaming(stack, monkeypatch):
    lose_reply(stack, monkeypatch)
    event, = stack.gateway.events
    stack.gateway.patch_event(event.id, {"description": "С телефона"})
    edit(stack, title="С компьютера")
    stack.engine.sync_once()
    assert len(stack.repo.list_all()) == len(stack.gateway.events) == 1
    assert local(stack).notes == "С телефона"
    assert stack.gateway.events[0].summary == "С компьютера"
    assert not stack.queue.has_unsynced_op(stack.task.uid)


def test_title_and_remote_move_compose_in_both_directions(stack, monkeypatch):
    stack.engine.sync_once()
    event_id = local(stack).google_calendar_event_id
    edit(stack, title="Встреча с командой")
    stack.service.complete_task(stack.task.id)
    stack.service.set_priority(stack.task.uid, 3)
    noon = stack.start.replace(hour=12)
    stack.gateway.patch_event(event_id, {"start": noon, "end": noon + timedelta(hours=1)})
    requests = []
    original = stack.gateway.patch_event

    def capture(event_id, patch, *, expected_etag=None):
        requests.append((patch, expected_etag))
        return original(event_id, patch, expected_etag=expected_etag)

    monkeypatch.setattr(stack.gateway, "patch_event", capture)
    stack.engine.sync_once()
    assert requests == [({"summary": "Встреча с командой"}, '"1"'),
                        ({"summary": "Встреча с командой"}, '"2"')]
    task, event = local(stack), stack.gateway.get_event(event_id)
    assert task.start == event.start == noon
    assert task.title == event.summary == "Встреча с командой"
    assert task.google_calendar_etag == event.etag
    assert task.completed and task.priority == 3
    assert not stack.queue.has_unsynced_op(task.uid)


def test_lost_patch_reply_does_not_report_conflict_or_write_again(stack, monkeypatch):
    stack.engine.sync_once()
    edit(stack, title="Новая версия")
    lose_reply(stack, monkeypatch, "patch_event")
    first = stack.gateway.events[0]
    stack.engine.sync_once()
    assert first.etag == stack.gateway.events[0].etag == local(stack).google_calendar_etag
    assert not stack.queue.has_unsynced_op(stack.task.uid)


def conflict(stack):
    stack.engine.sync_once()
    event_id = local(stack).google_calendar_event_id
    edit(stack, title="С компьютера", notes="Заметка Planner")
    noon = stack.start.replace(hour=12)
    stack.gateway.patch_event(event_id, {"summary": "С телефона", "description": "Заметка Google",
                                         "start": noon, "end": noon + timedelta(hours=1)})
    stack.engine.sync_once()
    stack.vm.refresh()
    assert local(stack).title == "С компьютера"
    assert stack.gateway.get_event(event_id).summary == "С телефона"
    row, = stack.vm.rows
    assert not row["canRetry"]
    for text in ("С компьютера", "С телефона", "Заметка Google", "Заметка Planner"):
        assert text in row["conflictText"]
    assert "Когда" not in row["conflictText"]
    return row["operationId"]


@pytest.mark.parametrize("choice", ["local", "google"])
def test_explicit_choice_retains_uncontested_phone_move(stack, choice):
    op_id = conflict(stack)
    assert not stack.vm.retryOperation(op_id)
    assert stack.vm.resolveConflict(op_id, choice)
    assert not stack.vm.resolveConflict(op_id, choice)
    stack.engine.sync_once()
    task, event = local(stack), stack.gateway.events[0]
    assert task.title == event.summary == ("С компьютера" if choice == "local" else "С телефона")
    assert task.notes == event.description == ("Заметка Planner" if choice == "local" else "Заметка Google")
    assert task.start == event.start == stack.start.replace(hour=12)
    assert not stack.queue.has_unsynced_op(stack.task.uid)


def test_another_edit_invalidates_consent_for_the_old_version(stack):
    op_id = conflict(stack)
    assert stack.vm.resolveConflict(op_id, "local")
    stack.gateway.patch_event(local(stack).google_calendar_event_id, {"summary": "Третья версия"})
    stack.engine.sync_once()
    stack.vm.refresh()
    assert stack.gateway.events[0].summary == "Третья версия"
    assert "Третья версия" in stack.vm.rows[0]["conflictText"]
    assert local(stack).title == "С компьютера"


def test_latest_local_edit_is_not_lost_when_merge_returns(stack, monkeypatch):
    stack.engine.sync_once()
    edit(stack, title="Версия 2")
    stack.gateway.patch_event(local(stack).google_calendar_event_id, {"description": "Телефон"})
    original = stack.repo.apply_calendar_update

    def interleave(task, expected, **kwargs):
        edit(stack, title="Версия 3")
        return original(task, expected, **kwargs)

    monkeypatch.setattr(stack.repo, "apply_calendar_update", interleave)
    stack.engine.sync_once()
    assert local(stack).title == "Версия 3"
    assert stack.queue.has_pending_op(stack.task.uid)
    assert stack.gateway.events[0].description == "Телефон"


def test_google_request_sets_precondition_and_recovers_reserved_insert_id():
    class Request:
        def __init__(self, status):
            self.status = status
            self.headers = {}

        def execute(self):
            exc = RuntimeError("HTTP failure")
            exc.status_code = self.status
            raise exc

    calls = {}
    patch = Request(412)
    api = SimpleNamespace(
        insert=lambda **kwargs: calls.update(kwargs) or Request(409),
        patch=lambda **kwargs: patch,
    )
    gateway = GoogleCalendarGateway(SimpleNamespace(events=lambda: api))
    event = CalendarEvent(id="a" * 32, start=datetime(2030, 1, 2, 10), end=datetime(2030, 1, 2, 11),
                          private_extended_properties={"plannerInsert": "test-token"})
    with pytest.raises(EventAlreadyExists):
        gateway.insert_event(event)
    assert calls["body"]["id"] == event.id
    assert calls["body"]["extendedProperties"]["private"] == event.private_extended_properties
    with pytest.raises(EventVersionChanged):
        gateway.patch_event("event", {"summary": "Новое"}, expected_etag='"old"')
    assert patch.headers == {"If-Match": '"old"'}


def test_pull_immediately_links_a_lost_insert_reply_before_unschedule(stack, monkeypatch):
    lose_reply(stack, monkeypatch)
    stack.engine.pull_remote_changes()
    event, = stack.gateway.events
    task, = stack.repo.list_all()
    assert task.google_calendar_event_id == event.id
    assert not stack.queue.has_unsynced_op(task.uid)
    assert stack.service.unschedule_task(task.uid).ok
    stack.engine.sync_once()
    assert stack.gateway.get_event(event.id).is_cancelled
    assert len(stack.repo.list_all()) == 1
    assert not stack.queue.has_unsynced_op(task.uid)


def test_legacy_etag_without_snapshot_never_guesses_on_conflict(stack):
    stack.engine.sync_once()
    event_id = local(stack).google_calendar_event_id
    stack.queue.set_state("ordinary_base:" + event_id, None)
    edit(stack, title="План")
    stack.gateway.patch_event(event_id, {"description": "Описание с телефона"})
    stack.engine.sync_once()
    assert local(stack).title == "План"
    assert stack.gateway.get_event(event_id).description == "Описание с телефона"
    assert "412" in stack.queue.list_terminal_ops()[0].last_error


def test_google_choice_preserves_independent_local_notes_and_entire_all_day_range(stack):
    stack.engine.sync_once()
    event_id = local(stack).google_calendar_event_id
    edit(stack, notes="Моя заметка", start=stack.start.replace(hour=12),
         end=stack.start.replace(hour=13))
    start = stack.start.date() + timedelta(days=1)
    stack.gateway.patch_event(event_id, {"start": start, "end": start + timedelta(days=3),
                                         "is_all_day": True})
    stack.engine.sync_once()
    stack.vm.refresh()
    row, = stack.vm.rows
    assert "03.01.2030 – 05.01.2030" in row["conflictText"]
    assert stack.vm.resolveConflict(row["operationId"], "google")
    stack.engine.sync_once()
    task = local(stack)
    assert task.notes == stack.gateway.get_event(event_id).description == "Моя заметка"
    assert task.is_all_day and task.start.date() == start
    assert task.end.date() == start + timedelta(days=3)
    assert not stack.queue.has_unsynced_op(task.uid)
