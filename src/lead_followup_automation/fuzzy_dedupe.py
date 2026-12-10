"""Fuzzy deduplication and merge (v2).

Exact dedup (``leads.deduplicate``) only catches identical normalized
email/phone. Real CRM exports contain near-duplicates: the same person
with a typo'd name, ``Acme Inc.`` vs ``ACME``, a phone written with a
different prefix, or two mailboxes on the same company domain.

This module clusters leads that are *probably* the same person using
blocking + pairwise similarity, then merges each cluster into one lead:

- blocking keys keep 10k-row imports fast (no O(n^2) all-pairs scan):
  email domain, phone last-4 digits, normalized company token;
- inside a block, two leads match when any rule fires:
    * same normalized email or same normalized phone (exact, v1 rule);
    * same email domain AND name similarity >= ``name_threshold``;
    * same phone last-4 AND normalized company similarity >=
      ``company_threshold`` (or one company name contains the other);
    * same normalized company AND name similarity >= ``name_threshold``
      AND (shared email domain or shared phone last-4 or both missing
      contact details) -- the strictest rule, to avoid merging two
      different employees of one company;
- clusters are the connected components of the match graph (union-find);
- merge policy: the highest-scored lead survives (ties broken by field
  completeness, then earliest ``created_at``, then input order);
  behavior signals are unioned, empty fields are filled from the other
  members in score order, ``created_at`` becomes the earliest, and
  ``deal_value`` keeps the maximum (a deal is not double-counted);
- every merge produces a :class:`MergeAudit` record naming the survivor,
  the absorbed lead ids, the rules that fired and the fields filled.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache

from .leads import Lead, normalize_email, normalize_phone

_COMPANY_SUFFIXES = {
    "inc", "ltd", "llc", "corp", "co", "company", "gmbh", "sarl", "bv",
    "pty", "limited", "group", "holdings", "labs", "lab", "technologies",
    "technology", "tech", "solutions", "systems", "software",
    "有限公司", "有限责任公司", "股份有限公司", "集团", "科技", "网络",
}

# Generic mailbox domains: sharing one says nothing about identity.
_FREE_DOMAINS = {
    "gmail.com", "qq.com", "163.com", "126.com", "outlook.com",
    "hotmail.com", "yahoo.com", "icloud.com", "foxmail.com", "sina.com",
    "proton.me", "protonmail.com", "live.com", "msn.com", "aol.com",
}


@lru_cache(maxsize=65536)
def _fold(text: str) -> str:
    """Lowercase, strip accents, collapse punctuation/space."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower()
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@lru_cache(maxsize=65536)
def normalize_company(company: str) -> str:
    """Normalize a company name for comparison.

    Drops legal suffixes and filler words so ``Acme SaaS Inc.`` and
    ``ACME`` compare equal-ish, and removes spaces between CJK chars.
    """
    folded = _fold(company)
    tokens = [t for t in folded.split(" ") if t and t not in _COMPANY_SUFFIXES]
    joined = " ".join(tokens)
    # CJK suffix removal works on the joined form (no spaces in Chinese).
    for suffix in ("有限公司", "有限责任公司", "股份有限公司", "集团"):
        if joined.endswith(suffix) and len(joined) > len(suffix):
            joined = joined[: -len(suffix)]
    return joined.strip()


def normalize_name(name: str) -> str:
    return _fold(name)


def _seq_ratio(a: str, b: str) -> float:
    """SequenceMatcher ratio with a quick-ratio prefilter.

    ``quick_ratio`` is an upper bound on ``ratio``; when it is below 0.5
    the pair is clearly dissimilar, so we return a conservative scaled
    value instead of paying for the full matching-blocks computation.
    Pairs that could plausibly match (>= 0.5) always get the exact ratio.
    """
    matcher = SequenceMatcher(None, a, b)
    quick = matcher.quick_ratio()
    if quick < 0.5:
        return quick * 0.9
    return matcher.ratio()


@lru_cache(maxsize=65536)
def name_similarity(a: str, b: str) -> float:
    """Similarity in [0, 1]: max of sequence ratio and token overlap."""
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ratio = _seq_ratio(na, nb)
    ta, tb = set(na.split()), set(nb.split())
    token = len(ta & tb) / max(len(ta | tb), 1)
    # CJK names have no spaces: compare character bigrams as well.
    if len(na) >= 2 and len(nb) >= 2:
        ba = {na[i:i + 2] for i in range(len(na) - 1)}
        bb = {nb[i:i + 2] for i in range(len(nb) - 1)}
        bigram = len(ba & bb) / max(len(ba | bb), 1)
        token = max(token, bigram)
    return max(ratio, token)


