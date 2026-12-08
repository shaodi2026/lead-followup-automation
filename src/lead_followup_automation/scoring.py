"""Weighted scoring rule engine with A/B/C/D grading."""
from __future__ import annotations

from dataclasses import dataclass, field

from .leads import Lead

SOURCE_WEIGHTS: dict[str, float] = {
    "referral": 25.0, "inbound": 20.0, "webinar": 15.0,
    "ads": 10.0, "outbound": 8.0, "scraped": 2.0, "unknown": 5.0,
}
INDUSTRY_WEIGHTS: dict[str, float] = {
    "saas": 15.0, "ecommerce": 12.0, "manufacturing": 10.0,
    "finance": 12.0, "education": 8.0, "general": 5.0,
}
SIGNAL_WEIGHTS: dict[str, float] = {
    "pricing_page": 15.0, "demo_request": 20.0, "replied": 15.0,
    "opened_email": 5.0, "downloaded": 8.0, "visited_twice": 6.0,
}


@dataclass
class ScoringRules:
    source_weights: dict[str, float] = field(default_factory=lambda: dict(SOURCE_WEIGHTS))
    industry_weights: dict[str, float] = field(default_factory=lambda: dict(INDUSTRY_WEIGHTS))
    signal_weights: dict[str, float] = field(default_factory=lambda: dict(SIGNAL_WEIGHTS))
    # size bands: (min_headcount, points), evaluated high to low
    size_bands: list[tuple[int, float]] = field(default_factory=lambda: [
        (500, 15.0), (100, 12.0), (50, 10.0), (10, 6.0), (1, 3.0),
    ])
    grade_thresholds: dict[str, float] = field(default_factory=lambda: {"A": 70.0, "B": 50.0, "C": 30.0})


def size_points(size: int, rules: ScoringRules) -> float:
    for min_size, pts in sorted(rules.size_bands, reverse=True):
        if size >= min_size:
            return pts
    return 0.0


def score_lead(lead: Lead, rules: ScoringRules | None = None) -> tuple[float, str, dict[str, float]]:
    rules = rules or ScoringRules()
    breakdown: dict[str, float] = {}
    breakdown["source"] = rules.source_weights.get(lead.source.lower(), 5.0)
    breakdown["industry"] = rules.industry_weights.get(lead.industry.lower(), 5.0)
    breakdown["size"] = size_points(lead.company_size, rules)
    sig = sum(rules.signal_weights.get(s.lower(), 0.0) for s in lead.behavior_signals)
    breakdown["behavior"] = min(sig, 30.0)  # cap behavior contribution
    total = round(sum(breakdown.values()), 2)
    total = max(0.0, min(total, 100.0))
    grade = "D"
    for g in ("A", "B", "C"):
        if total >= rules.grade_thresholds[g]:
            grade = g
            break
    lead.score = total
    lead.grade = grade
    return total, grade, breakdown


def score_all(leads: list[Lead], rules: ScoringRules | None = None) -> list[Lead]:
    for lead in leads:
        score_lead(lead, rules)
    return leads
