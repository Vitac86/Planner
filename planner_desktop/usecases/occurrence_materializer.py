"""Единый координатор материализации экземпляров серий (Phase 3.2A).

Страницы не генерируют экземпляры сами: Today/Calendar просят
материализатор обеспечить видимый диапазон. Правила:

- запрошенный диапазон расширяется документированным буфером
  (MATERIALIZATION_BUFFER_DAYS дней в обе стороны);
- одинаковые/вложенные запросы дедуплицируются кэшем покрытого диапазона,
  который сбрасывается при любом изменении серий;
- повторный вход (запрос во время запроса) возвращает нулевой результат;
- никакой сети/Google; никаких фоновых таймеров;
- «История» материализатор не вызывает вовсе;
- жёсткие пределы генерации — в domain/recurrence.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from threading import RLock
from typing import Optional

from planner_desktop.usecases.recurrence_service import (
    EnsureResult,
    RecurrenceService,
)

#: Буфер вокруг запрошенного видимого диапазона (дней в каждую сторону).
MATERIALIZATION_BUFFER_DAYS = 14
#: Максимальная ширина одного запроса (защита UI от гигантских диапазонов).
MAX_RANGE_DAYS = 400


@dataclass
class MaterializationResult:
    created: int = 0
    existing: int = 0
    skipped: int = 0
    #: Запрос отклонён (повторный вход или пустой диапазон).
    rejected: bool = False

    @classmethod
    def from_ensure(cls, ensure: EnsureResult) -> "MaterializationResult":
        return cls(
            created=ensure.created,
            existing=ensure.existing,
            skipped=ensure.skipped,
        )


class OccurrenceMaterializer:
    """Обеспечивает материализацию диапазона дат ровно один раз."""

    def __init__(
        self,
        recurrence_service: RecurrenceService,
        *,
        buffer_days: int = MATERIALIZATION_BUFFER_DAYS,
    ) -> None:
        self._service = recurrence_service
        self._buffer = timedelta(days=max(0, int(buffer_days)))
        # A jump to a distant date must not mark the gap as materialized.
        self._covered: list[tuple[date, date]] = []
        self._running = False
        self._lock = RLock()
        recurrence_service.add_change_listener(self.invalidate)

    @property
    def recurrence_service(self) -> RecurrenceService:
        return self._service

    def invalidate(self) -> None:
        """Серии изменились: покрытый диапазон больше не гарантирован."""
        with self._lock:
            self._covered.clear()

    @property
    def covered_start(self) -> Optional[date]:
        with self._lock:
            return self._covered[0][0] if self._covered else None

    @property
    def covered_end(self) -> Optional[date]:
        with self._lock:
            return self._covered[-1][1] if self._covered else None

    def _remember(self, start: date, end: date) -> None:
        """Merge only adjacent or overlapping inclusive ranges, under _lock."""
        merged: list[tuple[date, date]] = []
        for first, last in sorted([*self._covered, (start, end)]):
            if merged and (first - merged[-1][1]).days <= 1:
                previous_start, previous_end = merged[-1]
                merged[-1] = (previous_start, max(previous_end, last))
            else:
                merged.append((first, last))
        self._covered = merged

    def ensure_range(
        self, range_start: date, range_end: date
    ) -> MaterializationResult:
        """Материализовать [range_start, range_end] + буфер. Идемпотентно."""
        with self._lock:
            if range_end < range_start:
                return MaterializationResult(rejected=True)
            if self._running:
                # Re-entrant refresh from a mutation signal is rejected. Other
                # threads wait for this lock and then reuse the covered range.
                return MaterializationResult(rejected=True)

            start = range_start - self._buffer
            end = range_end + self._buffer
            if (end - start).days > MAX_RANGE_DAYS:
                end = start + timedelta(days=MAX_RANGE_DAYS)
            if any(first <= start and end <= last for first, last in self._covered):
                return MaterializationResult()  # диапазон уже обеспечен

            self._running = True
            try:
                ensure = self._service.ensure_occurrences(start, end)
            finally:
                self._running = False
            # ensure с created>0 уведомил слушателей и сбросил кэш; фиксируем
            # свежепокрытый диапазон ПОСЛЕ, чтобы кэш был валиден.
            self._remember(start, end)
            return MaterializationResult.from_ensure(ensure)

    def ensure_day(self, day: date) -> MaterializationResult:
        return self.ensure_range(day, day)


__all__ = [
    "MATERIALIZATION_BUFFER_DAYS",
    "MAX_RANGE_DAYS",
    "MaterializationResult",
    "OccurrenceMaterializer",
]