@lru_cache(maxsize=65536)
def company_similarity(a: str, b: str) -> float:
    """Similarity in [0, 1] over normalized company names."""
    ca, cb = normalize_company(a), normalize_company(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    if ca in cb or cb in ca:
        return 0.9
    return _seq_ratio(ca, cb)


def email_domain(email: str) -> str:
    key = normalize_email(email)
    return key.split("@", 1)[1] if "@" in key else ""


def phone_last4(phone: str) -> str:
    digits = normalize_phone(phone)
    return digits[-4:] if len(digits) >= 4 else ""


@dataclass
class MatchEvidence:
    lead_a: str
    lead_b: str
    rule: str
    detail: str


@dataclass
class MergeAudit:
    survivor_id: str
    absorbed_ids: list[str]
    rules: list[str]
    fields_filled: list[str] = field(default_factory=list)
    signals_merged: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (f"{self.survivor_id} absorbed {', '.join(self.absorbed_ids)} "
                f"via {', '.join(sorted(set(self.rules)))}")


def _match_rules(a: Lead, b: Lead, name_threshold: float,
                 company_threshold: float) -> list[MatchEvidence]:
    out: list[MatchEvidence] = []
    if a.email_key and a.email_key == b.email_key:
        out.append(MatchEvidence(a.lead_id, b.lead_id, "exact_email", a.email_key))
    if a.phone_key and a.phone_key == b.phone_key:
        out.append(MatchEvidence(a.lead_id, b.lead_id, "exact_phone", a.phone_key))
    if out:
        return out
    dom_a, dom_b = email_domain(a.email), email_domain(b.email)
    same_domain = bool(dom_a) and dom_a == dom_b and dom_a not in _FREE_DOMAINS
    last4_a, last4_b = phone_last4(a.phone), phone_last4(b.phone)
    same_last4 = bool(last4_a) and last4_a == last4_b
    nsim = name_similarity(a.name, b.name)
    csim = company_similarity(a.company, b.company)
    if same_domain and nsim >= name_threshold:
        out.append(MatchEvidence(a.lead_id, b.lead_id, "domain+name",
                                 f"domain={dom_a} name_sim={nsim:.2f}"))
    if same_last4 and csim >= company_threshold and nsim >= 0.5:
        out.append(MatchEvidence(a.lead_id, b.lead_id, "phone4+company",
                                 f"last4={last4_a} company_sim={csim:.2f} name_sim={nsim:.2f}"))
    if csim >= 0.95 and nsim >= name_threshold and (same_domain or same_last4):
        out.append(MatchEvidence(a.lead_id, b.lead_id, "company+name+contact",
                                 f"company_sim={csim:.2f} name_sim={nsim:.2f}"))
    return out


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, x: int, y: int) -> None:
        rx, ry = self.find(x), self.find(y)
        if rx != ry:
            self.parent[max(rx, ry)] = min(rx, ry)


def _blocking_keys(lead: Lead) -> list[str]:
    keys: list[str] = []
    if lead.email_key:
        keys.append(f"email:{lead.email_key}")
        dom = email_domain(lead.email)
        if dom and dom not in _FREE_DOMAINS:
            keys.append(f"domain:{dom}")
    if lead.phone_key:
        keys.append(f"phone:{lead.phone_key}")
        last4 = phone_last4(lead.phone)
        if last4:
            keys.append(f"last4:{last4}")
    comp = normalize_company(lead.company)
    if comp:
        keys.append(f"company:{comp}")
    return keys


