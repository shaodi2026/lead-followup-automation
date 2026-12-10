import contextlib
import io
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from lead_followup_automation.cli import main
from lead_followup_automation.fuzzy_dedupe import fuzzy_deduplicate
from lead_followup_automation.ics_export import build_ics, events_from_sends, parse_ics
from lead_followup_automation.intent import accuracy_on_labeled, classify_intent
from lead_followup_automation.leads import Lead
from lead_followup_automation.scoring import score_all
from lead_followup_automation.timezone_windows import schedule_sends, send_time_for_due_date

CSV = """lead_id,name,company,email,phone,source,industry,company_size,pain_point,behavior_signals,created_at,timezone,deal_value
L1,Alice Chen,Acme SaaS,alice@acme.com,13800001111,referral,saas,120,manual setup,pricing_page,2026-12-01,Asia/Shanghai,20000
L2,Alicia Chen,Acme Inc,alicia@acme.com,13900006666,inbound,saas,120,manual setup,replied,2026-12-01,Asia/Shanghai,20000
L3,Bob Li,Beta Store,bob@beta.shop,13900003333,ads,ecommerce,8,cart abandonment,opened_email,2026-12-01,America/New_York,5000
"""


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:  # argparse errors / --help
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.csv_path = Path(self.tmp.name) / "leads.csv"
        self.csv_path.write_text(CSV, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_dedupe_fuzzy(self):
        code, out, _ = run_cli(["dedupe", str(self.csv_path), "--fuzzy"])
        self.assertEqual(code, 0)
        self.assertIn("模糊去重", out)
        self.assertIn("合并后 2 条", out)

    def test_dedupe_exact(self):
        code, out, _ = run_cli(["dedupe", str(self.csv_path)])
        self.assertEqual(code, 0)
        self.assertIn("精确去重", out)

    def test_dedupe_out_file(self):
        out_path = Path(self.tmp.name) / "out.csv"
        code, _out, _ = run_cli(["dedupe", str(self.csv_path), "--fuzzy", "--out", str(out_path)])
        self.assertEqual(code, 0)
        self.assertIn("lead_id,name", out_path.read_text(encoding="utf-8"))

    def test_sla_command(self):
        code, out, _ = run_cli(["sla", str(self.csv_path), "--now", "2026-12-04T12:00:00"])
        self.assertEqual(code, 0)
        self.assertIn("SLA checked: 3", out)

    def test_intent_text(self):
        code, out, _ = run_cli(["intent", "有兴趣，约个时间"])
        self.assertEqual(code, 0)
        self.assertIn("interested", out)

    def test_intent_file(self):
        replies = Path(self.tmp.name) / "replies.txt"
        replies.write_text("有兴趣\n没兴趣\n", encoding="utf-8")
        code, out, _ = run_cli(["intent", "--file", str(replies)])
        self.assertEqual(code, 0)
        self.assertIn("汇总", out)

    def test_ics_command(self):
        ics_path = Path(self.tmp.name) / "out.ics"
        code, out, _ = run_cli(["ics", str(self.csv_path), "--out", str(ics_path),
                                "--today", "2026-12-04"])
        self.assertEqual(code, 0)
        self.assertIn("BEGIN:VCALENDAR", ics_path.read_text(encoding="utf-8"))
        self.assertIn("已生成日历", out)

    def test_score_and_forecast_commands(self):
        code, out, _ = run_cli(["score", str(self.csv_path)])
        self.assertEqual(code, 0)
        self.assertIn("grade=", out)
        code, out, _ = run_cli(["forecast", str(self.csv_path)])
        self.assertEqual(code, 0)
        self.assertIn("Expected value", out)

    def test_import_crm_command(self):
        code, out, _ = run_cli(["import-crm", str(self.csv_path)])
        self.assertEqual(code, 0)
        self.assertIn("导入线索：3", out)

    def test_missing_file_exit_2_chinese(self):
        code, _out, err = run_cli(["dedupe", str(Path(self.tmp.name) / "nope.csv")])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)
        self.assertIn("找不到文件", err)

    def test_bad_date_exit_2(self):
        code, _out, err = run_cli(["sla", str(self.csv_path), "--now", "not-a-date"])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)

    def test_no_subcommand_exit_2(self):
        code, _out, err = run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("子命令", err)

    def test_unknown_subcommand_exit_2(self):
        code, _out, err = run_cli(["bogus"])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)

    def test_intent_no_text_exit_2(self):
        code, _out, err = run_cli(["intent"])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)

    def test_version(self):
        code, out, _ = run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("2.0.0", out)


