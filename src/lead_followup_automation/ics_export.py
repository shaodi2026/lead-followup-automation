"""Follow-up calendar export to iCalendar (.ics) files (v2).

Pure-stdlib RFC 5545 assembly: VEVENT per follow-up task with UTC
timestamps, escaped text, 75-octet line folding, optional VALARM
reminders, and deterministic UIDs/DTSTAMP when a fixed stamp is
supplied (so exports are reproducible in tests). A small parser is
included so exports can be round-trip verified without third-party
libraries.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .leads import Lead
from .timezone_windows import ScheduledSend

PRODID = "-//lead-followup-automation//v2//EN"


def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n"))


def _unescape(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append("\n" if nxt in ("n", "N") else nxt)
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _fold(line: str) -> list[str]:
    """Fold a content line to <= 75 octets per RFC 5545 (UTF-8 aware)."""
    chunks: list[str] = []
    current = ""
    limit = 75
    for ch in line:
        piece = ch
        if len((current + piece).encode("utf-8")) > limit:
            chunks.append(current)
            current = " " + piece
            limit = 75
        else:
            current += piece
    chunks.append(current)
    return chunks


def _fmt_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


@dataclass
class CalendarEvent:
    uid: str
    summary: str
    start_utc: datetime
    end_utc: datetime
    description: str = ""
    location: str = ""


def events_from_sends(sends: list[ScheduledSend], leads_by_id: dict[str, Lead] | None = None,
                      duration_minutes: int = 30) -> list[CalendarEvent]:
    if duration_minutes <= 0:
        raise ValueError("duration_minutes must be > 0")
    leads_by_id = leads_by_id or {}
    events: list[CalendarEvent] = []
    for s in sends:
        lead = leads_by_id.get(s.lead_id)
        who = f"{lead.name} ({lead.company})" if lead and lead.company else s.lead_id
        events.append(CalendarEvent(
            uid=f"{s.lead_id}-step{s.step}@lead-followup-automation",
            summary=f"Follow up {who} - step {s.step} via {s.channel}",
            start_utc=s.send_at_utc,
            end_utc=s.send_at_utc + timedelta(minutes=duration_minutes),
            description=(f"Lead {s.lead_id}, step {s.step}, channel {s.channel}, "
                         f"local time {s.send_at_local:%Y-%m-%d %H:%M} {s.timezone}"),
        ))
    return events


def build_ics(events: list[CalendarEvent], dtstamp: datetime | None = None,
              reminder_minutes: int | None = 15,
              calendar_name: str = "Lead follow-ups") -> str:
    """Serialize events into an iCalendar document (CRLF line endings)."""
    stamp = _fmt_utc(dtstamp or datetime.now(timezone.utc))
    lines: list[str] = [
        "BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(calendar_name)}",
    ]
    for ev in events:
        if ev.end_utc <= ev.start_utc:
            raise ValueError(f"event {ev.uid} ends before it starts")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{ev.uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_fmt_utc(ev.start_utc)}",
            f"DTEND:{_fmt_utc(ev.end_utc)}",
            f"SUMMARY:{_escape(ev.summary)}",
        ]
        if ev.description:
            lines.append(f"DESCRIPTION:{_escape(ev.description)}")
        if ev.location:
            lines.append(f"LOCATION:{_escape(ev.location)}")
        if reminder_minutes is not None:
            if reminder_minutes < 0:
                raise ValueError("reminder_minutes must be >= 0")
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY",
                      f"TRIGGER:-PT{reminder_minutes}M",
                      f"DESCRIPTION:{_escape(ev.summary)}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    folded: list[str] = []
    for line in lines:
        folded.extend(_fold(line))
    return "\r\n".join(folded) + "\r\n"


def write_ics(path: str, events: list[CalendarEvent], **kwargs) -> str:
    text = build_ics(events, **kwargs)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return text


def _parse_utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def parse_ics(text: str) -> list[CalendarEvent]:
    """Minimal parser for calendars produced by :func:`build_ics`.

    Handles line unfolding, the VEVENT properties this module writes,
    and backslash unescaping. Not a general RFC 5545 parser.
    """
    raw_lines = text.replace("\r\n", "\n").split("\n")
    lines: list[str] = []
    for raw in raw_lines:
        if raw.startswith(" ") and lines:
            lines[-1] += raw[1:]
        elif raw.strip():
            lines.append(raw)
    events: list[CalendarEvent] = []
    current: dict[str, str] | None = None
    in_alarm = False
    for line in lines:
        if line == "BEGIN:VALARM":
            in_alarm = True
            continue
        if line == "END:VALARM":
            in_alarm = False
            continue
        if in_alarm:
            continue
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            for required in ("UID", "SUMMARY", "DTSTART", "DTEND"):
                if required not in current:
                    raise ValueError(f"VEVENT missing {required}")
            events.append(CalendarEvent(
                uid=current["UID"], summary=_unescape(current["SUMMARY"]),
                start_utc=_parse_utc(current["DTSTART"]),
                end_utc=_parse_utc(current["DTEND"]),
                description=_unescape(current.get("DESCRIPTION", "")),
                location=_unescape(current.get("LOCATION", "")),
            ))
            current = None
        elif current is not None and ":" in line:
            key, value = line.split(":", 1)
            key = key.split(";", 1)[0]
            if key in ("UID", "SUMMARY", "DTSTART", "DTEND", "DESCRIPTION", "LOCATION"):
                current[key] = value
    return events
