"""Three-way reconciliation of event fields managed by Planner.

The two ends and the type of a time range form one indivisible value. Only
ordinary events participate, never the separate recurring master workflow.
"""
from __future__ import annotations

from datetime import date, datetime

from planner_desktop.sync.sync_types import CalendarEvent, TerminalGatewayError


def fields(event: CalendarEvent) -> dict:
    if event.start is None or event.end is None:
        raise TerminalGatewayError("Google вернул неполный интервал события.")
    return {
        "summary": event.summary or "",
        "description": event.description or "",
        "time": [event.start.isoformat(), event.end.isoformat(), event.is_all_day],
    }


def patch(changes: dict) -> dict:
    result = dict(changes)
    if "time" in result:
        start, end, all_day = result.pop("time")
        parse = date.fromisoformat if all_day else datetime.fromisoformat
        result.update(start=parse(start), end=parse(end), is_all_day=all_day)
    return result


def changed(base: dict, desired: dict) -> dict:
    return {key: value for key, value in desired.items() if value != base.get(key)}


def reconcile(base: dict, local: dict, remote: CalendarEvent, decision: dict):
    """Return the safe outgoing delta plus a review snapshot if needed.

    A decision authorises only the versions previously shown to the user.
    A changed field or ETag invalidates the decision even during a retry.
    """
    current = fields(remote)
    delta = changed(base, local)
    overlap = [key for key in delta if current[key] not in (base.get(key), local[key])]
    review = {"id": remote.id, "etag": remote.etag, "local": local,
              "remote": current, "overlap": overlap}
    if overlap:
        if decision.get("review") != review or decision.get("choice") not in ("local", "google"):
            return {}, review
        if decision["choice"] == "google":
            for key in overlap:
                del delta[key]
    return patch(changed(current, delta)), None
