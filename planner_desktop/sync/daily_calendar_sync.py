"""Opt-in exchange of weekly checklist schedules. Completions stay local."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from typing import TYPE_CHECKING
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from planner_desktop.domain.daily_task import mask_weekdays
from planner_desktop.domain.recurrence import resolve_wall_clock
from planner_desktop.sync.calendar_series_mapper import master_payload_hash
from planner_desktop.sync.sync_types import (
    CalendarEvent,
    EventAlreadyExists,
    EventVersionChanged,
    RetryableGatewayError,
    TerminalGatewayError,
)

if TYPE_CHECKING:
    from planner_desktop.storage.daily_calendar_sync_store import (
        DailyCalendarSyncStore, DailyPublication,
    )
    from planner_desktop.sync.calendar_contract import DailyMasterGateway

_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_UID = "plannerDailyUid"
_OWNER = "plannerDailyOwner"
_REVISION = "plannerDailyRevision"
_DELETING = "delete"

DAILY_ACCESS_ERROR = "Google отклонил публикацию. Проверьте доступ к календарю."
DAILY_CONFLICT = (
    "Запись в Google изменилась или недоступна. Дело сохранено в Planner. "
    "Чтобы снять связь, отключите публикацию."
)


@dataclass
class DailySyncResult:
    pushed: int = 0
    failed: int = 0
    detached: int = 0


def _master(item: DailyPublication) -> CalendarEvent:
    if not item.remote_token or not item.remote_id:
        raise EventVersionChanged(DAILY_CONFLICT)
    weekdays = mask_weekdays(item.weekdays_mask)
    if not weekdays:
        raise ValueError("Не выбраны дни недели.")
    first = date.fromisoformat(item.start_date)
    first += timedelta(days=min((day - first.weekday()) % 7 for day in weekdays))
    by_day = ",".join(_DAYS[d] for d in weekdays)
    event = CalendarEvent(
        id=item.remote_id, summary=item.title,
        recurrence_lines=(f"RRULE:FREQ=WEEKLY;BYDAY={by_day}",),
        private_extended_properties={
            _UID: item.daily_uid, _OWNER: item.remote_token, _REVISION: str(item.revision),
        },
    )
    if not item.preferred_time:
        event.is_all_day = True
        event.start, event.end = first, first + timedelta(days=1)
    else:
        zone = ZoneInfo(item.timezone)
        wall_time = datetime.combine(first, time.fromisoformat(item.preferred_time))
        start = resolve_wall_clock(wall_time, item.timezone)
        end = start.astimezone(timezone.utc) + timedelta(minutes=item.duration_minutes)
        event.start = start.replace(tzinfo=None)
        event.end = end.astimezone(zone).replace(tzinfo=None)
        event.start_timezone = event.end_timezone = item.timezone
    return event


def _signature(event: CalendarEvent) -> str:
    # Google may reorder RRULE components and the days inside BYDAY.
    lines = []
    for line in event.recurrence_lines:
        if line.startswith("RRULE:"):
            # WKST cannot affect a weekly recurrence with interval one.
            parts = [p for p in line[6:].split(";") if p != "INTERVAL=1"]
            if not any(p.startswith("INTERVAL=") for p in parts):
                parts = [p for p in parts if not p.startswith("WKST=")]
            parts = [
                "BYDAY=" + ",".join(sorted(p[6:].split(","))) if p.startswith("BYDAY=") else p
                for p in parts
            ]
            line = "RRULE:" + ";".join(sorted(parts))
        lines.append(line)
    revision = event.private_extended_properties.get(_REVISION, "")
    return revision + ":" + master_payload_hash(replace(event, description="", recurrence_lines=tuple(lines)))


def _owned(item: DailyPublication, event: CalendarEvent) -> bool:
    private = event.private_extended_properties
    return bool(
        event.id == item.remote_id and event.is_recurring_master and event.etag
        and not event.is_cancelled and item.remote_token
        and private.get(_OWNER) == item.remote_token and private.get(_UID) == item.daily_uid
    )


def _matches_attempt(item: DailyPublication, event: CalendarEvent) -> bool:
    if not item.pending_write or not _owned(item, event):
        return False
    try:
        return item.pending_write == _signature(event)
    except (ValueError, ZoneInfoNotFoundError):
        return False


def _publish(
    store: DailyCalendarSyncStore, gateway: DailyMasterGateway,
    item: DailyPublication, result: DailySyncResult,
) -> None:
    current = gateway.get_event(item.remote_id) if item.remote_id else None
    if current is not None and current.is_cancelled:
        current = None
    recovered = current is not None and _matches_attempt(item, current)
    safe = current is not None and _owned(item, current) and (
        current.etag == item.remote_etag or recovered
    )
    if not item.desired:
        if safe:
            # A lost DELETE acknowledgement may be followed by a new opt-in
            # before the next sync. Record the intended retirement first.
            deleting = replace(item, pending_write=_DELETING, remote_etag=current.etag)
            if not store.prepare(item, deleting):
                return
            item = deleting
            try:
                gateway.delete_event(item.remote_id, expected_etag=current.etag)
                result.pushed += 1
            except EventVersionChanged:
                result.detached += 1
        elif current is not None:
            # Never delete a foreign or phone-edited master. The user can
            # still switch off publishing without fixing Google first.
            result.detached += 1
        store.finish(item)
        return

    if current is not None and not safe:
        raise EventVersionChanged(DAILY_CONFLICT)
    deleted = current is None and item.pending_write == _DELETING
    if current is None and item.remote_etag and not deleted:
        raise EventVersionChanged(DAILY_CONFLICT)

    # Reserve once per publication lifetime. Re-enabling after a deletion
    # requires a fresh ID because Google retains the old tombstone.
    attempt = item
    if not item.remote_id or deleted:
        attempt = replace(item, remote_id="da1" + uuid4().hex, remote_token=uuid4().hex)
    event = _master(attempt)
    signature = _signature(event)
    if recovered and item.pending_write == signature:
        store.finish(item, current.etag)
        result.pushed += 1
        return
    # If the UI changed after a lost response, first accept the ETag of
    # that exact previous write, then send the latest revision conditionally.
    etag = current.etag if current else None
    attempt = replace(attempt, pending_write=signature, remote_etag=etag)
    if not store.prepare(item, attempt):
        return
    try:
        written = gateway.write_daily_master(event, expected_etag=etag)
    except EventAlreadyExists:
        written = gateway.get_event(attempt.remote_id)
        if written is None:
            # Visibility of a just-created event can lag behind insert.
            raise RetryableGatewayError("Повторная проверка публикации.")
    if written is None or not _matches_attempt(attempt, written):
        raise EventVersionChanged(DAILY_CONFLICT)
    store.finish(attempt, written.etag)
    result.pushed += 1


def publish_daily_tasks(
    store: DailyCalendarSyncStore, gateway: DailyMasterGateway,
) -> DailySyncResult:
    result = DailySyncResult()
    for item in store.pending():
        try:
            _publish(store, gateway, item, result)
        except (RetryableGatewayError, OSError):
            store.fail(item, "Google не подтвердил запись. Повторим при синхронизации.", retry=True)
        except EventVersionChanged:
            store.fail(item, DAILY_CONFLICT, retry=False)
        except (ValueError, ZoneInfoNotFoundError, OverflowError):
            store.fail(item, "Проверьте время, дни недели и часовой пояс.", retry=False)
        except TerminalGatewayError:
            store.fail(item, DAILY_ACCESS_ERROR, retry=False)
        else:
            continue
        result.failed += 1
    return result


def _weekly_mask(lines: tuple[str, ...], day: date) -> int:
    # Never turn a split, bounded or fortnightly series into a weekly one.
    if len(lines) != 1 or not lines[0].startswith("RRULE:"):
        raise ValueError()
    parts = lines[0][6:].split(";")
    rule = dict(part.split("=", 1) for part in parts)
    if (len(parts) != len(rule) or set(rule) - {"FREQ", "INTERVAL", "WKST", "BYDAY"}
            or rule.get("INTERVAL", "1") != "1" or rule.get("WKST", "MO") not in _DAYS):
        raise ValueError()
    if rule.get("FREQ") == "DAILY" and "BYDAY" not in rule:
        return 127
    if rule.get("FREQ") != "WEEKLY":
        raise ValueError()
    days = set(rule.get("BYDAY", _DAYS[day.weekday()]).split(","))
    if _DAYS[day.weekday()] not in days:
        raise ValueError()
    return sum(1 << _DAYS.index(code) for code in days)


def _from_google(item: DailyPublication, event: CalendarEvent) -> DailyPublication:
    if not _owned(item, event) or not event.summary or not event.summary.strip():
        raise ValueError()
    start, end = event.recurrence_start or event.start, event.recurrence_end or event.end
    if event.is_all_day:
        if type(start) is not date or type(end) is not date or end - start != timedelta(days=1):
            raise ValueError()
        day, preferred, duration = start, "", item.duration_minutes
    else:
        if (not isinstance(start, datetime) or not isinstance(end, datetime)
                or event.start_timezone != item.timezone
                or event.end_timezone not in (None, item.timezone)
                or start.second or end.second or start.microsecond or end.microsecond):
            raise ValueError()
        def absolute(value):
            return resolve_wall_clock(value, item.timezone).astimezone(timezone.utc)
        duration = (absolute(end) - absolute(start)) // timedelta(minutes=1)
        if not 5 <= duration <= 1440:
            raise ValueError()
        day, preferred = start.date(), start.strftime("%H:%M")
    return replace(item, title=event.summary.strip(), preferred_time=preferred,
                   weekdays_mask=_weekly_mask(event.recurrence_lines, day),
                   duration_minutes=duration, start_date=day.isoformat(), remote_etag=event.etag)


def pull_daily_master(store: DailyCalendarSyncStore, event: CalendarEvent) -> str:
    item = store.linked_for_pull(event.id)
    if item is None or (not event.is_cancelled and event.etag == item.remote_etag):
        return "ignored"
    try:
        new = _from_google(item, event)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        message = DAILY_CONFLICT
        if _owned(item, event):
            message = ("Новое расписание Google не подходит для еженедельного повтора. "
                       "Проверьте серию в календаре. Локальные данные сохранены.")
        changed = store.observe_master(event.id, None if event.is_cancelled else event.etag, message)
        return "conflict" if changed else "ignored"
    return "updated" if store.accept_schedule(item, new) else "ignored"
