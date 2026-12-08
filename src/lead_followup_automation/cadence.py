"""Follow-up cadence engine: day 1/3/7/14 sequences with business-day skipping."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .leads import Lead

DEFAULT_SEQUENCE: list[int] = [1, 3, 7, 14]


def next_business_day(d: date) -> date:
    """Roll forward past Sat/Sun."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def add_business_days(start: date, n: int) -> date:
    """Add n calendar days then roll to next business day. n=0 -> next biz day of start."""
    return next_business_day(start + timedelta(days=n))


@dataclass
class FollowUpTask:
    lead_id: str
    step: int  # 1-based index in sequence
    due_date: date
    channel: str = "email"

    def is_overdue(self, today: date) -> bool:
        return self.due_date < today

    def is_due(self, today: date) -> bool:
        return self.due_date <= today


@dataclass
class Cadence:
    sequence_days: list[int] = None  # type: ignore[assignment]
    channels: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.sequence_days is None:
            self.sequence_days = list(DEFAULT_SEQUENCE)
        if self.channels is None:
            self.channels = ["email", "sms", "email", "dm"]
        if not self.sequence_days:
            raise ValueError("sequence_days must not be empty")
        if any(d < 0 for d in self.sequence_days):
            raise ValueError("sequence_days must be >= 0")
        if list(self.sequence_days) != sorted(self.sequence_days):
            raise ValueError("sequence_days must be ascending")

    def schedule(self, lead: Lead) -> list[FollowUpTask]:
        tasks: list[FollowUpTask] = []
        for idx, offset in enumerate(self.sequence_days):
            channel = self.channels[idx % len(self.channels)]
            tasks.append(FollowUpTask(
                lead_id=lead.lead_id, step=idx + 1,
                due_date=add_business_days(lead.created_at, offset), channel=channel,
            ))
        return tasks

    def due_tasks(self, leads: list[Lead], today: date, completed: set[tuple[str, int]] | None = None) -> list[FollowUpTask]:
        completed = completed or set()
        out: list[FollowUpTask] = []
        for lead in leads:
            if lead.status in ("won", "lost"):
                continue
            for t in self.schedule(lead):
                if (t.lead_id, t.step) in completed:
                    continue
                if t.is_due(today):
                    out.append(t)
        return sorted(out, key=lambda t: (t.due_date, t.lead_id, t.step))

    def overdue_tasks(self, leads: list[Lead], today: date, completed: set[tuple[str, int]] | None = None) -> list[FollowUpTask]:
        return [t for t in self.due_tasks(leads, today, completed) if t.is_overdue(today)]