class TestRandomizedV2(unittest.TestCase):
    def test_merge_count_conservation_and_signal_union(self):
        rng = random.Random(20261210)
        for trial in range(30):
            leads = []
            for i in range(rng.randint(1, 30)):
                base = rng.randint(0, 5)
                leads.append(Lead(
                    f"T{trial}-{i}", f"Person {base}", company=f"Company {base}",
                    email=f"p{base}@c{base}.com" if rng.random() < 0.8 else "",
                    phone=f"1390000{base:04d}" if rng.random() < 0.5 else "",
                    behavior_signals=rng.sample(["pricing_page", "replied", "downloaded"],
                                                 rng.randint(0, 3)),
                    created_at=date(2026, 12, 1), score=float(rng.randint(0, 100)),
                ))
            merged, audits = fuzzy_deduplicate(leads)
            absorbed = sum(len(a.absorbed_ids) for a in audits)
            self.assertEqual(len(merged) + absorbed, len(leads))
            # every input id appears exactly once across survivors+absorbed
            seen = [l.lead_id for l in merged] + [x for a in audits for x in a.absorbed_ids]
            self.assertEqual(sorted(seen), sorted(l.lead_id for l in leads))
            # signal union: survivor signals superset of each member's signals
            by_id = {l.lead_id: l for l in leads}
            for audit in audits:
                survivor = by_id[audit.survivor_id]
                for absorbed_id in audit.absorbed_ids:
                    self.assertTrue(set(by_id[absorbed_id].behavior_signals)
                                    <= set(survivor.behavior_signals))

    def test_timezone_against_datetime_reference(self):
        rng = random.Random(99)
        zones = ["Asia/Shanghai", "America/New_York", "Europe/London",
                 "Asia/Tokyo", "Australia/Sydney", "Europe/Berlin"]
        for _ in range(60):
            tz = rng.choice(zones)
            day = date(2026, 1, 1) + timedelta(days=rng.randint(0, 364))
            got = send_time_for_due_date(tz, day)
            local = got.astimezone(ZoneInfo(tz))
            self.assertEqual((local.hour, local.minute), (9, 0))
            self.assertLess(local.weekday(), 5)  # business day
            self.assertGreaterEqual(local.date(), day)
            self.assertLess((local.date() - day).days, 3)

    def test_ics_roundtrip_random(self):
        rng = random.Random(7)
        zones = ["Asia/Shanghai", "America/New_York", "Europe/London"]
        leads = [Lead(f"L{i}", f"Lead {i}, Inc; Co", company=f"C{i}",
                      timezone=rng.choice(zones), created_at=date(2026, 12, 1))
                 for i in range(12)]
        sends = schedule_sends(leads, today=date(2026, 12, 20))
        events = events_from_sends(sends, {l.lead_id: l for l in leads})
        parsed = parse_ics(build_ics(events, dtstamp=datetime(2026, 12, 4, tzinfo=timezone.utc)))
        self.assertEqual(len(parsed), len(events))
        for original, back in zip(events, parsed):
            self.assertEqual(original.uid, back.uid)
            self.assertEqual(original.summary, back.summary)
            self.assertEqual(original.start_utc, back.start_utc)
            self.assertEqual(original.end_utc, back.end_utc)

    def test_intent_labeled_agreement(self):
        labeled = [
            ("有兴趣，安排演示", "interested"), ("Let's schedule a demo", "interested"),
            ("不要再联系我", "rejected"), ("No thanks, unsubscribe", "rejected"),
            ("下个月再聊", "reschedule"), ("Next quarter please", "reschedule"),
            ("发资料给我", "request_info"), ("Send pricing please", "request_info"),
            ("我要举报你们", "complaint"), ("I will report you", "complaint"),
            ("自动回复", "auto_reply"), ("Out of office", "auto_reply"),
        ]
        self.assertGreaterEqual(accuracy_on_labeled(labeled), 0.9)
        for text, expected in labeled:
            self.assertEqual(classify_intent(text).intent, expected, text)

    def test_fuzzy_never_merges_distinct_emails_and_phones(self):
        rng = random.Random(5)
        leads = [Lead(f"L{i}", f"Unique Person{i}", company=f"Distinct{i}",
                      email=f"u{i}@d{i}.com", phone=f"138{i:08d}",
                      created_at=date(2026, 12, 1)) for i in range(20)]
        merged, audits = fuzzy_deduplicate(leads)
        self.assertEqual(len(merged), 20)
        self.assertEqual(audits, [])


if __name__ == "__main__":
    unittest.main()
