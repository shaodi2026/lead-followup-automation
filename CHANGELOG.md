# Changelog

## 2.0.0 — 2026-12-10

Backward compatible: every v1 API and all 29 v1 tests are unchanged. `Lead` gained optional keyword fields with defaults (`timezone`, `deal_value`, `first_contact_at`, `extra`); CSV import now also reads those columns when present.

- Fuzzy deduplication and merge (`fuzzy_dedupe.py`): email-domain + name similarity and phone last-4 + normalized-company rules over blocking + union-find clusters; highest-score survivor, behavior-signal union, field filling, earliest creation date, max deal value, and a per-merge audit record.
- First-response SLA detection (`sla.py`): per-grade limits (A 4h / B 24h / C 72h / D 120h), responded-late and pending-overdue violations with overdue hours, optional business-hours clock.
- Rule-based reply-intent classification (`intent.py`): Chinese/English keyword rules for interested / rejected / reschedule / request-info / complaint / auto-reply, with matched-phrase evidence and confidence. Explicitly rule-based, not machine learning.
- Timezone-aware send windows (`timezone_windows.py`): cadence due-dates become 09:00-local send instants via `zoneinfo` (DST-correct), with cross-timezone schedule tables.
- Sequence step analytics (`sequence_analytics.py`): per-step reply/conversion rates, step-to-step drop-off, cumulative reach, best-step recommendation with a small-sample guard.
- Pipeline value forecasting (`forecast.py`): expected won value from stage conversion rates (caller-supplied, history-derived, or defaults) with an 80% interval, labeled as an estimate.
- CRM field-mapping import (`crm_import.py`): HubSpot/Salesforce/Pipedrive/spreadsheet column aliases (English and Chinese) mapped to canonical fields, mapping report, unmapped columns preserved in `Lead.extra`, status-alias translation.
- ICS calendar export (`ics_export.py`): RFC 5545 generation with UTC stamps, text escaping, 75-octet folding and VALARM reminders, plus a round-trip parser.
- CLI (`cli.py`, `python -m lead_followup_automation`): `dedupe`, `sla`, `intent`, `ics`, `score`, `forecast`, `import-crm` subcommands; user errors print Chinese messages to stderr and exit with code 2.
- Benchmark (`benchmarks/bench.py`): 10,000-lead import + fuzzy dedupe + scoring + timezone scheduling, reproducible with a fixed seed.
- Tests: 178 total (149 new), including randomized checks for merge count conservation and signal union, intent agreement on a labeled set, timezone conversion against a `zoneinfo` reference, and ICS round-trips. CI on Python 3.11/3.12.

## 1.0.0 — 2026-12-08

- Lead CSV import with email/phone normalization and deduplication (first occurrence wins).
- Weighted scoring rule engine (source / industry / company size / behavior signals, behavior capped at 30) with A/B/C/D grading.
- Follow-up cadence engine: configurable day sequence (default 1/3/7/14), business-day roll-forward, due and overdue task generation.
- Template library keyed by industry × stage (intro/value/proof/close) × channel (email/sms/dm) with variable filling.
- Pipeline state machine (new → following → contacted → interested → won/lost) with transition validation, audit log and lost-reason tracking.
- Funnel analytics: stage counts, reached-stage conversion, won/lost rates, average new→won cycle, per-source/industry/grade breakdowns and CSV export.
- Randomized tests: funnel counts cross-checked against brute-force counting; random transition walks assert state-machine invariants.
