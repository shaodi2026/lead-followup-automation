"""Pipeline state machine with transition validation and audit log."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .leads import Lead

STAGES: list[str] = ["new", "following", "contacted", "interested", "won", "lost"]

ALLOWED: dict[str, set[str]] = {
    "new": {"following", "lost"},
    "following": {"contacted", "lost"},
    "contacted": {"interested", "following", "lost"},
    "interested": {"won", "lost", "contacted"},
    "won": set(),
    "lost": {"new"},  # reactivation
}

LOST_REASONS: set[str] = {"no_budget", "bad_timing", "competitor", "no_response", "not_fit", "other"}


class InvalidTransition(ValueError):
    pass


@dataclass
class Transition:
    lead_id: str
    from_stage: str
    to_stage: str
    on: date
    note: str = ""
    lost_reason: str = ""


@dataclass
class Pipeline:
    log: list[Transition] = field(default_factory=list)

    def can_transition(self, from_stage: str, to_stage: str) -> bool:
        return to_stage in ALLOWED.get(from_stage, set())

    def transition(self, lead: Lead, to_stage: str, on: date | None = None, note: str = "", lost_reason: str = "") -> Transition:
        if to_stage not in STAGES:
            raise InvalidTransition(f"unknown stage: {to_stage}")
        if lead.status not in ALLOWED:
            raise InvalidTransition(f"unknown current stage: {lead.status}")
        if not self.can_transition(lead.status, to_stage):
            raise InvalidTransition(f"{lead.status} -> {to_stage} is not allowed")
        if to_stage == "lost":
            if lost_reason and lost_reason not in LOST_REASONS:
                raise ValueError(f"invalid lost_reason: {lost_reason}; expected one of {sorted(LOST_REASONS)}")
            if not lost_reason:
                lost_reason = "other"
        entry = Transition(lead_id=lead.lead_id, from_stage=lead.status, to_stage=to_stage,
                           on=on or date.today(), note=note, lost_reason=lost_reason if to_stage == "lost" else "")
        lead.status = to_stage
        self.log.append(entry)
        return entry

    def history(self, lead_id: str) -> list[Transition]:
        return [t for t in self.log if t.lead_id == lead_id]

    def lost_reasons(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in self.log:
            if t.to_stage == "lost":
                out[t.lost_reason or "other"] = out.get(t.lost_reason or "other", 0) + 1
        return out
