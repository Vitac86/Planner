"""Today's progress counts scheduled tasks and checklist occurrences once."""
from contextlib import closing
from datetime import datetime, timedelta
import sqlite3

from planner_desktop.domain.calendar_layout import CalendarGridConfig
from planner_desktop.domain.daily_task import WEEKDAYS_ONLY_MASK
from planner_desktop.domain.task import Task
from planner_desktop.repositories.daily_task_repository import InMemoryDailyTaskRepository
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.storage.schema import CREATE_DAILY_COMPLETIONS_TABLE, CREATE_DAILY_TASKS_TABLE
from planner_desktop.storage.sqlite_daily_task_repository import SQLiteDailyTaskRepository
from planner_desktop.usecases.daily_task_service import DailyTaskService
from planner_desktop.viewmodels.calendar_viewmodel import CalendarViewModel
from planner_desktop.viewmodels.today_viewmodel import TodayViewModel


TUESDAY = datetime(2026, 7, 14, 8)
WEDNESDAY = TUESDAY + timedelta(days=1)


def test_two_completed_regular_items_are_100_percent_despite_two_undated_tasks():
    tasks = FakeTaskRepository(seed=False)
    tasks.add(Task(title="Позвонить"))
    tasks.add(Task(title="Забрать документы"))
    regular = DailyTaskService(InMemoryDailyTaskRepository())
    limits = regular.create("Лимиты", weekdays_mask=WEEKDAYS_ONLY_MASK).task
    placement = regular.create("Размещение").task
    regular.create("Корт созвон", weekdays_mask=1 << 2, preferred_time="11:00")
    regular.create("Пауза", enabled=False)
    vm = TodayViewModel(tasks, daily_service=regular, now_provider=lambda: TUESDAY)
    changes = []
    vm.progressChanged.connect(lambda: changes.append(vm.dayProgress))
    assert vm.todayCount == 0 and vm.undatedCount == 2
    assert vm.toggleDaily(limits.uid) and vm.toggleDaily(placement.uid)
    assert [change["percent"] for change in changes] == [50, 100]
    for mode in ("active", "important", "done", "all"):
        vm.setAgendaFilter(mode)
        assert vm.dayProgress == {"done": 2, "total": 2, "percent": 100, "left": 0}
    vm.toggleSection("undated")
    assert vm.toggleDaily(limits.uid)
    assert vm.dayProgress == {"done": 1, "total": 2, "percent": 50, "left": 1}


def test_day_rollover_applies_weekday_mask_and_keeps_checkmarks_on_the_original_date():
    now = TUESDAY
    regular = DailyTaskService(InMemoryDailyTaskRepository())
    recurring = regular.create("Будни", weekdays_mask=WEEKDAYS_ONLY_MASK).task
    call = regular.create("Только среда", weekdays_mask=1 << 2, preferred_time="11:00",
                          show_in_calendar=True).task
    tasks = FakeTaskRepository(seed=False)
    tasks.add(Task(title="Просрочено", start=TUESDAY - timedelta(days=1)))
    tasks.add(Task(title="Встреча в среду", start=WEDNESDAY, completed=True))
    vm = TodayViewModel(tasks, daily_service=regular, now_provider=lambda: now)
    assert vm.toggleDaily(recurring.uid)
    assert vm.dayProgress == {"done": 1, "total": 1, "percent": 100, "left": 0}
    now = WEDNESDAY
    vm.refresh()
    assert vm.dayProgress == {"done": 1, "total": 3, "percent": 33, "left": 2}
    assert vm.toggleDaily(call.uid)
    assert vm.dayProgress == {"done": 2, "total": 3, "percent": 67, "left": 1}
    now += timedelta(days=1)
    vm.refresh()
    assert vm.dayProgress == {"done": 0, "total": 1, "percent": 0, "left": 1}
    assert regular.is_completed(call.uid, WEDNESDAY.date())
    assert regular.is_completed(recurring.uid, TUESDAY.date())
    regular.set_enabled(recurring.uid, False)
    vm.refreshDaily()
    assert vm.dayProgress == {"done": 0, "total": 0, "percent": 0, "left": 0}


