import unittest
from datetime import date, datetime, timezone

from lead_followup_automation.intent import (
    accuracy_on_labeled, classify_batch, classify_intent, explain,
    intent_counts, suggested_action,
)
from lead_followup_automation.leads import Lead
from lead_followup_automation.sla import SLAConfig, check_sla, elapsed_hours, worst_offenders

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def mk(lid, grade="A", **kw):
    return Lead(lid, f"Name {lid}", grade=grade, created_at=date(2026, 12, 1), **kw)


class TestSLA(unittest.TestCase):
    def test_compliant_fast_response(self):
        lead = mk("L1", first_contact_at=datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc))
        report = check_sla([lead], NOW)
        self.assertEqual(report.compliant, 1)
        self.assertEqual(report.violations, [])

    def test_responded_late(self):
        lead = mk("L1", grade="B", first_contact_at=datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc))
        report = check_sla([lead], NOW)
        self.assertEqual(len(report.violations), 1)
        v = report.violations[0]
        self.assertEqual(v.status, "responded_late")
        self.assertEqual(v.elapsed_hours, 30.0)
        self.assertEqual(v.overdue_hours, 6.0)

    def test_pending_overdue(self):
        report = check_sla([mk("L1", grade="C")], NOW)
        self.assertEqual(report.violations[0].status, "pending_overdue")
        self.assertEqual(report.violations[0].overdue_hours, 12.0)

    def test_pending_within_sla(self):
        report = check_sla([mk("L1", grade="D")], datetime(2026, 12, 2, tzinfo=timezone.utc))
        self.assertEqual(report.pending_within_sla, 1)
        self.assertEqual(report.violations, [])

    def test_grade_limits_differ(self):
        cfg = SLAConfig()
        self.assertEqual(cfg.limit_hours("A"), 4.0)
        self.assertEqual(cfg.limit_hours("B"), 24.0)
        self.assertEqual(cfg.limit_hours("C"), 72.0)
        self.assertLess(cfg.limit_hours("A"), cfg.limit_hours("D"))

    def test_custom_limits(self):
        cfg = SLAConfig(hours_by_grade={"A": 1.0})
        lead = mk("L1", first_contact_at=datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc))
        report = check_sla([lead], NOW, cfg)
        self.assertEqual(len(report.violations), 1)

    def test_invalid_config(self):
        with self.assertRaises(ValueError):
            SLAConfig(hours_by_grade={"A": 0})
        with self.assertRaises(ValueError):
            SLAConfig(business_start=datetime(2026, 1, 1, 18).time(),
                      business_end=datetime(2026, 1, 1, 9).time())

    def test_responses_mapping_overrides(self):
        lead = mk("L1")
        report = check_sla([lead], NOW, responses={"L1": datetime(2026, 12, 1, 1, tzinfo=timezone.utc)})
        self.assertEqual(report.compliant, 1)

    def test_response_before_creation_raises(self):
        lead = mk("L1", first_contact_at=datetime(2026, 11, 30, tzinfo=timezone.utc))
        with self.assertRaises(ValueError):
            check_sla([lead], NOW)

    def test_business_hours_pause_weekend(self):
        cfg = SLAConfig(business_hours_only=True)
        # Fri 2026-12-04 17:00 -> Mon 2026-12-07 10:00 = 1h Fri + 1h Mon
        hours = elapsed_hours(datetime(2026, 12, 4, 17, tzinfo=timezone.utc),
                              datetime(2026, 12, 7, 10, tzinfo=timezone.utc), cfg)
        self.assertEqual(hours, 2.0)

    def test_wall_clock_elapsed(self):
        hours = elapsed_hours(datetime(2026, 12, 1, tzinfo=timezone.utc), NOW, SLAConfig())
        self.assertEqual(hours, 84.0)

    def test_elapsed_reversed_raises(self):
        with self.assertRaises(ValueError):
            elapsed_hours(NOW, datetime(2026, 12, 1, tzinfo=timezone.utc), SLAConfig())

    def test_skip_stages(self):
        lead = mk("L1", status="lost")
        report = check_sla([lead], NOW, skip_stages={"lost"})
        self.assertEqual(report.checked, 0)

    def test_violations_sorted_worst_first(self):
        leads = [mk("L1", grade="C"), mk("L2", grade="A")]
        report = check_sla(leads, NOW)
        self.assertEqual(report.violations[0].lead_id, "L2")
        self.assertEqual(worst_offenders(report, 1)[0].lead_id, "L2")

    def test_compliance_rate(self):
        leads = [mk("L1", first_contact_at=datetime(2026, 12, 1, 1, tzinfo=timezone.utc)),
                 mk("L2")]
        report = check_sla(leads, NOW)
        self.assertEqual(report.compliance_rate, 50.0)
        self.assertIn("Violations: 1", report.summary())
        self.assertEqual(report.by_grade(), {"A": 1})

    def test_empty(self):
        report = check_sla([], NOW)
        self.assertEqual(report.checked, 0)
        self.assertEqual(report.compliance_rate, 100.0)


