# lead-followup-automation

**把杂乱的线索表变成今天该联系谁、何时联系、说什么、值多少钱的确定性决策核心——零依赖、纯标准库、可审计。**
**A zero-dependency, deterministic decision core that turns a messy lead spreadsheet into who to contact today, when, with what message, and what the pipeline is worth.**

Import leads from CSV or a CRM export, merge duplicates (exact *and* fuzzy), score and grade them, check first-response SLAs, classify replies by intent with rule-based evidence, schedule sends inside each lead's local timezone window, analyze which sequence step actually works, forecast pipeline value, and export the follow-up calendar as an `.ics` file. Python 3.11+ standard library only — no third-party packages, no network, no database.

## 快速上手 / Quick start (3 steps)

```bash
git clone <this-repo> && cd lead-followup-automation
PYTHONPATH=src python3 examples/demo.py          # 1. run the full v2 demo
PYTHONPATH=src python3 -m lead_followup_automation dedupe leads.csv --fuzzy   # 2. merge your list
PYTHONPATH=src python3 -m lead_followup_automation ics leads.csv --out followups.ics --today 2026-12-04  # 3. get a calendar
```

Or as a library:

```python
from datetime import date, datetime, timezone
from lead_followup_automation import (
    check_sla, classify_intent, forecast_pipeline, fuzzy_deduplicate,
    import_crm_csv_text, schedule_sends, score_all,
)

leads, mapping = import_crm_csv_text(open("hubspot_export.csv").read())
print(mapping.summary())                    # what was mapped, what was preserved
score_all(leads)
unique, audits = fuzzy_deduplicate(leads)   # near-duplicates merged, audit trail kept
score_all(unique)
print(check_sla(unique, datetime.now(timezone.utc)).summary())
print(classify_intent("有兴趣，约个时间聊聊").summary())
for send in schedule_sends(unique, today=date.today()):
    print(send.summary())                   # 09:00 in each lead's own timezone
print(forecast_pipeline(unique).summary())
```

Canonical CSV columns: `lead_id,name,company,email,phone,source,industry,company_size,pain_point,behavior_signals,created_at` plus optional v2 columns `timezone,deal_value,first_contact_at`. CRM exports (HubSpot/Salesforce/Pipedrive/spreadsheet aliases, English and Chinese) are mapped automatically by `import_crm_csv_text`; unmapped columns are preserved in `lead.extra`, never dropped.

## 功能表 / Features

| Module | Responsibility | Since |
| --- | --- | --- |
| `leads.py` | CSV import, email normalization (lowercase, `+tag` stripped), phone normalization (CN `+86` handling), exact dedup by email OR phone | v1 |
| `scoring.py` | Weighted rule engine: source + industry + size band + behavior signals (capped at 30), graded A ≥70 / B ≥50 / C ≥30 / D below | v1 |
| `cadence.py` | Configurable sequence (default days 1/3/7/14), business-day roll-forward, due & overdue task lists, won/lost excluded | v1 |
| `templates.py` | Industry × stage (intro/value/proof/close) × channel (email/sms/dm) templates with `{name}` / `{company}` / `{pain_point}` filling | v1 |
| `pipeline.py` | State machine `new → following → contacted → interested → won/lost`, illegal-transition rejection, audit log, lost-reason tracking, lost→new reactivation | v1 |
| `funnel.py` | Stage counts, reached-stage conversion, won/lost rates, average new→won cycle, breakdowns by source/industry/grade, CSV export | v1 |
| `fuzzy_dedupe.py` | **Fuzzy dedupe & merge**: email-domain + name similarity, phone last-4 + normalized company, blocking + union-find clustering, highest-score survivor, signal union, per-merge audit record | **v2 新增** |
| `sla.py` | **First-response SLA detection**: per-grade limits (A 4h / B 24h / C 72h / D 120h), responded-late and pending-overdue lists with overdue hours, optional business-hours clock | **v2 新增** |
| `intent.py` | **Reply-intent classification**: rule-based CN/EN rules for interested / rejected / reschedule / request-info / complaint / auto-reply, with matched-phrase evidence and confidence. Explicitly **not** an ML model | **v2 新增** |
| `timezone_windows.py` | **Timezone-aware send windows**: each cadence due-date becomes a 09:00-local send instant via `zoneinfo` (DST-correct), cross-timezone schedule tables | **v2 新增** |
| `sequence_analytics.py` | **Sequence step analytics**: per-step reply/conversion rates, step-to-step drop-off, cumulative reach, best-step recommendation with small-sample guard | **v2 新增** |
| `forecast.py` | **Pipeline value forecast**: expected won value from stage conversion rates (caller / history-derived / defaults) with an 80% interval, labeled as an estimate | **v2 新增** |
| `crm_import.py` | **CRM field-mapping import**: common export column aliases (EN + CN) mapped to canonical fields, mapping report, unmapped columns preserved, status-alias translation | **v2 新增** |
| `ics_export.py` | **Calendar export**: RFC 5545 `.ics` generation (UTC stamps, escaping, 75-octet folding, VALARM) plus a round-trip parser for verification | **v2 新增** |
| `cli.py` | **CLI**: `dedupe` / `sla` / `intent` / `ics` / `score` / `forecast` / `import-crm` subcommands; user errors print Chinese messages to stderr and exit 2 | **v2 新增** |

