import unittest
from datetime import date, datetime

from lead_followup_automation.fuzzy_dedupe import (
    audit_report, company_similarity, email_domain, find_clusters,
    fuzzy_deduplicate, merge_cluster, name_similarity, normalize_company,
    phone_last4,
)
from lead_followup_automation.leads import Lead


def mk(lid, name="Alice Chen", company="Acme SaaS", email="", phone="", **kw):
    return Lead(lid, name, company=company, email=email, phone=phone,
                created_at=date(2026, 12, 1), **kw)


class TestNormalization(unittest.TestCase):
    def test_company_suffix_stripped(self):
        self.assertEqual(normalize_company("Acme Inc."), "acme")
        self.assertEqual(normalize_company("ACME"), "acme")

    def test_company_cjk_suffix(self):
        self.assertEqual(normalize_company("恒星科技有限公司"), "恒星科技")

    def test_company_similarity_equal(self):
        self.assertEqual(company_similarity("Acme Inc", "ACME"), 1.0)

    def test_company_similarity_containment(self):
        self.assertEqual(company_similarity("Acme", "Acme SaaS"), 0.9)

    def test_company_similarity_unrelated_low(self):
        self.assertLess(company_similarity("Acme", "Zebra Holdings"), 0.5)

    def test_name_similarity_exact(self):
        self.assertEqual(name_similarity("Alice Chen", "alice chen"), 1.0)

    def test_name_similarity_typo_high(self):
        self.assertGreaterEqual(name_similarity("Alice Chen", "Alicia Chen"), 0.8)

    def test_name_similarity_unrelated_low(self):
        self.assertLess(name_similarity("Alice Chen", "Bob Smith"), 0.5)

    def test_name_similarity_cjk(self):
        self.assertGreater(name_similarity("张小明", "张小朋"), name_similarity("张小明", "王大锤"))

    def test_email_domain(self):
        self.assertEqual(email_domain("Alice+tag@Acme.com"), "acme.com")
        self.assertEqual(email_domain(""), "")

    def test_phone_last4(self):
        self.assertEqual(phone_last4("+86 138-0000-1111"), "1111")
        self.assertEqual(phone_last4("12"), "")


