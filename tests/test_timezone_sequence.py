import unittest
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from lead_followup_automation.leads import Lead
from lead_followup_automation.sequence_analytics import (
    StepEvent, analyze_sequence, events_from_outcomes, step_table_csv,
)
from lead_followup_automation.timezone_windows import (
    SendWindow, group_by_timezone, is_within_window, next_send_time,
    schedule_sends, schedule_table, send_time_for_due_date, to_local, to_utc,
    utc_offset_hours,
)


def mk(lid, tz="Asia/Shanghai", **kw):
    return Lead(lid, f"Name {lid}", timezone=tz, created_at=date(2026, 12, 1), **kw)


class TestTimezoneWindows(unittest.TestCase):
    def test_shanghai_send_time(self):
        utc = send_time_for_due_date("Asia/Shanghai", date(2026, 12, 2))
        self.assertEqual(utc, datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc))

    def test_new_york_send_time(self):
        utc = send_time_for_due_date("America/New_York", date(2026, 12, 2))
        self.assertEqual(utc, datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc))

    def test_weekend_rolls_to_monday(self):
        # 2026-12-05 is Saturday
        utc = send_time_for_due_date("Asia/Shanghai", date(2026, 12, 5))
        self.assertEqual(to_local(utc, "Asia/Shanghai").date(), date(2026, 12, 7))

    def test_weekend_allowed_when_window_permits(self):
        window = SendWindow(business_days_only=False)
        utc = send_time_for_due_date("Asia/Shanghai", date(2026, 12, 5), window)
        self.assertEqual(to_local(utc, "Asia/Shanghai").date(), date(2026, 12, 5))

    def test_matches_zoneinfo_reference(self):
        for tz in ("Asia/Shanghai", "America/New_York", "Europe/London", "Asia/Tokyo"):
            expected = datetime.combine(date(2026, 6, 15), time(9, 0),
                                        tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
            self.assertEqual(send_time_for_due_date(tz, date(2026, 6, 15)), expected)

    def test_dst_offset_differs(self):
        winter = utc_offset_hours("America/New_York", date(2026, 1, 15))
        summer = utc_offset_hours("America/New_York", date(2026, 7, 15))
        self.assertEqual(winter, -5.0)
        self.assertEqual(summer, -4.0)

    def test_shanghai_offset_constant(self):
        self.assertEqual(utc_offset_hours("Asia/Shanghai", date(2026, 7, 15)), 8.0)

    def test_next_send_time_before_window(self):
        # 2026-12-02 00:00 UTC = 08:00 Shanghai -> next slot 09:00 local = 01:00 UTC
        nxt = next_send_time("Asia/Shanghai", datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(nxt, datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc))

    def test_next_send_time_inside_window(self):
        inside = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)  # 11:00 Shanghai
        self.assertEqual(next_send_time("Asia/Shanghai", inside), inside)

    def test_next_send_time_after_window_rolls_day(self):
        late = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)  # 20:00 Shanghai
        nxt = next_send_time("Asia/Shanghai", late)
        self.assertEqual(nxt, datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc))

    def test_next_send_time_weekend_skips(self):
        fri_late = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)  # Fri 20:00 Shanghai
        nxt = next_send_time("Asia/Shanghai", fri_late)
        self.assertEqual(to_local(nxt, "Asia/Shanghai").date(), date(2026, 12, 7))

    def test_unknown_timezone_raises(self):
        with self.assertRaises(ValueError):
            send_time_for_due_date("Mars/Olympus", date(2026, 12, 2))

    def test_invalid_window_raises(self):
        with self.assertRaises(ValueError):
            SendWindow(start=time(18, 0), end=time(9, 0))

    def test_is_within_window(self):
        self.assertTrue(is_within_window("Asia/Shanghai", datetime(2026, 12, 2, 3, tzinfo=timezone.utc)))
        self.assertFalse(is_within_window("Asia/Shanghai", datetime(2026, 12, 2, 20, tzinfo=timezone.utc)))

    def test_to_utc_roundtrip(self):
        local = datetime(2026, 12, 2, 9, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
        self.assertEqual(to_local(to_utc(local, "Asia/Tokyo"), "Asia/Tokyo"), local)

    def test_schedule_sends_sorted_and_filtered(self):
        leads = [mk("L1", "Asia/Tokyo"), mk("L2", "America/New_York")]
        sends = schedule_sends(leads, today=date(2026, 12, 2))
        self.assertEqual(len(sends), 2)  # only step 1 due
        self.assertEqual(sends[0].lead_id, "L1")  # Tokyo 09:00 = 00:00 UTC, earliest
        self.assertTrue(all(s.send_at_local.hour == 9 for s in sends))

    def test_schedule_skips_won_lost(self):
        leads = [mk("L1", status="won"), mk("L2", status="lost"), mk("L3")]
        sends = schedule_sends(leads, today=date(2026, 12, 20))
        self.assertEqual({s.lead_id for s in sends}, {"L3"})

    def test_schedule_table_and_grouping(self):
        sends = schedule_sends([mk("L1", "Asia/Tokyo"), mk("L2", "Asia/Tokyo")],
                               today=date(2026, 12, 2))
        table = schedule_table(sends)
        self.assertIn("lead,step,channel,timezone", table)
        self.assertEqual(len(group_by_timezone(sends)["Asia/Tokyo"]), 2)
        self.assertEqual(schedule_table([]), "No sends scheduled.")


class TestSequenceAnalytics(unittest.TestCase):
    def setUp(self):
        self.events = events_from_outcomes([
            ("L1", 1, True, False), ("L2", 1, False, False),
            ("L3", 1, True, False), ("L4", 1, False, False),
            ("L1", 2, True, True), ("L2", 2, False, False), ("L3", 2, False, False),
            ("L1", 3, False, False), ("L2", 3, True, False),
        ])

    def test_step_rates(self):
        report = analyze_sequence(self.events, min_sample=2)
        self.assertEqual(report.steps[0].reply_rate, 50.0)
        self.assertEqual(report.steps[1].conversion_rate, 33.33)

    def test_dropoff(self):
        report = analyze_sequence(self.events, min_sample=2)
        self.assertIsNone(report.steps[0].dropoff_from_prev)
        self.assertEqual(report.steps[1].dropoff_from_prev, 25.0)
        self.assertEqual(report.steps[2].dropoff_from_prev, 33.33)

    def test_cumulative_reply(self):
        report = analyze_sequence(self.events, min_sample=2)
        self.assertEqual(report.steps[0].cumulative_reply_rate, 50.0)
        self.assertEqual(report.steps[2].cumulative_reply_rate, 75.0)

    def test_best_steps(self):
        report = analyze_sequence(self.events, min_sample=2)
        self.assertEqual(report.best_step_by_reply, 1)
        self.assertEqual(report.best_step_by_conversion, 2)

    def test_overall_rates(self):
        report = analyze_sequence(self.events, min_sample=2)
        self.assertEqual(report.total_sent, 9)
        self.assertEqual(report.overall_reply_rate, 44.44)
        self.assertEqual(report.overall_conversion_rate, 11.11)

    def test_recommendation_mentions_best(self):
        report = analyze_sequence(self.events, min_sample=2)
        self.assertIn("step 1", report.recommendation)

    def test_small_sample_recommendation(self):
        report = analyze_sequence(self.events, min_sample=100)
        self.assertIn("directional", report.recommendation)

    def test_empty_events(self):
        report = analyze_sequence([])
        self.assertEqual(report.total_sent, 0)
        self.assertIsNone(report.best_step_by_reply)
        self.assertIn("no step events", report.recommendation)

    def test_zero_reply_step_flagged(self):
        events = events_from_outcomes([("L1", 1, True, False), ("L2", 1, False, False),
                                       ("L1", 2, False, False), ("L2", 2, False, False)])
        report = analyze_sequence(events, min_sample=2)
        self.assertIn("zero replies", report.recommendation)

    def test_invalid_event(self):
        with self.assertRaises(ValueError):
            StepEvent("L1", 0)
        with self.assertRaises(ValueError):
            StepEvent("L1", 1, sent=False, replied=True)

    def test_invalid_min_sample(self):
        with self.assertRaises(ValueError):
            analyze_sequence([], min_sample=0)

    def test_csv_export(self):
        report = analyze_sequence(self.events, min_sample=2)
        csv_text = step_table_csv(report)
        self.assertTrue(csv_text.startswith("step,sent,replied"))
        self.assertIn("1,4,2,0,50.0", csv_text)

    def test_to_dict(self):
        report = analyze_sequence(self.events, min_sample=2)
        data = report.to_dict()
        self.assertEqual(data["total_sent"], 9)
        self.assertEqual(len(data["steps"]), 3)


if __name__ == "__main__":
    unittest.main()
