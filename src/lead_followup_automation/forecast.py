"""Pipeline value forecasting (v2) -- an estimate, labeled as such.

Each open lead contributes ``deal_value * P(won | current stage)`` to
the expected pipeline value. Stage probabilities come from, in order:
caller-supplied rates, rates derived from the pipeline transition log
(reached-stage history), or documented defaults. The report includes
a low/high interval from a normal approximation over independent
Bernoulli outcomes (expected +/- 1.28 sigma, roughly an 80% band);
it is a planning estimate, not a promise of revenue.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .leads import Lead
from .pipeline import STAGES, Transition

DEFAULT_STAGE_RATES: dict[str, float] = {
    "new": 0.05, "following": 0.12, "contacted": 0.25,
    "interested": 0.50, "won": 1.0, "lost": 0.0,
}
_OPEN_STAGES = ("new", "following", "contacted", "interested")
_FUNNEL_ORDER = ["new", "following", "contacted", "interested", "won"]


def _validate_rates(rates: dict[str, float]) -> dict[str, float]:
    out = dict(DEFAULT_STAGE_RATES)
    for stage, rate in rates.items():
        if stage not in STAGES:
            raise ValueError(f"unknown stage in rates: {stage}")
        if not 0.0 <= rate <= 1.0:
            raise ValueError(f"rate for {stage} must be within [0, 1]")
        out[stage] = float(rate)
    out["won"] = 1.0
    out["lost"] = 0.0
    return out


def rates_from_history(leads: list[Lead], log: list[Transition]) -> dict[str, float]:
    """Derive P(won | reached stage) from transition history.

    A lead "reached" a stage if its current status is at/past it in the
    funnel order or the log shows a transition into it (or beyond).
    Stages with no reached leads keep the default rate.
    """
    reached: dict[str, set[str]] = {s: set() for s in _FUNNEL_ORDER}
    won: set[str] = set()
    for lead in leads:
        reached["new"].add(lead.lead_id)
        if lead.status in _FUNNEL_ORDER:
            for s in _FUNNEL_ORDER[: _FUNNEL_ORDER.index(lead.status) + 1]:
                reached[s].add(lead.lead_id)
        if lead.status == "won":
            won.add(lead.lead_id)
    for t in log:
        if t.to_stage in _FUNNEL_ORDER:
            for s in _FUNNEL_ORDER[: _FUNNEL_ORDER.index(t.to_stage) + 1]:
                reached[s].add(t.lead_id)
        if t.to_stage == "won":
            won.add(t.lead_id)
    rates = dict(DEFAULT_STAGE_RATES)
    for stage in _OPEN_STAGES:
        denom = len(reached[stage])
        if denom:
            rates[stage] = round(len(won & reached[stage]) / denom, 4)
    return rates


@dataclass
class StageForecast:
    stage: str
    leads: int
    gross_value: float
    rate: float
    expected_value: float


@dataclass
class ForecastReport:
    expected_value: float
    low: float
    high: float
    open_leads: int
    gross_open_value: float
    by_stage: list[StageForecast]
    rates: dict[str, float]
    rate_source: str  # "caller" | "history" | "defaults"
    is_estimate: bool = True

    def summary(self) -> str:
        lines = ["Pipeline forecast (estimate, not a revenue guarantee):",
                 f"Open leads: {self.open_leads} | gross open value: {self.gross_open_value:.2f}",
                 f"Expected value: {self.expected_value:.2f} "
                 f"(80% band {self.low:.2f} - {self.high:.2f})",
                 f"Stage rates from: {self.rate_source}"]
        for sf in self.by_stage:
            lines.append(f"  {sf.stage}: {sf.leads} lead(s), gross {sf.gross_value:.2f}, "
                         f"rate {sf.rate}, expected {sf.expected_value:.2f}")
        return "\n".join(lines)


def forecast_pipeline(leads: list[Lead], rates: dict[str, float] | None = None,
                      log: list[Transition] | None = None) -> ForecastReport:
    """Estimate expected won value of the open pipeline."""
    if rates is not None:
        use_rates, source = _validate_rates(rates), "caller"
    elif log:
        use_rates, source = rates_from_history(leads, log), "history"
    else:
        use_rates, source = dict(DEFAULT_STAGE_RATES), "defaults"
    by_stage: dict[str, StageForecast] = {
        s: StageForecast(s, 0, 0.0, use_rates[s], 0.0) for s in _OPEN_STAGES
    }
    expected = 0.0
    variance = 0.0
    gross = 0.0
    open_count = 0
    for lead in leads:
        if lead.status not in _OPEN_STAGES:
            continue
        if lead.deal_value < 0:
            raise ValueError(f"deal_value must be >= 0 (lead {lead.lead_id})")
        p = use_rates[lead.status]
        sf = by_stage[lead.status]
        sf.leads += 1
        sf.gross_value = round(sf.gross_value + lead.deal_value, 2)
        sf.expected_value = round(sf.expected_value + p * lead.deal_value, 2)
        expected += p * lead.deal_value
        variance += p * (1.0 - p) * lead.deal_value ** 2
        gross += lead.deal_value
        open_count += 1
    sigma = math.sqrt(variance)
    low = max(0.0, expected - 1.28 * sigma)
    high = min(gross, expected + 1.28 * sigma) if gross else expected
    return ForecastReport(
        expected_value=round(expected, 2), low=round(low, 2), high=round(high, 2),
        open_leads=open_count, gross_open_value=round(gross, 2),
        by_stage=[by_stage[s] for s in _OPEN_STAGES],
        rates=use_rates, rate_source=source,
    )


def expected_value_of(lead: Lead, rates: dict[str, float] | None = None) -> float:
    use = _validate_rates(rates) if rates is not None else dict(DEFAULT_STAGE_RATES)
    if lead.status not in STAGES:
        raise ValueError(f"unknown stage: {lead.status}")
    return round(use[lead.status] * lead.deal_value, 2)