class TestFuzzyMerge(unittest.TestCase):
    def test_exact_email_still_merges(self):
        a = mk("A", email="alice@acme.com")
        b = mk("B", email="alice+promo@acme.com")
        merged, audits = fuzzy_deduplicate([a, b])
        self.assertEqual(len(merged), 1)
        self.assertIn("exact_email", audits[0].rules)

    def test_domain_plus_name_typo_merges(self):
        a = mk("A", email="alice@acme.com")
        b = mk("B", name="Alicia Chen", email="alicia@acme.com")
        merged, audits = fuzzy_deduplicate([a, b])
        self.assertEqual(len(merged), 1)
        self.assertIn("domain+name", audits[0].rules)

    def test_free_domain_does_not_merge_by_domain(self):
        a = mk("A", email="alice@gmail.com", company="Acme")
        b = mk("B", name="Alicia Chen", email="alicia@gmail.com", company="Other Co")
        merged, _ = fuzzy_deduplicate([a, b])
        self.assertEqual(len(merged), 2)

    def test_phone4_plus_company_merges(self):
        a = mk("A", company="Beta Store", phone="13900003333")
        b = mk("B", company="Beta Store Ltd", phone="13800003333")
        merged, audits = fuzzy_deduplicate([a, b])
        self.assertEqual(len(merged), 1)
        self.assertIn("phone4+company", audits[0].rules)

    def test_same_company_different_people_not_merged(self):
        a = mk("A", name="Alice Chen", email="alice@acme.com", phone="13800001111")
        b = mk("B", name="Bob Smith", email="bob@acme.com", phone="13800002222")
        merged, _ = fuzzy_deduplicate([a, b])
        self.assertEqual(len(merged), 2)

    def test_highest_score_survives(self):
        a = mk("A", email="alice@acme.com", score=10.0)
        b = mk("B", email="alice@acme.com", score=90.0)
        merged, audits = fuzzy_deduplicate([a, b])
        self.assertEqual(merged[0].lead_id, "B")
        self.assertEqual(audits[0].absorbed_ids, ["A"])

    def test_signals_unioned(self):
        a = mk("A", email="alice@acme.com", behavior_signals=["pricing_page"])
        b = mk("B", email="alice@acme.com", behavior_signals=["replied", "pricing_page"])
        merged, audits = fuzzy_deduplicate([a, b])
        self.assertEqual(set(merged[0].behavior_signals), {"pricing_page", "replied"})
        self.assertEqual(audits[0].signals_merged, ["replied"])

    def test_empty_fields_filled(self):
        a = mk("A", email="alice@acme.com", score=50.0, pain_point="")
        b = mk("B", email="alice@acme.com", score=10.0, pain_point="slow onboarding")
        merged, audits = fuzzy_deduplicate([a, b])
        self.assertEqual(merged[0].pain_point, "slow onboarding")
        self.assertIn("pain_point", audits[0].fields_filled)

    def test_earliest_created_and_max_deal(self):
        a = mk("A", email="alice@acme.com", deal_value=5000.0)
        b = mk("B", email="alice@acme.com", deal_value=9000.0)
        b.created_at = date(2026, 11, 1)
        merged, _ = fuzzy_deduplicate([a, b])
        self.assertEqual(merged[0].created_at, date(2026, 11, 1))
        self.assertEqual(merged[0].deal_value, 9000.0)

    def test_first_contact_earliest(self):
        a = mk("A", email="alice@acme.com", first_contact_at=datetime(2026, 12, 2))
        b = mk("B", email="alice@acme.com", first_contact_at=datetime(2026, 12, 1, 6))
        merged, _ = fuzzy_deduplicate([a, b])
        self.assertEqual(merged[0].first_contact_at, datetime(2026, 12, 1, 6))

    def test_transitive_cluster(self):
        a = mk("A", email="alice@acme.com", phone="13800001111")
        b = mk("B", email="alice@acme.com", phone="13800002222")
        c = mk("C", name="Alice Chen", email="other@other.com", phone="13800002222")
        merged, audits = fuzzy_deduplicate([a, b, c])
        self.assertEqual(len(merged), 1)
        self.assertEqual(len(audits[0].absorbed_ids), 2)

    def test_no_contact_leads_not_merged(self):
        merged, audits = fuzzy_deduplicate([mk("A", name="A One", company="X"),
                                            mk("B", name="B Two", company="Y")])
        self.assertEqual(len(merged), 2)
        self.assertEqual(audits, [])

    def test_threshold_validation(self):
        with self.assertRaises(ValueError):
            fuzzy_deduplicate([], name_threshold=1.5)
        with self.assertRaises(ValueError):
            find_clusters([], company_threshold=-0.1)

    def test_strict_threshold_prevents_typo_merge(self):
        a = mk("A", email="alice@acme.com")
        b = mk("B", name="Alicia Chen", email="alicia@acme.com")
        merged, _ = fuzzy_deduplicate([a, b], name_threshold=0.99)
        self.assertEqual(len(merged), 2)

    def test_merge_empty_cluster_raises(self):
        with self.assertRaises(ValueError):
            merge_cluster([])

    def test_audit_report_text(self):
        a = mk("A", email="alice@acme.com")
        b = mk("B", email="alice@acme.com")
        _merged, audits = fuzzy_deduplicate([a, b])
        text = audit_report(audits)
        self.assertIn("Merges: 1", text)
        self.assertIn("No merges", audit_report([]))

    def test_extra_dicts_merged(self):
        a = mk("A", email="alice@acme.com", extra={"k1": "v1"})
        b = mk("B", email="alice@acme.com", extra={"k2": "v2"})
        merged, _ = fuzzy_deduplicate([a, b])
        self.assertEqual(merged[0].extra, {"k1": "v1", "k2": "v2"})


if __name__ == "__main__":
    unittest.main()
