"""Benchmark: 10,000-lead import + fuzzy dedupe + scoring + scheduling.

Run:  PYTHONPATH=src python3 benchmarks/bench.py [--n 10000] [--rounds 3]

Data is generated deterministically (seeded) with ~8% near-duplicates
(name typo + same company domain, or same phone last-4 + company
suffix variant), so the fuzzy path does real merge work. Timings use
time.perf_counter; the best of N rounds is reported per stage.
"""
import argparse
import random
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lead_followup_automation import (
    Cadence, fuzzy_deduplicate, leads_from_csv_text, schedule_sends, score_all,
)

FIRST = ["Alice", "Bob", "Carol", "Dan", "Eve", "Frank", "Grace", "Henry",
         "Ivy", "Jack", "Karen", "Leo", "Mia", "Noah", "Olivia", "Peter"]
LAST = ["Chen", "Li", "Wu", "Xu", "Zhang", "Wang", "Liu", "Yang",
        "Huang", "Zhou", "Smith", "Brown", "Taylor", "Wilson"]
SOURCES = ["referral", "inbound", "webinar", "ads", "outbound"]
INDUSTRIES = ["saas", "ecommerce", "finance", "manufacturing", "education"]
SIGNALS = ["pricing_page", "demo_request", "replied", "opened_email", "downloaded", "visited_twice"]
ZONES = ["Asia/Shanghai", "America/New_York", "Europe/London", "Asia/Tokyo", "Australia/Sydney"]
WORDS = ["Alpha", "Bravo", "Cedar", "Delta", "Ember", "Falcon", "Garnet", "Harbor",
         "Indigo", "Juniper", "Kestrel", "Lagoon", "Marble", "Nimbus", "Onyx", "Pioneer",
         "Quartz", "Raven", "Summit", "Timber", "Umber", "Vertex", "Willow", "Xenon",
         "Yarrow", "Zephyr", "Anchor", "Beacon", "Cobalt", "Drift", "Elm", "Flint",
         "Glacier", "Hollow", "Iron", "Jade", "Kite", "Lumen", "Meadow", "North"]


def build_csv(n: int, seed: int = 20261210) -> str:
    rng = random.Random(seed)
    lines = ["lead_id,name,company,email,phone,source,industry,company_size,"
             "pain_point,behavior_signals,created_at,timezone,deal_value"]
    base: list[tuple[str, str, str, str]] = []
    for i in range(n):
        if base and rng.random() < 0.08:
            name, company, domain, phone = rng.choice(base)
            variant = rng.random()
            if variant < 0.5:
                # name typo + same domain
                typo = name[:-1] + ("a" if name[-1] != "a" else "e")
                lines.append(
                    f"L{i},{typo},{company} Inc,alt{i}@{domain},139{rng.randint(10000000, 99999999)},"
                    f"{rng.choice(SOURCES)},{rng.choice(INDUSTRIES)},{rng.choice([8, 55, 120, 600])},"
                    f"manual work,{rng.choice(SIGNALS)},2026-12-01,{rng.choice(ZONES)},{rng.choice([5000, 12000, 20000])}")
            else:
                # same phone last-4 + company suffix variant
                lines.append(
                    f"L{i},{name},{company} Ltd,other{i}@example{i}.com,138{phone[-8:]},"
                    f"{rng.choice(SOURCES)},{rng.choice(INDUSTRIES)},{rng.choice([8, 55, 120, 600])},"
                    f"manual work,{rng.choice(SIGNALS)},2026-12-01,{rng.choice(ZONES)},{rng.choice([5000, 12000, 20000])}")
            continue
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        company = f"{rng.choice(WORDS)} {rng.choice(WORDS)} {rng.choice(WORDS)}"
        domain = f"company{i}.com"
        phone = f"139{rng.randint(10000000, 99999999)}"
        base.append((name, company, domain, phone))
        signals = ";".join(rng.sample(SIGNALS, rng.randint(0, 3)))
        lines.append(
            f"L{i},{name},{company},user{i}@{domain},{phone},"
            f"{rng.choice(SOURCES)},{rng.choice(INDUSTRIES)},{rng.choice([8, 55, 120, 600])},"
            f"manual work,{signals},2026-12-01,{rng.choice(ZONES)},{rng.choice([5000, 12000, 20000])}")
    return "\n".join(lines) + "\n"


def time_stage(fn, rounds: int) -> tuple[float, object]:
    best = float("inf")
    result = None
    for _ in range(rounds):
        start = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - start)
    return best, result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=10000)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()

    csv_text = build_csv(args.n)
    print(f"Benchmark: {args.n} leads, best of {args.rounds} round(s)")

    t_import, leads = time_stage(lambda: leads_from_csv_text(csv_text), args.rounds)
    print(f"  import (CSV parse):        {t_import * 1000:8.1f} ms  ({len(leads)} leads)")

    def dedupe_and_score():
        fresh = leads_from_csv_text(csv_text)
        score_all(fresh)
        merged, audits = fuzzy_deduplicate(fresh)
        score_all(merged)
        return merged, audits

    t_dedupe, (merged, audits) = time_stage(dedupe_and_score, args.rounds)
    absorbed = sum(len(a.absorbed_ids) for a in audits)
    print(f"  score + fuzzy dedupe:      {t_dedupe * 1000:8.1f} ms  "
          f"({len(merged)} merged, {absorbed} absorbed)")

    cadence = Cadence()
    t_sched, sends = time_stage(
        lambda: schedule_sends(merged, cadence, today=date(2026, 12, 20)), args.rounds)
    print(f"  timezone scheduling:       {t_sched * 1000:8.1f} ms  ({len(sends)} sends)")

    total = t_import + t_dedupe + t_sched
    print(f"  total pipeline:            {total * 1000:8.1f} ms  "
          f"({args.n / total:,.0f} leads/sec end-to-end)")


if __name__ == "__main__":
    main()
