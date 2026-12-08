import unittest
from datetime import date
from lead_followup_automation.cadence import Cadence, add_business_days, next_business_day
from lead_followup_automation.leads import Lead
from lead_followup_automation.templates import render, render_for_step, stage_for_step

class TestCadence(unittest.TestCase):
    def test_business_day_skip(self):
        # 2026-12-05 is Saturday, 2026-12-06 Sunday, 2026-12-07 Monday
        self.assertEqual(date(2026, 12, 5).weekday(), 5)
        self.assertEqual(next_business_day(date(2026, 12, 5)), date(2026, 12, 7))
        self.assertEqual(add_business_days(date(2026, 12, 4), 1), date(2026, 12, 7))  # Fri+1=Sat->Mon
    def test_default_sequence(self):
        lead = Lead("L1", "Alice", created_at=date(2026, 12, 1))  # Tuesday
        tasks = Cadence().schedule(lead)
        self.assertEqual([t.step for t in tasks], [1, 2, 3, 4])
        self.assertEqual(tasks[0].due_date, date(2026, 12, 2))
        self.assertEqual(tasks[3].due_date, date(2026, 12, 15))
    def test_custom_sequence_validation(self):
        with self.assertRaises(ValueError):
            Cadence(sequence_days=[7, 1])
        with self.assertRaises(ValueError):
            Cadence(sequence_days=[])
    def test_due_and_overdue(self):
        lead = Lead("L1", "Alice", created_at=date(2026, 12, 1), status="following")
        c = Cadence()
        due = c.due_tasks([lead], date(2026, 12, 4))
        self.assertEqual([t.step for t in due], [1, 2])  # day1=12-02, day3=12-04
        overdue = c.overdue_tasks([lead], date(2026, 12, 4))
        self.assertEqual([t.step for t in overdue], [1])
    def test_won_lead_excluded(self):
        lead = Lead("L1", "Alice", created_at=date(2026, 12, 1), status="won")
        self.assertEqual(Cadence().due_tasks([lead], date(2026, 12, 20)), [])
    def test_completed_excluded(self):
        lead = Lead("L1", "Alice", created_at=date(2026, 12, 1), status="following")
        due = Cadence().due_tasks([lead], date(2026, 12, 4), completed={("L1", 1)})
        self.assertEqual([t.step for t in due], [2])

class TestTemplates(unittest.TestCase):
    def setUp(self):
        self.lead = Lead("L1", "Alice Chen", company="Acme SaaS", industry="saas", pain_point="slow onboarding")
    def test_render_email(self):
        text = render(self.lead, "intro", "email")
        self.assertIn("Alice", text); self.assertIn("Acme SaaS", text); self.assertIn("slow onboarding", text)
    def test_render_channels_differ(self):
        e = render(self.lead, "intro", "email"); s = render(self.lead, "intro", "sms"); d = render(self.lead, "intro", "dm")
        self.assertNotEqual(e, s); self.assertNotEqual(s, d)
    def test_stage_by_step(self):
        self.assertEqual(stage_for_step(1), "intro"); self.assertEqual(stage_for_step(4), "close")
        self.assertEqual(stage_for_step(99), "close")
        self.assertIn("Alice", render_for_step(self.lead, 2, "sms"))
    def test_unknown_stage_channel(self):
        with self.assertRaises(ValueError): render(self.lead, "nope", "email")
        with self.assertRaises(ValueError): render(self.lead, "intro", "fax")
    def test_fallback_industry_and_defaults(self):
        lead = Lead("L9", "Zoe", industry="unknown-ind")
        text = render(lead, "intro", "email")
        self.assertIn("Zoe", text); self.assertIn("your team", text)

if __name__ == "__main__":
    unittest.main()
