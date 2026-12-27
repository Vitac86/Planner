"""SQLite-репозиторий ежедневных задач нового десктопа.

Тот же интерфейс, что у InMemoryDailyTaskRepository, поверх той же
изолированной БД (``PlannerDesktop/app_desktop.db``). Как и
:class:`CalendarSyncStore`, открывает собственное соединение к тому же
файлу и вызывает идемпотентный ``create_schema`` — старый ``Planner/app.db``
не открывается никогда, сети и Google API здесь нет.

Удаление ежедневной задачи — тумбстоун (``deleted_at``); отметки
выполнения по датам живут в отдельной таблице ``desktop_daily_completions``.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Set, Union

from planner_desktop.domain.daily_task import DailyTask
from planner_desktop.domain.task import utc_now
from planner_desktop.domain.recurrence import default_timezone_name
from planner_desktop.repositories.daily_task_repository import DailyCompletion
from planner_desktop.storage.paths import ensure_desktop_data_dir, get_desktop_db_path
from planner_desktop.storage.schema import create_schema


def _dt_to_text(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _text_to_dt(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


_DAILY_QUERY = """
    SELECT d.*, c.google_sync, c.show_in_calendar, c.duration_minutes, c.start_date,
           c.revision, c.synced_revision, c.error
    FROM desktop_daily_tasks d LEFT JOIN desktop_daily_calendar c ON d.uid = c.daily_uid