def test_regular_calendar_projection_does_not_double_count_or_mark_another_day():
    tasks = FakeTaskRepository(seed=False)
    meeting = tasks.add(Task(title="Клиент", start=WEDNESDAY, duration_minutes=60))
    regular = DailyTaskService(InMemoryDailyTaskRepository())
    exercise = regular.create("Зарядка", preferred_time="9:00", show_in_calendar=True).task
    overnight = regular.create("Ночной звонок", preferred_time="23:45", duration_minutes=60,
                               show_in_calendar=True).task
    today = TodayViewModel(tasks, daily_service=regular, now_provider=lambda: WEDNESDAY)
    calendar = CalendarViewModel(tasks, daily_service=regular, now_provider=lambda: WEDNESDAY,
                                 grid_config=CalendarGridConfig(0, 24))
    calendar.dailyMutated.connect(today.refreshDaily)
    today.dailyMutated.connect(calendar.refreshDaily)
    # Wednesday includes the end of Tuesday's call as well as its own evening call.
    assert len(calendar.gridDays[2]["timedEvents"]) == 4
    assert calendar.selectedTaskTotal == 1 and calendar.selectedDailyCount == 2
    assert today.dayProgress == {"done": 0, "total": 3, "percent": 0, "left": 3}
    calendar.selectDay(1)
    assert calendar.toggleDailyCompleted(overnight.uid)
    assert today.dayProgress["done"] == 0
    calendar.selectDay(2)
    assert calendar.toggleDailyCompleted(exercise.uid)
    assert today.dayProgress["percent"] == 33
    today.setAgendaFilter("important")
    assert today.toggleCompleted(meeting.uid)
    assert today.dayProgress["percent"] == 67
    assert today.toggleDaily(overnight.uid)
    assert today.dayProgress == {"done": 3, "total": 3, "percent": 100, "left": 0}
    assert [task.uid for task in tasks.all()] == [meeting.uid]


def test_legacy_checklist_survives_opening_profile_without_daily_calendar(tmp_path):
    path = tmp_path / "app_desktop.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA user_version = 13")
        db.execute(CREATE_DAILY_TASKS_TABLE)
        db.execute(CREATE_DAILY_COMPLETIONS_TABLE)
        stamp = WEDNESDAY.isoformat()
        db.execute("""INSERT INTO desktop_daily_tasks
                   (uid, title, notes, weekdays_mask, preferred_time, created_at, updated_at)
                   VALUES ('legacy', 'Корт', 'Архив', 4, '11:00', ?, ?)""", (stamp, stamp))
        db.execute("INSERT INTO desktop_daily_completions VALUES ('legacy', ?, ?)",
                   (WEDNESDAY.date().isoformat(), stamp))
    with closing(SQLiteDailyTaskRepository(path)) as repository:
        regular = DailyTaskService(repository)
        item = regular.get("legacy")
        assert item.notes == "Архив" and item.duration_minutes == 30
        assert not item.show_in_calendar and not item.google_sync and not item.calendar_pending
        tasks = FakeTaskRepository(seed=False)
        today = TodayViewModel(tasks, daily_service=regular, now_provider=lambda: WEDNESDAY)
        calendar = CalendarViewModel(tasks, daily_service=regular, now_provider=lambda: WEDNESDAY)
        assert today.dayProgress == {"done": 1, "total": 1, "percent": 100, "left": 0}
        assert not calendar.gridDays[2]["timedEvents"]
        assert regular.edit(item.uid, item.title, notes=item.notes, preferred_time=item.preferred_time,
                            show_in_calendar=True).ok
    with closing(SQLiteDailyTaskRepository(path)) as repository:
        item = repository.get_by_uid("legacy")
        assert item.show_in_calendar and not item.google_sync and not item.calendar_pending
        assert item.weekdays_mask == 4 and item.preferred_time == "11:00"
        assert repository.is_completed(item.uid, WEDNESDAY.date())
        assert not repository.is_completed(item.uid, TUESDAY.date())
