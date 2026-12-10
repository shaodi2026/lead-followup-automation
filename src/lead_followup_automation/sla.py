"""First-response SLA violation detection (v2).

Sales teams promise a first response within a window that depends on
lead grade (A leads are answered fastest). This module checks, for each
lead, whether the first contact happened inside the window, and lists
violations with how late they are.

Semantics:
- the clock starts at ``created_at`` (start of day, UTC) unless a
  ``created_times`` mapping supplies a precise creation datetime;
- the clock stops at ``lead.first_contact_at`` or a ``responses``
  mapping (lead_id -> datetime); leads with no response yet are judged
  against ``now`` and reported as ``pending_overdue`` when past due;
- elapsed time is wall-clock by default; with ``business_hours_only``
  only Mon-Fri 09:00-18:00 local-to-``now`` hours count (weekends and
  nights pause the clock) -- a simple, documented approximation;
- won/lost leads are still checked (the SLA is about first response,
  which happened or not before the outcome), but callers can exclude
  stages via ``skip_stages``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

from .leads import Lead

DEFAULT_SLA_HOURS: dict[str, float] = {"A": 4.0, "B": 24.0, "C": 72.0, "D": 120.0}


@dataclass
class SLAConfig:
    hours_by_grade: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SLA_HOURS))
    business_hours_only: bool = False
    business_start: time = time(9, 0)
    business_end: time = time(18, 0)

    def __post_init__(self) -> None:
        for grade, hours in self.hours_by_grade.items():
            if hours <= 0:
                raise ValueError(f"SLA hours for grade {grade} must be > 0")
        if self.business_end <= self.business_start:
            raise ValueError("business_end must be after business_start")

    def limit_hours(self, grade: str) -> float:
        return self.hours_by_grade.get((grade or "D").upper(),
                                       self.hours_by_grade.get("D", 120.0))


@dataclass
class SLAViolation:
    lead_id: str
    grade: str
    limit_hours: float
    elapsed_hours: float
    overdue_hours: float
    status: str  # "responded_late" | "pending_overdue"
    created_at: datetime
    responded_at: datetime | None

    def summary(self) -> str:
        return (f"{self.lead_id} grade={self.grade} limit={self.limit_hours}h "
                f"elapsed={self.elapsed_hours}h overdue={self.overdue_hours}h ({self.status})")


@dataclass
class SLAReport:
    checked: int
    violations: list[SLAViolation]
    compliant: int
    pending_within_sla: int

    @property
    def compliance_rate(self) -> float:
        return round(100.0 * self.compliant / self.checked, 2) if self.checked else 100.0

    def by_grade(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for v in self.violations:
            out[v.grade] = out.get(v.grade, 0) + 1
        return out

    def summary(self) -> str:
        lines = [f"SLA checked: {self.checked} lead(s)",
                 f"Compliant: {self.compliant} ({self.compliance_rate}%)",
                 f"Pending within SLA: {self.pending_within_sla}",
                 f"Violations: {len(self.violations)}"]
        for v in self.violations:
            lines.append(f"  {v.summary()}")
        return "\n".join(lines)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _business_elapsed_hours(start: datetime, end: datetime, config: SLAConfig) -> float:
    """Count only Mon-Fri business-window hours between start and end."""
    if end <= start:
        return 0.0
    total = 0.0
    day = start.date()
    last = end.date()
    one_day = timedelta(days=1)
    while day <= last:
        if day.weekday() < 5:
            win_start = datetime.combine(day, config.business_start, tzinfo=start.tzinfo)
            win_end = datetime.combine(day, config.business_end, tzinfo=start.tzinfo)
            lo = max(start, win_start)
            hi = min(end, win_end)
            if hi > lo:
                total += (hi - lo).total_seconds() / 3600.0
        day += one_day
    return total


def elapsed_hours(start: datetime, end: datetime, config: SLAConfig) -> float:
    start, end = _aware(start), _aware(end)
    if end < start:
        raise ValueError("end must not be before start")
    if config.business_hours_only:
        return round(_business_elapsed_hours(start, end, config), 2)
    return round((end - start).total_seconds() / 3600.0, 2)


def check_sla(leads: list[Lead], now: datetime, config: SLAConfig | None = None,
              responses: dict[str, datetime] | None = None,
              created_times: dict[str, datetime] | None = None,
              skip_stages: set[str] | None = None) -> SLAReport:
    """Check first-response SLA for every lead and return a report."""
    config = config or SLAConfig()
    responses = responses or {}
    created_times = created_times or {}
    skip_stages = skip_stages or set()
    now = _aware(now)
    violations: list[SLAViolation] = []
    compliant = 0
    pending_ok = 0
    checked = 0
    for lead in leads:
        if lead.status in skip_stages:
            continue
        checked += 1
        created = created_times.get(lead.lead_id)
        if created is None:
            created = datetime.combine(lead.created_at, time.min, tzinfo=timezone.utc)
        created = _aware(created)
        responded = responses.get(lead.lead_id, lead.first_contact_at)
        if responded is not None:
            responded = _aware(responded)
            if responded < created:
                raise ValueError(f"response for {lead.lead_id} predates creation")
        limit = config.limit_hours(lead.grade)
        if responded is not None:
            elapsed = elapsed_hours(created, responded, config)
            if elapsed > limit:
                violations.append(SLAViolation(
                    lead.lead_id, lead.grade, limit, elapsed,
                    round(elapsed - limit, 2), "responded_late", created, responded))
            else:
                compliant += 1
        else:
            elapsed = elapsed_hours(created, now, config)
            if elapsed > limit:
                violations.append(SLAViolation(
                    lead.lead_id, lead.grade, limit, elapsed,
                    round(elapsed - limit, 2), "pending_overdue", created, None))
            else:
                pending_ok += 1
    violations.sort(key=lambda v: (-v.overdue_hours, v.lead_id))
    return SLAReport(checked=checked, violations=violations,
                     compliant=compliant, pending_within_sla=pending_ok)


def worst_offenders(report: SLAReport, top: int = 5) -> list[SLAViolation]:
    if top < 0:
        raise ValueError("top must be >= 0")
    return report.violations[:top]
