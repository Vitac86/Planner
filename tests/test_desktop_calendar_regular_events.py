"""Read-only daily occurrences in the local calendar and free-time search."""
from datetime import date, datetime, timedelta

from planner_desktop.domain.calendar_layout import CalendarGridConfig
from planner_desktop.domain.task import Task
from planner_desktop.repositories.daily_task_repository import InMemoryDailyTaskRepository
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.usecases.daily_task_service import DailyTaskService
from planner_desktop.viewmodels.calendar_viewmodel import CalendarViewModel


MONDAY = datetime(2026, 7, 13)


def calendar(start_hour=6):
    daily = DailyTaskService(InMemoryDailyTaskRepository())
    vm = CalendarViewModel(
        repository=FakeTaskRepository(seed=False),
        daily_service=daily,
        now_provider=lambda: MONDAY,
        grid_config=CalendarGridConfig(start_hour, 24),
    )
    return vm, daily


def test_regular_events_use_weekday_mask_and_share_overlap_layout_only():
    vm, daily = calendar()
    exercise = daily.create("Зарядка", preferred_time="9:00", weekdays_mask=0b101,
                            show_in_calendar=True).task
    daily.create("Почта", preferred_time="11:00", duration_minutes=45,
                 weekdays_mask=1, show_in_calendar=True)
    daily.create("Только список", preferred_time="10:00")
    daily.create("Пауза", enabled=False, show_in_calendar=True)
    reminder = daily.create("Полить цветы", weekdays_mask=1, show_in_calendar=True).task
    meeting = vm.service.create_task(Task(
        title="Встреча", start=MONDAY.replace(hour=9, minute=15), duration_minutes=60,
    ))
    rows = vm.gridDays
    early, normal, late = rows[0]["timedEvents"]
    assert early["dailyUid"] == exercise.uid
    assert early["gridTimeLabel"] == "09:00–09:30"
    assert normal["uid"] == meeting.uid
    assert early["overlapColumnCount"] == normal["overlapColumnCount"] == 2
    assert late["gridTimeLabel"] == "11:00–11:45"
    assert [event["dailyUid"] for event in rows[0]["allDayEvents"]] == [reminder.uid]
    assert not rows[1]["timedEvents"] and not rows[1]["allDayEvents"]
    assert rows[2]["timedEvents"][0]["dailyUid"] == exercise.uid
    assert rows[2]["timedEvents"][0]["uid"] != early["uid"]
    assert vm.selectedDailyCount == 4
    assert vm.selectedTaskTotal == vm.selectedActiveCount == vm.visibleDates[0]["taskCount"] == 1
    assert [row["uid"] for row in vm.selectedDayTasks] == [meeting.uid]
    assert [task.uid for task in vm.repository.all()] == [meeting.uid]
    vm.selectNextEvent()
    assert vm.selectedUid == meeting.uid
    assert not vm.beginDrag(early["uid"], "timed_grid")
    assert not vm.beginResize(early["uid"], "end")


def test_free_time_combines_regular_and_ordinary_intervals_in_order():
    vm, daily = calendar()
    daily.create("Весь день", show_in_calendar=True)
    daily.create("Только список", preferred_time="6:00", duration_minutes=420)
    daily.create("Отключено", preferred_time="6:00", enabled=False, show_in_calendar=True)
    assert vm.suggestFreeTime() == "06:00"
    daily.create("Разминка", preferred_time="6:30", duration_minutes=40, show_in_calendar=True)
    vm.service.create_task(Task(
        title="Встреча", start=MONDAY.replace(hour=7), duration_minutes=75,
    ))
    daily.create("Почта", preferred_time="08:10", duration_minutes=25, show_in_calendar=True)
    daily.create("Звонок", preferred_time="09:45", show_in_calendar=True)
    vm.setFilter("completed")
    assert vm.suggestFreeTime() == "08:45"


def test_previous_day_spillover_remembers_original_completion_date():
    vm, daily = calendar(start_hour=0)
    night = daily.create("Ночная смена", preferred_time="23:45", duration_minutes=61,
                         weekdays_mask=1 << 6, show_in_calendar=True).task
    for mode in ("day", "week", "work_week"):
        vm.setDisplayMode(mode)
        segment, = vm.gridDays[0]["timedEvents"]
        assert segment["gridTimeLabel"] == "00:00–00:46"
        assert segment["dailyDate"] == "2026-07-12"
        assert segment["dateText"] == "2026-07-13"
        assert not segment["completed"]
        assert vm.suggestFreeTime() == "01:00"
    vm.selectDailyDate(segment["dailyDate"])
    assert vm.displayMode == "week" and vm.filterMode == "daily"
    assert vm.selectedDateText == "2026-07-12"
    changes = []
    vm.gridChanged.connect(lambda: changes.append(True))
    assert vm.toggleDailyCompleted(segment["dailyUid"])
    assert changes and vm.gridDays[6]["timedEvents"][0]["completed"]
    assert daily.is_completed(night.uid, date(2026, 7, 12))
    assert not daily.is_completed(night.uid, MONDAY.date())
    vm.nextWeek()
    assert vm.gridDays[0]["timedEvents"][0]["completed"]
    assert not vm.gridDays[6]["timedEvents"][0]["completed"]
    assert vm.repository.all() == []


def test_refresh_daily_reloads_changed_times_and_completion_without_task_writes():
    vm, daily = calendar()
    task = daily.create("Ходьба", preferred_time="08:00", show_in_calendar=True).task
    assert vm.gridDays[0]["timedEvents"][0]["gridTimeLabel"] == "08:00–08:30"
    daily.set_completed(task.uid, (MONDAY + timedelta(days=1)).date(), True)
    daily.edit(task.uid, task.title, preferred_time="8:30")
    changes = []
    vm.gridChanged.connect(lambda: changes.append(True))
    vm.refreshDaily()
    assert changes
    monday, tuesday = vm.gridDays[:2]
    assert monday["timedEvents"][0]["gridTimeLabel"] == "08:30–09:00"
    assert not monday["timedEvents"][0]["completed"]
    assert tuesday["timedEvents"][0]["completed"]
    daily.delete(task.uid)
    vm.refreshDaily()
    assert not any(day["timedEvents"] for day in vm.gridDays)
    assert vm.repository.all() == []