## CLI

```bash
PYTHONPATH=src python3 -m lead_followup_automation dedupe leads.csv --fuzzy --out clean.csv
PYTHONPATH=src python3 -m lead_followup_automation sla leads.csv --now 2026-12-04T12:00:00
PYTHONPATH=src python3 -m lead_followup_automation intent "现在太忙，下个月再说"
PYTHONPATH=src python3 -m lead_followup_automation intent --file replies.txt
PYTHONPATH=src python3 -m lead_followup_automation ics leads.csv --out followups.ics --today 2026-12-04
PYTHONPATH=src python3 -m lead_followup_automation forecast leads.csv
```

## Example output

Real output of `PYTHONPATH=src python3 examples/demo.py` (verified verbatim against the script by an automated diff):

```
Imported 7 leads, 4 after fuzzy merge
  merge: L1 absorbed L6, L2 via domain+name, exact_email
  merge: L7 absorbed L3 via company+name+contact, domain+name, phone4+company
  L1 Alice Chen (Acme SaaS): score=82.0 grade=A signals=['pricing_page', 'demo_request', 'replied']
  L4 Carol Wu (Gamma Labs): score=54.0 grade=B signals=['downloaded', 'visited_twice']
  L7 Bob Li (Beta Store Ltd): score=36.0 grade=C signals=['visited_twice', 'opened_email']
  L5 Dan Xu (Delta Pay): score=35.0 grade=C signals=[]
SLA checked: 4 lead(s)
Compliant: 1 (25.0%)
Pending within SLA: 0
Violations: 3
  L5 grade=C limit=72.0h elapsed=84.0h overdue=12.0h (pending_overdue)
  L7 grade=C limit=72.0h elapsed=84.0h overdue=12.0h (pending_overdue)
  L4 grade=B limit=24.0h elapsed=30.0h overdue=6.0h (responded_late)
Reply intents (rule-based):
  interested (confidence=0.895): 有兴趣，约个时间聊聊演示吧
  reschedule (confidence=0.833): 现在太忙，下个月再说
  request_info (confidence=0.8): 请把价格表和案例发我一份
  rejected (confidence=0.663): Not interested, please unsubscribe
  auto_reply (confidence=0.892): 自动回复：我正在休假中
Timezone-aware sends due by 2026-12-04: 8
  L5 step 1 via email: 2026-12-02 09:00 Asia/Tokyo (2026-12-02 00:00 UTC)
  L1 step 1 via email: 2026-12-02 09:00 Asia/Shanghai (2026-12-02 01:00 UTC)
  L4 step 1 via email: 2026-12-02 09:00 Europe/London (2026-12-02 09:00 UTC)
  L7 step 1 via email: 2026-12-02 09:00 America/New_York (2026-12-02 14:00 UTC)
  L5 step 2 via sms: 2026-12-04 09:00 Asia/Tokyo (2026-12-04 00:00 UTC)
  L1 step 2 via sms: 2026-12-04 09:00 Asia/Shanghai (2026-12-04 01:00 UTC)
  L4 step 2 via sms: 2026-12-04 09:00 Europe/London (2026-12-04 09:00 UTC)
  L7 step 2 via sms: 2026-12-04 09:00 America/New_York (2026-12-04 14:00 UTC)
Template (Alice, step 1, email):
  Hi Alice, teams at Acme SaaS often tell us manual setup slows onboarding. We help SaaS teams cut that in half — open to a 15-min look?
Sequence: 9 sent, 4 replied (44.44%), 1 converted (11.11%)
  step 1: sent=4 reply=50.0% conv=0.0% cum_reply=50.0%
  step 2: sent=3 reply=33.33% conv=33.33% cum_reply=50.0% dropoff=25.0%
  step 3: sent=2 reply=50.0% conv=0.0% cum_reply=75.0% dropoff=33.33%
Best step (reply): 1 | Best step (conversion): 2
Recommendation: step 1 earns the most replies; keep its angle and timing; step 2 converts best; move its proof/close earlier
Pipeline forecast (estimate, not a revenue guarantee):
Open leads: 2 | gross open value: 35000.00
Expected value: 10000.00 (80% band 0.00 - 26932.81)
Stage rates from: history
  new: 1 lead(s), gross 30000.00, rate 0.25, expected 7500.00
  following: 0 lead(s), gross 0.00, rate 0.5, expected 0.00
  contacted: 1 lead(s), gross 5000.00, rate 0.5, expected 2500.00
  interested: 0 lead(s), gross 0.00, rate 1.0, expected 0.00
CRM import: 1 lead(s), unmapped preserved: ['内部备注']
  C1 Eve Zhang deal_value=9000.0 extra={'内部备注': '展会认识'}
ICS export: 8 event(s), round-trip parsed 8, first UID L5-step1@lead-followup-automation
Total leads: 4
  new: 1 (25.0%)
  following: 0 (0.0%)
  contacted: 1 (25.0%)
  interested: 0 (0.0%)
  won: 1 (25.0%)
  lost: 1 (25.0%)
Won rate: 25.0% | Lost rate: 25.0%
Avg cycle (new->won): 10.0 days
Conversion (reached contacted): 50.0%
Lost reasons: {'bad_timing': 1}
```

