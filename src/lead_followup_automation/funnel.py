"""Conversion funnel statistics and report export."""
from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

from .leads import Lead
from .pipeline import STAGES, Transition


@dataclass
class FunnelReport:
    total: int
    by_stage: dict[str, int]
    conversion: dict[str, float]  # stage -> % of total reaching at least this stage (ordered funnel)
    won_rate: float
    lost_rate: float
    avg_cycle_days: float | None  # new -> won, from transition log
    by_source: dict[str, dict[str, int]]
    by_industry: dict[str, dict[str, int]]
    by_grade: dict[str, dict[str, int]]

    def to_dict(self) -> dict:
        return {
            "total": self.total, "by_stage": self.by_stage, "conversion": self.conversion,
            "won_rate": self.won_rate, "lost_rate": self.lost_rate,
            "avg_cycle_days": self.avg_cycle_days,
            "by_source": self.by_source, "by_industry": self.by_industry, "by_grade": self.by_grade,
        }

    def to_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["stage", "count", "pct_of_total"])
        for stage in STAGES:
            c = self.by_stage.get(stage, 0)
            pct = round(100.0 * c / self.total, 2) if self.total else 0.0
            w.writerow([stage, c, pct])
        return buf.getvalue()

    def summary(self) -> str:
        lines = [f"Total leads: {self.total}"]
        for stage in STAGES:
            c = self.by_stage.get(stage, 0)
            pct = round(100.0 * c / self.total, 1) if self.total else 0.0
            lines.append(f"  {stage}: {c} ({pct}%)")
        lines.append(f"Won rate: {self.won_rate}% | Lost rate: {self.lost_rate}%")
        if self.avg_cycle_days is not None:
            lines.append(f"Avg cycle (new->won): {self.avg_cycle_days} days")
        return "\n".join(lines)


def _dimension(leads: list[Lead], attr: str) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "won": 0, "lost": 0})
    for lead in leads:
        key = getattr(lead, attr) or "unknown"
        out[key]["total"] += 1
        if lead.status == "won":
            out[key]["won"] += 1
        if lead.status == "lost":
            out[key]["lost"] += 1
    return dict(out)


# Ordered funnel order for "reached at least" computation via log + current status.
_FUNNEL_ORDER = ["new", "following", "contacted", "interested", "won"]


def _reached(leads: list[Lead], log: list[Transition]) -> dict[str, set[str]]:
    reached: dict[str, set[str]] = {s: set() for s in _FUNNEL_ORDER}
    for lead in leads:
        reached["new"].add(lead.lead_id)
        if lead.status in _FUNNEL_ORDER:
            idx = _FUNNEL_ORDER.index(lead.status)
            for s in _FUNNEL_ORDER[: idx + 1]:
                reached[s].add(lead.lead_id)
    for t in log:
        if t.to_stage in _FUNNEL_ORDER:
            idx = _FUNNEL_ORDER.index(t.to_stage)
            for s in _FUNNEL_ORDER[: idx + 1]:
                reached[s].add(t.lead_id)
    return reached


def funnel_report(leads: list[Lead], log: list[Transition] | None = None) -> FunnelReport:
    log = log or []
    total = len(leads)
    by_stage = {s: 0 for s in STAGES}
    for lead in leads:
        by_stage[lead.status] = by_stage.get(lead.status, 0) + 1
    reached = _reached(leads, log)
    conversion = {s: (round(100.0 * len(reached[s]) / total, 2) if total else 0.0) for s in _FUNNEL_ORDER}
    won_rate = round(100.0 * by_stage.get("won", 0) / total, 2) if total else 0.0
    lost_rate = round(100.0 * by_stage.get("lost", 0) / total, 2) if total else 0.0
    # avg cycle: created_at -> won transition date
    created = {l.lead_id: l.created_at for l in leads}
    cycles: list[int] = []
    for t in log:
        if t.to_stage == "won" and t.lead_id in created:
            cycles.append((t.on - created[t.lead_id]).days)
    avg_cycle = round(sum(cycles) / len(cycles), 2) if cycles else None
    return FunnelReport(
        total=total, by_stage=by_stage, conversion=conversion,
        won_rate=won_rate, lost_rate=lost_rate, avg_cycle_days=avg_cycle,
        by_source=_dimension(leads, "source"),
        by_industry=_dimension(leads, "industry"),
        by_grade=_dimension(leads, "grade"),
    )
