"""v2 demo: fuzzy merge -> score -> SLA -> intent -> timezone sends ->
sequence analytics -> pipeline -> forecast -> CRM import -> ICS -> funnel.
Deterministic: every date/time is fixed, so the output is reproducible."""
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lead_followup_automation import (
    Cadence, Pipeline, analyze_sequence, build_ics, check_sla, classify_intent,
    events_from_outcomes, events_from_sends, forecast_pipeline, funnel_report,
    fuzzy_deduplicate, import_crm_csv_text, leads_from_csv_text, parse_ics,
    render_for_step, schedule_sends, score_all,
)

CSV = """lead_id,name,company,email,phone,source,industry,company_size,pain_point,behavior_signals,created_at,timezone,deal_value,first_contact_at
L1,Alice Chen,Acme SaaS,alice@acme.com,13800001111,referral,saas,120,manual setup,pricing_page;demo_request,2026-12-01,Asia/Shanghai,20000,2026-12-01T02:00:00
L2,Alice Chen,Acme SaaS,alice+promo@acme.com,13900002222,inbound,saas,120,manual setup,,2026-12-01,Asia/Shanghai,20000,
L6,Alicia Chen,Acme Inc,alicia@acme.com,13900006666,inbound,saas,120,manual setup,replied,2026-12-01,Asia/Shanghai,20000,
L3,Bob Li,Beta Store,bob@beta.shop,13900003333,ads,ecommerce,8,cart abandonment,opened_email,2026-12-01,America/New_York,5000,
L7,Bob Li,Beta Store Ltd,robert@beta.shop,13800003333,ads,ecommerce,8,cart abandonment,visited_twice,2026-12-01,America/New_York,5000,
L4,Carol Wu,Gamma Labs,carol@gamma.io,13900004444,webinar,saas,55,manual reporting,downloaded;visited_twice,2026-12-01,Europe/London,12000,2026-12-02T06:00:00
L5,Dan Xu,Delta Pay,dan@delta.io,13900005555,outbound,finance,600,compliance cost,,2026-12-01,Asia/Tokyo,30000,
"""

CRM_CSV = """Contact ID,Full Name,Company Name,Email Address,Mobile,Lead Source,预计金额,内部备注
C1,Eve Zhang,Epsilon Tech,eve@epsilon.dev,13700007777,referral,9000,展会认识
"""

REPLIES = [
    "有兴趣，约个时间聊聊演示吧",
    "现在太忙，下个月再说",
    "请把价格表和案例发我一份",
    "Not interested, please unsubscribe",
    "自动回复：我正在休假中",
]


def main() -> None:
    leads = leads_from_csv_text(CSV)
    score_all(leads)
    unique, audits = fuzzy_deduplicate(leads)
    print(f"Imported {len(leads)} leads, {len(unique)} after fuzzy merge")
    for audit in audits:
        print(f"  merge: {audit.summary()}")
    score_all(unique)
    for lead in sorted(unique, key=lambda l: -l.score):
        print(f"  {lead.lead_id} {lead.name} ({lead.company}): score={lead.score} grade={lead.grade} signals={lead.behavior_signals}")

    sla = check_sla(unique, datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    print(sla.summary())

    print("Reply intents (rule-based):")
    for reply in REPLIES:
        result = classify_intent(reply)
        print(f"  {result.intent} (confidence={result.confidence}): {reply}")

    cadence = Cadence()
    today = date(2026, 12, 4)
    sends = schedule_sends(unique, cadence, today=today)
    print(f"Timezone-aware sends due by {today}: {len(sends)}")
    for s in sends:
        print(f"  {s.summary()}")

    print("Template (Alice, step 1, email):")
    print(" ", render_for_step(unique[0], 1, "email"))

    outcomes = [
        ("L1", 1, True, False), ("L3", 1, False, False), ("L4", 1, True, False),
        ("L5", 1, False, False), ("L1", 2, True, True), ("L3", 2, False, False),
        ("L4", 2, False, False), ("L1", 3, False, False), ("L3", 3, True, False),
    ]
    print(analyze_sequence(events_from_outcomes(outcomes), min_sample=2).summary())

    pipeline = Pipeline()
    alice = unique[0]
    for stage in ["following", "contacted", "interested", "won"]:
        pipeline.transition(alice, stage, on=date(2026, 12, 11))
    pipeline.transition(unique[1], "following")
    pipeline.transition(unique[1], "contacted")
    pipeline.transition(unique[2], "lost", lost_reason="bad_timing")
    print(forecast_pipeline(unique, log=pipeline.log).summary())

    crm_leads, mapping = import_crm_csv_text(CRM_CSV)
    print(f"CRM import: {mapping.imported} lead(s), unmapped preserved: {mapping.unmapped}")
    print(f"  {crm_leads[0].lead_id} {crm_leads[0].name} deal_value={crm_leads[0].deal_value} extra={crm_leads[0].extra}")

    events = events_from_sends(sends, {l.lead_id: l for l in unique})
    ics_text = build_ics(events, dtstamp=datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc))
    parsed = parse_ics(ics_text)
    print(f"ICS export: {len(events)} event(s), round-trip parsed {len(parsed)}, first UID {parsed[0].uid}")

    report = funnel_report(unique, pipeline.log)
    print(report.summary())
    print(f"Conversion (reached contacted): {report.conversion['contacted']}%")
    print(f"Lost reasons: {pipeline.lost_reasons()}")


if __name__ == "__main__":
    main()
