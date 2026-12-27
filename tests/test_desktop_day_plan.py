from datetime import datetime, timedelta

from planner_desktop.domain.tags import Tag
from planner_desktop.domain.task import Task, utc_now
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.storage.sqlite_task_repository import SQLiteTaskRepository
from planner_desktop.storage.tag_repository import SQLiteTagRepository
from planner_desktop.viewmodels.today_viewmodel import TodayViewModel


DAY = datetime(2026, 12, 31)


def make_vm(*tasks):
    repo = FakeTaskRepository(seed=False)
    for task in tasks:
        repo.add(task)
    return TodayViewModel(repo, now_provider=lambda: DAY)


def names(vm, key):
    return [row["title"] for section in vm.agenda if section["key"] == key
            for row in section["rows"]]


def test_today_keeps_overnight_work_and_excludes_finished_or_deleted_overdue():
    yesterday = DAY - timedelta(days=1)
    vm = make_vm(
        Task(title="Late", start=yesterday, is_all_day=True),
        Task(title="Ends at midnight", start=DAY - timedelta(hours=1), end=DAY),
        Task(title="Overnight", start=DAY - timedelta(minutes=45), duration_minutes=60),
        Task(title="Two days", start=yesterday, is_all_day=True, end=DAY + timedelta(days=1)),
        Task(title="Deleted", start=yesterday, deleted_at=utc_now()),
        Task(title="Done", start=yesterday, completed=True),
        Task(title="Future", start=DAY + timedelta(days=7)),
    )
    assert names(vm, "overdue") == ["Ends at midnight", "Late"]
    assert set(names(vm, "today")) == {"Overnight", "Two days"}
    assert vm.todayCount == 2 and vm.completedTodayCount == 0


def test_hidden_sections_never_enter_shift_range_or_bulk_action():
    vm = make_vm(
        Task(title="Today", uid="a", start=DAY),
        Task(title="Inbox", uid="b"),
        Task(title="Tomorrow", uid="c", start=DAY + timedelta(days=1)),
    )
    assert names(vm, "tomorrow") == []
    vm.toggleSection("tomorrow")
    vm.selectTaskWithModifiers("a", False, False)
    vm.selectTaskWithModifiers("c", False, True)
    assert vm.selectedUids == ["a", "b", "c"]
    vm.toggleSection("tomorrow")
    assert vm.selectedUid in ("a", "b")
    assert vm.bulkComplete()["affected"] == 2
    assert not vm.repository.get_by_uid("c").completed
    vm.setAgendaFilter("active")
    assert not vm.selectedUid and not vm.selectedUids
    assert vm.bulkDelete()["affected"] == 0


def test_sort_filter_and_progress_have_separate_scopes():
    vm = make_vm(
        Task(title="Late", start=DAY.replace(hour=18), priority=3),
        Task(title="Early", start=DAY.replace(hour=8), uid="early"),
        Task(title="Done", start=DAY.replace(hour=7), completed=True),
        Task(title="Backlog", priority=3),
    )
    assert names(vm, "today") == ["Early", "Late", "Done"]
    vm.setPriorityFirst(True)
    assert names(vm, "today") == ["Late", "Early", "Done"]
    vm.selectTask("early")
    vm.setAgendaFilter("important")
    assert vm.selectedUid == ""
    assert names(vm, "today") == ["Late"]
    assert names(vm, "undated") == ["Backlog"]
    vm.setAgendaFilter("done")
    assert names(vm, "today") == ["Done"]
    assert (vm.completedTodayCount, vm.todayCount) == (1, 3)


def test_large_overdue_group_collapses_until_opened_and_move_preserves_time():
    vm = make_vm(*(Task(title=f"Old {i}", uid=str(i), start=DAY.replace(hour=10)
                        - timedelta(days=i), duration_minutes=45) for i in range(1, 6)))
    assert not names(vm, "overdue")
    assert vm.agenda[0]["count"] == 5
    vm.toggleSection("overdue")
    assert vm.applyTaskPreset("1", "today")
    assert len(names(vm, "overdue")) == 4
    assert vm.repository.get_by_uid("1").start == DAY.replace(hour=10)
    assert vm.todayTasks[0]["timeLabel"] == "10:00–10:45"


def test_list_all_reads_tags_in_one_snapshot_without_duplicates(tmp_path):
    db = tmp_path / "tasks.db"
    tasks = SQLiteTaskRepository(db)
    tags = SQLiteTagRepository(db)
    try:
        tagged = tasks.add(Task(title="Tagged"))
        tasks.add(Task(title="Plain"))
        removed = tasks.add(Task(title="Removed"))
        tasks.delete(removed.id)
        tag_ids = [tags.add(Tag(name, name.lower())).id for name in ("Z", "A")]
        tags.set_for_task(tagged.uid, tag_ids, utc_now())
        traced = []
        tasks._connection.set_trace_callback(traced.append)
        assert [(t.title, t.tags) for t in tasks.list_all()] == [
            ("Tagged", ("A", "Z")), ("Plain", ()),
        ]
        assert len(traced) == 1
    finally:
        tags.close()
        tasks.close()