def find_clusters(leads: list[Lead], name_threshold: float = 0.8,
                  company_threshold: float = 0.7) -> tuple[list[list[int]], list[MatchEvidence]]:
    """Return (clusters of input indexes, all match evidence)."""
    if not 0.0 <= name_threshold <= 1.0:
        raise ValueError("name_threshold must be within [0, 1]")
    if not 0.0 <= company_threshold <= 1.0:
        raise ValueError("company_threshold must be within [0, 1]")
    uf = _UnionFind(len(leads))
    evidence: list[MatchEvidence] = []
    blocks: dict[str, list[int]] = {}
    for i, lead in enumerate(leads):
        for key in _blocking_keys(lead):
            blocks.setdefault(key, []).append(i)
    compared: set[tuple[int, int]] = set()
    for members in blocks.values():
        if len(members) < 2:
            continue
        for x in range(len(members)):
            for y in range(x + 1, len(members)):
                i, j = members[x], members[y]
                if (i, j) in compared:
                    continue
                compared.add((i, j))
                hits = _match_rules(leads[i], leads[j], name_threshold, company_threshold)
                if hits:
                    uf.union(i, j)
                    evidence.extend(hits)
    clusters: dict[int, list[int]] = {}
    for i in range(len(leads)):
        clusters.setdefault(uf.find(i), []).append(i)
    return sorted(clusters.values(), key=lambda c: c[0]), evidence


_FILLABLE = ("name", "company", "email", "phone", "pain_point", "industry", "source", "timezone")


def _completeness(lead: Lead) -> int:
    return sum(1 for f in _FILLABLE if getattr(lead, f)) + (1 if lead.company_size else 0)


def merge_cluster(members: list[Lead], evidence: list[MatchEvidence] | None = None) -> tuple[Lead, MergeAudit]:
    """Merge one cluster into a single lead per the policy in the module docstring."""
    if not members:
        raise ValueError("cannot merge an empty cluster")
    ordered = sorted(members, key=lambda l: (-l.score, -_completeness(l), l.created_at))
    survivor = ordered[0]
    audit = MergeAudit(
        survivor_id=survivor.lead_id,
        absorbed_ids=[l.lead_id for l in ordered[1:]],
        rules=[e.rule for e in (evidence or [])],
    )
    if len(members) == 1:
        return survivor, audit
    merged_signals = list(survivor.behavior_signals)
    for other in ordered[1:]:
        for sig in other.behavior_signals:
            if sig not in merged_signals:
                merged_signals.append(sig)
    audit.signals_merged = [s for s in merged_signals if s not in survivor.behavior_signals]
    survivor.behavior_signals = merged_signals
    for other in ordered[1:]:
        for fname in _FILLABLE:
            if not getattr(survivor, fname) and getattr(other, fname):
                setattr(survivor, fname, getattr(other, fname))
                if fname not in audit.fields_filled:
                    audit.fields_filled.append(fname)
        if not survivor.company_size and other.company_size:
            survivor.company_size = other.company_size
            if "company_size" not in audit.fields_filled:
                audit.fields_filled.append("company_size")
        for k, v in other.extra.items():
            survivor.extra.setdefault(k, v)
    survivor.created_at = min(l.created_at for l in members)
    survivor.deal_value = max(l.deal_value for l in members)
    contacts = [l.first_contact_at for l in members if l.first_contact_at is not None]
    if contacts:
        survivor.first_contact_at = min(contacts)
    return survivor, audit


def fuzzy_deduplicate(leads: list[Lead], name_threshold: float = 0.8,
                      company_threshold: float = 0.7) -> tuple[list[Lead], list[MergeAudit]]:
    """Cluster + merge. Returns (merged leads in first-seen order, audits for clusters > 1).

    Count conservation: ``len(merged) + sum(len(a.absorbed_ids) for a in audits) == len(leads)``.
    """
    clusters, evidence = find_clusters(leads, name_threshold, company_threshold)
    ev_by_pair: dict[frozenset, list[MatchEvidence]] = {}
    for e in evidence:
        ev_by_pair.setdefault(frozenset((e.lead_a, e.lead_b)), []).append(e)
    merged: list[Lead] = []
    audits: list[MergeAudit] = []
    for cluster in clusters:
        members = [leads[i] for i in cluster]
        cluster_ev: list[MatchEvidence] = []
        ids = [l.lead_id for l in members]
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                cluster_ev.extend(ev_by_pair.get(frozenset((ids[x], ids[y])), []))
        survivor, audit = merge_cluster(members, cluster_ev)
        merged.append(survivor)
        if len(members) > 1:
            audits.append(audit)
    return merged, audits


def audit_report(audits: list[MergeAudit]) -> str:
    if not audits:
        return "No merges: every lead was already unique."
    lines = [f"Merges: {len(audits)} cluster(s), "
             f"{sum(len(a.absorbed_ids) for a in audits)} lead(s) absorbed"]
    for a in audits:
        extra = f" filled={','.join(a.fields_filled)}" if a.fields_filled else ""
        lines.append(f"  {a.summary()}{extra}")
    return "\n".join(lines)
