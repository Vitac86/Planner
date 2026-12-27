from datetime import datetime, timedelta

import pytest

from planner_desktop.domain.tags import (
    MAX_TAGS_PER_TASK,
    TagLimitError,
    TagNameConflictError,
)
from planner_desktop.domain.task import Task
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.repositories.tag_repository import InMemoryTagRepository
from planner_desktop.storage.calendar_sync_store import CalendarSyncStore
from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository
from planner_desktop.storage.tag_repository import SQLiteTagRepository
from planner_desktop.usecases.tag_service import TagService
from planner_desktop.usecases.task_service import DesktopTaskService
from planner_desktop.viewmodels.settings_viewmodel import SettingsViewModel
from planner_desktop.viewmodels.today_viewmodel import TodayViewModel


def _memory_service():
    tasks = FakeTaskRepository(seed=False)
    task = tasks.add(Task(title="Задача"))
    return TagService(InMemoryTagRepository(), tasks), task


def test_cyrillic_casefold_uniqueness():
    service, _ = _memory_service()
    first = service.create("Проект")
    with pytest.raises(TagNameConflictError):
        service.create("  ПРОЕКТ ")
    assert service.get_or_create("проект").id == first.id


def test_rename_preserves_assignment_and_delete_only_unlinks():
    service, task = _memory_service()
    tag = service.create("Работа")
    service.set_task_tags(task.uid, [tag.id])
    renamed = service.rename(tag.id, "Проект")
    assert renamed.id == tag.id
    assert [item.name for item in service.tags_for_task(task.uid)] == ["Проект"]
    assert service.delete(tag.id) is True
    assert service.tags_for_task(task.uid) == []
    assert service.task_repository.get_by_uid(task.uid).title == "Задача"


def test_maximum_tags_per_task_is_deterministic():
    service, task = _memory_service()
    tags = [service.create(f"Тег {index}") for index in range(MAX_TAGS_PER_TASK + 1)]
    service.set_task_tags(task.uid, [tag.id for tag in tags[:MAX_TAGS_PER_TASK]])
    with pytest.raises(TagLimitError):
        service.set_task_tags(task.uid, [tag.id for tag in tags])
    assert len(service.tags_for_task(task.uid)) == MAX_TAGS_PER_TASK


def test_tag_only_edits_enqueue_no_calendar_operation(tmp_path):
    db_path = tmp_path / "desktop.db"
    tasks = SQLiteTaskRepository(db_path)
    queue = CalendarSyncStore(db_path)
    task_service = DesktopTaskService(tasks, calendar_queue=queue)
    start = datetime(2026, 7, 14, 9, 0)
    task = task_service.create_task(Task(
        title="Связанная", start=start, end=start + timedelta(hours=1),
        google_calendar_event_id="event-1",
    ))
    for op in queue.list_due_ops():
        queue.remove_op(op.id)

    tag_repo = SQLiteTagRepository(db_path)
    tags = TagService(tag_repo, tasks)
    tag = tags.create("Локальный")
    tags.set_task_tags(task.uid, [tag.id])
    tags.rename(tag.id, "Только Planner")
    tags.remove_tag(task.uid, tag.id)

    assert queue.list_due_ops() == []
    assert tasks.get_by_uid(task.uid).google_calendar_event_id == "event-1"
    tag_repo.close()
    queue.close()
    tasks.close()


def test_editor_creates_and_reopens_task_with_selected_tags(tmp_path):
    db_path = tmp_path / "desktop.db"
    tasks = SQLiteTaskRepository(db_path)
    queue = CalendarSyncStore(db_path)
    tag_repo = SQLiteTagRepository(db_path)
    tags = TagService(tag_repo, tasks)
    service = DesktopTaskService(tasks, calendar_queue=queue, tag_service=tags)
    vm = TodayViewModel(service=service)
    tag = tags.create("Клиент")

    assert vm.saveEditorWithTags(
        "", "Позвонить", "", 1, False, False, "", "", "", False,
        [tag.id],
    )
    task = tasks.list_all()[0]
    assert task.tags == ("Клиент",)
    assert vm.editorDataFor(task.uid)["tagIds"] == [tag.id]
    assert queue.list_due_ops() == []
    tag_repo.close(); queue.close(); tasks.close()