"""


def _row_to_daily(row: sqlite3.Row) -> DailyTask:
    return DailyTask(
        title=row["title"],
        id=row["id"],
        uid=row["uid"],
        notes=row["notes"],
        enabled=bool(row["enabled"]),
        weekdays_mask=row["weekdays_mask"],
        preferred_time=row["preferred_time"],
        created_at=_text_to_dt(row["created_at"]) or utc_now(),
        updated_at=_text_to_dt(row["updated_at"]) or utc_now(),
        deleted_at=_text_to_dt(row["deleted_at"]),
        show_in_calendar=bool(row["show_in_calendar"]),
        google_sync=bool(row["google_sync"]),
        duration_minutes=row["duration_minutes"] or 30,
        calendar_pending=row["revision"] != row["synced_revision"],
        calendar_error=row["error"] or "",
        calendar_start=date.fromisoformat(row["start_date"]) if row["start_date"] else None,
    )


class SQLiteDailyTaskRepository:
    """Ежедневные задачи и отметки выполнения в собственной SQLite-БД."""

    def __init__(self, db_path: Union[Path, str, None] = None) -> None:
        if db_path is None:
            ensure_desktop_data_dir()
            db_path = get_desktop_db_path()
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(self.db_path))
        self._connection.row_factory = sqlite3.Row
        create_schema(self._connection)

    def close(self) -> None:
        self._connection.close()

    # ---- CRUD задач ----------------------------------------------------------

    def _save_calendar(self, task: DailyTask, old: Optional[DailyTask]) -> None:
        def published(item):
            return bool(item and item.google_sync and item.enabled and not item.is_deleted)

        def fields(item):
            return (item.title, item.weekdays_mask, item.preferred_time,
                    item.duration_minutes, item.enabled, item.google_sync,
                    item.show_in_calendar, item.is_deleted)

        if old and fields(task) == fields(old):
            return  # notes and completion state are always local
        if not (task.show_in_calendar or task.google_sync or task.duration_minutes != 30
                or (old and old.calendar_start)):
            return
        changed = published(old) or published(task) or bool(old and old.calendar_pending)
        self._connection.execute(
            """
            INSERT INTO desktop_daily_calendar
                (daily_uid,show_in_calendar,google_sync,duration_minutes,start_date,
                 timezone,synced_revision)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(daily_uid) DO UPDATE SET
                show_in_calendar = excluded.show_in_calendar,
                google_sync = excluded.google_sync,
                duration_minutes = excluded.duration_minutes,
                start_date = CASE WHEN ? THEN excluded.start_date ELSE start_date END,
                timezone = CASE WHEN ? THEN excluded.timezone ELSE timezone END,
                revision = revision + 1,
                synced_revision = CASE WHEN ? THEN synced_revision ELSE revision + 1 END,
                error = ''
            """,
            (task.uid, int(task.show_in_calendar), int(task.google_sync), task.duration_minutes,
             date.today().isoformat(), default_timezone_name(), int(not changed),
             published(task) and not published(old), published(task) and not published(old),
             changed),
        )

    def add(self, task: DailyTask) -> DailyTask:
        with self._connection:
            cursor = self._insert(task)
            self._save_calendar(task, None)
        if task.id is None:
            task.id = cursor.lastrowid
        return task

    def _insert(self, task: DailyTask) -> sqlite3.Cursor:
        return self._connection.execute(
            """
            INSERT INTO desktop_daily_tasks (
                id, uid, title, notes, enabled, weekdays_mask,
                preferred_time, created_at, updated_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.id,
                task.uid,
                task.title,
                task.notes,
                int(task.enabled),
                int(task.weekdays_mask),
                task.preferred_time,
                _dt_to_text(task.created_at),
                _dt_to_text(task.updated_at),
                _dt_to_text(task.deleted_at),
            ),
        )

    def update(self, task: DailyTask) -> DailyTask:
        if task.id is None:
            raise ValueError("Нельзя обновить ежедневную задачу без id — сначала add()")
        original = self.get_by_uid(task.uid)
        if original is None or original.id != task.id or original.is_deleted:
            raise ValueError("Регулярная задача больше недоступна.")
        if not task.is_deleted:
            task.touch()
        with self._connection:
            self._update_row(task)
            self._save_calendar(task, original)
        return task

    def _update_row(self, task: DailyTask) -> None:
        self._connection.execute(
            """
            UPDATE desktop_daily_tasks SET
                uid = ?, title = ?, notes = ?, enabled = ?, weekdays_mask = ?,
                preferred_time = ?, updated_at = ?, deleted_at = ?
            WHERE id = ?
            """,
            (
                task.uid,
                task.title,
                task.notes,
                int(task.enabled),
                int(task.weekdays_mask),
                task.preferred_time,
                _dt_to_text(task.updated_at),
                _dt_to_text(task.deleted_at),
                task.id,
            ),
        )

    def get_by_uid(self, uid: str) -> Optional[DailyTask]:
        row = self._connection.execute(
            _DAILY_QUERY + " WHERE d.uid = ?", (uid,)
        ).fetchone()
        return _row_to_daily(row) if row is not None else None

    def list_all(self) -> List[DailyTask]:
        rows = self._connection.execute(
            _DAILY_QUERY + " WHERE d.deleted_at IS NULL ORDER BY d.id"
        ).fetchall()
        return [_row_to_daily(row) for row in rows]

    def delete(self, uid: str) -> bool:
        task = self.get_by_uid(uid)
        if task is None or task.is_deleted:
            return False
        task.mark_deleted()
        self.update(task)
        return True

    def exceptions_for(self, day: date) -> dict[str, Optional[dict]]:
        """Only the current opt-in publication can override a checklist day."""
        rows = self._connection.execute("""
            SELECT e.daily_uid, e.cancelled, e.title, e.preferred_time, e.duration_minutes
              FROM desktop_daily_calendar_exceptions e
              JOIN desktop_daily_calendar c ON c.daily_uid=e.daily_uid AND c.remote_id=e.remote_id
              JOIN desktop_daily_tasks d ON d.uid=e.daily_uid
             WHERE e.original_day=? AND c.google_sync AND d.enabled AND d.deleted_at IS NULL
        """, (day.isoformat(),))
        return {
            row["daily_uid"]: None if row["cancelled"] else {
                key: row[key] for key in ("title", "preferred_time", "duration_minutes")
            }
            for row in rows
        }

    # ---- отметки выполнения по датам -----------------------------------------

    def set_completed(self, uid: str, day: date, completed: bool) -> None:
        stamp = day.isoformat()
        if completed:
            self._connection.execute(
                """
                INSERT INTO desktop_daily_completions (daily_uid, done_date, completed_at)
                VALUES (?, ?, ?)
                ON CONFLICT(daily_uid, done_date) DO UPDATE SET
                    completed_at = excluded.completed_at
                """,
                (uid, stamp, _dt_to_text(utc_now())),
            )
        else:
            self._connection.execute(
                "DELETE FROM desktop_daily_completions WHERE daily_uid = ? AND done_date = ?",
                (uid, stamp),
            )
        self._connection.commit()

    def is_completed(self, uid: str, day: date) -> bool:
        row = self._connection.execute(
            "SELECT 1 FROM desktop_daily_completions "
            "WHERE daily_uid = ? AND done_date = ? LIMIT 1",
            (uid, day.isoformat()),
        ).fetchone()
        return row is not None

    def completed_uids_for(self, day: date) -> Set[str]:
        rows = self._connection.execute(
            "SELECT daily_uid FROM desktop_daily_completions WHERE done_date = ?",
            (day.isoformat(),),
        ).fetchall()
        return {row["daily_uid"] for row in rows}

    def all_completions(
        self, since: Optional[date] = None
    ) -> List[DailyCompletion]:
        """Все отметки выполнения (для «Истории»), новые сверху. since —
        нижняя граница по done_date включительно."""
        if since is not None:
            rows = self._connection.execute(
                "SELECT daily_uid, done_date, completed_at "
                "FROM desktop_daily_completions WHERE done_date >= ? "
                "ORDER BY done_date DESC, completed_at DESC",
                (since.isoformat(),),
            ).fetchall()
        else:
            rows = self._connection.execute(
                "SELECT daily_uid, done_date, completed_at "
                "FROM desktop_daily_completions "
                "ORDER BY done_date DESC, completed_at DESC"
            ).fetchall()
        return [
            DailyCompletion(
                daily_uid=row["daily_uid"],
                done_date=date.fromisoformat(row["done_date"]),
                completed_at=_text_to_dt(row["completed_at"]),
            )
            for row in rows
        ]
