import unittest
from datetime import date, datetime, timezone

from lead_followup_automation.crm_import import import_crm_csv_text, map_headers
from lead_followup_automation.forecast import (
    expected_value_of, forecast_pipeline, rates_from_history,
)
from lead_followup_automation.ics_export import (
    CalendarEvent, build_ics, events_from_sends, parse_ics,
)
from lead_followup_automation.leads import Lead
from lead_followup_automation.pipeline import Pipeline
from lead_followup_automation.timezone_windows import schedule_sends


def mk(lid, status="new", deal=10000.0, **kw):
    return Lead(lid, f"Name {lid}", status=status, deal_value=deal,
                created_at=date(2026, 12, 1), **kw)


class TestForecast(unittest.TestCase):
    def test_default_rates_expected(self):
        leads = [mk("L1", "new", 10000.0), mk("L2", "interested", 10000.0)]
        report = forecast_pipeline(leads)
        self.assertEqual(report.expected_value, 5500.0)  # 500 + 5000
        self.assertEqual(report.rate_source, "defaults")
        self.assertTrue(report.is_estimate)

    def test_won_lost_excluded(self):
        leads = [mk("L1", "won", 10000.0), mk("L2", "lost", 10000.0), mk("L3", "new", 10000.0)]
        report = forecast_pipeline(leads)
        self.assertEqual(report.open_leads, 1)
        self.assertEqual(report.gross_open_value, 10000.0)

    def test_interval_brackets_expected(self):
        leads = [mk(f"L{i}", "contacted", 10000.0) for i in range(20)]
        report = forecast_pipeline(leads)
        self.assertLessEqual(report.low, report.expected_value)
        self.assertGreaterEqual(report.high, report.expected_value)
        self.assertLessEqual(report.high, report.gross_open_value)

    def test_caller_rates(self):
        report = forecast_pipeline([mk("L1", "new", 10000.0)], rates={"new": 0.2})
        self.assertEqual(report.expected_value, 2000.0)
        self.assertEqual(report.rate_source, "caller")

    def test_invalid_rates(self):
        with self.assertRaises(ValueError):
            forecast_pipeline([], rates={"new": 1.5})
        with self.assertRaises(ValueError):
            forecast_pipeline([], rates={"bogus": 0.5})

    def test_negative_deal_raises(self):
        with self.assertRaises(ValueError):
            forecast_pipeline([mk("L1", "new", -5.0)])

    def test_rates_from_history(self):
        leads = [mk("L1"), mk("L2"), mk("L3"), mk("L4")]
        p = Pipeline()
        for s in ["following", "contacted", "interested", "won"]:
            p.transition(leads[0], s)
        p.transition(leads[1], "following")
        rates = rates_from_history(leads, p.log)
        self.assertEqual(rates["new"], 0.25)       # 1 of 4 won
        self.assertEqual(rates["following"], 0.5)  # 1 of 2 reached following won
        self.assertEqual(rates["won"], 1.0)

    def test_history_source_used_with_log(self):
        leads = [mk("L1"), mk("L2")]
        p = Pipeline()
        for s in ["following", "contacted", "interested", "won"]:
            p.transition(leads[0], s)
        report = forecast_pipeline(leads, log=p.log)
        self.assertEqual(report.rate_source, "history")

    def test_expected_value_of(self):
        self.assertEqual(expected_value_of(mk("L1", "interested", 8000.0)), 4000.0)
        self.assertEqual(expected_value_of(mk("L1", "lost", 8000.0)), 0.0)
        with self.assertRaises(ValueError):
            expected_value_of(mk("L1", "bogus", 8000.0))

    def test_empty_forecast(self):
        report = forecast_pipeline([])
        self.assertEqual(report.expected_value, 0.0)
        self.assertEqual(report.open_leads, 0)
        self.assertIn("estimate", report.summary())

    def test_by_stage_breakdown(self):
        leads = [mk("L1", "new", 1000.0), mk("L2", "new", 3000.0)]
        report = forecast_pipeline(leads)
        new_stage = [s for s in report.by_stage if s.stage == "new"][0]
        self.assertEqual(new_stage.leads, 2)
        self.assertEqual(new_stage.gross_value, 4000.0)


CRM_CSV = """Contact ID,Full Name,Company Name,Email Address,Mobile,Lead Source,预计金额,内部备注
C1,Eve Zhang,Epsilon Tech,eve@epsilon.dev,13700007777,referral,9000,展会认识
C2,Frank Zhou,Zeta Media,frank@zeta.io,13700008888,ads,"12,000",
"""