def test_settings_tag_management_refreshes_counts_and_assignments(tmp_path):
    db_path = tmp_path / "desktop.db"
    tasks = SQLiteTaskRepository(db_path)
    tag_repo = SQLiteTagRepository(db_path)
    tags = TagService(tag_repo, tasks)
    service = DesktopTaskService(tasks, tag_service=tags)
    task = tasks.add(Task(title="Задача"))
    vm = SettingsViewModel(
        service,
        tag_service=tags,
        connection_checker=lambda: None,
    )
    mutations = []
    vm.tasksMutated.connect(lambda: mutations.append(True))

    assert vm.createTag("Работа")
    tag_id = vm.tags[0]["id"]
    tags.set_task_tags(task.uid, [tag_id])
    vm.refresh()
    assert vm.tags[0]["taskCount"] == 1
    assert vm.renameTag(tag_id, "Проект")
    assert tasks.get_by_uid(task.uid).tags == ("Проект",)
    assert vm.deleteTag(tag_id)
    assert tasks.get_by_uid(task.uid).title == "Задача"
    assert tasks.get_by_uid(task.uid).tags == ()
    assert mutations
    tag_repo.close(); tasks.close()


def test_quick_add_bulk_changes_and_renaming_active_search_filter(tmp_path):
    from contextlib import closing
    from planner_desktop.viewmodels.search_viewmodel import SearchViewModel

    path = tmp_path / "desktop.db"
    with (closing(SQLiteTaskRepository(path)) as tasks,
          closing(SQLiteTagRepository(path)) as tag_repo,
          closing(CalendarSyncStore(path)) as queue):
        tags = TagService(tag_repo, tasks)
        service = DesktopTaskService(tasks, tag_service=tags, calendar_queue=queue)
        today = TodayViewModel(service=service)
        search = SearchViewModel(service)
        settings = SettingsViewModel(service, tag_service=tags, connection_checker=lambda: None)
        today.tasksMutated.connect(search.invalidate)
        settings.tagNameChanged.connect(search.onTagRenamed)
        settings.tasksMutated.connect(search.invalidate)

        first = today.createTag("  Работа  ")["id"]
        assert today.createTag("рАбоТА")["id"] == first
        second = today.createTag("Срочно")["id"]
        assert today.addQuick("Подготовить расчёт", 1, [first])
        assert today.addQuick("Отправить расчёт", 0, [first, first])
        assert today.addQuick("Прогулка", 0)
        search.setQuery("прогулка")
        search.setStatusFilter("completed")
        search.openForTag("Работа")
        assert search.resultCount == 2 and not search.query
        search.selectAllVisible()
        assert search.bulkAddTag(second)["affected"] == 2
        search.toggleTagFilter("срочно")
        assert search.resultCount == 2
        assert not settings.renameTag(first, "Срочно")
        assert settings.renameTag(first, "Мой  проект")
        assert search.tagFilters == ["Мой  проект", "Срочно"]
        assert search.resultCount == 2
        assert all(row["tags"] == ["Мой  проект", "Срочно"] for row in search.results)
        search.selectAllVisible()
        assert search.bulkRemoveTag(second)["affected"] == 2
        assert search.resultCount == 0
        assert settings.deleteTag(second)
        assert search.tagFilters == ["Мой  проект"] and search.resultCount == 2
        assert not today.addQuick("Просроченный черновик", 0, [second])
        assert len(tasks.list_all()) == 3
        assert queue.list_due_ops() == []

    with closing(SQLiteTaskRepository(path)) as reopened:
        assert [t.tags for t in reopened.list_all()] == [("Мой  проект",), ("Мой  проект",), ()]


def test_calendar_week_reuses_tasks_and_tracks_tag_writes_from_another_connection(tmp_path):
    from contextlib import closing
    from planner_desktop.viewmodels.calendar_viewmodel import CalendarViewModel

    path = tmp_path / "desktop.db"
    with closing(SQLiteTaskRepository(path)) as tasks, closing(SQLiteTagRepository(path)) as tag_repo:
        tags = TagService(tag_repo, tasks)
        first = tags.create("Команда")
        monday = datetime(2026, 12, 28)
        event = tasks.add(Task(title="Переезд", start=monday - timedelta(hours=1),
                               end=monday + timedelta(hours=10)))
        vm = CalendarViewModel(repository=tasks, now_provider=lambda: monday)
        # A task that starts in the previous week must survive SQL prefiltering.
        tags.set_task_tags(event.uid, [first.id])
        queries = []
        tasks._connection.set_trace_callback(queries.append)
        assert vm.visibleDates[0]["taskCount"] == 1
        assert vm.gridDays and vm.weekDays
        assert vm.selectedDayTasks[0]["tags"] == ["Команда"]
        assert len([q for q in queries if "SELECT tasks.*" in q]) == 1
        tags.rename(first.id, "Выезд")
        assert vm.selectedDayTasks[0]["tags"] == ["Выезд"]
        queries.clear()
        signals = []
        vm.gridChanged.connect(lambda: signals.append("grid"))
        vm.clockChanged.connect(lambda: signals.append("clock"))
        vm.refreshCurrentTime()
        assert signals == ["clock"]
        assert not queries
        vm.nextWeek()
        assert vm.gridDays and vm.visibleDates[0]["taskCount"] == 0
        assert len([q for q in queries if "SELECT tasks.*" in q]) == 1