## 性能基准 / Performance

Measured on the development machine on **2026-12-10**, best of 3 rounds, deterministic seeded data with ~8% near-duplicates (`PYTHONPATH=src python3 benchmarks/bench.py`):

| Stage | Time | Result |
| --- | --- | --- |
| Import (CSV parse, 10,000 leads) | 521.4 ms | 10,000 leads |
| Score + fuzzy dedupe + merge | 2,596.1 ms | 9,216 merged, 784 absorbed |
| Timezone scheduling | 1,242.1 ms | 36,864 sends |
| **Total pipeline** | **4,359.7 ms** | **2,294 leads/sec end-to-end** |

Fuzzy dedupe uses blocking (email domain / phone last-4 / normalized company) plus union-find, so it avoids an O(n²) all-pairs scan; similarity calls are cached and pre-filtered with `SequenceMatcher.quick_ratio`.

## v2 升级说明 / What's new in v2.0.0

v2 keeps every v1 API and test intact (all 29 original tests still pass unchanged; `Lead` gained only optional keyword fields with defaults) and adds eight capabilities: fuzzy dedupe with merge audits, SLA violation detection, rule-based CN/EN intent classification, timezone-aware send windows, sequence step analytics, pipeline value forecasting, CRM field-mapping import, and ICS calendar export — plus a CLI, a reproducible benchmark, and 149 new tests (178 total). Version is `2.0.0` in both `pyproject.toml` and `lead_followup_automation.__version__`.

## 与同类工具的差异 / How this differs

- **vs. a full CRM (HubSpot/Salesforce)**: this is the deterministic decision core, not a hosted CRM — no accounts, no per-seat pricing, no network. It cleans and prioritizes the list your CRM exports, and its rules are plain Python you can read and tune.
- **vs. spreadsheet dedup macros**: fuzzy matching goes beyond exact duplicates (name typos on the same domain, phone last-4 + company-suffix variants), merges behavior signals instead of deleting rows blindly, and leaves an audit record for every merge.
- **vs. LLM-based lead tools**: intent classification here is transparent rules with matched-phrase evidence and confidence — auditable and reproducible, and honest about not being ML. Pair it with an LLM for drafting while this library enforces cadence, stage legality, SLA clocks and timezone windows deterministically.

## FAQ

**Does it send email or SMS?** No. It decides who gets contacted, when (in their timezone), at which sequence step, and with which template. Wire the output to your ESP/CRM for delivery; `ics` export covers the human-calendar workflow.

**Is the intent classifier machine learning?** No — it is a documented keyword/pattern rule engine for Chinese and English. Every result lists the exact phrases that matched, so a human can audit or override it.

**Will fuzzy dedupe merge two different employees of one company?** The rules require contact evidence (shared domain with a similar name, or shared phone last-4 with a similar company, or an exact email/phone). Same company + different name + different contact details does not merge. Thresholds are configurable, and every merge is audited.

**How accurate is the forecast?** It is an estimate: expected value from stage conversion rates with an 80% interval, explicitly labeled as an estimate in the report. Supply your own rates or derive them from your transition history.

**Which timezones are supported?** Any IANA name resolvable by `zoneinfo` (e.g. `Asia/Shanghai`, `America/New_York`); DST transitions are handled by the stdlib tz database, never fixed offsets.

**What happens to CRM columns it doesn't recognize?** They are preserved verbatim in `lead.extra` and listed in the mapping report — nothing is silently dropped.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

178 tests (29 from v1, unchanged, plus 149 new), including randomized cross-checks: merge count conservation and signal-union invariants over random lead sets, intent agreement on a labeled CN/EN set, timezone conversion against a `zoneinfo` reference over random dates, ICS build/parse round-trips, funnel counts vs brute force, and random pipeline transition walks. CI runs the suite on Python 3.11 and 3.12 (`.github/workflows/tests.yml`, mirrored at `ci/tests.yml`).

## Limitations

- In-memory only: no database, no persistence, no actual email/SMS sending — this is the decision core, not a sender.
- Business-day logic skips weekends only; public holidays are not modeled.
- Scoring weights and forecast default rates are sensible defaults, not learned from your data — tune them to your market.
- Intent classification is rule-based: it covers common CN/EN phrasings and returns `unknown` (route to a human) when no rule fires, rather than guessing.
- The ICS parser verifies calendars this library produces; it is not a general RFC 5545 parser.

## License

MIT — see [LICENSE](LICENSE).