class TestCRMImport(unittest.TestCase):
    def test_hubspot_style_headers(self):
        leads, report = import_crm_csv_text(CRM_CSV)
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0].email, "eve@epsilon.dev")
        self.assertEqual(leads[0].phone, "13700007777")
        self.assertEqual(report.mapped["Email Address"], "email")

    def test_chinese_headers(self):
        text = "姓名,公司名称,邮箱,手机号,线索来源\n王小明,恒星科技,wm@star.cn,13800001111,展会\n"
        leads, _report = import_crm_csv_text(text)
        self.assertEqual(leads[0].name, "王小明")
        self.assertEqual(leads[0].company, "恒星科技")
        self.assertEqual(leads[0].source, "展会")

    def test_unmapped_preserved(self):
        leads, report = import_crm_csv_text(CRM_CSV)
        self.assertEqual(report.unmapped, ["内部备注"])
        self.assertEqual(leads[0].extra, {"内部备注": "展会认识"})
        self.assertEqual(leads[1].extra, {})

    def test_deal_value_parsed(self):
        leads, _ = import_crm_csv_text(CRM_CSV)
        self.assertEqual(leads[0].deal_value, 9000.0)
        self.assertEqual(leads[1].deal_value, 12000.0)

    def test_status_aliases(self):
        text = "name,status\nA,Closed Won\nB,跟进中\nC,Qualified\nD,已放弃\n"
        leads, _ = import_crm_csv_text(text)
        self.assertEqual([l.status for l in leads], ["won", "following", "interested", "lost"])

    def test_unknown_status_warns(self):
        leads, report = import_crm_csv_text("name,status\nA,weird-stage\n")
        self.assertEqual(leads[0].status, "new")
        self.assertTrue(any("weird-stage" in w for w in report.warnings))

    def test_override_mapping(self):
        leads, report = import_crm_csv_text("客户,mail\n王小明,wm@star.cn\n",
                                            overrides={"客户": "name", "mail": "email"})
        self.assertEqual(leads[0].name, "王小明")
        self.assertEqual(report.mapped["客户"], "name")

    def test_bad_override_target(self):
        with self.assertRaises(ValueError):
            map_headers(["x"], overrides={"x": "not_a_field"})

    def test_duplicate_canonical_second_unmapped(self):
        mapping = map_headers(["email", "Email Address"])
        self.assertEqual(mapping["email"], "email")
        self.assertIsNone(mapping["Email Address"])

    def test_missing_name_warns_and_fallbacks(self):
        leads, report = import_crm_csv_text("email\na@b.com\n")
        self.assertEqual(leads[0].name, "Lead 1")
        self.assertTrue(any("no name column" in w for w in report.warnings))

    def test_report_summary(self):
        _leads, report = import_crm_csv_text(CRM_CSV)
        text = report.summary()
        self.assertIn("2/2", text)
        self.assertIn("内部备注", text)


class TestICS(unittest.TestCase):
    def setUp(self):
        self.stamp = datetime(2026, 12, 4, tzinfo=timezone.utc)
        self.event = CalendarEvent(
            uid="L1-step1@test", summary="Follow up Alice, Acme; step 1",
            start_utc=datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc),
            end_utc=datetime(2026, 12, 2, 1, 30, tzinfo=timezone.utc),
            description="Line one\nLine two",
        )

    def test_structure(self):
        text = build_ics([self.event], dtstamp=self.stamp)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertIn("BEGIN:VEVENT", text)
        self.assertIn("DTSTART:20261202T010000Z", text)
        self.assertIn("END:VCALENDAR", text)

    def test_escaping(self):
        text = build_ics([self.event], dtstamp=self.stamp)
        self.assertIn("Alice\\, Acme\\; step 1", text)
        self.assertIn("Line one\\nLine two", text)

    def test_roundtrip(self):
        parsed = parse_ics(build_ics([self.event], dtstamp=self.stamp))
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].uid, "L1-step1@test")
        self.assertEqual(parsed[0].summary, "Follow up Alice, Acme; step 1")
        self.assertEqual(parsed[0].description, "Line one\nLine two")
        self.assertEqual(parsed[0].start_utc, self.event.start_utc)
        self.assertEqual(parsed[0].end_utc, self.event.end_utc)

    def test_line_folding(self):
        long_event = CalendarEvent(
            uid="x@test", summary="Follow up " + "非常长的客户名称" * 20,
            start_utc=self.event.start_utc, end_utc=self.event.end_utc)
        text = build_ics([long_event], dtstamp=self.stamp)
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        parsed = parse_ics(text)
        self.assertEqual(parsed[0].summary, long_event.summary)

    def test_reminder_included_and_optional(self):
        with_alarm = build_ics([self.event], dtstamp=self.stamp, reminder_minutes=30)
        self.assertIn("TRIGGER:-PT30M", with_alarm)
        without = build_ics([self.event], dtstamp=self.stamp, reminder_minutes=None)
        self.assertNotIn("VALARM", without)

    def test_invalid_event_raises(self):
        bad = CalendarEvent(uid="b@test", summary="x", start_utc=self.event.end_utc,
                            end_utc=self.event.start_utc)
        with self.assertRaises(ValueError):
            build_ics([bad], dtstamp=self.stamp)
        with self.assertRaises(ValueError):
            build_ics([self.event], reminder_minutes=-1)

    def test_parse_missing_field_raises(self):
        broken = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:x\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        with self.assertRaises(ValueError):
            parse_ics(broken)

    def test_events_from_sends(self):
        leads = [mk("L1"), mk("L2")]
        sends = schedule_sends(leads, today=date(2026, 12, 2))
        events = events_from_sends(sends, {l.lead_id: l for l in leads})
        self.assertEqual(len(events), 2)
        self.assertIn("L1", events[0].uid)
        with self.assertRaises(ValueError):
            events_from_sends(sends, duration_minutes=0)

    def test_empty_calendar(self):
        text = build_ics([], dtstamp=self.stamp)
        self.assertEqual(parse_ics(text), [])
        self.assertIn("VERSION:2.0", text)


if __name__ == "__main__":
    unittest.main()
