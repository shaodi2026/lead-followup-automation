"""Template library: industry x stage x channel, with variable filling."""
from __future__ import annotations

from string import Formatter

from .leads import Lead

# stage: intro / value / proof / close ; channel: email / sms / dm
TEMPLATES: dict[str, dict[str, dict[str, str]]] = {
    "saas": {
        "intro": {
            "email": "Hi {name}, teams at {company} often tell us {pain_point} slows onboarding. We help SaaS teams cut that in half — open to a 15-min look?",
            "sms": "{name}, quick idea for {company} on {pain_point}. Worth a short chat?",
            "dm": "Hi {name} — saw {company} is scaling. We help SaaS teams fix {pain_point}. Mind if I share a 2-min breakdown?",
        },
        "value": {
            "email": "{name}, a similar SaaS team fixed {pain_point} and saved 6 hrs/week. I can map the same steps for {company} — want the checklist?",
            "sms": "{name}, checklist for {pain_point} ready. Send it over?",
            "dm": "{name}, put together a short checklist on {pain_point} for {company}. Want it here?",
        },
        "proof": {
            "email": "{name}, case study: a 60-person SaaS cut {pain_point} costs by 32% in one quarter. Happy to walk {company} through the numbers.",
            "sms": "{name}, proof point on {pain_point}: -32% cost in a quarter. Details?",
            "dm": "{name} — sharing a proof point: similar SaaS team, -32% on {pain_point}. Open to seeing how?",
        },
        "close": {
            "email": "{name}, should I close the loop on {pain_point} for {company}, or is timing the issue? Either answer helps.",
            "sms": "{name}, close the loop or keep open? One word is fine.",
            "dm": "{name}, last nudge from me — keep {pain_point} on the radar for {company}?",
        },
    },
    "ecommerce": {
        "intro": {
            "email": "Hi {name}, stores like {company} lose sales when {pain_point} hits checkout. We fix that without a rebuild — 15 mins?",
            "sms": "{name}, idea to lift {company} conversion around {pain_point}. Chat?",
            "dm": "Hi {name} — we help ecommerce brands fix {pain_point}. Want a quick teardown for {company}?",
        },
        "value": {
            "email": "{name}, three checkout tweaks that lifted a similar store 11%. I can tailor them to {company} — send the notes?",
            "sms": "{name}, 3 tweaks for {pain_point} ready. Send?",
            "dm": "{name}, mapped 3 fixes for {pain_point} at {company}. Want them?",
        },
        "proof": {
            "email": "{name}, a peer store recovered 9% of abandoned carts after fixing {pain_point}. I can show {company} the before/after.",
            "sms": "{name}, peer store: +9% cart recovery on {pain_point}. Details?",
            "dm": "{name} — proof: peer store +9% recovery on {pain_point}. See how?",
        },
        "close": {
            "email": "{name}, is {pain_point} still a priority for {company} this quarter, or should I check back later?",
            "sms": "{name}, still a priority or check back later?",
            "dm": "{name}, last one — keep {pain_point} open for {company}?",
        },
    },
    "general": {
        "intro": {
            "email": "Hi {name}, we help teams at {company} tackle {pain_point}. Open to a brief intro?",
            "sms": "{name}, quick idea on {pain_point} for {company}. Chat?",
            "dm": "Hi {name} — we help teams fix {pain_point}. Mind a short intro?",
        },
        "value": {
            "email": "{name}, here is a practical approach to {pain_point} that worked for similar teams. Want the summary for {company}?",
            "sms": "{name}, summary on {pain_point} ready. Send it?",
            "dm": "{name}, short summary on {pain_point} for {company} — want it?",
        },
        "proof": {
            "email": "{name}, a similar team saw measurable gains after addressing {pain_point}. Happy to share the details with {company}.",
            "sms": "{name}, proof point on {pain_point} available. Details?",
            "dm": "{name} — can share a proof point on {pain_point}. Interested?",
        },
        "close": {
            "email": "{name}, should I close this out, or keep {pain_point} open for {company}?",
            "sms": "{name}, close out or keep open?",
            "dm": "{name}, last nudge — keep {pain_point} open?",
        },
    },
}

STAGE_BY_STEP: list[str] = ["intro", "value", "proof", "close"]


def stage_for_step(step: int) -> str:
    return STAGE_BY_STEP[min(max(step, 1), len(STAGE_BY_STEP)) - 1]


def required_vars(template: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(template) if name}


def render(lead: Lead, stage: str, channel: str = "email", industry: str | None = None) -> str:
    ind = (industry or lead.industry or "general").lower()
    by_stage = TEMPLATES.get(ind, TEMPLATES["general"])
    if stage not in by_stage:
        raise ValueError(f"unknown stage: {stage}")
    by_channel = by_stage[stage]
    if channel not in by_channel:
        raise ValueError(f"unknown channel: {channel}")
    template = by_channel[channel]
    values = {
        "name": lead.name.split()[0] if lead.name else "there",
        "company": lead.company or "your team",
        "pain_point": lead.pain_point or "your current bottleneck",
    }
    missing = required_vars(template) - set(values)
    if missing:
        raise ValueError(f"missing template variables: {sorted(missing)}")
    return template.format(**values)


def render_for_step(lead: Lead, step: int, channel: str = "email") -> str:
    return render(lead, stage_for_step(step), channel)
