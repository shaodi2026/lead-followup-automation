# lead-followup-automation

Zero-dependency Python toolkit for sales lead follow-up: import and deduplicate leads, score and grade them, generate a day-1/3/7/14 follow-up cadence, render industry-specific outreach templates, drive a validated pipeline state machine, and report conversion-funnel analytics.

## Who this is for / use cases

- **Solo sellers and small sales teams** drowning in spreadsheets: import a CSV of leads, drop duplicates, and see exactly who to contact today.
- **Agencies running outbound for clients**: per-industry templates (email / SMS / DM styles) plus per-source funnel breakdowns to show clients which channels convert.
- **AI workflow builders**: a clean, testable core to wire behind an LLM agent — the agent drafts, this library decides *who* gets contacted, *when*, and *what stage* they are in.

## Install

Requires Python 3.11+. No third-party dependencies.

```bash
git clone <this-repo>
cd lead-followup-automation
PYTHONPATH=src python3 examples/demo.py
# or: pip install .
```

## Quick start

```python
from datetime import date
from lead_followup_automation import (
    Cadence, Pipeline, deduplicate, funnel_report,
    leads_from_csv_text, render_for_step, score_all,
)

leads = leads_from_csv_text(open("leads.csv").read())
unique, dupes = deduplicate(leads)
score_all(unique)  # fills lead.score / lead.grade (A/B/C/D)

due = Cadence().due_tasks(unique, date.today())  # day 1/3/7/14, weekends skipped
message = render_for_step(unique[0], step=1, channel="email")

pipeline = Pipeline()
pipeline.transition(unique[0], "following")  # raises on illegal jumps
report = funnel_report(unique, pipeline.log)
print(report.summary())
```

CSV columns: `lead_id,name,company,email,phone,source,industry,company_size,pain_point,behavior_signals,created_at` (behavior signals separated by `;`).

## How it works

| Module | Responsibility |
| --- | --- |
| `leads.py` | CSV import, email normalization (lowercase, `+tag` stripped), phone normalization (CN `+86` handling), dedup by email OR phone |
| `scoring.py` | Weighted rule engine: source + industry + size band + behavior signals (capped at 30), graded A ≥70 / B ≥50 / C ≥30 / D below |
| `cadence.py` | Configurable sequence (default days 1/3/7/14), business-day roll-forward, due & overdue task lists, won/lost excluded |
| `templates.py` | Industry × stage (intro/value/proof/close) × channel (email/sms/dm) templates with `{name}` / `{company}` / `{pain_point}` filling |
| `pipeline.py` | State machine `new → following → contacted → interested → won/lost`, illegal-transition rejection, audit log, lost-reason tracking, lost→new reactivation |
| `funnel.py` | Stage counts, reached-stage conversion, won/lost rates, average new→won cycle, breakdowns by source/industry/grade, CSV export |

## Example output

Real output of `python3 examples/demo.py` (verified verbatim against the script):

```
Imported 5 leads, 4 unique, 1 duplicates removed
  L1 Alice Chen (Acme SaaS): score=82.0 grade=A
  L4 Carol Wu (Gamma Labs): score=54.0 grade=B
  L5 Dan Xu (Delta Pay): score=35.0 grade=C
  L3 Bob Li (Beta Store): score=30.0 grade=C
Due tasks on 2026-12-04: 8
  L1 step 1 due 2026-12-02 via email
  L3 step 1 due 2026-12-02 via email
  L4 step 1 due 2026-12-02 via email
  L5 step 1 due 2026-12-02 via email
  L1 step 2 due 2026-12-04 via sms
  L3 step 2 due 2026-12-04 via sms
  L4 step 2 due 2026-12-04 via sms
  L5 step 2 due 2026-12-04 via sms
Overdue: 4
Template (Alice, step 1, email):
  Hi Alice, teams at Acme SaaS often tell us manual setup slows onboarding. We help SaaS teams cut that in half — open to a 15-min look?
Template (Bob, step 2, sms):
  Bob, 3 tweaks for cart abandonment ready. Send?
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
Funnel CSV:
stage,count,pct_of_total
new,1,25.0
following,0,0.0
contacted,1,25.0
interested,0,0.0
won,1,25.0
lost,1,25.0
```

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

29 tests, including randomized checks: funnel counts are cross-checked against brute-force counting over random lead sets, and random transition walks assert the state machine never mutates state on a rejected transition and that the audit-log chain is consistent.

## Limitations

- In-memory only: no database, no persistence, no actual email/SMS sending — this is the decision core, not a sender. Wire it to your ESP/CRM for delivery.
- Business-day logic skips weekends only; public holidays are not modeled.
- Scoring weights are sensible defaults, not learned from your data — tune `ScoringRules` to your market.
- Dedup is exact-match on normalized email/phone; fuzzy name/company matching is out of scope.
- Templates ship for SaaS, ecommerce and a general fallback; add industries by extending `TEMPLATES`.

## Monetization / integration ideas

- **Sales-automation service**: offer "lead cleanup + follow-up cadence" as a packaged service — import a client's messy list, return graded leads, today's task list and rendered first-touch messages.
- **AI workflow upsell**: pair with an LLM for per-lead personalization while this library enforces cadence, stage legality and funnel reporting — the deterministic guardrails agents need.
- **CRM add-on**: embed the scoring/funnel modules into an existing CRM or spreadsheet workflow and charge per seat or per cleaned list.

## Roadmap

- Holiday calendars per region
- SQLite persistence adapter
- Fuzzy dedup (name + company similarity)
- A/B template outcome tracking feeding back into scoring

## License

MIT — see [LICENSE](LICENSE).
