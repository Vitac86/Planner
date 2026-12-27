"""ViewModel страницы «Сегодня».

Правила валидации живут в domain/commands.py; здесь только адаптация
под QML: свойства-списки словарей, сигналы об изменениях и слоты.
QObject можно создавать без QApplication, поэтому тесты гоняют этот
класс без какого-либо окна.

Общие действия над задачами (редактор, удаление, снуз, выбор задачи,
busy-защита, тосты) — в базе TaskActionsViewModel; здесь остаются только
специфичные для «Сегодня» вещи: Quick Add, ежедневный чек-лист и
статистика шапки.

Сигналы:

- tasksChanged — данные списков/статистики устарели, QML перечитает свойства;
- tasksMutated (база) — эта ViewModel сама изменила задачи; MainWindow
  подписывает на него refresh() других ViewModel-ей, чтобы страницы
  не расходились. refresh() эмитит только tasksChanged, поэтому петля
  исключена;
- toastMessage/toastError (база) — всплывашки успеха/ошибки.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Callable, Dict, List

from PySide6.QtCore import Property, Signal, Slot

from planner_desktop.domain.commands import (
    QuickAddCommand,
    execute_quick_add,
    normalize_priority,
)
from planner_desktop.domain.quick_parse import parse_natural
from planner_desktop.repositories import TaskRepository
from planner_desktop.repositories.daily_task_repository import (
    InMemoryDailyTaskRepository,
)
from planner_desktop.repositories.fake_task_repository import FakeTaskRepository
from planner_desktop.usecases.daily_task_service import DailyTaskService
from planner_desktop.usecases.task_service import DesktopTaskService
from planner_desktop.viewmodels.task_actions import TaskActionsViewModel
from planner_desktop.viewmodels.day_plan import DayPlan, FILTERS, GROUPS

_MONTHS_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]
_WEEKDAYS = [
    "понедельник", "вторник", "среда", "четверг",
    "пятница", "суббота", "воскресенье",
]


def _header_date_text(day: date) -> str:
    return (
        f"{_WEEKDAYS[day.weekday()]}, {day.day} "
        f"{_MONTHS_GENITIVE[day.month - 1]} {day.year}"
    )


class TodayViewModel(TaskActionsViewModel):
    tasksChanged = Signal()
    agendaChanged = Signal()
    dailyChanged = Signal()
    progressChanged = Signal()
    dailyMutated = Signal()
    errorChanged = Signal()

    def __init__(self, repository: TaskRepository | None = None,
                 parent=None,
                 service: DesktopTaskService | None = None,
                 daily_service: DailyTaskService | None = None,
                 default_duration_provider: Callable[[], int] | None = None,
                 **kwargs) -> None:
        """CRUD идёт через DesktopTaskService: он же ставит Calendar-операции
        в очередь, когда сервис создан с CalendarSyncStore (см. main_window).
        Старый вызов TodayViewModel(repository) работает как раньше —
        сервис без очереди собирается автоматически.

        Ежедневные задачи — через DailyTaskService (общий с DailyTasksViewModel
        в MainWindow). Без явного daily_service поднимается in-memory сервис,
        поэтому старые вызовы TodayViewModel(repository) не ломаются."""
        if service is None:
            service = DesktopTaskService(repository or FakeTaskRepository())
        super().__init__(service, parent, **kwargs)
        self._repository = self._service.repository
        self._daily = daily_service or DailyTaskService(InMemoryDailyTaskRepository())
        self._default_duration = default_duration_provider or (lambda: 60)
        self._error = ""
        self._mode = "all"
        self._priority_first = False
        self._collapsed = {"tomorrow"}
        self._overdue_touched = False
        self.dailyChanged.connect(self.progressChanged.emit)
        self.tasksChanged.connect(self.progressChanged.emit)
        self._ensure_today(notify=False)
        self._reload_plan()

    def _reload_plan(self) -> None:
        day = self._now().date()
        candidates = getattr(self._repository, "agenda_candidates", None)
        tasks = candidates(day) if candidates else self._repository.list_all()
        self._plan = DayPlan(tasks, day, self._service.pending_task_uids())
        # An initial Calendar import can contain years of old meetings.
        if not self._overdue_touched:
            if len(self._plan.groups["overdue"]) > 3:
                self._collapsed.add("overdue")
            else:
                self._collapsed.discard("overdue")
        self._build_sections()

    def _build_sections(self) -> None:
        self._sections = self._plan.sections(self._mode, self._priority_first, self._collapsed)
        self._visible_ids = [row["uid"] for section in self._sections for row in section["rows"]]

    def _refresh_agenda(self) -> None:
        self._build_sections()
        self._prune_selection()
        self.agendaChanged.emit()

    @Property("QVariantList", notify=agendaChanged)
    def agenda(self) -> list[dict]:
        return self._sections

    @Property(str, notify=agendaChanged)
    def agendaFilter(self) -> str:
        return self._mode

    @Slot(str)
    def setAgendaFilter(self, mode: str) -> None:
        if mode in FILTERS and self._mode != mode:
            self._mode = mode
            self._refresh_agenda()

    @Property(bool, notify=agendaChanged)
    def priorityFirst(self) -> bool:
        return self._priority_first

    @Slot(bool)
    def setPriorityFirst(self, value: bool) -> None:
        if self._priority_first != value:
            self._priority_first = value
            self._refresh_agenda()

    @Slot(str)
    def toggleSection(self, key: str) -> None:
        if key in GROUPS:
            if key == "overdue":
                self._overdue_touched = True
            self._collapsed.symmetric_difference_update({key})
            self._refresh_agenda()

    def _prune_selection(self) -> None:
        super()._prune_selection()
        # Don't leave Delete or the inspector targeting a hidden row.
        if self._selected_uid and self._selected_uid not in self._visible_ids:
            self._selected_uid = next(iter(self._selection.selected), "")
            self.selectedTaskChanged.emit()

    def _emit_data_changed(self) -> None:
        self._reload_plan()
        self.tasksChanged.emit()
        self.agendaChanged.emit()

    def _ensure_today(self, *, notify: bool = True) -> None:
        """Материализовать экземпляры на сегодня и завтра перед показом.

        Идемпотентно и локально (см. usecases/occurrence_materializer.py);
        mutated эмитится только при реальном создании строк, поэтому петли
        обновлений нет."""
        materializer = getattr(self._service, "materializer", None)
        if materializer is None:
            return
        today = self._now().date()
        result = materializer.ensure_range(today, today + timedelta(days=1))
        if notify and result.created:
            self.tasksMutated.emit()

    @Slot()
    def refresh(self) -> None:
        self._ensure_today()
        super().refresh()
        self.refreshDaily()

    def _visible_task_uids(self) -> List[str]:
        return self._visible_ids

    # ---- свойства для QML -------------------------------------------------

    @Property(str, notify=tasksChanged)
    def headerDateText(self) -> str:
        return _header_date_text(self._now().date())

    @Property("QVariantList", notify=tasksChanged)
    def todayTasks(self) -> List[Dict[str, Any]]:
        return self._plan.rows("today")

    @Property("QVariantList", notify=tasksChanged)
    def undatedTasks(self) -> List[Dict[str, Any]]:
        return self._plan.rows("undated")

    @Property(str, notify=tasksChanged)
    def todayIso(self) -> str:
        return self._plan.day.isoformat()

    @Slot(str, result="QVariantMap")
    def previewQuick(self, text: str) -> dict:
        parsed = parse_natural(text, today=self._now().date())
        return {"title": parsed.title, "date": parsed.date_text,
                "time": parsed.time_text, "allDay": parsed.is_all_day}

    @Property("QVariantList", notify=dailyChanged)
    def dailyTasks(self) -> List[Dict[str, Any]]:
        """Пункты ежедневного чек-листа на сегодня с отметкой выполнения."""
        return [
            {
                "uid": occ.task.uid,
                "title": occ.task.title,
                "timeLabel": occ.task.preferred_time,
                "notes": occ.task.notes,
                "done": occ.done,
            }
            for occ in self._daily.occurrences_for(self._now().date())
        ]

    @Property(int, notify=dailyChanged)
    def dailyTotalCount(self) -> int:
        return len(self._daily.occurrences_for(self._now().date()))

    @Property(int, notify=dailyChanged)
    def dailyDoneCount(self) -> int:
        return sum(
            1 for occ in self._daily.occurrences_for(self._now().date()) if occ.done
        )

    # ---- статистика шапки ---------------------------------------------------

    @Property("QVariantMap", notify=progressChanged)
    def dayProgress(self) -> Dict[str, int]:
        # Calendar overlays are views of this same checklist, never extra tasks.
        checklist = self._daily.occurrences_for(self._now().date())
        done = self.completedTodayCount + sum(occ.done for occ in checklist)
        total = self.todayCount + len(checklist)
        percent = (200 * done + total) // (2 * total) if total else 0
        return {"done": done, "total": total, "percent": percent, "left": total - done}

    @Property(int, notify=tasksChanged)
    def todayCount(self) -> int:
        return len(self._plan.groups["today"])

    @Property(int, notify=tasksChanged)
    def undatedCount(self) -> int:
        return len(self._plan.groups["undated"])

    @Property(int, notify=tasksChanged)
    def completedTodayCount(self) -> int:
        return self._plan.completed

    @Property(int, notify=tasksChanged)
    def pendingSyncCount(self) -> int:
        return self._service.count_pending_ops()

    @Property(bool, constant=True)
    def hasSyncQueue(self) -> bool:
        return self._service.has_sync_queue

    @Property(str, notify=errorChanged)
    def errorMessage(self) -> str:
        return self._error

    # ---- слоты Quick Add ----------------------------------------------------

    @Slot(str, str, bool, bool, str, str, str, result=bool)
    def addTask(self, title: str, notes: str, add_to_calendar: bool,
                is_all_day: bool, date_text: str, time_text: str,
                duration_text: str) -> bool:
        """Quick Add с явными полями (обратная совместимость). Любой
        невалидный ввод даёт False + errorMessage, исключения наружу не
        выпускаются — UI не зависает."""
        return self._create_from_command(QuickAddCommand(
            title=title,
            notes=notes,
            add_to_calendar=add_to_calendar,
            is_all_day=is_all_day,
            date_text=date_text,
            time_text=time_text,
            duration_text=duration_text,
        ))

    @Slot(str, int, result=bool)
    @Slot(str, int, "QVariantList", result=bool)
    def addQuick(self, text: str, priority: int, tag_ids=()) -> bool:
        """Компактный Quick Add с лёгким разбором ввода: «Отчет 15:00»,
        «Позвонить Ивану завтра». Разбор консервативный (см. quick_parse),
        приоритет приходит из компактной строки."""
        parsed = parse_natural(text, today=self._now().date())
        return self._create_from_command(parsed.to_command(), priority=priority, tag_ids=tag_ids)

    @Slot(str, str, int, bool, bool, str, str, str, result=bool)
    @Slot(str, str, int, bool, bool, str, str, str, "QVariantList", result=bool)
    def addTaskDetailed(self, title: str, notes: str, priority: int,
                        add_to_calendar: bool, is_all_day: bool,
                        date_text: str, time_text: str,
                        duration_text: str, tag_ids=()) -> bool:
        """Развёрнутый Quick Add: явные поля расписания + приоритет."""
        return self._create_from_command(
            QuickAddCommand(
                title=title,
                notes=notes,
                add_to_calendar=add_to_calendar,
                is_all_day=is_all_day,
                date_text=date_text,
                time_text=time_text,
                duration_text=duration_text,
            ),
            priority=priority, tag_ids=tag_ids,
        )

    def _create_from_command(self, command: QuickAddCommand,
                             priority: int | None = None, tag_ids=()) -> bool:
        dedupe_key = f"{command!r}\x1f{priority!r}\x1f{tuple(tag_ids)!r}"
        if not self._begin("quickAdd", dedupe_key, dedupe=True):
            return False
        try:
            if (command.add_to_calendar and not command.is_all_day
                    and not command.duration_text.strip()):
                minutes = self._default_duration()
                if type(minutes) is not int or not 5 <= minutes <= 1440:
                    raise ValueError("Длительность новой задачи должна быть от 5 до 1440 минут.")
                command = replace(command, duration_text=str(minutes))
            result = execute_quick_add(command)
            if not result.ok:
                self._set_error(" ".join(result.errors))
                return False
            if priority is not None:
                result.task.priority = normalize_priority(priority)
            if tag_ids:
                tags = self._service.tag_service
                if tags is None:
                    raise ValueError("Сервис тегов недоступен.")
                # The SQLite adapter writes the task and its links in one transaction.
                result.task.tags = tuple(t.name for t in tags.resolve_tag_ids(tag_ids))
            self._service.create_task(result.task)
            if tag_ids and isinstance(self._repository, FakeTaskRepository):
                tags.set_task_tags(result.task.uid, tag_ids)
        except Exception as exc:  # в том числе repository/Calendar queue
            message = f"Не удалось добавить задачу: {exc}"
            self._set_error(message)
            self.toastError.emit(message)
            return False
        finally:
            self._end()

        self._set_error("")
        self._notify_mutation("Задача добавлена")
        return True

    # ---- ежедневные -----------------------------------------------------------

    @Slot(str, result=bool)
    def toggleDaily(self, uid: str) -> bool:
        """Отметить/снять выполнение ежедневной задачи на сегодня."""
        result = self._daily.toggle_completed(uid, self._now().date())
        if result is None:
            return False
        self.dailyChanged.emit()
        self.dailyMutated.emit()
        return True

    @Slot()
    def refreshDaily(self) -> None:
        """Перечитать ежедневные (вызывается после мутаций DailyTasksViewModel)."""
        self.dailyChanged.emit()

    @Slot()
    def clearError(self) -> None:
        self._set_error("")

    # ---- внутреннее -------------------------------------------------------

    def _set_error(self, message: str) -> None:
        if self._error != message:
            self._error = message
            self.errorChanged.emit()

    @property
    def repository(self) -> TaskRepository:
        return self._repository
