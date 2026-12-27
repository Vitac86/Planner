"""Receive a single Google instance without rewriting the weekly checklist."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from planner_desktop.domain.commands import parse_time
from planner_desktop.domain.daily_task import weekday_in_mask
from planner_desktop.domain.recurrence import resolve_wall_clock
from planner_desktop.storage.daily_calendar_sync_store import DailyCalendarSyncStore
from planner_desktop.sync.sync_types import CalendarEvent, EVENT_STATUS_CONFIRMED


def _local(value, source_zone, zone):
    if not isinstance(value, datetime):
        raise ValueError
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(source_zone) if source_zone else zone)
    return value.astimezone(timezone.utc).astimezone(zone)


def _bound(event, key, zone):
    # The transport's start/end are naive *computer* times. Prefer the
    # original RFC3339 offsets, including when Google omitted timeZone.
    raw = (event.raw_payload.get(key) or {}).get("dateTime")
    value = (datetime.fromisoformat(raw) if raw else
             getattr(event, "recurrence_" + key) or getattr(event, key))
    return _local(value, getattr(event, key + "_timezone") or event.start_timezone, zone)


def _original_day(row, event, zone):
    original = event.original_start
    if row["preferred_time"]:
        instant = _local(original, event.original_start_timezone, zone)
        day = instant.date()
        wall = datetime.combine(day, parse_time(row["preferred_time"]))
        expected = resolve_wall_clock(wall, zone.key)
        if expected.astimezone(timezone.utc) != instant.astimezone(timezone.utc):
            raise ValueError
    elif type(original) is date:
        day = original
    else:
        raise ValueError
    if day.isoformat() < row["start_date"] or not weekday_in_mask(row["weekdays_mask"], day.weekday()):
        raise ValueError
    return day


class _OtherDay(ValueError):
    pass


def _changes(row, event, day, zone):
    if event.recurrence_lines:
        raise ValueError
    if event.is_cancelled:
        return None, None, None
    title = (event.summary or "").strip()
    if not title or event.status != EVENT_STATUS_CONFIRMED:
        raise ValueError
    if event.is_all_day:
        if row["preferred_time"] or type(event.start) is not date:
            raise ValueError
        if event.start != day:
            raise _OtherDay
        if event.end != day + timedelta(days=1):
            raise ValueError
        return title, "", row["duration_minutes"]
    if not row["preferred_time"]:
        raise ValueError
    start, end = _bound(event, "start", zone), _bound(event, "end", zone)
    if start.date() != day:
        raise _OtherDay
    delta = end.astimezone(timezone.utc) - start.astimezone(timezone.utc)
    minutes, remainder = divmod(delta, timedelta(minutes=1))
    if start.second or start.microsecond or start.fold or remainder or not 5 <= minutes <= 1440:
        raise ValueError
    return title, start.strftime("%H:%M"), minutes


def apply_exception(store: DailyCalendarSyncStore, event: CalendarEvent) -> bool:
    """Return True for a conflict. A retired or disabled master is ignored."""
    db = store._db
    row = db.execute("""
        SELECT c.*, d.preferred_time, d.weekdays_mask
          FROM desktop_daily_calendar c JOIN desktop_daily_tasks d ON d.uid=c.daily_uid
         WHERE c.remote_id=? AND c.google_sync AND d.enabled AND d.deleted_at IS NULL
    """, (event.recurring_event_id,)).fetchone()
    if not row or not row["remote_etag"]:
        return False
    key = row["daily_uid"], row["remote_id"], row["revision"], row["remote_etag"]
    try:
        private = event.private_extended_properties
        if (row["revision"] != row["synced_revision"] or row["pending_write"]
                or private.get("plannerDailyUid", row["daily_uid"]) != row["daily_uid"]
                or private.get("plannerDailyOwner", row["remote_token"]) != row["remote_token"]):
            raise ValueError
        zone = ZoneInfo(row["timezone"])
        day = _original_day(row, event, zone)
        fields = _changes(row, event, day, zone)
        updated = event.updated_at.astimezone(timezone.utc).isoformat() if event.updated_at else None
    except _OtherDay:
        message = (f"Google перенёс запись за {day:%d.%m.%Y} на другой день. "
                   "В Planner сохранена исходная дата, чтобы не объединить две отметки.")
    except (TypeError, ValueError, OverflowError, ZoneInfoNotFoundError):
        message = ("Не удалось сопоставить отдельную запись Google с расписанием Planner. "
                   "Проверьте исходную дату, время и длительность записи.")
    else:
        with db:
            db.execute("""
                INSERT INTO desktop_daily_calendar_exceptions
                    (daily_uid, remote_id, original_day, cancelled, title,
                     preferred_time, duration_minutes, updated_at)
                SELECT daily_uid, remote_id, ?, ?, ?, ?, ?, ?
                  FROM desktop_daily_calendar
                 WHERE daily_uid=? AND remote_id=? AND revision=? AND remote_etag=? AND google_sync
                ON CONFLICT(original_day, daily_uid, remote_id) DO UPDATE SET
                    cancelled=excluded.cancelled, title=excluded.title,
                    preferred_time=excluded.preferred_time,
                    duration_minutes=excluded.duration_minutes, updated_at=excluded.updated_at
                WHERE updated_at IS NULL OR excluded.updated_at IS NULL OR updated_at <= excluded.updated_at
            """, (day.isoformat(), int(event.is_cancelled), *fields, updated, *key))
        return False
    with db:
        db.execute("""
            UPDATE desktop_daily_calendar SET error=?
             WHERE daily_uid=? AND remote_id=? AND revision=? AND remote_etag=? AND google_sync AND error=''
        """, (message, *key))
    return True
