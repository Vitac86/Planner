"""SQLite-репозиторий задач нового десктопа (экспериментальный).

Тот же интерфейс, что у FakeTaskRepository, плюс полный CRUD:
list_all/list_today/list_undated/add/update/get/delete/complete.
Удаление — всегда тумбстоун (``deleted_at``), запись физически остаётся,
чтобы будущая синхронизация могла допушить delete в Google Calendar.

Изоляция от старого приложения:
- по умолчанию БД лежит в ``<user data dir>/PlannerDesktop/app_desktop.db``
  (см. paths.py), старый ``Planner/app.db`` не открывается никогда;
- ничего из ``models/``, ``storage/``, ``services/``, ``core/`` старого
  кода не импортируется;
- никакой Google-синхронизации и сетевых вызовов здесь нет.

Для тестов путь к БД передаётся явно (tmp_path).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import List, Optional, Union

from planner_desktop.domain.task import Task, utc_now
from planner_desktop.domain.task_undo import GOOGLE_LINK_FIELDS, UNDO_FIELDS, prepare_task_undo
from planner_desktop.domain.tags import normalized_tag_name
from planner_desktop.storage.paths import ensure_desktop_data_dir, get_desktop_db_path
from planner_desktop.storage.schema import create_schema


def _dt_to_text(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _text_to_dt(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def _row_to_task(row: sqlite3.Row, tags=()) -> Task:
    return Task(
        title=row["title"],
        id=row["id"],
        uid=row["uid"],
        notes=row["notes"],
        tags=tuple(tags),
        start=_text_to_dt(row["start"]),
        end=_text_to_dt(row["end"]),
        duration_minutes=row["duration_minutes"],
        is_all_day=bool(row["is_all_day"]),
        priority=row["priority"],
        completed=bool(row["completed"]),
        completed_at=_text_to_dt(row["completed_at"]),
        google_calendar_event_id=row["google_calendar_event_id"],
        google_calendar_etag=row["google_calendar_etag"],
        google_calendar_recurring_event_id=row["google_calendar_recurring_event_id"],
        google_calendar_original_start=_text_to_dt(row["google_calendar_original_start"]),
        series_uid=row["series_uid"],
        occurrence_key=row["occurrence_key"],
        series_revision=row["series_revision"],
        is_series_exception=bool(row["is_series_exception"]),
        updated_at=_text_to_dt(row["updated_at"]) or utc_now(),
        deleted_at=_text_to_dt(row["deleted_at"]),
        track_overdue=bool(row["track_overdue"]),
    )


class SQLiteTaskRepository:
    """Хранит задачи в собственной SQLite-БД нового десктопа."""

    def __init__(self, db_path: Union[Path, str, None] = None) -> None:
        if db_path is None:
            # Явный запрос на создание каталога — только здесь, при старте
            # приложения с путём по умолчанию.
            ensure_desktop_data_dir()
            db_path = get_desktop_db_path()
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(self.db_path))
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        create_schema(self._connection)
        # Тот же фиксированный чек-лист, что и у FakeTaskRepository:
        # состояние галочек живёт в ViewModel, в БД не пишется.
        self.daily_titles: List[str] = [
            "Зарядка",
            "Разбор почты",
            "Итоги дня",
        ]

    def close(self) -> None:
        self._connection.close()

    # ---- CRUD ---------------------------------------------------------------

    def add(self, task: Task) -> Task:
        try:
            cursor = self._connection.execute(
                """
            INSERT INTO tasks (
                id, uid, title, notes, start, "end", duration_minutes,
                is_all_day, priority, completed, completed_at,
                google_calendar_event_id, google_calendar_etag,
                google_calendar_recurring_event_id, google_calendar_original_start,
                series_uid, occurrence_key, series_revision, is_series_exception,
                updated_at, deleted_at, track_overdue
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                task.id,
                task.uid,
                task.title,
                task.notes,
                _dt_to_text(task.start),
                _dt_to_text(task.end),
                task.duration_minutes,
                int(task.is_all_day),
                task.priority,
                int(task.completed),
                _dt_to_text(task.completed_at),
                task.google_calendar_event_id,
                task.google_calendar_etag,
                task.google_calendar_recurring_event_id,
                _dt_to_text(task.google_calendar_original_start),
                task.series_uid,
                task.occurrence_key,
                task.series_revision,
                int(task.is_series_exception),
                _dt_to_text(task.updated_at),
                _dt_to_text(task.deleted_at),
                int(task.track_overdue),
                ),
            )
            for tag_name in task.tags:
                row = self._connection.execute(
                    "SELECT id FROM tags WHERE normalized_name = ?",
                    (normalized_tag_name(tag_name),),
                ).fetchone()
                if row is None:
                    raise ValueError(f"Неизвестный тег: {tag_name}")
                self._connection.execute(
                    "INSERT OR IGNORE INTO task_tags "
                    "(task_uid, tag_id, created_at) VALUES (?, ?, ?)",
                    (task.uid, row["id"], _dt_to_text(task.updated_at)),
                )
            self._connection.commit()
        except Exception:
            self._connection.rollback()
            raise
        if task.id is None:
            task.id = cursor.lastrowid
        return task

    def set_track_overdue(self, uid: str, enabled: bool) -> bool:
        """Local presentation preference. Do not change the Calendar revision."""
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE tasks SET track_overdue = ? WHERE uid = ? AND deleted_at IS NULL",
                (int(enabled), uid),
            )
            return cursor.rowcount > 0

    def update(self, task: Task) -> Task:
        """Перезаписывает задачу целиком и обновляет updated_at."""
        if task.id is None:
            raise ValueError("Нельзя обновить задачу без id — сначала add()")
        task.touch()
        self._connection.execute(
            """
            UPDATE tasks SET
                uid = ?, title = ?, notes = ?, start = ?, "end" = ?,
                duration_minutes = ?, is_all_day = ?, priority = ?, completed = ?,
                completed_at = ?,
                google_calendar_event_id = ?, google_calendar_etag = ?,
                google_calendar_recurring_event_id = ?,
                google_calendar_original_start = ?,
                series_uid = ?, occurrence_key = ?, series_revision = ?,
                is_series_exception = ?,
                updated_at = ?, deleted_at = ?
            WHERE id = ?
            """,
            (
                task.uid,
                task.title,
                task.notes,
                _dt_to_text(task.start),
                _dt_to_text(task.end),
                task.duration_minutes,
                int(task.is_all_day),
                task.priority,
                int(task.completed),
                _dt_to_text(task.completed_at),
                task.google_calendar_event_id,
                task.google_calendar_etag,
                task.google_calendar_recurring_event_id,
                _dt_to_text(task.google_calendar_original_start),
                task.series_uid,
                task.occurrence_key,
                task.series_revision,
                int(task.is_series_exception),
                _dt_to_text(task.updated_at),
                _dt_to_text(task.deleted_at),
                task.id,
            ),
        )
        self._connection.commit()
        return task

    def update_local(self, task: Task) -> Task:
        """Save user edits while retaining a binding received during editing.

        Hold the write lock from reading metadata through the ordinary update;
        a background insert/patch reply cannot slip between these two writes.
        Unschedule explicitly clears the binding and therefore bypasses merge.
        """
        with self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            current = self.get_by_uid(task.uid)
            if (task.start is not None and current is not None
                    and current.google_calendar_event_id is not None):
                task.google_calendar_event_id = current.google_calendar_event_id
                task.google_calendar_etag = current.google_calendar_etag
                task.google_calendar_recurring_event_id = current.google_calendar_recurring_event_id
                task.google_calendar_original_start = current.google_calendar_original_start
            return self.update(task)

    def update_local_fields(
        self, uid: str, *, priority: Optional[int] = None,
        completed: Optional[bool] = None,
    ) -> Optional[Task]:
        """Change only Planner fields; preserve the Calendar payload/version.

        A remote pull may finish after an editor read its Task. Updating these
        columns directly keeps the pulled title, schedule and tombstone intact.
        Local completion/priority must not invalidate a pending pull's CAS or
        make an old Calendar payload win the next timestamp comparison.
        """
        assignments, values = [], []
        if priority is not None:
            assignments.append("priority = ?")
            values.append(priority)
        if completed is not None:
            assignments.extend([
                "completed_at = CASE WHEN ? = 0 THEN NULL "
                "WHEN completed = 0 THEN ? ELSE completed_at END",
                "completed = ?",
            ])
            values.extend([int(completed), _dt_to_text(utc_now()), int(completed)])
        with self._connection:
            if assignments:
                cursor = self._connection.execute(
                    "UPDATE tasks SET " + ", ".join(assignments)
                    + " WHERE uid = ? AND deleted_at IS NULL",
                    (*values, uid),
                )
                if cursor.rowcount == 0:
                    return None
            current = self.get_by_uid(uid)
            return current if current is not None and not current.is_deleted else None

    def detach_calendar_task(self, task: Task) -> tuple[Task, Optional[str]]:
        """Clear the binding and return the event actually detached under lock."""
        with self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            current = self.get_by_uid(task.uid)
            event_id = current.google_calendar_event_id if current is not None else None
            task.google_calendar_event_id = None
            task.google_calendar_etag = None
            task.google_calendar_recurring_event_id = None
            task.google_calendar_original_start = None
            return self.update(task), event_id

    def apply_undo(
        self, expected: Task, previous: Optional[Task], *, sync_enabled: bool = False,
    ) -> Task:
        """Compare, invert and queue in one transaction, excluding remote IO.

        In-flight workers retain only old operation ids. Undelete never reuses
        an event whose deletion may already have reached Google.
        """
        with self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            current = self.get_by_uid(expected.uid)
            target, calendar_changed, cleanup_id = prepare_task_undo(current, expected, previous)
            tag_ids = []
            for name in target.tags:
                row = self._connection.execute(
                    "SELECT id FROM tags WHERE normalized_name = ?",
                    (normalized_tag_name(name),),
                ).fetchone()
                if row is None:
                    raise ValueError(f"Тег «{name}» больше не существует; отмена не применена.")
                tag_ids.append(row["id"])
            columns = [name for name in UNDO_FIELDS if name != "tags"]
            columns.extend(GOOGLE_LINK_FIELDS)
            columns.append("updated_at")
            values = []
            for name in columns:
                value = getattr(target, name)
                if isinstance(value, datetime):
                    value = _dt_to_text(value)
                elif isinstance(value, bool):
                    value = int(value)
                values.append(value)
            assignments = ", ".join(f'"{name}" = ?' for name in columns)
            self._connection.execute(
                "UPDATE tasks SET " + assignments + " WHERE uid = ?",
                (*values, target.uid),
            )
            self._connection.execute("DELETE FROM task_tags WHERE task_uid = ?", (target.uid,))
            stamp = _dt_to_text(utc_now())
            for tag_id in tag_ids:
                self._connection.execute(
                    "INSERT INTO task_tags (task_uid, tag_id, created_at) VALUES (?, ?, ?)",
                    (target.uid, tag_id, stamp),
                )
            if sync_enabled and calendar_changed:
                self._connection.execute(
                    "DELETE FROM desktop_pending_calendar_ops "
                    "WHERE task_uid = ? AND op IN ('create', 'update')", (target.uid,),
                )
                if cleanup_id:
                    # Supersede identical cleanup with a fresh generation;
                    # keep deletions of other previously detached events.
                    rows = self._connection.execute(
                        "SELECT id, payload_json FROM desktop_pending_calendar_ops "
                        "WHERE task_uid = ? AND op = 'delete'", (target.uid,),
                    ).fetchall()
                    for row in rows:
                        if row["payload_json"] and json.loads(row["payload_json"]).get("event_id") == cleanup_id:
                            self._connection.execute(
                                "DELETE FROM desktop_pending_calendar_ops WHERE id = ?", (row["id"],),
                            )
                    self._enqueue_undo_operation(
                        target.uid, "delete", stamp,
                        {"event_id": cleanup_id, "cleanup": True},
                    )
                if target.start is not None and not target.is_deleted:
                    self._enqueue_undo_operation(
                        target.uid, "update" if target.google_calendar_event_id else "create", stamp,
                    )
            return target

    def _enqueue_undo_operation(self, uid, operation, stamp, payload=None) -> None:
        self._connection.execute(
            "INSERT INTO desktop_pending_calendar_ops "
            "(op, task_uid, payload_json, attempts, status, created_at, next_try_at) "
            "VALUES (?, ?, ?, 0, 'pending', ?, ?)",
            (operation, uid, json.dumps(payload, ensure_ascii=False) if payload else None,
             stamp, stamp),
        )

    def update_calendar_metadata(
        self, uid: str, event_id: str, etag: Optional[str],
        expected_event_id: Optional[str],
    ) -> bool:
        """Merge a push reply without rewriting user fields or their timestamp.

        A detached/rescheduled task must not regain its old Calendar binding.
        Tombstones retain the binding so the newly created event can be deleted.
        """
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE tasks SET google_calendar_event_id = ?, google_calendar_etag = ? "
                "WHERE uid = ? AND google_calendar_event_id IS ? "
                "AND (start IS NOT NULL OR deleted_at IS NOT NULL)",
                (event_id, etag, uid, expected_event_id),
            )
        return cursor.rowcount > 0

    def apply_calendar_update(
        self, task: Task, expected: Task, *, for_operation: Optional[int] = None,
    ) -> bool:
        """Apply pull only if the observed local version is still unchanged.

        The condition and write are one SQLite statement, including the queue
        check: another connection cannot edit/delete the task between them.
        Local-only fields (completion, tags and priority) are never overwritten.
        """
        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE tasks SET title = ?, notes = ?, start = ?, "end" = ?,
                    duration_minutes = ?, is_all_day = ?,
                    google_calendar_event_id = ?, google_calendar_etag = ?,
                    google_calendar_recurring_event_id = ?,
                    google_calendar_original_start = ?, updated_at = ?, deleted_at = ?
                WHERE uid = ? AND updated_at = ?
                    AND google_calendar_event_id IS ? AND google_calendar_etag IS ?
                    AND (
                        (? IS NULL AND NOT EXISTS (
                            SELECT 1 FROM desktop_pending_calendar_ops WHERE task_uid = tasks.uid
                        )) OR EXISTS (
                            SELECT 1 FROM desktop_pending_calendar_ops
                            WHERE id = ? AND task_uid = tasks.uid AND status = 'pending'
                                AND op IN ('update', 'create')
                        )
                    )
                """,
                (
                    task.title, task.notes, _dt_to_text(task.start), _dt_to_text(task.end),
                    task.duration_minutes, int(task.is_all_day),
                    task.google_calendar_event_id, task.google_calendar_etag,
                    task.google_calendar_recurring_event_id,
                    _dt_to_text(task.google_calendar_original_start),
                    _dt_to_text(utc_now()), _dt_to_text(task.deleted_at),
                    expected.uid, _dt_to_text(expected.updated_at),
                    expected.google_calendar_event_id, expected.google_calendar_etag,
                    for_operation, for_operation,
                ),
            )
        return cursor.rowcount > 0

    def get(self, task_id: int) -> Optional[Task]:
        """Возвращает задачу по id, включая тумбстоуны (для проверок удаления)."""
        row = self._connection.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        return self._task_from_row(row) if row is not None else None

    def get_by_uid(self, uid: str) -> Optional[Task]:
        row = self._connection.execute(
            "SELECT * FROM tasks WHERE uid = ?", (uid,)
        ).fetchone()
        return self._task_from_row(row) if row is not None else None

    def get_by_google_event_id(self, event_id: str) -> Optional[Task]:
        """Задача, привязанная к событию календаря, включая тумбстоуны:
        pull не должен воскрешать локально удалённую задачу как новую."""
        row = self._connection.execute(
            "SELECT * FROM tasks WHERE google_calendar_event_id = ?", (event_id,)
        ).fetchone()
        return self._task_from_row(row) if row is not None else None

    def delete(self, task_id: int) -> bool:
        """Тумбстоун: помечает deleted_at, физически строку не удаляет."""
        task = self.get(task_id)
        if task is None or task.is_deleted:
            return False
        task.mark_deleted()
        self._connection.execute(
            "UPDATE tasks SET deleted_at = ?, updated_at = ? WHERE id = ?",
            (_dt_to_text(task.deleted_at), _dt_to_text(task.updated_at), task_id),
        )
        self._connection.commit()
        return True

    def complete(self, task_id: int, completed: bool = True) -> bool:
        task = self.get(task_id)
        if task is None or task.is_deleted:
            return False
        return self.update_local_fields(task.uid, completed=completed) is not None

    # ---- списки (тумбстоуны скрыты) ------------------------------------------

    def list_all(self) -> List[Task]:
        return self._read_tasks("1")

    def change_token(self) -> tuple[int, int]:
        # Cover writes from the GUI connection AND separate tag/sync connections.
        return (self._connection.total_changes,
                self._connection.execute("PRAGMA data_version").fetchone()[0])

    def calendar_candidates(self, first: date, until: date) -> List[Task]:
        # ISO wall time, with an exclusive upper bound. Keep open-ended
        # intervals for the domain layer to apply its fallback duration.
        return self._read_tasks(
            'tasks.start < ? AND (tasks.start >= ? OR tasks."end" >= ? '
            'OR tasks."end" IS NULL OR tasks."end" <= tasks.start)',
            (until.isoformat(), first.isoformat(), first.isoformat()),
        )

    def agenda_candidates(self, day: date) -> List[Task]:
        return self._read_tasks(
            'tasks.start IS NULL OR (tasks.start < ? AND (tasks.completed = 0 '
            'OR tasks.start >= ? OR tasks."end" >= ? OR tasks."end" IS NULL))',
            ((day + timedelta(days=2)).isoformat(), day.isoformat(), day.isoformat()),
        )

    def completed_candidates(self, since: Optional[date]) -> List[Task]:
        if since is None:
            return self._read_tasks("tasks.completed = 1")
        # Completion instants can be stored with an offset. Use a conservative
        # boundary, then test local calendar dates in HistoryService.
        return self._read_tasks(
            "tasks.completed = 1 AND COALESCE(tasks.completed_at, tasks.updated_at) >= ?",
            ((since - timedelta(days=2)).isoformat(),),
        )

    def _read_tasks(self, condition: str, parameters: tuple = ()) -> List[Task]:
        # Read one consistent snapshot, without one tag lookup per task
        # each time the agenda, search or week grid refreshes.
        rows = self._connection.execute(
            f"""
            SELECT tasks.*, tags.name AS tag_name
            FROM tasks
            LEFT JOIN task_tags ON task_tags.task_uid = tasks.uid
            LEFT JOIN tags ON tags.id = task_tags.tag_id
            WHERE tasks.deleted_at IS NULL AND ({condition})
            ORDER BY tasks.id, tags.normalized_name, tags.id
            """, parameters
        )
        result = []
        for _, group in groupby(rows, key=lambda row: row["id"]):
            first = next(group)
            names = [] if first["tag_name"] is None else [first["tag_name"]]
            names.extend(row["tag_name"] for row in group if row["tag_name"] is not None)
            result.append(_row_to_task(first, names))
        return result

    def _task_from_row(self, row: sqlite3.Row) -> Task:
        tag_rows = self._connection.execute(
            """
            SELECT tags.name
            FROM tags
            JOIN task_tags ON task_tags.tag_id = tags.id
            WHERE task_tags.task_uid = ?
            ORDER BY tags.normalized_name, tags.id
            """,
            (row["uid"],),
        ).fetchall()
        return _row_to_task(row, (item["name"] for item in tag_rows))

    def list_today(self, reference_date: Optional[date] = None) -> List[Task]:
        day = reference_date or datetime.now().date()
        return [
            t
            for t in self.list_all()
            if t.start is not None and t.start.date() == day
        ]

    def list_undated(self) -> List[Task]:
        return self._read_tasks("tasks.start IS NULL")

    # ---- локальные серии (Phase 3.2A) -----------------------------------------

    def list_by_series(self, series_uid: str) -> List[Task]:
        """ВСЕ строки серии, включая тумбстоуны: тумбстоун — это защита
        слота от регенерации, поэтому материализация обязана его видеть."""
        rows = self._connection.execute(
            "SELECT * FROM tasks WHERE series_uid = ? ORDER BY id",
            (series_uid,),
        ).fetchall()
        return [self._task_from_row(row) for row in rows]

    def hard_delete_by_uid(self, uid: str) -> bool:
        """Физическое удаление строки (только для замены материализованных
        экземпляров серии при split/update; пользовательское удаление —
        всегда тумбстоун через delete())."""
        cursor = self._connection.execute(
            "DELETE FROM tasks WHERE uid = ?", (uid,)
        )
        self._connection.commit()
        return cursor.rowcount > 0

    # ---- диагностика (для панели «Настройки») --------------------------------

    def schema_version(self) -> int:
        """Фактическая версия схемы БД (PRAGMA user_version)."""
        row = self._connection.execute("PRAGMA user_version").fetchone()
        return int(row[0]) if row is not None else 0

    def count_active(self) -> int:
        """Число живых (не удалённых) задач — для диагностики."""
        row = self._connection.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE deleted_at IS NULL"
        ).fetchone()
        return int(row["n"])

    # ---- совместимость с интерфейсом FakeTaskRepository ----------------------

    def all(self) -> List[Task]:
        return self.list_all()

    def toggle_completed(self, uid: str) -> bool:
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE tasks SET completed_at = CASE WHEN completed = 1 "
                "THEN NULL ELSE ? END, completed = 1 - completed "
                "WHERE uid = ? AND deleted_at IS NULL",
                (_dt_to_text(utc_now()), uid),
            )
        return cursor.rowcount > 0
