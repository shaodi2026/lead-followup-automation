"""CRM export field-mapping import (v2).

HubSpot, Salesforce, Pipedrive and spreadsheet exports all name the
same fields differently (``Email Address`` / ``E-mail`` / ``邮箱``).
This module maps common aliases onto the canonical lead fields, keeps
every unmapped column in ``Lead.extra`` (nothing is silently dropped),
and returns a :class:`MappingReport` describing exactly what was
mapped, what was preserved as-is, and which rows had problems.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .leads import Lead, _parse_signals

CANONICAL_FIELDS = (
    "lead_id", "name", "company", "email", "phone", "source", "industry",
    "company_size", "pain_point", "behavior_signals", "created_at",
    "status", "timezone", "deal_value", "first_contact_at",
)

# alias (normalized: lowercase, spaces/underscores removed) -> canonical
_ALIASES: dict[str, str] = {
    "leadid": "lead_id", "id": "lead_id", "contactid": "lead_id", "编号": "lead_id",
    "客户编号": "lead_id", "线索id": "lead_id",
    "name": "name", "fullname": "name", "contactname": "name", "姓名": "name",
    "客户姓名": "name", "联系人": "name", "firstname": "name",
    "company": "company", "companyname": "company", "accountname": "company",
    "organization": "company", "organisation": "company", "公司": "company",
    "公司名称": "company", "企业名称": "company",
    "email": "email", "emailaddress": "email", "mail": "email", "邮箱": "email",
    "电子邮箱": "email", "联系邮箱": "email",
    "phone": "phone", "phonenumber": "phone", "mobile": "phone", "telephone": "phone",
    "电话": "phone", "手机号": "phone", "联系电话": "phone", "手机": "phone",
    "source": "source", "leadsource": "source", "channel": "source", "来源": "source",
    "线索来源": "source", "渠道": "source",
    "industry": "industry", "行业": "industry", "所属行业": "industry",
    "companysize": "company_size", "employees": "company_size",
    "numberofemployees": "company_size", "headcount": "company_size",
    "员工数": "company_size", "公司规模": "company_size", "人数": "company_size",
    "painpoint": "pain_point", "painpoints": "pain_point", "需求": "pain_point",
    "痛点": "pain_point", "备注需求": "pain_point",
    "behaviorsignals": "behavior_signals", "signals": "behavior_signals",
    "tags": "behavior_signals", "行为信号": "behavior_signals", "标签": "behavior_signals",
    "createdat": "created_at", "createdate": "created_at", "created": "created_at",
    "创建时间": "created_at", "创建日期": "created_at", "录入时间": "created_at",
    "status": "status", "stage": "status", "leadstatus": "status",
    "状态": "status", "阶段": "status", "线索状态": "status",
    "timezone": "timezone", "tz": "timezone", "时区": "timezone",
    "dealvalue": "deal_value", "amount": "deal_value", "dealamount": "deal_value",
    "value": "deal_value", "金额": "deal_value", "商机金额": "deal_value",
    "预计金额": "deal_value",
    "firstcontactat": "first_contact_at", "firstresponse": "first_contact_at",
    "首次联系时间": "first_contact_at", "首响时间": "first_contact_at",
}

# Common CRM stage labels -> canonical pipeline stages.
_STATUS_ALIASES: dict[str, str] = {
    "new": "new", "新建": "new", "未跟进": "new", "open": "new",
    "following": "following", "跟进中": "following", "in progress": "following",
    "working": "following", "nurturing": "following",
    "contacted": "contacted", "已联系": "contacted", "已沟通": "contacted",
    "interested": "interested", "有意向": "interested", "qualified": "interested",
    "won": "won", "成交": "won", "closed won": "won", "已成交": "won",
    "lost": "lost", "流失": "lost", "closed lost": "lost", "已放弃": "lost",
    "unqualified": "lost",
}


def _norm_header(header: str) -> str:
    return "".join((header or "").strip().lower().replace("_", " ").split())


def map_headers(headers: list[str],
                overrides: dict[str, str] | None = None) -> dict[str, str | None]:
    """Map each source header to a canonical field or None (unmapped)."""
    overrides = overrides or {}
    for src, dst in overrides.items():
        if dst not in CANONICAL_FIELDS:
            raise ValueError(f"override target is not a canonical field: {dst}")
    out: dict[str, str | None] = {}
    used: set[str] = set()
    for header in headers:
        if header in overrides:
            out[header] = overrides[header]
            used.add(overrides[header])
            continue
        canonical = _ALIASES.get(_norm_header(header))
        if canonical is not None and canonical not in used:
            out[header] = canonical
            used.add(canonical)
        else:
            out[header] = None
    return out


@dataclass
class MappingReport:
    total_rows: int
    imported: int
    mapped: dict[str, str]          # source header -> canonical field
    unmapped: list[str]             # preserved in Lead.extra
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"CRM import: {self.imported}/{self.total_rows} row(s) imported",
                 f"Mapped columns: {len(self.mapped)}"]
        for src, dst in self.mapped.items():
            lines.append(f"  {src!r} -> {dst}")
        lines.append(f"Unmapped columns preserved in extra: {self.unmapped or 'none'}")
        for w in self.warnings:
            lines.append(f"  warning: {w}")
        return "\n".join(lines)


def _parse_date(raw: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _parse_datetime(raw: str) -> datetime | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        d = _parse_date(raw)
        return datetime.combine(d, datetime.min.time()) if d else None


def _parse_number(raw: str) -> float:
    cleaned = (raw or "").strip().replace(",", "").replace("¥", "").replace("$", "")
    try:
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def import_crm_csv_text(text: str,
                        overrides: dict[str, str] | None = None) -> tuple[list[Lead], MappingReport]:
    """Import a CRM-export CSV. Returns (leads, mapping report)."""
    reader = csv.DictReader(io.StringIO(text))
    headers = [h for h in (reader.fieldnames or []) if h is not None]
    mapping = map_headers(headers, overrides)
    mapped = {h: c for h, c in mapping.items() if c is not None}
    unmapped = [h for h, c in mapping.items() if c is None]
    warnings: list[str] = []
    if "name" not in mapped.values():
        warnings.append("no name column mapped; fallback names were generated")
    leads: list[Lead] = []
    total = 0
    for i, row in enumerate(reader, start=1):
        total += 1
        fields: dict[str, str] = {}
        extra: dict[str, str] = {}
        for header, value in row.items():
            if header is None:
                continue
            canonical = mapping.get(header)
            cleaned = (value or "").strip()
            if canonical is not None:
                fields[canonical] = cleaned
            elif cleaned:
                extra[header] = cleaned
        status = _STATUS_ALIASES.get(fields.get("status", "").strip().lower(), "new")
        if fields.get("status") and fields["status"].strip().lower() not in _STATUS_ALIASES:
            warnings.append(f"row {i}: unknown status {fields['status']!r} mapped to new")
        created = _parse_date(fields.get("created_at", "")) or date.today()
        leads.append(Lead(
            lead_id=fields.get("lead_id") or f"L{i:04d}",
            name=fields.get("name") or f"Lead {i}",
            company=fields.get("company", ""),
            email=fields.get("email", ""),
            phone=fields.get("phone", ""),
            source=(fields.get("source") or "unknown").lower(),
            industry=(fields.get("industry") or "general").lower(),
            company_size=int(_parse_number(fields.get("company_size", ""))),
            pain_point=fields.get("pain_point", ""),
            behavior_signals=_parse_signals(fields.get("behavior_signals", "")),
            created_at=created,
            status=status,
            timezone=fields.get("timezone") or "Asia/Shanghai",
            deal_value=_parse_number(fields.get("deal_value", "")),
            first_contact_at=_parse_datetime(fields.get("first_contact_at", "")),
            extra=extra,
        ))
    report = MappingReport(total_rows=total, imported=len(leads),
                           mapped=mapped, unmapped=unmapped, warnings=warnings)
    return leads, report


def import_crm_csv(path: str | Path,
                   overrides: dict[str, str] | None = None) -> tuple[list[Lead], MappingReport]:
    return import_crm_csv_text(Path(path).read_text(encoding="utf-8-sig"), overrides)
