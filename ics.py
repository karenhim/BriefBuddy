"""Deadline -> .ics calendar file (all-day event with a reminder 3 days before)."""
import time
import uuid
from datetime import date, timedelta


def _escape(text):
    return (text or "").replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,") \
        .replace("\n", r"\n")


def make_ics(deadline_iso, summary, description=""):
    day = date.fromisoformat(deadline_iso)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Behoerdenbrief Lite//EN",
        "BEGIN:VEVENT",
        f"UID:{uuid.uuid4()}@behoerdenbrief-lite",
        f"DTSTAMP:{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}",
        f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
        f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
        f"SUMMARY:{_escape(summary)}",
        f"DESCRIPTION:{_escape(description)}",
        "BEGIN:VALARM",
        "TRIGGER:-P3D",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{_escape(summary)}",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
