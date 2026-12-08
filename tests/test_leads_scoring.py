import unittest
from datetime import date
from lead_followup_automation.leads import Lead, deduplicate, leads_from_csv_text, normalize_email, normalize_phone
from lead_followup_automation.scoring import ScoringRules, score_lead

CSV = """lead_id,name,company,email,phone,source,industry,company_size,pain_point,behavior_signals,created_at
L1,Alice Chen,Acme SaaS, Alice+promo@Acme.com ,+86 138-0000-1111,referral,saas,120,slow onboarding,pricing_page;demo_request,2026-12-01
L2,Alice Chen,Acme SaaS,alice@acme.com,13900002222,inbound,saas,120,slow onboarding,,2026-12-01
L3,Bob Li,Beta Store,bob@beta.shop,13800001111,ads,ecommerce,8,cart abandonment,opened_email,2026-12-01
L4,Carol Wu,Gamma,, ,scraped,general,0,,,2026-12-01
L5,Dan Xu,Delta,dan@delta.io,,outbound,finance,600,compliance cost,downloaded,2026-12-01
"""

class TestLeads(unittest.TestCase):
    def test_normalize_email(self):
        self.assertEqual(normalize_email(" Alice+promo@Acme.com "), "alice@acme.com")
    def test_normalize_phone_cn(self):
        self.assertEqual(normalize_phone("+86 138-0000-1111"), "13800001111")
        self.assertEqual(normalize_phone("008613800001111"), "13800001111")
    def test_csv_import(self):
        leads = leads_from_csv_text(CSV)
        self.assertEqual(len(leads), 5)
        self.assertEqual(leads[0].company_size, 120)
        self.assertEqual(leads[0].behavior_signals, ["pricing_page", "demo_request"])
        self.assertEqual(leads[0].created_at, date(2026, 12, 1))
    def test_dedup_email_and_phone(self):
        leads = leads_from_csv_text(CSV)
        unique, dupes = deduplicate(leads)
        # L2 dup by email, L3 dup by phone (13800001111)
        self.assertEqual([l.lead_id for l in unique], ["L1", "L4", "L5"])
        self.assertEqual([l.lead_id for l in dupes], ["L2", "L3"])
    def test_dedup_no_contact_not_duped(self):
        a = Lead("A", "A"); b = Lead("B", "B")
        unique, dupes = deduplicate([a, b])
        self.assertEqual(len(unique), 2); self.assertEqual(dupes, [])

class TestScoring(unittest.TestCase):
    def test_high_value_lead_grade_a(self):
        lead = Lead("L1", "Alice", source="referral", industry="saas", company_size=120,
                    behavior_signals=["pricing_page", "demo_request"])
        score, grade, bd = score_lead(lead)
        # 25+15+12+min(35,30)=82
        self.assertEqual(score, 82.0); self.assertEqual(grade, "A")
        self.assertEqual(bd["behavior"], 30.0)
    def test_low_value_grade_d(self):
        lead = Lead("L4", "Carol", source="scraped", industry="general", company_size=0)
        score, grade, _ = score_lead(lead)
        self.assertEqual(score, 7.0); self.assertEqual(grade, "D")
    def test_grade_thresholds(self):
        rules = ScoringRules()
        lead = Lead("X", "X", source="inbound", industry="ecommerce", company_size=50, behavior_signals=["replied"])
        score, grade, _ = score_lead(lead, rules)  # 20+12+10+15=57 -> B
        self.assertEqual((score, grade), (57.0, "B"))
    def test_score_clamped(self):
        lead = Lead("X", "X", source="referral", industry="saas", company_size=9999,
                    behavior_signals=["demo_request"] * 5)
        score, _, _ = score_lead(lead)
        self.assertLessEqual(score, 100.0)

if __name__ == "__main__":
    unittest.main()
