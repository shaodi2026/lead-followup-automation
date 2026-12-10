"""Follow-up sequence step effectiveness analysis (v2).

Given per-step outcome events (sent / replied / converted), this module
computes each step's reply and conversion rates, the drop-off between
consecutive steps, cumulative reach, and a best-step recommendation.
Rates are reported with their denominators so small samples are visible
instead of hidden behind a percentage.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StepEvent:
    lead_id: str
    step: int
    sent: bool = True
    replied: bool = False
    converted: bool = False

    def __post_init__(self) -> None:
        if self.step < 1:
            raise ValueError("step must be >= 1")
        if (self.replied or self.converted) and not self.sent:
            raise ValueError("a reply/conversion requires a sent message")


@dataclass
class StepStats:
    step: int
    sent: int
    replied: int
    converted: int
    reply_rate: float        # replied / sent, percent
    conversion_rate: float   # converted / sent, percent
    cumulative_reply_rate: float  # leads replied at or before this step / leads sent step 1
    dropoff_from_prev: float | None  # sent(step) vs sent(step-1), percent lost


@dataclass
class SequenceReport:
    steps: list[StepStats]
    total_sent: int
    total_replied: int
    total_converted: int
    overall_reply_rate: float
    overall_conversion_rate: float
    best_step_by_reply: int | None
    best_step_by_conversion: int | None
    recommendation: str

    def to_dict(self) -> dict:
        return {
            "steps": [vars(s) for s in self.steps],
            "total_sent": self.total_sent, "total_replied": self.total_replied,
            "total_converted": self.total_converted,
            "overall_reply_rate": self.overall_reply_rate,
            "overall_conversion_rate": self.overall_conversion_rate,
            "best_step_by_reply": self.best_step_by_reply,
            "best_step_by_conversion": self.best_step_by_conversion,
            "recommendation": self.recommendation,
        }

    def summary(self) -> str:
        lines = [f"Sequence: {self.total_sent} sent, {self.total_replied} replied "
                 f"({self.overall_reply_rate}%), {self.total_converted} converted "
                 f"({self.overall_conversion_rate}%)"]
        for s in self.steps:
            drop = f" dropoff={s.dropoff_from_prev}%" if s.dropoff_from_prev is not None else ""
            lines.append(f"  step {s.step}: sent={s.sent} reply={s.reply_rate}% "
                         f"conv={s.conversion_rate}% cum_reply={s.cumulative_reply_rate}%{drop}")
        lines.append(f"Best step (reply): {self.best_step_by_reply} | "
                     f"Best step (conversion): {self.best_step_by_conversion}")
        lines.append(f"Recommendation: {self.recommendation}")
        return "\n".join(lines)


def _pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 2) if den else 0.0


def analyze_sequence(events: list[StepEvent], min_sample: int = 5) -> SequenceReport:
    """Aggregate step events into per-step statistics and a recommendation.

    ``min_sample``: steps with fewer sends are excluded from "best step"
    selection (their rates are still reported).
    """
    if min_sample < 1:
        raise ValueError("min_sample must be >= 1")
    by_step: dict[int, list[StepEvent]] = {}
    for e in events:
        by_step.setdefault(e.step, []).append(e)
    steps: list[StepStats] = []
    replied_leads: set[str] = set()
    first_step_sent = 0
    prev_sent: int | None = None
    for step in sorted(by_step):
        evs = by_step[step]
        sent = sum(1 for e in evs if e.sent)
        replied = sum(1 for e in evs if e.replied)
        converted = sum(1 for e in evs if e.converted)
        if first_step_sent == 0:
            first_step_sent = sent
        replied_leads.update(e.lead_id for e in evs if e.replied)
        dropoff = None
        if prev_sent is not None:
            dropoff = round(100.0 * (prev_sent - sent) / prev_sent, 2) if prev_sent else 0.0
        steps.append(StepStats(
            step=step, sent=sent, replied=replied, converted=converted,
            reply_rate=_pct(replied, sent), conversion_rate=_pct(converted, sent),
            cumulative_reply_rate=_pct(len(replied_leads), first_step_sent),
            dropoff_from_prev=dropoff,
        ))
        prev_sent = sent
    total_sent = sum(s.sent for s in steps)
    total_replied = sum(s.replied for s in steps)
    total_converted = sum(s.converted for s in steps)
    eligible = [s for s in steps if s.sent >= min_sample] or steps
    best_reply = max(eligible, key=lambda s: (s.reply_rate, -s.step)).step if eligible else None
    best_conv = max(eligible, key=lambda s: (s.conversion_rate, -s.step)).step if eligible else None
    recommendation = _recommend(steps, best_reply, best_conv, min_sample)
    return SequenceReport(
        steps=steps, total_sent=total_sent, total_replied=total_replied,
        total_converted=total_converted,
        overall_reply_rate=_pct(total_replied, total_sent),
        overall_conversion_rate=_pct(total_converted, total_sent),
        best_step_by_reply=best_reply, best_step_by_conversion=best_conv,
        recommendation=recommendation,
    )


def _recommend(steps: list[StepStats], best_reply: int | None,
               best_conv: int | None, min_sample: int) -> str:
    if not steps:
        return "no step events yet; collect sends before judging the sequence"
    if all(s.sent < min_sample for s in steps):
        return (f"every step has fewer than {min_sample} sends; "
                "treat rates as directional and collect more data")
    weak = [s for s in steps if s.sent >= min_sample and s.reply_rate == 0.0]
    parts = [f"step {best_reply} earns the most replies; keep its angle and timing"]
    if best_conv is not None and best_conv != best_reply:
        parts.append(f"step {best_conv} converts best; move its proof/close earlier")
    if weak:
        parts.append("step(s) " + ", ".join(str(s.step) for s in weak) +
                     " got zero replies; rewrite or drop them")
    late = [s for s in steps if s.dropoff_from_prev is not None and s.dropoff_from_prev >= 50.0]
    if late:
        parts.append("drop-off >= 50% before step(s) " +
                     ", ".join(str(s.step) for s in late) +
                     "; shorten the gap or add a channel switch")
    return "; ".join(parts)


def events_from_outcomes(outcomes: list[tuple[str, int, bool, bool]]) -> list[StepEvent]:
    """Build events from (lead_id, step, replied, converted) tuples."""
    return [StepEvent(lead_id=lid, step=step, sent=True, replied=r, converted=c)
            for lid, step, r, c in outcomes]


def step_table_csv(report: SequenceReport) -> str:
    lines = ["step,sent,replied,converted,reply_rate,conversion_rate,cumulative_reply_rate,dropoff_from_prev"]
    for s in report.steps:
        drop = "" if s.dropoff_from_prev is None else str(s.dropoff_from_prev)
        lines.append(f"{s.step},{s.sent},{s.replied},{s.converted},{s.reply_rate},"
                     f"{s.conversion_rate},{s.cumulative_reply_rate},{drop}")
    return "\n".join(lines) + "\n"
