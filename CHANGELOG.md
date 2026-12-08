# Changelog

## 1.0.0 — 2026-12-08

- Lead CSV import with email/phone normalization and deduplication (first occurrence wins).
- Weighted scoring rule engine (source / industry / company size / behavior signals, behavior capped at 30) with A/B/C/D grading.
- Follow-up cadence engine: configurable day sequence (default 1/3/7/14), business-day roll-forward, due and overdue task generation.
- Template library keyed by industry × stage (intro/value/proof/close) × channel (email/sms/dm) with variable filling.
- Pipeline state machine (new → following → contacted → interested → won/lost) with transition validation, audit log and lost-reason tracking.
- Funnel analytics: stage counts, reached-stage conversion, won/lost rates, average new→won cycle, per-source/industry/grade breakdowns and CSV export.
- Randomized tests: funnel counts cross-checked against brute-force counting; random transition walks assert state-machine invariants.
