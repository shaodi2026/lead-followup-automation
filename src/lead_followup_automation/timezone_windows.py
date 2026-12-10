"""Timezone-aware send windows (v2).

A follow-up scheduled for "09:00" should mean 09:00 where the *lead*
is, not where the sender sits. Each lead carries a ``timezone`` field
(IANA name, default ``Asia/Shanghai``); this module converts cadence
due-dates into concrete UTC send instants inside the lead's local
working window, and builds cross-timezone schedule tables.

Rules:
- the local window defaults to 09:00-18:00 local, Mon-Fri;
- a due date is first mapped to the window start on that local date,
  then rolled forward to the next business day if it lands on a
  weekend or before ``not_before``;
- all conversions go through :mod:`zoneinfo`, so DST transitions are
  handled by the stdlib tz database, never by fixed offsets.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .cadence import Cadence, FollowUpTask
from .leads import Lead


def load_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise ValueError(f"unknown timezone: {name!r}") from exc


@dataclass
class SendWindow:
    start: time = time(9, 0)
    end: time = time(18, 0)
    business_days_only: bool = True

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("send window end must be after start")

    def contains(self, local_dt: datetime) -> bool:
        if self.business_days_only and local_dt.weekday() >= 5:
            return False
        return self.start <= local_dt.time() < self.end


DEFAULT_WINDOW = SendWindow()


def to_local(dt_utc: datetime, tz_name: str) -> datetime:
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    return dt_utc.astimezone(load_zone(tz_name))


def to_utc(local_dt: datetime, tz_name: str) -> datetime:
    if local_dt.tzinfo is None:
        local_dt = local_dt.replace(tzinfo=load_zone(tz_name))
    return local_dt.astimezone(timezone.utc)


def utc_offset_hours(tz_name: str, on: date | None = None) -> float:
    """UTC offset (hours) of a zone on a date; exposes DST differences."""
    zone = load_zone(tz_name)
    probe = datetime.combine(on or date(2026, 1, 15), time(12, 0), tzinfo=zone)
    offset = probe.utcoffset()
    return offset.total_seconds() / 3600.0 if offset else 0.0


def next_send_time(tz_name: str, not_before_utc: datetime,
                   window: SendWindow | None = None) -> datetime:
    """Earliest UTC instant >= not_before that lies in the local window."""
    window = window or DEFAULT_WINDOW
    zone = load_zone(tz_name)
    if not_before_utc.tzinfo is None:
        not_before_utc = not_before_utc.replace(tzinfo=timezone.utc)
    local = not_before_utc.astimezone(zone)
    candidate = local
    for _ in range(370):  # bounded search: at most ~a year of days
        if window.contains(candidate):
            return candidate.astimezone(timezone.utc)
        # jump to the next window start
        same_day_start = datetime.combine(candidate.date(), window.start, tzinfo=zone)
        if candidate < same_day_start and not (window.business_days_only and candidate.weekday() >= 5):
            candidate = same_day_start
        else:
            candidate = datetime.combine(candidate.date() + timedelta(days=1),
                                         window.start, tzinfo=zone)
    raise ValueError("no send slot found within a year")  # defensive; unreachable in practice


def send_time_for_due_date(tz_name: str, due: date,
                           window: SendWindow | None = None) -> datetime:
    """UTC send instant for a cadence due-date: window start local time,
    rolled forward past weekends when the window requires business days."""
    window = window or DEFAULT_WINDOW
    zone = load_zone(tz_name)
    local = datetime.combine(due, window.start, tzinfo=zone)
    if window.business_days_only:
        while local.weekday() >= 5:
            local += timedelta(days=1)
    return local.astimezone(timezone.utc)


@dataclass
class ScheduledSend:
    lead_id: str
    step: int
    channel: str
    timezone: str
    due_date: date
    send_at_utc: datetime
    send_at_local: datetime

    def summary(self) -> str:
        return (f"{self.lead_id} step {self.step} via {self.channel}: "
                f"{self.send_at_local:%Y-%m-%d %H:%M} {self.timezone} "
                f"({self.send_at_utc:%Y-%m-%d %H:%M} UTC)")


def schedule_sends(leads: list[Lead], cadence: Cadence | None = None,
                   window: SendWindow | None = None,
                   today: date | None = None) -> list[ScheduledSend]:
    """Expand every lead's cadence into timezone-aware send instants.

    When ``today`` is given, only tasks due on/before it are included
    (mirrors :meth:`Cadence.due_tasks`); won/lost leads are skipped.
    """
    cadence = cadence or Cadence()
    window = window or DEFAULT_WINDOW
    out: list[ScheduledSend] = []
    for lead in leads:
        if lead.status in ("won", "lost"):
            continue
        tasks: list[FollowUpTask] = cadence.schedule(lead)
        for task in tasks:
            if today is not None and not task.is_due(today):
                continue
            send_utc = send_time_for_due_date(lead.timezone, task.due_date, window)
            out.append(ScheduledSend(
                lead_id=lead.lead_id, step=task.step, channel=task.channel,
                timezone=lead.timezone, due_date=task.due_date,
                send_at_utc=send_utc, send_at_local=to_local(send_utc, lead.timezone),
            ))
    return sorted(out, key=lambda s: (s.send_at_utc, s.lead_id, s.step))


def schedule_table(sends: list[ScheduledSend]) -> str:
    if not sends:
        return "No sends scheduled."
    lines = ["lead,step,channel,timezone,local_send,utc_send"]
    for s in sends:
        lines.append(f"{s.lead_id},{s.step},{s.channel},{s.timezone},"
                     f"{s.send_at_local:%Y-%m-%d %H:%M},{s.send_at_utc:%Y-%m-%d %H:%M}")
    return "\n".join(lines)


def group_by_timezone(sends: list[ScheduledSend]) -> dict[str, list[ScheduledSend]]:
    out: dict[str, list[ScheduledSend]] = {}
    for s in sends:
        out.setdefault(s.timezone, []).append(s)
    return out


def is_within_window(tz_name: str, dt_utc: datetime,
                     window: SendWindow | None = None) -> bool:
    window = window or DEFAULT_WINDOW
    return window.contains(to_local(dt_utc, tz_name))
