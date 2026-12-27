"""Durable Google publication state. User settings live in the daily repository."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from planner_desktop.domain.task import utc_now


@dataclass(frozen=True)
class DailyPublication:
    daily_uid: str
    title: str
    weekdays_mask: int
    preferred_time: str
    duration_minutes: int
    start_date: str
    timezone: str
    revision: int
    desired: bool
    remote_id: str | None
    remote_token: str | None
    remote_etag: str | None
    pending_write: str | None


class DailyCalendarSyncStore:
    """Shares CalendarSyncStore's connection. No transaction spans network I/O."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection

    def pending_count(self) -> int:
        return self._db.execute(
            "SELECT COUNT(*) FROM desktop_daily_calendar WHERE revision > synced_revision"
        ).fetchone()[0]

    def terminal_count(self) -> int:
        return self._db.execute("""
            SELECT COUNT(*) FROM desktop_daily_calendar
             WHERE revision=synced_revision AND error<>''
        """).fetchone()[0]

    def issues(self) -> list[sqlite3.Row]:
        # Include deleted items: a failed removal still needs a visible retry.
        return self._db.execute("""
            SELECT d.id, d.title, d.deleted_at, d.enabled, c.daily_uid, c.google_sync,
                   c.revision, c.error, c.revision > c.synced_revision AS pending
              FROM desktop_daily_calendar c JOIN desktop_daily_tasks d ON d.uid=c.daily_uid
             WHERE c.error<>'' ORDER BY d.id
        """).fetchall()

    def retry(self, uid: str, revision: int, expected_error: str) -> bool:
        """Reopen precisely the failed publication, preserving its reservation."""
        with self._db:
            return self._db.execute("""
                UPDATE desktop_daily_calendar SET synced_revision=revision-1, error=''
                 WHERE daily_uid=? AND revision=? AND synced_revision=revision
                   AND error=? AND error<>''
            """, (uid, revision, expected_error)).rowcount == 1

    def pending(self) -> list[DailyPublication]:
        # Never read checklist completions or notes in the publication path.
        rows = self._db.execute("""
            SELECT c.daily_uid, d.title, d.weekdays_mask, d.preferred_time,
                   c.duration_minutes, c.start_date, c.timezone, c.revision,
                   (d.deleted_at IS NULL AND d.enabled AND c.google_sync) AS desired,
                   c.remote_id, c.remote_token, c.remote_etag, c.pending_write
              FROM desktop_daily_calendar AS c
              JOIN desktop_daily_tasks AS d ON d.uid = c.daily_uid
             WHERE c.revision > c.synced_revision
             ORDER BY d.id
        """)
        return [DailyPublication(**dict(row)) for row in rows]

    def master_ids(self) -> set[str]:
        # Cancelled instances can arrive long after the master was retired,
        # with only recurringEventId and no extended properties.
        return {row[0] for row in self._db.execute("""
            SELECT remote_id FROM desktop_daily_calendar WHERE remote_id IS NOT NULL
            UNION ALL SELECT remote_id FROM desktop_daily_calendar_retired
        """)}

    def prepare(self, old: DailyPublication, new: DailyPublication) -> bool:
        """Commit the exact outgoing id, ownership and fingerprint before a write."""
        with self._db:
            updated = self._db.execute("""
                UPDATE desktop_daily_calendar
                   SET remote_id=?, remote_token=?, remote_etag=?, pending_write=?
                 WHERE daily_uid=? AND revision=? AND revision > synced_revision
                   AND remote_id IS ? AND remote_etag IS ? AND pending_write IS ?
            """, (new.remote_id, new.remote_token, new.remote_etag, new.pending_write,
                  old.daily_uid, old.revision, old.remote_id, old.remote_etag, old.pending_write))
            if updated.rowcount and old.remote_id and old.remote_id != new.remote_id:
                self._retire(old.remote_id)
            return updated.rowcount == 1

    def _retire(self, remote_id: str) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO desktop_daily_calendar_retired(remote_id) VALUES (?)",
            (remote_id,),
        )

    def finish(self, item: DailyPublication, etag: str | None = None) -> None:
        """A concurrent edit must stay pending, even if the older write succeeded."""
        retiring = etag is None
        with self._db:
            updated = self._db.execute("""
                UPDATE desktop_daily_calendar
                   SET synced_revision=?, remote_id=?, remote_token=?, remote_etag=?,
                       pending_write=NULL, error=''
                 WHERE daily_uid=? AND synced_revision < ?
                   AND remote_id IS ? AND remote_etag IS ? AND pending_write IS ?
            """, (item.revision, None if retiring else item.remote_id,
                  None if retiring else item.remote_token, etag, item.daily_uid, item.revision,
                  item.remote_id, item.remote_etag, item.pending_write))
            if retiring and item.remote_id and updated.rowcount:
                self._retire(item.remote_id)

    def fail(self, item: DailyPublication, message: str, *, retry: bool) -> None:
        # A permanent failure blocks only this revision. The GUI displays error
        # independently of pending state, and a new edit enables another attempt.
        with self._db:
            self._db.execute("""
                UPDATE desktop_daily_calendar
                   SET error=?, synced_revision=CASE WHEN ? THEN synced_revision ELSE revision END
                 WHERE daily_uid=? AND revision=? AND synced_revision < revision
            """, (message, retry, item.daily_uid, item.revision))

    def linked_for_pull(self, remote_id: str) -> DailyPublication | None:
        row = self._db.execute("""
            SELECT c.daily_uid, d.title, d.weekdays_mask, d.preferred_time,
                   c.duration_minutes, c.start_date, c.timezone, c.revision, 1 AS desired,
                   c.remote_id, c.remote_token, c.remote_etag, c.pending_write
              FROM desktop_daily_calendar c JOIN desktop_daily_tasks d ON d.uid=c.daily_uid
             WHERE c.remote_id=? AND c.remote_etag IS NOT NULL AND c.google_sync=1
               AND c.revision=c.synced_revision AND c.error='' AND c.pending_write IS NULL
               AND d.deleted_at IS NULL AND d.enabled=1
        """, (remote_id,)).fetchone()
        return DailyPublication(**dict(row)) if row else None

    def accept_schedule(self, old: DailyPublication, new: DailyPublication) -> bool:
        # Claim the unchanged version BEFORE touching the checklist. A local edit
        # made during the network request keeps its place in the outgoing queue.
        with self._db:
            updated = self._db.execute("""
                UPDATE desktop_daily_calendar
                   SET duration_minutes=?, start_date=?, remote_etag=?
                 WHERE daily_uid=? AND revision=? AND revision=synced_revision
                   AND remote_id=? AND remote_etag=? AND google_sync=1
                   AND pending_write IS NULL AND error=''
            """, (new.duration_minutes, new.start_date, new.remote_etag, old.daily_uid,
                  old.revision, old.remote_id, old.remote_etag))
            if not updated.rowcount:
                return False
            self._db.execute("""
                UPDATE desktop_daily_tasks SET title=?, weekdays_mask=?, preferred_time=?, updated_at=?
                 WHERE uid=? AND enabled=1 AND deleted_at IS NULL
            """, (new.title, new.weekdays_mask, new.preferred_time,
                  utc_now().isoformat(), old.daily_uid))
            return True

    def observe_master(self, remote_id: str, etag: str | None, message: str) -> bool:
        """Surface external edits without importing them or adopting their ETag."""
        with self._db:
            return self._db.execute("""
                UPDATE desktop_daily_calendar SET error=?
                 WHERE remote_id=? AND remote_etag IS NOT NULL AND remote_etag IS NOT ?
                   AND revision=synced_revision AND error=''
            """, (message, remote_id, etag)).rowcount == 1
