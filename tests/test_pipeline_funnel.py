import random
import unittest
from datetime import date, timedelta
from lead_followup_automation.funnel import funnel_report
from lead_followup_automation.leads import Lead
from lead_followup_automation.pipeline import ALLOWED, STAGES, InvalidTransition, Pipeline

def mk(lid, **kw):
    return Lead(lid, f"Name {lid}", created_at=date(2026, 12, 1), **kw)

class TestPipeline(unittest.TestCase):
    def test_happy_path(self):
        lead = mk("L1"); p = Pipeline()
        for s in ["following", "contacted", "interested", "won"]:
            p.transition(lead, s)
        self.assertEqual(lead.status, "won"); self.assertEqual(len(p.log), 4)
    def test_illegal_transition(self):
        lead = mk("L1"); p = Pipeline()
        with self.assertRaises(InvalidTransition):
            p.transition(lead, "won")
        with self.assertRaises(InvalidTransition):
            p.transition(lead, "nope")
    def test_won_is_terminal(self):
        lead = mk("L1"); p = Pipeline()
        for s in ["following", "contacted", "interested", "won"]:
            p.transition(lead, s)
        with self.assertRaises(InvalidTransition):
            p.transition(lead, "lost")
    def test_lost_reason(self):
        lead = mk("L1"); p = Pipeline()
        p.transition(lead, "lost", lost_reason="no_budget")
        self.assertEqual(p.lost_reasons(), {"no_budget": 1})
        lead2 = mk("L2")
        with self.assertRaises(ValueError):
            p.transition(lead2, "lost", lost_reason="bogus")
    def test_lost_reactivation(self):
        lead = mk("L1"); p = Pipeline()
        p.transition(lead, "lost", lost_reason="bad_timing")
        p.transition(lead, "new")
        self.assertEqual(lead.status, "new")

class TestFunnel(unittest.TestCase):
    def test_basic_funnel(self):
        leads = [mk("L1", source="referral", industry="saas", grade="A"),
                 mk("L2", source="ads", industry="saas", grade="B"),
                 mk("L3", source="ads", industry="ecommerce", grade="C")]
        p = Pipeline()
        for s in ["following", "contacted", "interested", "won"]:
            p.transition(leads[0], s, on=date(2026, 12, 11))
        p.transition(leads[1], "following"); p.transition(leads[1], "contacted")
        p.transition(leads[2], "lost", lost_reason="no_response")
        r = funnel_report(leads, p.log)
        self.assertEqual(r.total, 3)
        self.assertEqual(r.by_stage["won"], 1)
        self.assertEqual(r.conversion["contacted"], 66.67)
        self.assertEqual(r.avg_cycle_days, 10.0)
        self.assertEqual(r.by_source["referral"]["won"], 1)
        self.assertIn("stage,count", r.to_csv())
    def test_empty_funnel(self):
        r = funnel_report([])
        self.assertEqual(r.total, 0); self.assertEqual(r.won_rate, 0.0); self.assertIsNone(r.avg_cycle_days)

class TestRandomized(unittest.TestCase):
    def test_random_funnel_vs_bruteforce(self):
        rng = random.Random(42)
        for trial in range(30):
            n = rng.randint(1, 40)
            leads = []
            for i in range(n):
                lead = mk(f"L{trial}-{i}", source=rng.choice(["ads", "referral", "inbound"]),
                          industry=rng.choice(["saas", "ecommerce"]), grade=rng.choice(["A", "B", "C", "D"]))
                lead.status = rng.choice(STAGES)
                leads.append(lead)
            r = funnel_report(leads, [])
            # brute force counts
            brute = {s: sum(1 for l in leads if l.status == s) for s in STAGES}
            self.assertEqual(r.by_stage, brute)
            self.assertEqual(r.total, n)
            self.assertEqual(sum(r.by_stage.values()), n)
            for dim, attr in [(r.by_source, "source"), (r.by_industry, "industry"), (r.by_grade, "grade")]:
                self.assertEqual(sum(v["total"] for v in dim.values()), n)
    def test_random_transitions_invariant(self):
        rng = random.Random(7)
        for _ in range(50):
            lead = mk("LX"); p = Pipeline()
            for _step in range(30):
                target = rng.choice(STAGES)
                before = lead.status
                if target in ALLOWED[before]:
                    p.transition(lead, target, on=date(2026, 12, 1) + timedelta(days=rng.randint(0, 20)),
                                 lost_reason="other" if target == "lost" else "")
                    self.assertEqual(lead.status, target)
                else:
                    with self.assertRaises(InvalidTransition):
                        p.transition(lead, target)
                    self.assertEqual(lead.status, before)  # failed transition must not mutate
            # log chain invariant: each entry's from == previous entry's to
            for a, b in zip(p.log, p.log[1:]):
                self.assertEqual(a.to_stage, b.from_stage)
            if p.log:
                self.assertEqual(p.log[-1].to_stage, lead.status)

if __name__ == "__main__":
    unittest.main()
