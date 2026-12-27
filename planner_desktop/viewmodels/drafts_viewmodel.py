"""Debounced form drafts, separate from saving tasks or queuing Calendar writes."""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from planner_desktop.storage.draft_store import DraftStore

logger = logging.getLogger(__name__)

_CONTEXTS = {"quick-add", "editor:new", "editor:task", "editor:occurrence"}
_EDIT_CONTEXTS = {"editor:task", "editor:occurrence"}
_FIELDS = {
    "title", "notes", "priority", "mode", "dateText", "timeText",
    "durationText", "completed", "tagIds", "recurring", "rule",
    "rulePreset", "ruleCustomVisible", "expanded", "calendarChecked", "allDay",
}

# A schedule and a recurrence rule are each one user choice. Mixing the
# date from one edit with the time from another can create a third appointment.
_GROUPS = (
    ("Название", ("title",)),
    ("Заметки", ("notes",)),
    ("Приоритет", ("priority",)),
    ("Расписание", ("mode", "dateText", "timeText", "durationText")),
    ("Выполнение", ("completed",)),
    ("Теги", ("tagIds",)),
    ("Повторение", ("rule", "rulePreset", "ruleCustomVisible")),
)


def _value(record, keys):
    key = keys[0]
    if key == "tagIds":
        # Renaming a tag can reorder the same set of IDs.
        return sorted(record.get(key) or [])
    if key == "mode":
        mode = record.get(key)
        count = {"none": 1, "allday": 2}.get(mode, len(keys))
        return tuple(record.get(k) for k in keys[:count])
    # The rule preset and panel expansion are presentation details.
    return record.get(key)


def _subset(record, keys):
    return {k: record[k] for k in keys if k in record}


class DraftsViewModel(QObject):
    stateChanged = Signal()

    def __init__(self, store: DraftStore, *,
                 task_exists: Callable[[str], bool] | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._task_exists = task_exists
        self._storage_error = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.flush)

    @Property(str, notify=stateChanged)
    def storageError(self) -> str:
        return self._storage_error

    def _valid_context(self, context: str, uid: str) -> bool:
        return context in _CONTEXTS and bool(uid) == (context in _EDIT_CONTEXTS)

    def _task_is_available(self, context: str, uid: str) -> bool:
        if context not in _EDIT_CONTEXTS or self._task_exists is None:
            return True
        if self._task_exists(uid):
            return True
        # A form cannot recreate a task deleted elsewhere while it was closed.
        self._store.discard(context, uid)
        self._timer.start()
        return False

    @Slot("QVariantMap", "QVariantMap", result="QVariantMap")
    def editorPatch(self, base: dict, fields: dict) -> dict:
        """Keep the original value of each changed field, never a stale full form."""
        changes, originals = {}, {}
        for _, keys in _GROUPS:
            key = keys[0]
            if key not in fields or (key == "rule" and not fields.get("recurring")):
                continue
            if key in base and _value(fields, keys) == _value(base, keys):
                continue
            changes.update(_subset(fields, keys))
            originals.update(_subset(base, keys))
        return {**changes, "_base": originals} if changes else {}

    @Slot("QVariantMap", "QVariantMap", result="QVariantMap")
    def mergeEditorPatch(self, patch: dict, current: dict) -> dict:
        """Rebase non-conflicting fields. Old drafts have no trusted baseline."""
        original = patch.get("_base")
        if not isinstance(original, dict):
            original = {}
        changes, base, conflicts = {}, dict(current), []
        for label, keys in _GROUPS:
            key = keys[0]
            if key not in patch or (key == "rule" and not current.get("recurring")):
                continue
            if _value(current, keys) == _value(patch, keys):
                continue
            changes.update(_subset(patch, keys))
            if key in original and _value(original, keys) == _value(current, keys):
                continue
            conflicts.append({"key": key, "label": label, "latest": _subset(current, keys)})
            # While unresolved the old value is no longer a valid baseline.
            # Even typing it back should not override the newer value.
            for k in keys:
                base.pop(k, None)
        return {"fields": changes, "base": base, "conflicts": conflicts}

    @Slot(str, str, result="QVariantMap")
    def loadDraft(self, context: str, uid: str) -> dict:
        if not self._valid_context(context, uid):
            return {}
        try:
            if not self._task_is_available(context, uid):
                return {}
            allowed = _FIELDS | {"_base"} if context in _EDIT_CONTEXTS else _FIELDS
            return _subset(self._store.load(context, uid), allowed)
        except Exception:
            logger.exception("Could not load form draft")
            return {}

    @Slot(str, str, "QVariantMap")
    def saveDraft(self, context: str, uid: str, payload) -> None:
        if not self._valid_context(context, uid):
            return
        try:
            if not self._task_is_available(context, uid):
                return
            clean = _subset(payload, _FIELDS)
            if context in _EDIT_CONTEXTS and isinstance(payload.get("_base"), dict):
                clean["_base"] = _subset(payload["_base"], _FIELDS)
            if clean:
                self._store.save(context, uid, clean)
            else:
                self._store.discard(context, uid)
            self._timer.start()
        except Exception:
            logger.exception("Could not stage form draft")

    @Slot(str, str)
    def discardDraft(self, context: str, uid: str) -> None:
        if not self._valid_context(context, uid):
            return
        self._store.discard(context, uid)
        self.flush()

    @Slot()
    def flush(self) -> None:
        self._timer.stop()
        try:
            self._store.flush()
            error = ""
        except OSError:
            logger.exception("Could not persist form drafts")
            error = "Черновик сохранён в памяти, но не удалось записать его на диск."
        if error != self._storage_error:
            self._storage_error = error
            self.stateChanged.emit()
