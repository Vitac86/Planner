"""Двусторонний движок Calendar-синхронизации нового десктопа.

Работает поверх трёх зависимостей и ничего не знает про их реализацию:

- репозиторий задач (SQLiteTaskRepository / FakeTaskRepository);
- CalendarSyncStore — локальная очередь push-операций + курсор pull-а;
- CalendarGateway — сейчас FakeCalendarGateway, позже реальный Google;
  движок не импортирует ни Google-клиенты, ни OAuth и не делает сети.

Схема одного цикла sync_once():

1. push_pending() — отложенные локальные операции уходят в календарь:
   - задача с датой без google_calendar_event_id -> insert_event,
     полученные id/etag записываются в задачу;
   - задача с event_id -> patch_event (патч строит маппер; для экземпляра
     повторяющегося события start/end сознательно опускаются);
   - тумбстоун с event_id -> delete_event;
   - временная ошибка шлюза -> requeue с бэкоффом, постоянная -> terminal
     (dead-letter), бесконечных ретраев нет.
2. pull_remote_changes() — изменения календаря (в т.ч. с телефона):
   - незнакомое активное событие -> новая локальная задача;
   - знакомое событие -> обновление локальной задачи по конфликтной
     политике (ниже);
   - cancelled -> тумбстоун локальной задачи.

Для обычных событий идентификатор резервируется в SQLite перед первым
запросом. После потери ответа проверяем возвращённое событие по идентификатору
и приватной метке. Изменения отправляются с If-Match. Если версия разошлась,
сопоставляем название, описание и весь интервал с последней общей версией.
Независимые поля объединяются автоматически, конфликтующие требуют выбора.

Политика при чтении изменений:

1. Если у задачи есть pending/terminal-операция в очереди — remote её НЕ трогает:
   локальная правка ещё не допушена, перезапись потеряла бы её.
   Задача «догонит» календарь после push-а следующего цикла.
2. Иначе, если etag события совпадает с сохранённым в задаче — это эхо
   нашего же push-а, пропускаем.
3. Иначе побеждает бОльший updated_at: remote новее -> накатываем на
   задачу; локальная новее -> ставим push update в очередь.
4. Равенство (или неизвестный remote updated_at) — оставляем локальную
   версию без изменений (лог/отладка), ничего не пушим.

Прочие правила фазы 1:

- локальный тумбстоун «липкий»: если delete уже допушен, поздние
  remote-правки того же события задачу не воскрешают;
- unschedule (запланирована -> без даты) выполняет DesktopTaskService
  (_commit_schedule_change): для непушенной задачи снимается pending create,
  для привязанной одиночной ставится delete события (event_id — в payload)
  и задача отвязывается; экземпляры повторяющихся серий не отвязываются
  (сервис возвращает ошибку). record_local_update по-прежнему игнорирует
  задачи без start — правка без даты сама по себе операций не ставит;
- задачи без даты в календарь не отправляются вовсе.
"""
from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Optional

from planner_desktop.domain.external_series import (
    EXTERNAL_PROVIDER_GOOGLE,
    EXTERNAL_START_ALL_DAY,
    EXTERNAL_START_TIMED,
    ExternalCalendarSeries,
)
from planner_desktop.domain.google_recurrence import parse_google_recurrence
from planner_desktop.domain.recurrence import SeriesSchedule
from planner_desktop.domain.series_calendar_link import (
    PLANNER_PAYLOAD_HASH_PROPERTY,
    PLANNER_SERIES_UID_PROPERTY,
    RemoteOccurrenceChange,
    SeriesLinkStatus,
)
from planner_desktop.domain.task import Task
from planner_desktop.domain.task import utc_now
from planner_desktop.sync import calendar_mapper, ordinary_events
from planner_desktop.sync.daily_calendar_sync import pull_daily_master
from planner_desktop.sync.daily_exceptions import apply_exception
from planner_desktop.sync.sync_types import (
    CalendarEvent,
    CalendarPullStats,
    EventAlreadyExists,
    EventVersionChanged,
    OpKind,
    PendingOp,
    RetryableGatewayError,
    NetworkUnavailableError,
    TerminalGatewayError,
)

if TYPE_CHECKING:  # только подсказки типов: движок зависит от поведения, не модулей
    from planner_desktop.repositories import TaskRepository
    from planner_desktop.storage.calendar_sync_store import CalendarSyncStore
    from planner_desktop.sync.calendar_contract import CalendarGateway
    from planner_desktop.repositories.external_series_repository import (
        ExternalSeriesRepository,
    )

logger = logging.getLogger(__name__)


# ---- запись локальных изменений в очередь -------------------------------------
#
# Эти функции — единственное место, где решается, какая операция ставится
# в очередь; ими пользуются и движок (handle_local_task_*), и
# DesktopTaskService (usecases/task_service.py), чтобы правила не расходились.

def record_local_create(store: "CalendarSyncStore", task: Task) -> None:
    """Локально создана задача: событие нужно только задачам с датой."""
    if not calendar_mapper.is_syncable(task):
        return
    store.enqueue_create(task.uid)


def record_local_update(store: "CalendarSyncStore", task: Task) -> None:
    """Локально изменена задача: create/update/delete по её состоянию."""
    if task.is_deleted:
        record_local_delete(store, task)
        return
    if task.start is None:
        # Unschedule снимает связь и ставит delete в DesktopTaskService.
        return
    if task.google_calendar_event_id is None:
        store.enqueue_create(task.uid)
    else:
        store.enqueue_update(task.uid)


def record_local_delete(store: "CalendarSyncStore", task: Task) -> None:
    """Локально удалена задача (тумбстоун): delete только если событие было."""
    if task.google_calendar_event_id is not None:
        store.enqueue_delete(
            task.uid, payload={"event_id": task.google_calendar_event_id}
        )
    else:
        # Событие не создавалось — снимаем и отложенный create, если был.
        store.cancel_pending_ops(task.uid)


