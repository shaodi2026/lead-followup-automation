"""Lead import, normalization and deduplication."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path


def normalize_email(email: str) -> str:
    """Lowercase, strip, and drop +tag part for dedup key."""
    e = (email or "").strip().lower()
    if "@" not in e:
        return e
    local, domain = e.split("@", 1)
    local = local.split("+", 1)[0]
    # Gmail-style dot-insensitivity is unsafe for other domains; keep dots.
    return f"{local}@{domain.strip()}"


def normalize_phone(phone: str) -> str:
    """Keep digits, strip leading 86 country code for CN numbers."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0086"):
        digits = digits[4:]
    elif digits.startswith("86") and len(digits) == 13:
        digits = digits[2:]
    return digits


@dataclass
class Lead:
    lead_id: str
    name: str
    company: str = ""
    email: str = ""
    phone: str = ""
    source: str = "unknown"
    industry: str = "general"
    company_size: int = 0  # headcount
    pain_point: str = ""
    behavior_signals: list[str] = field(default_factory=list)
    created_at: date = field(default_factory=date.today)
    status: str = "new"
    score: float = 0.0
    grade: str = "D"
    # v2 optional fields (defaults keep the v1 constructor fully compatible)
    timezone: str = "Asia/Shanghai"
    deal_value: float = 0.0
    first_contact_at: datetime | None = None
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def email_key(self) -> str:
        return normalize_email(self.email)

    @property
    def phone_key(self) -> str:
        return normalize_phone(self.phone)

    def dedup_keys(self) -> list[str]:
        keys: list[str] = []
        if self.email_key:
            keys.append(f"email:{self.email_key}")
        if self.phone_key:
            keys.append(f"phone:{self.phone_key}")
        return keys


def _parse_signals(raw: str) -> list[str]:
    if not raw:
        return []
    return [s.strip() for s in re.split(r"[;|]", raw) if s.strip()]


def leads_from_csv_text(text: str) -> list[Lead]:
    reader = csv.DictReader(io.StringIO(text))
    leads: list[Lead] = []
    for i, row in enumerate(reader, start=1):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        created = date.today()
        if row.get("created_at"):
            try:
                created = date.fromisoformat(row["created_at"])
            except ValueError:
                created = date.today()
        try:
            size = int(float(row.get("company_size") or 0))
        except ValueError:
            size = 0
        try:
            deal_value = float(row.get("deal_value") or 0)
        except ValueError:
            deal_value = 0.0
        first_contact = None
        if row.get("first_contact_at"):
            try:
                first_contact = datetime.fromisoformat(row["first_contact_at"])
            except ValueError:
                first_contact = None
        leads.append(Lead(
            lead_id=row.get("lead_id") or f"L{i:04d}",
            name=row.get("name") or f"Lead {i}",
            company=row.get("company", ""),
            email=row.get("email", ""),
            phone=row.get("phone", ""),
            source=(row.get("source") or "unknown").lower(),
            industry=(row.get("industry") or "general").lower(),
            company_size=size,
            pain_point=row.get("pain_point", ""),
            behavior_signals=_parse_signals(row.get("behavior_signals", "")),
            created_at=created,
            timezone=row.get("timezone") or "Asia/Shanghai",
            deal_value=deal_value,
            first_contact_at=first_contact,
        ))
    return leads


def import_csv(path: str | Path) -> list[Lead]:
    return leads_from_csv_text(Path(path).read_text(encoding="utf-8-sig"))


def deduplicate(leads: list[Lead]) -> tuple[list[Lead], list[Lead]]:
    """Return (unique, duplicates). First occurrence wins.

    A lead is a duplicate if its normalized email OR phone was seen.
    Leads with neither email nor phone are never deduped against each other.
    """
    seen: set[str] = set()
    unique: list[Lead] = []
    dupes: list[Lead] = []
    for lead in leads:
        keys = lead.dedup_keys()
        if keys and any(k in seen for k in keys):
            dupes.append(lead)
        else:
            unique.append(lead)
            seen.update(keys)
    return unique, dupes
