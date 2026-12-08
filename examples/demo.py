"""Demo: import -> dedup -> score -> cadence -> templates -> pipeline -> funnel."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lead_followup_automation import Cadence, Pipeline, funnel_report, leads_from_csv_text, render_for_step, score_all, deduplicate

CSV = """lead_id,name,company,email,phone,source,industry,company_size,pain_point,behavior_signals,created_at
L1,Alice Chen,Acme SaaS,alice@acme.com,13800001111,referral,saas,120,manual setup,pricing_page;demo_request,2026-12-01
L2,Alice Chen,Acme SaaS,alice+promo@acme.com,13900002222,inbound,saas,120,manual setup,,2026-12-01
L3,Bob Li,Beta Store,bob@beta.shop,13900003333,ads,ecommerce,8,cart abandonment,opened_email,2026-12-01
L4,Carol Wu,Gamma Labs,carol@gamma.io,13900004444,webinar,saas,55,manual reporting,downloaded;visited_twice,2026-12-01
L5,Dan Xu,Delta Pay,dan@delta.io,13900005555,outbound,finance,600,compliance cost,,2026-12-01
"""


def main() -> None:
    leads = leads_from_csv_text(CSV)
    unique, dupes = deduplicate(leads)
    print(f"Imported {len(leads)} leads, {len(unique)} unique, {len(dupes)} duplicates removed")
    score_all(unique)
    for lead in sorted(unique, key=lambda l: -l.score):
        print(f"  {lead.lead_id} {lead.name} ({lead.company}): score={lead.score} grade={lead.grade}")

    cadence = Cadence()
    today = date(2026, 12, 4)
    due = cadence.due_tasks(unique, today)
    print(f"Due tasks on {today}: {len(due)}")
    for t in due:
        print(f"  {t.lead_id} step {t.step} due {t.due_date} via {t.channel}")
    print(f"Overdue: {len(cadence.overdue_tasks(unique, today))}")

    alice = unique[0]
    print("Template (Alice, step 1, email):")
    print(" ", render_for_step(alice, 1, "email"))
    print("Template (Bob, step 2, sms):")
    print(" ", render_for_step(unique[1], 2, "sms"))

    pipeline = Pipeline()
    for stage in ["following", "contacted", "interested", "won"]:
        pipeline.transition(alice, stage, on=date(2026, 12, 11))
    pipeline.transition(unique[1], "following")
    pipeline.transition(unique[1], "contacted")
    pipeline.transition(unique[2], "lost", lost_reason="bad_timing")

    report = funnel_report(unique, pipeline.log)
    print(report.summary())
    print(f"Conversion (reached contacted): {report.conversion['contacted']}%")
    print(f"Lost reasons: {pipeline.lost_reasons()}")
    print("Funnel CSV:")
    print(report.to_csv(), end="")


if __name__ == "__main__":
    main()
