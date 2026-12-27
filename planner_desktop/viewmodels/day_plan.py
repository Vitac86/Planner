"""One projection for today's list, its section headers and bulk selection."""
from __future__ import annotations

from datetime import date, time, timedelta
from typing import Iterable

from planner_desktop.domain.task import Task
from planner_desktop.viewmodels.task_rows import task_to_row

GROUPS = ("overdue", "today", "undated", "tomorrow")
FILTERS = ("all", "active", "important", "done")


def _group(task: Task, day: date) -> str | None:
    if task.start is None:
        return "undated"
    start = task.start.date()
    if start == day:
        return "today"
    if start == day + timedelta(days=1):
        return "tomorrow"
    if start > day:
        return None

    # A task spanning midnight is still on the plan, not overdue. Calendar
    # end dates are exclusive, including for multi-day all-day events.
    end = task.end
    if not end and task.duration_minutes:
        end = task.start + timedelta(minutes=task.duration_minutes)
    if end and (end.date() > day or
                (end.date() == day and not task.is_all_day and end.time() != time.min)):
        return "today"
    if task.completed or (task.google_calendar_event_id and not task.track_overdue):
        return None
    return "overdue"


def _order(task: Task, priority_first: bool):
    start = task.start
    return (task.completed, -task.priority if priority_first else 0,
            start.date() if start else date.max, task.is_all_day,
            start.time() if start else None, -task.priority)


class DayPlan:
    def __init__(self, tasks: Iterable[Task], day: date, pending: set[str]):
        self.day = day
        self.groups = {key: [] for key in GROUPS}
        for task in tasks:
            group = _group(task, day)
            if group:
                self.groups[group].append(task)
        self.pending = pending
        self.completed = sum(t.completed for t in self.groups["today"])

    def _matching(self, key: str, mode: str) -> list[Task]:
        tasks = self.groups[key]
        if mode == "active":
            return [task for task in tasks if not task.completed]
        if mode == "done":
            return [task for task in tasks if task.completed]
        if mode == "important":
            return [task for task in tasks if not task.completed and task.priority >= 3]
        return tasks

    def rows(self, key: str, *, mode: str = "all", priority_first: bool = False) -> list[dict]:
        rows = []
        for task in sorted(self._matching(key, mode), key=lambda t: _order(t, priority_first)):
            row = task_to_row(task, self.pending)
            if key == "today" and task.start.date() < self.day:
                row["fromPreviousDay"] = True
            if key == "overdue":
                label = "Вчера" if (self.day - task.start.date()).days == 1 else task.start.strftime("%d.%m.%Y")
                row["timeLabel"] = label if task.is_all_day else label + " · " + task.start.strftime("%H:%M")
            rows.append(row)
        return rows

    def sections(self, mode: str, priority_first: bool, collapsed: set[str]) -> list[dict]:
        sections = []
        for key in GROUPS:
            folded = key in collapsed
            rows = [] if folded else self.rows(key, mode=mode, priority_first=priority_first)
            count = len(self._matching(key, mode)) if folded else len(rows)
            if count:
                sections.append({"key": key, "count": count, "collapsed": folded, "rows": rows})
        return sections
