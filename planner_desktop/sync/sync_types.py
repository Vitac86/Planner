"""Общие типы Calendar-синхронизации нового десктопа.

Здесь нет ни Google-клиентов, ни сети: CalendarEvent — собственная
модель события, «мост» между фейковым шлюзом сейчас и реальным Google
Calendar позже. Реальный шлюз будет конвертировать её в тело
Calendar API v3 и обратно, но движок и маппер об этом не узнают.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Union

# Статусы события — как в Calendar API: cancelled означает удаление
# (в том числе сделанное на телефоне в приложении Google Calendar).
EVENT_STATUS_CONFIRMED = "confirmed"
EVENT_STATUS_CANCELLED = "cancelled"


class OpKind(str, Enum):
    """Вид отложенной операции в локальной очереди push-а."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class OpStatus(str, Enum):
    """Статус операции: pending — ждёт push-а, terminal — dead-letter."""

    PENDING = "pending"
    TERMINAL = "terminal"


@dataclass
class CalendarEvent:
    """Событие календаря, независимое от Google-клиентов.

    Семантика start/end повторяет Calendar API:

    - событие со временем: start/end — ``datetime`` (dateTime/dateTime);
    - all-day событие: start/end — ``date`` (date/date), конец —
      ЭКСКЛЮЗИВНАЯ дата (событие на 5 июня: start=05.06, end=06.06);
    - формы не смешиваются: у одного события либо оба datetime,
      либо оба date.

    recurring_event_id + original_start заполняются у экземпляра
    повторяющегося события; такому экземпляру нельзя слепо патчить
    start/end (правило 3 контракта).
    """

    id: Optional[str] = None
    etag: Optional[str] = None
    summary: str = ""
    description: str = ""
    start: Optional[Union[date, datetime]] = None
    end: Optional[Union[date, datetime]] = None
    is_all_day: bool = False
    status: str = EVENT_STATUS_CONFIRMED
    updated_at: Optional[datetime] = None
    recurring_event_id: Optional[str] = None
    original_start: Optional[Union[date, datetime]] = None
    original_start_timezone: Optional[str] = None
    recurrence_lines: Tuple[str, ...] = field(default_factory=tuple)
    start_timezone: Optional[str] = None
    end_timezone: Optional[str] = None
    # Provider wall-clock DTSTART retained for lossless UTC UNTIL analysis.
    # ``start`` keeps the long-standing local-naive Task mapping semantics.
    recurrence_start: Optional[Union[date, datetime]] = None
    # Matching provider wall-clock end. Transported masters need both bounds
    # to round-trip independently of the computer's local timezone.
    recurrence_end: Optional[Union[date, datetime]] = None
    # Private metadata on the calendar-local event copy. The sync engine
    # attaches an ordinary insert reservation or recurring ownership markers.
    private_extended_properties: Dict[str, str] = field(default_factory=dict)
    # Complete provider resource for safe recurring-instance quarantine and
    # full-resource updates. Ordinary/master code may ignore it.
    raw_payload: Dict[str, object] = field(default_factory=dict)

    @property
    def is_cancelled(self) -> bool:
        return self.status == EVENT_STATUS_CANCELLED

    @property
    def is_recurring_instance(self) -> bool:
        return self.recurring_event_id is not None

    @property
    def is_recurring_master(self) -> bool:
        # An instance wins classification even if a provider returns extra
        # recurrence metadata on it.
        return bool(self.recurrence_lines) and self.recurring_event_id is None

    @property
    def is_ordinary_event(self) -> bool:
        return not self.is_recurring_master and not self.is_recurring_instance


@dataclass
class CalendarPullStats:
    """Additive classification counts for one explicit pull."""

    total_events: int = 0
    ordinary_events: int = 0
    recurring_masters: int = 0
    recurring_instances: int = 0
    unsupported_masters: int = 0
    cancelled_masters: int = 0
    linked_instance_changes_quarantined: int = 0
    occurrence_conflicts_detected: int = 0
    occurrence_remote_cancellations: int = 0
    occurrence_quarantine_resolved: int = 0
    # Phase 3.2B3C1: unexpected remote master changes detected during an
    # active split plan (the plan itself moved to conflict).
    split_conflicts_detected: int = 0
    # Phase 3.2B3C2: pull-side unexpected changes while a durable adoption
    # claim is active.
    adoption_conflicts_detected: int = 0
    daily_conflicts: int = 0
    daily_pulled: int = 0


@dataclass
class RemoteChangeBatch:
    """Результат pull-а: изменившиеся события + курсор для следующего pull-а.

    Аналог nextSyncToken из Calendar API; курсор хранится в
    desktop_sync_state и передаётся в следующий list_changes().
    """

    events: List[CalendarEvent] = field(default_factory=list)
    next_cursor: str = ""


@dataclass
class PendingOp:
    """Строка очереди desktop_pending_calendar_ops."""

    id: int
    op: str  # значение OpKind
    task_uid: str
    payload_json: Optional[str] = None
    attempts: int = 0
    last_error: Optional[str] = None
    status: str = OpStatus.PENDING.value
    created_at: Optional[datetime] = None
    next_try_at: Optional[datetime] = None


class CalendarGatewayError(Exception):
    """Базовая ошибка шлюза календаря."""


class RetryableGatewayError(CalendarGatewayError):
    """Временная ошибка (аналог сети/5xx/429): операцию можно повторить.

    Очередь перепланирует операцию с бэкоффом; после MAX_ATTEMPTS
    попыток операция уходит в terminal — бесконечных ретраев нет.
    Исключение — NetworkUnavailableError: ожидание сети не тратит попытки.
    """


class NetworkUnavailableError(RetryableGatewayError):
    """Transport unavailable: defer without spending an operation's retry budget.

    A long offline period is not evidence that task contents are invalid.
    HTTP failures and unknown adapter errors retain the bounded retry policy.
    """


class TerminalGatewayError(CalendarGatewayError):
    """Постоянная ошибка (аналог 400/410): повтор бессмысленен.

    Операция сразу помечается terminal (dead-letter) и больше
    не выбирается в push.
    """


class EventVersionChanged(TerminalGatewayError):
    """A conditional ordinary-event write encountered another version."""


class EventAlreadyExists(TerminalGatewayError):
    """An insert needs reconciliation against its reserved Google ID."""


class RemoteMasterConflictError(CalendarGatewayError):
    """Remote recurring master no longer satisfies a safe-write precondition."""

    def __init__(
        self, message: str, remote_event: Optional[CalendarEvent] = None
    ) -> None:
        super().__init__(message)
        self.remote_event = remote_event


class RemoteOccurrenceConflictError(CalendarGatewayError):
    """A recurring instance changed after the user's acknowledged ETag."""

    def __init__(
        self, message: str, remote_payload: Optional[dict] = None
    ) -> None:
        super().__init__(message)
        self.remote_payload = remote_payload
