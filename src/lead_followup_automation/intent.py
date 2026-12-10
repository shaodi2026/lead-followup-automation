"""Rule-based reply-intent classification (v2).

This is a transparent keyword/pattern rule engine for Chinese and
English sales replies. It is **not** a machine-learning model and does
not pretend to be one: every classification returns the exact phrases
that matched (``evidence``) and a confidence derived from how strongly
the winning intent outscored the runner-up, so a human can audit or
override any decision.

Intents:
- ``interested``  有意向: wants a call/demo/pricing discussion
- ``rejected``    拒绝: not interested / stop contacting
- ``reschedule``  改期: interested later, busy now
- ``request_info`` 要资料: asks for documents/pricing/details first
- ``complaint``   投诉: unhappy, wants escalation
- ``auto_reply``  自动回复: out-of-office / system notifications
- ``unknown``     无匹配: no rule fired

Priority: ``auto_reply`` and ``complaint`` patterns are checked with a
boost because an out-of-office notice containing the word "meeting"
must not be read as interest, and a complaint mentioning a demo must
not be read as a booking. Negated interest ("not interested",
"没兴趣") is handled by explicit rejection phrases, which outrank the
bare interest phrases they contain.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

INTENTS = ("interested", "rejected", "reschedule", "request_info",
           "complaint", "auto_reply", "unknown")

INTENT_LABELS_CN = {
    "interested": "有意向", "rejected": "拒绝", "reschedule": "改期",
    "request_info": "要资料", "complaint": "投诉",
    "auto_reply": "自动回复", "unknown": "未识别",
}

# (pattern, weight). Patterns are matched case-insensitively on the
# lowercased text; Chinese patterns match as substrings.
_RULES: dict[str, list[tuple[str, float]]] = {
    "auto_reply": [
        ("自动回复", 3.0), ("不在办公室", 3.0), ("休假中", 2.5), ("外出", 1.5),
        ("out of office", 3.0), ("auto-reply", 3.0), ("automatic reply", 3.0),
        ("away from my desk", 2.5), ("on leave", 2.0), ("do not reply", 2.5),
        ("系统邮件", 2.5), ("请勿回复", 2.5), ("delivery has failed", 3.0),
        ("退信", 2.5), ("邮箱已停用", 3.0), ("no longer with", 2.5),
    ],
    "complaint": [
        ("投诉", 3.0), ("太差", 2.5), ("骗人", 3.0), ("欺诈", 3.0),
        ("退款", 2.5), ("举报", 3.0), ("骚扰", 2.5), ("很生气", 2.5),
        ("complaint", 3.0), ("refund", 2.5), ("scam", 3.0), ("terrible", 2.0),
        ("unacceptable", 2.5), ("report you", 3.0), ("harassment", 3.0),
        ("服务态度", 2.0), ("一直没人", 2.0), ("没人回复", 2.0),
    ],
    "rejected": [
        ("没兴趣", 3.0), ("没有兴趣", 3.0), ("不需要", 2.5), ("不用了", 2.5),
        ("不要再联系", 3.0), ("别再发", 3.0), ("退订", 3.0), ("已有供应商", 2.5),
        ("已经有合作", 2.0), ("not interested", 3.0), ("no thanks", 2.5),
        ("unsubscribe", 3.0), ("remove me", 3.0), ("stop emailing", 3.0),
        ("already have a vendor", 2.5), ("we're all set", 2.0), ("no budget", 2.0),
        ("没有预算", 2.0), ("预算不足", 2.0), ("不考虑", 2.5),
    ],
    "reschedule": [
        ("下个月再", 2.5), ("下周再", 2.0), ("过段时间", 2.5), ("以后再说", 2.5),
        ("现在太忙", 2.5), ("最近很忙", 2.0), ("改期", 2.5), ("推迟", 2.0),
        ("下季度", 2.0), ("明年再", 2.5), ("有空再聊", 2.0), ("忙完再", 2.0),
        ("next month", 2.0), ("next quarter", 2.5), ("later this year", 2.0),
        ("too busy", 2.0), ("reschedule", 2.5), ("circle back", 2.0),
        ("reach out later", 2.0), ("not right now", 2.0), ("bad timing", 2.0),
        ("时机不对", 2.0), ("现在不是时候", 2.5),
    ],
    "request_info": [
        ("发资料", 2.5), ("资料发", 2.5), ("介绍发", 2.0), ("报价", 2.0),
        ("价格表", 2.5), ("多少钱", 2.0), ("案例", 1.5), ("方案发", 2.5),
        ("发一份", 2.0), ("详细", 1.0), ("send me", 2.0), ("pricing", 2.0),
        ("price list", 2.5), ("more info", 2.5), ("details", 1.5),
        ("brochure", 2.5), ("case study", 2.0), ("send over", 2.0),
        ("资料", 1.5), ("文档", 1.5), ("whitepaper", 2.0),
    ],
    "interested": [
        ("有兴趣", 2.5), ("感兴趣", 2.5), ("想了解", 2.0), ("约个时间", 2.5),
        ("约时间", 2.5), ("演示", 2.0), ("试用", 2.5), ("聊聊", 1.5),
        ("可以聊", 2.0), ("安排一下", 2.0), ("什么时候方便", 2.5),
        ("interested", 2.5), ("book a call", 3.0), ("schedule a", 2.0),
        ("demo", 2.0), ("let's talk", 2.5), ("sounds good", 2.0),
        ("tell me more", 1.5), ("trial", 2.0), ("sign me up", 3.0),
        ("什么时候", 1.0), ("方便", 1.0),
    ],
}

# Intents whose presence should dominate mixed signals.
_PRIORITY_BOOST = {"auto_reply": 1.5, "complaint": 1.2, "rejected": 1.15}


@dataclass
class IntentEvidence:
    intent: str
    pattern: str
    weight: float


@dataclass
class IntentResult:
    intent: str
    confidence: float
    evidence: list[IntentEvidence] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def label_cn(self) -> str:
        return INTENT_LABELS_CN[self.intent]

    def summary(self) -> str:
        ev = ", ".join(e.pattern for e in self.evidence) or "no rule matched"
        return f"{self.intent} ({self.label_cn}) confidence={self.confidence} evidence=[{ev}]"


def _score_text(text: str) -> tuple[dict[str, float], list[IntentEvidence]]:
    lowered = (text or "").lower()
    scores: dict[str, float] = {k: 0.0 for k in _RULES}
    evidence: list[IntentEvidence] = []
    for intent, rules in _RULES.items():
        for pattern, weight in rules:
            if pattern in lowered:
                scores[intent] += weight
                evidence.append(IntentEvidence(intent, pattern, weight))
    for intent, boost in _PRIORITY_BOOST.items():
        if scores[intent] > 0:
            scores[intent] = round(scores[intent] * boost, 3)
    return scores, evidence


def classify_intent(text: str) -> IntentResult:
    """Classify one reply. Empty / unmatched text returns ``unknown``."""
    if not (text or "").strip():
        return IntentResult("unknown", 0.0, [], {k: 0.0 for k in _RULES})
    scores, evidence = _score_text(text)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    best_intent, best = ranked[0]
    if best <= 0:
        return IntentResult("unknown", 0.0, [], scores)
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    # Confidence: share of the winner over (winner + runner-up + 1).
    confidence = round(best / (best + second + 1.0), 3)
    winning = [e for e in evidence if e.intent == best_intent]
    winning.sort(key=lambda e: -e.weight)
    return IntentResult(best_intent, confidence, winning, scores)


def classify_batch(texts: list[str]) -> list[IntentResult]:
    return [classify_intent(t) for t in texts]


def intent_counts(results: list[IntentResult]) -> dict[str, int]:
    out = {k: 0 for k in INTENTS}
    for r in results:
        out[r.intent] = out.get(r.intent, 0) + 1
    return out


def suggested_action(intent: str) -> str:
    """Map an intent to the next operational step (advisory only)."""
    actions = {
        "interested": "book a meeting and move the lead to interested",
        "rejected": "mark lost with reason not_fit and stop the sequence",
        "reschedule": "pause the sequence and set a revisit date",
        "request_info": "send the requested material and keep following",
        "complaint": "escalate to a human owner before any further automation",
        "auto_reply": "ignore for scoring; retry after the stated return date",
        "unknown": "route to a human for manual reading",
    }
    if intent not in actions:
        raise ValueError(f"unknown intent: {intent}")
    return actions[intent]


def accuracy_on_labeled(labeled: list[tuple[str, str]]) -> float:
    """Fraction of (text, expected_intent) pairs classified correctly."""
    if not labeled:
        return 0.0
    correct = sum(1 for text, expected in labeled if classify_intent(text).intent == expected)
    return round(correct / len(labeled), 4)


def explain(text: str) -> str:
    """Human-readable audit trail for one classification."""
    result = classify_intent(text)
    lines = [f"Intent: {result.intent} ({result.label_cn})",
             f"Confidence: {result.confidence}",
             f"Suggested action: {suggested_action(result.intent)}"]
    if result.evidence:
        lines.append("Evidence:")
        for e in result.evidence:
            lines.append(f"  - {e.pattern!r} (weight {e.weight})")
    else:
        lines.append("Evidence: none (no rule matched)")
    nonzero = {k: v for k, v in result.scores.items() if v > 0}
    if nonzero:
        lines.append(f"All scores: {nonzero}")
    return "\n".join(lines)