LABELED = [
    ("有兴趣，约个时间聊聊", "interested"),
    ("Sounds good, let's book a call", "interested"),
    ("想安排一次演示试用", "interested"),
    ("没兴趣，不要再联系了", "rejected"),
    ("Not interested, please unsubscribe", "rejected"),
    ("我们已经有合作的供应商了，不需要", "rejected"),
    ("现在太忙，下个月再说", "reschedule"),
    ("Bad timing, circle back next quarter", "reschedule"),
    ("过段时间再聊吧", "reschedule"),
    ("请把价格表发我一份", "request_info"),
    ("Please send me the pricing details", "request_info"),
    ("发一份案例资料看看", "request_info"),
    ("我要投诉，服务太差了", "complaint"),
    ("This is a scam, I want a refund", "complaint"),
    ("自动回复：我正在休假中", "auto_reply"),
    ("Out of office until Monday", "auto_reply"),
    ("系统邮件，请勿回复", "auto_reply"),
    ("好的，收到", "unknown"),
    ("嗯嗯", "unknown"),
    ("", "unknown"),
]


class TestIntent(unittest.TestCase):
    def test_interested_cn(self):
        self.assertEqual(classify_intent("有兴趣，约个时间聊聊").intent, "interested")

    def test_interested_en(self):
        self.assertEqual(classify_intent("Interested! Book a call please").intent, "interested")

    def test_rejected_cn(self):
        self.assertEqual(classify_intent("不需要了，退订").intent, "rejected")

    def test_rejected_en_negation(self):
        result = classify_intent("Not interested, thanks")
        self.assertEqual(result.intent, "rejected")

    def test_reschedule_cn(self):
        self.assertEqual(classify_intent("下季度再说吧，现在太忙").intent, "reschedule")

    def test_reschedule_en(self):
        self.assertEqual(classify_intent("Too busy now, reach out later").intent, "reschedule")

    def test_request_info_cn(self):
        self.assertEqual(classify_intent("把报价和资料发我").intent, "request_info")

    def test_request_info_en(self):
        self.assertEqual(classify_intent("Send me more info and pricing").intent, "request_info")

    def test_complaint_cn(self):
        self.assertEqual(classify_intent("我要投诉并要求退款").intent, "complaint")

    def test_complaint_en(self):
        self.assertEqual(classify_intent("Terrible service, this is a complaint").intent, "complaint")

    def test_auto_reply_cn(self):
        self.assertEqual(classify_intent("自动回复：外出休假中").intent, "auto_reply")

    def test_auto_reply_beats_meeting_word(self):
        text = "Automatic reply: I am out of office and will miss our meeting"
        self.assertEqual(classify_intent(text).intent, "auto_reply")

    def test_unknown(self):
        result = classify_intent("好的")
        self.assertEqual(result.intent, "unknown")
        self.assertEqual(result.confidence, 0.0)
        self.assertEqual(result.evidence, [])

    def test_empty_unknown(self):
        self.assertEqual(classify_intent("   ").intent, "unknown")

    def test_evidence_present(self):
        result = classify_intent("有兴趣，约个时间")
        patterns = [e.pattern for e in result.evidence]
        self.assertIn("有兴趣", patterns)
        self.assertTrue(all(e.intent == "interested" for e in result.evidence))

    def test_confidence_range(self):
        result = classify_intent("有兴趣")
        self.assertGreater(result.confidence, 0.0)
        self.assertLessEqual(result.confidence, 1.0)

    def test_stronger_signal_higher_confidence(self):
        weak = classify_intent("有兴趣")
        strong = classify_intent("有兴趣，约个时间聊聊演示，安排一下试用")
        self.assertGreater(strong.confidence, weak.confidence)

    def test_label_cn(self):
        self.assertEqual(classify_intent("没兴趣").label_cn, "拒绝")

    def test_batch_and_counts(self):
        results = classify_batch(["有兴趣", "没兴趣", "好的"])
        counts = intent_counts(results)
        self.assertEqual(counts["interested"], 1)
        self.assertEqual(counts["rejected"], 1)
        self.assertEqual(counts["unknown"], 1)

    def test_suggested_action(self):
        self.assertIn("book a meeting", suggested_action("interested"))
        self.assertIn("escalate", suggested_action("complaint"))
        with self.assertRaises(ValueError):
            suggested_action("bogus")

    def test_explain_mentions_evidence(self):
        text = explain("请发价格表")
        self.assertIn("request_info", text)
        self.assertIn("价格表", text)

    def test_labeled_accuracy(self):
        self.assertGreaterEqual(accuracy_on_labeled(LABELED), 0.9)

    def test_accuracy_empty(self):
        self.assertEqual(accuracy_on_labeled([]), 0.0)


if __name__ == "__main__":
    unittest.main()