class CalendarSyncEngine:
    """Оркестратор push/pull. Создаётся на репозитории, очереди и шлюзе."""

    def __init__(
        self,
        repository: "TaskRepository",
        store: "CalendarSyncStore",
        gateway: "CalendarGateway",
        external_series_repository: Optional["ExternalSeriesRepository"] = None,
        *,
        external_series_provider: str = EXTERNAL_PROVIDER_GOOGLE,
        external_series_calendar_id: Optional[str] = None,
        series_link_store=None,
        occurrence_sync_store=None,
        series_repository=None,
        split_store=None,
        adoption_store=None,
    ) -> None:
        self._repository = repository
        self._store = store
        self._gateway = gateway
        self._external_series_repository = external_series_repository
        self._external_series_provider = external_series_provider
        self._external_series_calendar_id = (
            external_series_calendar_id
            or getattr(gateway, "calendar_id", None)
            or "primary"
        )
        self.last_pull_stats = CalendarPullStats()
        self._series_link_store = series_link_store
        self._occurrence_sync_store = occurrence_sync_store
        self._series_repository = series_repository
        self._split_store = split_store
        self._adoption_store = adoption_store
        self._calendar_access_role = ""

    # ---- реакция на локальные изменения ---------------------------------------

    def handle_local_task_created(self, task: Task) -> None:
        record_local_create(self._store, task)

    def handle_local_task_updated(self, task: Task) -> None:
        record_local_update(self._store, task)

    def handle_local_task_deleted(self, task: Task) -> None:
        record_local_delete(self._store, task)

    # ---- цикл синхронизации -----------------------------------------------------

    def sync_once(self) -> None:
        """Один полный цикл: сначала push (локальное — наружу), потом pull.

        Такой порядок вместе с проверкой etag не даёт собственным правкам
        вернуться «удалёнными изменениями» и перезаписать задачу.
        """
        self.push_pending()
        self.pull_remote_changes()

    def push_pending(self, limit: int = 50) -> int:
        """Отправляет отложенные операции; возвращает число УСПЕШНЫХ push-ей
        (requeue/dead-letter не считаются) — для сводки ручного синка."""
        pushed = 0
        for op in self._store.list_due_ops(limit):
            if not self._store.is_pending_op(op.id):
                continue  # superseded/cancelled since this batch was fetched
            try:
                self._push_op(op)
            except RetryableGatewayError as exc:
                self._store.requeue_op(
                    op.id, str(exc),
                    consume_attempt=not isinstance(exc, NetworkUnavailableError),
                )
            except TerminalGatewayError as exc:
                self._store.mark_terminal(op.id, str(exc))
            else:
                self._store.remove_op(op.id)
                pushed += 1
        return pushed

    def pull_remote_changes(self) -> int:
        """Забирает и применяет удалённые изменения; возвращает число
        полученных событий (включая эхо собственных push-ей)."""
        if self._adoption_store is not None:
            access_getter = getattr(self._gateway, "get_calendar_access", None)
            if callable(access_getter):
                access = access_getter(self._external_series_calendar_id)
                self._calendar_access_role = str(
                    (access or {}).get("access_role") or ""
                )
        batch = self._gateway.list_changes(self._store.get_sync_cursor())
        self.last_pull_stats = CalendarPullStats(total_events=len(batch.events))
        daily_ids = self._store.daily.master_ids() if batch.events else set()
        exceptions = []
        for event in batch.events:
            if event.recurring_event_id in daily_ids:
                exceptions.append(event)
                continue
            if event.id in daily_ids:
                outcome = pull_daily_master(self._store.daily, event)
                if outcome == "conflict":
                    self.last_pull_stats.daily_conflicts += 1
                elif outcome == "updated":
                    self.last_pull_stats.daily_pulled += 1
                continue
            self._apply_remote_event(event)
        # The provider may deliver an exception before the corresponding
        # schedule. Resolve it against the final schedule in this same batch.
        for event in exceptions:
            if apply_exception(self._store.daily, event):
                self.last_pull_stats.daily_conflicts += 1
        self._store.set_sync_cursor(batch.next_cursor)
        return len(batch.events)

    # ---- push одной операции ------------------------------------------------------

    def _push_op(self, op: PendingOp) -> None:
        stored = self._repository.get_by_uid(op.task_uid)
        # Fake repositories may expose references. Keep the exact sent version
        # separately, just as a SQLite read does, throughout the network call.
        task = replace(stored) if stored is not None else None

        if op.op == OpKind.DELETE.value:
            self._push_delete(op, task)
            return

        if task is None:
            return  # задачи больше нет — пушить нечего
        if task.is_deleted:
            # Задача умерла, пока операция ждала: доводим до delete.
            self._push_delete(op, task)
            return
        if task.start is None:
            # Страховка: unschedule снимает/заменяет операции ещё в сервисе
            # (_commit_schedule_change), сюда такие задачи попадать не должны.
            logger.debug("Пропуск push %s: у задачи %s нет даты", op.op, task.uid)
            return

        previous_event_id = task.google_calendar_event_id
        if previous_event_id is None:
            outgoing = calendar_mapper.task_to_event(task)
            reservation = self._store.reserve_event(op, ordinary_events.fields(outgoing))
            if not reservation:
                return
            outgoing.id = reservation["id"]
            outgoing.private_extended_properties = {
                "plannerTaskUid": task.uid, "plannerInsert": reservation["token"],
            }
            try:
                remote = self._gateway.insert_event(outgoing)
            except EventAlreadyExists:
                existing = self._gateway.get_event(outgoing.id)
                if not existing:
                    raise RetryableGatewayError("Созданное событие ещё не доступно для проверки.")
                if not self._matches_insert(existing, task.uid, reservation):
                    raise TerminalGatewayError("HTTP 409. Идентификатор события уже занят.")
                remote = self._merge_event(op, task, existing, reservation["original"])
            if not self._matches_insert(remote, task.uid, reservation):
                raise TerminalGatewayError("HTTP 409. Не удалось подтвердить создание события.")
        elif task.google_calendar_recurring_event_id:
            # Recurring instances have a different contract, including their
            # own time-edit flow. Ordinary three-way reconciliation excludes them.
            patch = calendar_mapper.task_to_event_patch(task)
            remote = self._gateway.patch_event(previous_event_id, patch)
        else:
            remote = self._patch_ordinary(op, task)

        # A three-way merge can include a phone edit. Copy those values into
        # Planner atomically, only if this exact version is still pending.
        if (remote.is_ordinary_event
                and ordinary_events.fields(remote) != ordinary_events.fields(
                    calendar_mapper.task_to_event(task))):
            updated = calendar_mapper.apply_event_to_task(remote, replace(task))
            if not self._repository.apply_calendar_update(updated, task, for_operation=op.id):
                raise RetryableGatewayError("Задача изменилась во время объединения версий.")
            self._remember_event(remote)
            if previous_event_id is None:
                self._store.clear_reservation(task.uid, remote.id)
            return

        merged = self._repository.update_calendar_metadata(
            task.uid, remote.id, remote.etag, previous_event_id,
        )
        current = self._repository.get_by_uid(task.uid)
        if not merged or current is None or current.google_calendar_event_id != remote.id:
            # A create may finish after unschedule/delete. Its event still
            # exists remotely; persist cleanup instead of resurrecting a task.
            if previous_event_id is None:
                if current is None or current.google_calendar_event_id != remote.id:
                    self._store.enqueue_event_cleanup(task.uid, remote.id)
                self._store.clear_reservation(task.uid, remote.id)
            return
        self._remember_event(remote)
        if previous_event_id is None:
            self._store.clear_reservation(task.uid, remote.id)
        if current.is_deleted:
            self._store.enqueue_delete(task.uid, payload={"event_id": remote.id})
        elif current.start is None:
            self._store.enqueue_event_cleanup(task.uid, remote.id)
        elif current.updated_at != task.updated_at:
            # This also covers the short gap between a local repository write
            # and its queue write. Acknowledge only the old operation below.
            record_local_update(self._store, current)

    def _remember_event(self, event: CalendarEvent) -> None:
        if (not event.is_ordinary_event or not event.id or not event.etag
                or event.is_cancelled or event.start is None or event.end is None):
            return
        self._store.set_state(
            "ordinary_base:" + event.id,
            json.dumps({"etag": event.etag, "fields": ordinary_events.fields(event),
                        "updated": event.updated_at.isoformat() if event.updated_at else None},
                       ensure_ascii=False),
        )

    def _ordinary_snapshot(self, task: Task) -> dict:
        if not task.google_calendar_event_id or not task.google_calendar_etag:
            return {}
        saved = json.loads(self._store.get_state(
            "ordinary_base:" + task.google_calendar_event_id) or "{}")
        return saved if saved.get("etag") == task.google_calendar_etag else {}

    @staticmethod
    def _ordinary_local_fields(task: Task, base: dict) -> dict:
        fields = ordinary_events.fields(calendar_mapper.task_to_event(task))
        # An empty Google title has a local display fallback. Editing the
        # time or description must not publish that fallback as a rename.
        if base.get("summary") == "" and task.title == calendar_mapper.UNTITLED_EVENT:
            fields["summary"] = ""
        return fields

    def _newer_than_last_google_version(self, event: CalendarEvent, task: Task) -> bool:
        # SQLite stamps a pulled edit with this computer's clock. A later
        # phone edit may predate that stamp. Compare server times only when
        # both the ETag and all locally editable event fields still match.
        if (not event.is_ordinary_event or not event.etag or not event.updated_at
                or task.google_calendar_recurring_event_id or not task.start):
            return False
        saved = self._ordinary_snapshot(task)
        base = saved.get("fields")
        return bool(base and saved.get("updated")
                    and event.updated_at > datetime.fromisoformat(saved["updated"])
                    and self._ordinary_local_fields(task, base) == base)

    @staticmethod
    def _matches_insert(event: CalendarEvent, uid: str, reservation: dict) -> bool:
        private = event.private_extended_properties
        return bool(event.is_ordinary_event and not event.is_cancelled and event.etag
                    and event.id == reservation.get("id")
                    and private.get("plannerTaskUid") == uid
                    and private.get("plannerInsert") == reservation.get("token"))

    def _pending_insert_echo(self, event: CalendarEvent) -> bool:
        """Don't import our own POST as a second task while its reply is missing."""
        uid = event.private_extended_properties.get("plannerTaskUid")
        if not uid or event.is_cancelled:
            return False
        reservation = json.loads(self._store.get_state("ordinary_insert:" + uid) or "{}")
        if not self._matches_insert(event, uid, reservation):
            return False
        pending = [row for row in self._store.snapshot_task_ops(uid)
                   if row["op"] == OpKind.CREATE.value]
        current = self._repository.get_by_uid(uid)
        if current and current.is_scheduled and not current.is_deleted:
            # Accept an unmodified echo as the lost acknowledgement. Binding
            # immediately also makes a subsequent local delete target this ID.
            # Otherwise reconcile on retry, using the ID and a fresh GET.
            if (not pending or current.google_calendar_event_id is not None
                    or ordinary_events.fields(event) != reservation["original"]):
                return True
            if self._repository.update_calendar_metadata(uid, event.id, event.etag, None):
                self._remember_event(event)
                self._store.clear_reservation(uid, event.id)
                if ordinary_events.fields(calendar_mapper.task_to_event(current)) == reservation["original"]:
                    self._store.remove_op(pending[0]["id"])
                return True
            current = self._repository.get_by_uid(uid)
            if current and current.is_scheduled and not current.is_deleted:
                return True
        # User cancelled the create while it was in flight. Never clean up
        # an event somebody has already changed since the lost POST.
        if ordinary_events.fields(event) != reservation["original"]:
            return False
        self._store.enqueue_event_cleanup(uid, event.id)
        self._store.clear_reservation(uid, event.id)
        return True

    def _patch_ordinary(self, op: PendingOp, task: Task) -> CalendarEvent:
        event_id = task.google_calendar_event_id
        base = self._ordinary_snapshot(task).get("fields", {})
        desired = self._ordinary_local_fields(task, base)
        changes = ordinary_events.patch(ordinary_events.changed(base, desired))
        # An older local database may have only the ETag. It is still safe to
        # write conditionally, but not to guess the winner after a conflict.
        etag = task.google_calendar_etag
        if etag and changes:
            try:
                return self._gateway.patch_event(event_id, changes, expected_etag=etag)
            except EventVersionChanged:
                pass
        current = self._gateway.get_event(event_id)
        if not current or current.id != event_id or current.is_cancelled:
            raise TerminalGatewayError("HTTP 410. Связанное событие удалено.")
        return self._merge_event(op, task, current, base)

    def _merge_event(self, op: PendingOp, task: Task,
                     current: CalendarEvent, base: dict) -> CalendarEvent:
        if not current.etag or not current.is_ordinary_event:
            raise TerminalGatewayError("HTTP 412. Изменился тип события или нет версии Google.")
        changes, review = ordinary_events.reconcile(
            base, self._ordinary_local_fields(task, base), current,
            json.loads(op.payload_json or "{}"),
        )
        if review:
            self._store.record_event_conflict(op.id, review)
            raise EventVersionChanged("HTTP 412. Конфликт изменений в Planner и Google Calendar.")
        if not changes:
            return current
        if not self._store.is_pending_op(op.id):
            raise RetryableGatewayError("Операция устарела.")
        try:
            return self._gateway.patch_event(current.id, changes, expected_etag=current.etag)
        except EventVersionChanged as exc:
            # The event changed even between GET and PATCH. Start with a
            # fresh read next cycle, never fall back to an unconditional write.
            raise RetryableGatewayError("Событие снова изменилось. Нужна повторная сверка.") from exc

    def _push_delete(self, op: PendingOp, task: Optional[Task]) -> None:
        # The explicit target belongs to this operation. A task may already
        # have been rescheduled and linked to an entirely different event.
        event_id = json.loads(op.payload_json).get("event_id") if op.payload_json else None
        if event_id is None and task is not None:
            event_id = task.google_calendar_event_id
        if event_id:
            self._gateway.delete_event(event_id)

    # ---- применение одного удалённого изменения --------------------------------------

    def _apply_remote_event(self, event: CalendarEvent) -> None:
        known_master = self._known_external_master(event)
        linked_master = self._linked_master(event.id)
        if event.is_recurring_master or known_master is not None or linked_master is not None:
            self.last_pull_stats.recurring_masters += 1
            if event.is_cancelled:
                self.last_pull_stats.cancelled_masters += 1
            self._apply_remote_master(event, known_master, linked_master)
            return

        if event.is_recurring_instance:
            self.last_pull_stats.recurring_instances += 1
            linked_parent = self._linked_master(event.recurring_event_id)
            if linked_parent is not None:
                if self._quarantine_linked_instance(event, linked_parent):
                    self.last_pull_stats.linked_instance_changes_quarantined += 1
                return
            if self._handle_adoption_instance_pull(event):
                return
            self._record_external_exception(event)
        else:
            self.last_pull_stats.ordinary_events += 1

        stored = self._repository.get_by_google_event_id(event.id)
        task = replace(stored) if stored is not None else None

        if task is None:
            if (event.is_cancelled or self._store.has_event_delete(event.id)
                    or self._pending_insert_echo(event)):
                return  # detached events awaiting cleanup must not reappear
            self._repository.add(calendar_mapper.event_to_new_task(event))
            self._remember_event(event)
            return

        if self._store.has_unsynced_op(task.uid):
            # Failed as well as pending writes must not lose local changes.
            logger.debug("Pending-операция защищает задачу %s от pull", task.uid)
            return

        if event.is_cancelled:
            if not task.is_deleted:
                tombstone = replace(task)
                tombstone.mark_deleted()
                self._repository.apply_calendar_update(tombstone, task)
            return

        if task.is_deleted:
            # Липкий тумбстоун: delete уже допушен, remote-правку игнорируем.
            return

        if event.etag is not None and event.etag == task.google_calendar_etag:
            return  # эхо нашего собственного push-а

        if event.updated_at is None or event.updated_at == task.updated_at:
            # Политика №4: ничья — локальная версия остаётся.
            logger.debug("Ничья updated_at по задаче %s: оставляем локальную", task.uid)
            return
        if event.updated_at > task.updated_at or self._newer_than_last_google_version(event, task):
            updated = calendar_mapper.apply_event_to_task(event, replace(task))
            if self._repository.apply_calendar_update(updated, task):
                self._remember_event(event)
        else:
            # Локальная новее: не затираем, а пушим её в календарь.
            record_local_update(self._store, task)

    # ---- recurring-master catalog (read-only remote discovery) ----------------

    def _known_external_master(
        self, event: CalendarEvent
    ) -> Optional[ExternalCalendarSeries]:
        if self._external_series_repository is None or not event.id:
            return None
        return self._external_series_repository.get(
            self._external_series_provider,
            self._external_series_calendar_id,
            event.id,
        )

    def _linked_master(self, remote_event_id: Optional[str]):
        if self._series_link_store is None or not remote_event_id:
            return None
        return self._series_link_store.get_link_by_remote(
            self._external_series_provider,
            self._external_series_calendar_id,
            remote_event_id,
        )

    @staticmethod
    def _event_schedule(event: CalendarEvent) -> Optional[SeriesSchedule]:
        recurrence_start = event.recurrence_start or event.start
        if recurrence_start is None:
            return None
        if event.is_all_day:
            start_day = (recurrence_start if isinstance(recurrence_start, date)
                         and not isinstance(recurrence_start, datetime)
                         else recurrence_start.date())
            return SeriesSchedule(
                start_date=start_day,
                all_day=True,
                timezone_name=event.start_timezone or "UTC",
            )
        if not isinstance(recurrence_start, datetime):
            return None
        return SeriesSchedule(
            start_date=recurrence_start.date(),
            all_day=False,
            local_time=recurrence_start.time().replace(tzinfo=None),
            duration_minutes=None,
            timezone_name=event.start_timezone or "UTC",
        )

    def _apply_remote_master(
        self,
        event: CalendarEvent,
        existing: Optional[ExternalCalendarSeries],
        linked=None,
    ) -> None:
        # Phase 3.2B3C1: an active remote split plan classifies its two
        # masters BEFORE ordinary B3A conflict handling.  Expected split
        # echoes update plan ETags; unexpected changes mark the plan conflict;
        # neither master ever becomes an ordinary Task or an unowned external
        # master while the plan is active.
        if self._handle_adoption_master_pull(event):
            return
        if self._handle_split_master_pull(event):
            return
        repository = self._external_series_repository
        # Compatibility mode for older engine construction: the classification
        # still prevents an ordinary Task even when no catalog was supplied.
        if repository is None:
            return
        if not event.id:
            raise ValueError("Recurring master does not have a remote event id.")
        seen_at = utc_now()
        if event.is_cancelled:
            if existing is not None:
                repository.mark_deleted(
                    self._external_series_provider,
                    self._external_series_calendar_id,
                    event.id,
                    etag=event.etag,
                    remote_updated_at=event.updated_at,
                    seen_at=seen_at,
                )
            if linked is not None:
                mark_remote_deleted = getattr(
                    self._series_link_store, "mark_remote_deleted", None
                )
                if callable(mark_remote_deleted):
                    # v9: one transaction cancels pending work, supersedes a
                    # pending explicit resolution and records the dead master.
                    mark_remote_deleted(
                        linked.series_uid,
                        error="Связанный мастер Google удалён.",
                        remote_etag=event.etag,
                        remote_updated_at=event.updated_at,
                    )
                else:  # pragma: no cover - legacy store compatibility
                    self._series_link_store.cancel_pending_ops(linked.series_uid)
                    self._series_link_store.set_link_status(
                        linked.series_uid,
                        SeriesLinkStatus.REMOTE_DELETED,
                        error="Связанный мастер Google удалён.",
                        remote_etag=event.etag,
                        remote_updated_at=event.updated_at,
                    )
            return

        schedule = self._event_schedule(event)
        parsed = parse_google_recurrence(
            event.recurrence_lines, schedule=schedule
        )
        if not parsed.supported:
            self.last_pull_stats.unsupported_masters += 1
        catalog_start = event.recurrence_start or event.start
        start_value = catalog_start.isoformat() if catalog_start is not None else ""
        end_value = event.end.isoformat() if event.end is not None else ""
        remote_payload_hash = event.private_extended_properties.get(
            PLANNER_PAYLOAD_HASH_PROPERTY
        )
        remote_series_uid = event.private_extended_properties.get(
            PLANNER_SERIES_UID_PROPERTY
        )
        raw = dict(event.raw_payload or {})
        if not raw:
            try:
                from planner_desktop.sync.calendar_series_mapper import (
                    master_event_to_owned_payload,
                )

                raw = master_event_to_owned_payload(event)
                raw.update(
                    {
                        "id": event.id,
                        "etag": event.etag,
                        "status": event.status,
                    }
                )
            except (TypeError, ValueError):
                raw = {}
        duration_minutes = None
        if event.start is not None and event.end is not None:
            try:
                duration_minutes = int(
                    (event.end - event.start).total_seconds() // 60
                )
            except (AttributeError, TypeError):
                if event.is_all_day:
                    duration_minutes = int((event.end - event.start).days * 1440)
        previous_exception_count = existing.exception_count if existing else 0
        previous_exception_dates = (
            existing.exception_dates_json if existing else "[]"
        )
        repository.upsert(ExternalCalendarSeries(
            provider=self._external_series_provider,
            calendar_id=self._external_series_calendar_id,
            remote_event_id=event.id,
            etag=event.etag,
            title=event.summary,
            description=event.description,
            start_kind=(EXTERNAL_START_ALL_DAY if event.is_all_day
                        else EXTERNAL_START_TIMED),
            start_value=start_value,
            end_value=end_value,
            timezone_name=event.start_timezone,
            recurrence_lines=event.recurrence_lines,
            parsed_rule=parsed.planner_rule,
            support_status=parsed.support.value,
            unsupported_reason=parsed.readable_reason or None,
            remote_status=event.status,
            remote_updated_at=event.updated_at,
            first_seen_at=seen_at,
            last_seen_at=seen_at,
            deleted_at=seen_at if event.is_cancelled else None,
            planner_owned=bool(remote_series_uid),
            linked_series_uid=(linked.series_uid if linked is not None else None),
            planner_payload_hash=remote_payload_hash,
            raw_snapshot_json=json.dumps(
                raw,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            private_properties_json=json.dumps(
                event.private_extended_properties,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            calendar_access_role=self._calendar_access_role,
            organizer_self=(
                bool((raw.get("organizer") or {}).get("self"))
                if raw.get("organizer") is not None
                else None
            ),
            event_type=str(raw.get("eventType") or "default"),
            locked=bool(raw.get("locked")),
            exception_count=previous_exception_count,
            exception_dates_json=previous_exception_dates,
            duration_minutes=duration_minutes,
            adopted_series_uid=(
                linked.series_uid
                if linked is not None
                and getattr(linked, "link_origin", "") == "adopted_external"
                else (existing.adopted_series_uid if existing else None)
            ),
            adoption_state=(existing.adoption_state if existing else None),
        ))
        if linked is not None:
            etag_matches = (
                linked.remote_etag is None or event.etag == linked.remote_etag
            )
            hash_matches = (
                linked.last_synced_payload_hash is not None
                and remote_payload_hash == linked.last_synced_payload_hash
                and remote_series_uid == linked.series_uid
            )
            if etag_matches and hash_matches:
                # A recorded conflict or dead master never self-heals from an
                # echo: foreign edits do not update the private markers, so a
                # marker match here proves nothing.  Only an explicit user
                # resolution (Phase 3.2B3A) clears these states.
                if linked.link_status in (
                    SeriesLinkStatus.CONFLICT,
                    SeriesLinkStatus.REMOTE_DELETED,
                ):
                    return
                linked.remote_etag = event.etag
                linked.remote_updated_at = event.updated_at
                linked.last_error = None
                # Preserve a pending local op; an echo cannot silently make it
                # synced before its write succeeds.
                if linked.link_status not in (
                    SeriesLinkStatus.PENDING_CREATE,
                    SeriesLinkStatus.PENDING_UPDATE,
                    SeriesLinkStatus.PENDING_DELETE,
                ):
                    linked.link_status = SeriesLinkStatus.SYNCED
                self._series_link_store.update_link(linked)
            else:
                self._persist_linked_master_mismatch(event, linked)

    def _handle_adoption_master_pull(self, event: CalendarEvent) -> bool:
        """Suppress claimed echoes/orphans before ordinary catalog ownership."""
        store = self._adoption_store
        if store is None or not event.id:
            return False
        plan = store.get_active_adoption(
            self._external_series_provider,
            self._external_series_calendar_id,
            event.id,
        )
        if plan is None:
            return False
        from planner_desktop.domain.google_series_split import (
            master_content_fingerprint,
        )
        from planner_desktop.domain.series_adoption import (
            PLANNER_ADOPTION_ID_PROPERTY,
            SeriesAdoptionState,
        )
        from planner_desktop.sync.calendar_series_mapper import (
            master_event_to_owned_payload,
        )

        if event.is_cancelled:
            store.mark_remote_deleted(plan.id)
            return True
        try:
            actual_hash = master_content_fingerprint(
                master_event_to_owned_payload(event)
            )
        except (TypeError, ValueError):
            actual_hash = None
        if plan.state is SeriesAdoptionState.PENDING:
            # Keep the row externally visible.  A change after acknowledgement
            # invalidates the pending plan but is still persisted below.
            if (
                event.etag != plan.remote_etag_base
                or actual_hash != plan.canonical_remote_payload_hash
            ):
                store.mark_conflict(
                    plan.id,
                    "Master изменён после подтверждения импорта.",
                    json.dumps(
                        event.raw_payload or {},
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                )
                self.last_pull_stats.adoption_conflicts_detected += 1
            return False
        if plan.state in (
            SeriesAdoptionState.REMOTE_CLAIMED,
            SeriesAdoptionState.LOCAL_FINALIZE_PENDING,
            SeriesAdoptionState.ROLLBACK_PENDING,
        ):
            private = event.private_extended_properties
            expected_identity = (
                str(private.get(PLANNER_ADOPTION_ID_PROPERTY) or "")
                == str(plan.id)
            )
            if expected_identity and actual_hash == plan.canonical_remote_payload_hash:
                if event.etag:
                    store.update_claimed_etag(plan.id, event.etag)
                return True
            store.mark_conflict(
                plan.id,
                "Claimed master неожиданно изменён до локальной финализации.",
                json.dumps(
                    event.raw_payload or {},
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            self.last_pull_stats.adoption_conflicts_detected += 1
            return True
        return False

    def _handle_adoption_instance_pull(self, event: CalendarEvent) -> bool:
        store = self._adoption_store
        if store is None or not event.recurring_event_id:
            return False
        plan = store.get_active_adoption(
            self._external_series_provider,
            self._external_series_calendar_id,
            event.recurring_event_id,
        )
        if plan is None:
            return False
        store.mark_conflict(
            plan.id,
            "Во время импорта обнаружен изменённый или отменённый экземпляр.",
            json.dumps(
                event.raw_payload or {},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
        )
        self.last_pull_stats.adoption_conflicts_detected += 1
        return True

    def _record_external_exception(self, event: CalendarEvent) -> None:
        repository = self._external_series_repository
        if (
            repository is None
            or not event.recurring_event_id
            or event.original_start is None
        ):
            return
        existing = repository.get(
            self._external_series_provider,
            self._external_series_calendar_id,
            event.recurring_event_id,
        )
        if existing is None:
            return
        dates = list(existing.exception_dates)
        value = event.original_start.isoformat()
        if value not in dates:
            dates.append(value)
        existing.exception_count = max(existing.exception_count, len(dates))
        existing.exception_dates_json = json.dumps(
            dates, ensure_ascii=False, separators=(",", ":")
        )
        repository.upsert(existing)

    def _handle_split_master_pull(self, event: CalendarEvent) -> bool:
        """Split-aware master classification; True when fully handled here."""
        store = self._split_store
        if store is None or not event.id:
            return False
        plan = store.get_active_plan_by_source_remote(event.id)
        if plan is not None:
            return self._handle_split_source_pull(event, plan)
        plan = store.get_plan_by_successor_remote(event.id)
        if plan is not None and plan.is_active:
            return self._handle_split_successor_pull(event, plan)
        return False

    @staticmethod
    def _pulled_master_hash(event: CalendarEvent) -> Optional[str]:
        from planner_desktop.domain.google_series_split import (
            master_content_fingerprint,
        )
        from planner_desktop.sync.calendar_series_mapper import (
            master_event_to_owned_payload,
        )

        try:
            # RRULE-normalized: an echo of our own write hashes equally even
            # after Google canonicalizes the stored recurrence line.
            return master_content_fingerprint(
                master_event_to_owned_payload(event)
            )
        except (TypeError, ValueError):
            return None

    def _handle_split_source_pull(self, event: CalendarEvent, plan) -> bool:
        store = self._split_store
        if event.is_cancelled:
            # Recorded without automatic recreation (Part 12).
            store.mark_conflict(
                plan.id,
                "Исходный мастер отменён в Google во время разделения.",
            )
            self.last_pull_stats.split_conflicts_detected += 1
            return True
        actual_hash = self._pulled_master_hash(event)
        if actual_hash == plan.source_trimmed_payload_hash:
            # Expected echo of our own trim: refresh the acknowledged ETag.
            if event.etag:
                store.update_remote_etags(
                    plan.id, source_trimmed_remote_etag=event.etag
                )
            return True
        if actual_hash == plan.source_original_payload_hash:
            return True  # pre-trim state, nothing unexpected yet
        store.mark_conflict(
            plan.id,
            "Исходный мастер изменён вне Planner во время разделения; "
            "план остановлен.",
        )
        self.last_pull_stats.split_conflicts_detected += 1
        return True

    def _handle_split_successor_pull(self, event: CalendarEvent, plan) -> bool:
        from planner_desktop.domain.google_series_split import (
            RemoteSeriesSplitStatus,
        )

        store = self._split_store
        if event.is_cancelled:
            if plan.state in (
                RemoteSeriesSplitStatus.SUCCESSOR_REMOVED_FOR_ROLLBACK,
                RemoteSeriesSplitStatus.ROLLBACK_PENDING,
            ):
                return True  # expected rollback deletion echo
            if plan.state in (
                RemoteSeriesSplitStatus.SUCCESSOR_CREATED,
                RemoteSeriesSplitStatus.LOCAL_FINALIZE_PENDING,
            ):
                store.mark_conflict(
                    plan.id,
                    "Мастер-преемник отменён в Google до завершения "
                    "разделения; автоматическое пересоздание отключено.",
                )
                self.last_pull_stats.split_conflicts_detected += 1
            return True
        actual_hash = self._pulled_master_hash(event)
        if actual_hash == plan.successor_payload_hash:
            # Expected echo of our own insert, associated with the reserved
            # successor series UID; never an unowned external master.
            if event.etag:
                store.update_remote_etags(
                    plan.id, successor_remote_etag=event.etag
                )
            return True
        if plan.state in (
            RemoteSeriesSplitStatus.SUCCESSOR_CREATED,
            RemoteSeriesSplitStatus.LOCAL_FINALIZE_PENDING,
        ):
            store.mark_conflict(
                plan.id,
                "Мастер-преемник изменён вне Planner до завершения "
                "разделения; план остановлен.",
            )
            self.last_pull_stats.split_conflicts_detected += 1
        return True

    def _persist_linked_master_mismatch(self, event: CalendarEvent, linked) -> None:
        """Unexpected remote master state for an active link (Phase 3.2B3A).

        Never overwrites the local series and never queues an automatic
        UPDATE.  A live conflict gets its stored snapshot/etag/hash base
        refreshed (a stale acknowledged decision becomes superseded inside
        ``record_conflict``); a ``remote_deleted`` master that reappeared at
        the old id is only recorded as a diagnostic — no automatic relink.
        """
        from planner_desktop.sync.calendar_series_mapper import (
            remote_master_snapshot_json,
        )

        record_conflict = getattr(self._series_link_store, "record_conflict", None)
        if not callable(record_conflict):  # pragma: no cover - legacy store
            self._series_link_store.cancel_pending_ops(linked.series_uid)
            self._series_link_store.set_link_status(
                linked.series_uid,
                SeriesLinkStatus.CONFLICT,
                error=(
                    "Мастер Google изменён вне Planner. Локальная серия "
                    "сохранена; автоматическая перезапись отключена."
                ),
                remote_etag=event.etag,
                remote_updated_at=event.updated_at,
            )
            return
        snapshot_json = remote_master_snapshot_json(event)
        remote_payload_hash = event.private_extended_properties.get(
            PLANNER_PAYLOAD_HASH_PROPERTY
        )
        if linked.link_status is SeriesLinkStatus.REMOTE_DELETED:
            self._series_link_store.note_remote_reappeared(
                linked.series_uid,
                remote_etag=event.etag,
                remote_updated_at=event.updated_at,
                remote_snapshot_json=snapshot_json,
            )
            return
        record_conflict(
            linked.series_uid,
            reason=(
                "Мастер Google изменён вне Planner. Локальная серия "
                "сохранена; автоматическая перезапись отключена."
            ),
            remote_etag=event.etag,
            remote_payload_hash=remote_payload_hash,
            remote_snapshot_json=snapshot_json,
            remote_updated_at=event.updated_at,
        )

    def _quarantine_linked_instance(self, event: CalendarEvent, linked) -> bool:
        if self._series_link_store is None or not event.id:
            return False
        if (
            self._occurrence_sync_store is not None
            and self._series_repository is not None
        ):
            return self._handle_owned_linked_instance(event, linked)
        original_start = (
            event.original_start.isoformat() if event.original_start is not None else ""
        )
        payload = {
            "id": event.id,
            "status": event.status,
            "recurringEventId": event.recurring_event_id,
            "originalStartTime": original_start,
            "summary": event.summary,
            "description": event.description,
            "start": event.start.isoformat() if event.start is not None else None,
            "end": event.end.isoformat() if event.end is not None else None,
        }
        seen = utc_now()
        self._series_link_store.upsert_occurrence_change(
            RemoteOccurrenceChange(
                provider=linked.provider,
                calendar_id=linked.calendar_id,
                remote_master_event_id=linked.remote_event_id,
                remote_instance_event_id=event.id,
                original_start_value=original_start,
                status=event.status,
                payload_json=json.dumps(
                    payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ),
                remote_etag=event.etag,
                remote_updated_at=event.updated_at,
                first_seen_at=seen,
                last_seen_at=seen,
            )
        )
        return True

    def _handle_owned_linked_instance(self, event: CalendarEvent, linked) -> bool:
        """Match exact originalStartTime and quarantine without Task import."""
        from planner_desktop.domain.google_occurrence import (
            OccurrenceSyncStatus,
            canonical_occurrence_payload_fingerprint,
            google_original_start_to_occurrence_key,
            local_occurrence_to_google_original_start,
        )

        series = self._series_repository.get_by_uid(linked.series_uid)
        if series is None or series.is_deleted:
            return False
        raw = dict(event.raw_payload or {})
        if not raw:
            original = (
                {"date": event.original_start.isoformat()}
                if isinstance(event.original_start, date)
                and not isinstance(event.original_start, datetime)
                else {
                    "dateTime": (
                        event.original_start.isoformat()
                        if event.original_start is not None else ""
                    ),
                    "timeZone": (
                        event.original_start_timezone
                        or series.schedule.timezone_name
                    ),
                }
            )
            raw = {
                "id": event.id,
                "etag": event.etag,
                "status": event.status,
                "recurringEventId": event.recurring_event_id,
                "originalStartTime": original,
                "summary": event.summary,
                "description": event.description,
                "start": (
                    {"date": event.start.isoformat()}
                    if isinstance(event.start, date)
                    and not isinstance(event.start, datetime)
                    else {
                        "dateTime": event.start.isoformat() if event.start else "",
                        "timeZone": event.start_timezone or series.schedule.timezone_name,
                    }
                ),
                "end": (
                    {"date": event.end.isoformat()}
                    if isinstance(event.end, date)
                    and not isinstance(event.end, datetime)
                    else {
                        "dateTime": event.end.isoformat() if event.end else "",
                        "timeZone": event.end_timezone or series.schedule.timezone_name,
                    }
                ),
            }
        original = raw.get("originalStartTime") or {}
        try:
            key = google_original_start_to_occurrence_key(series, original)
            identity = local_occurrence_to_google_original_start(series, key)
        except ValueError:
            # Wrong kind/timezone/slot is still retained for diagnostics, but
            # cannot be attached to an arbitrary local occurrence.
            seen = utc_now()
            self._occurrence_sync_store.upsert_occurrence_change(
                RemoteOccurrenceChange(
                    provider=linked.provider,
                    calendar_id=linked.calendar_id,
                    remote_master_event_id=linked.remote_event_id,
                    remote_instance_event_id=event.id,
                    original_start_value=json.dumps(
                        original, sort_keys=True, separators=(",", ":")
                    ),
                    status=event.status,
                    payload_json=json.dumps(
                        raw, ensure_ascii=False, sort_keys=True,
                        separators=(",", ":")
                    ),
                    remote_etag=event.etag,
                    remote_updated_at=event.updated_at,
                    first_seen_at=seen,
                    last_seen_at=seen,
                    resolution_status="unresolved",
                    resolution_error=(
                        "originalStartTime не соответствует локальной серии"
                    ),
                )
            )
            return True
        occurrence_link = self._occurrence_sync_store.ensure_occurrence_link(
            series.uid, key, linked, identity
        )
        remote_hash = canonical_occurrence_payload_fingerprint(raw)
        cancelled = event.is_cancelled
        echo = (
            occurrence_link.last_synced_remote_hash == remote_hash
            and (
                (cancelled and occurrence_link.sync_status is OccurrenceSyncStatus.CANCELLED)
                or (
                    not cancelled
                    and occurrence_link.sync_status
                    in (
                        OccurrenceSyncStatus.SYNCED_EXCEPTION,
                        OccurrenceSyncStatus.PENDING_UPDATE,
                    )
                )
            )
        )
        if echo:
            occurrence_link.remote_instance_event_id = event.id
            occurrence_link.remote_etag = event.etag
            occurrence_link.remote_updated_at = event.updated_at
            occurrence_link.is_cancelled_remote = cancelled
            self._occurrence_sync_store.update_occurrence_link(occurrence_link)
            resolved = self._occurrence_sync_store.resolve_matching_quarantine(
                series.uid, key, resolution_kind="echo"
            )
            self.last_pull_stats.occurrence_quarantine_resolved += resolved
            return False
        seen = utc_now()
        change = self._occurrence_sync_store.upsert_occurrence_change(
            RemoteOccurrenceChange(
                provider=linked.provider,
                calendar_id=linked.calendar_id,
                remote_master_event_id=linked.remote_event_id,
                remote_instance_event_id=event.id,
                original_start_value=identity.value,
                status=event.status,
                payload_json=json.dumps(
                    raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ),
                remote_etag=event.etag,
                remote_updated_at=event.updated_at,
                first_seen_at=seen,
                last_seen_at=seen,
                matched_series_uid=series.uid,
                matched_occurrence_key=key,
                resolution_status="unresolved",
            )
        )
        self._occurrence_sync_store.record_remote_conflict(
            series.uid,
            key,
            reason=(
                "Экземпляр Google отменён вне Planner."
                if cancelled else "Экземпляр Google изменён вне Planner."
            ),
            snapshot=raw,
            remote_instance_event_id=event.id,
            remote_etag=event.etag,
            remote_updated_at=event.updated_at,
            cancelled=cancelled,
        )
        self.last_pull_stats.occurrence_conflicts_detected += 1
        if cancelled:
            self.last_pull_stats.occurrence_remote_cancellations += 1
        return True
