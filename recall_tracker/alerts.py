"""Emails staff about new matches.

Set SMTP_HOST, ALERT_FROM and ALERT_TO to send real email. Without them, each email is
saved in the outbox folder instead, where any mail app can open it.
"""

import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Match, Recall
from .matching import LIKELY


def send_alerts(session: Session) -> int:
    """Emails the new likely matches with recalls still under way. Returns how many."""
    waiting = list(session.scalars(select(Match).where(Match.needs_email)))
    urgent = [m for m in waiting if m.score >= LIKELY and m.recall.status == "Ongoing"]
    if urgent:
        deliver(write_email(urgent))
    for match in waiting:  # Only reached if the email went out, so a failure is retried.
        match.needs_email = False
    return len(urgent)


def write_email(matches: list[Match]) -> EmailMessage:
    by_recall: dict[str, list[Match]] = {}
    for match in sorted(matches, key=lambda m: (m.recall.classification, m.recall_number)):
        by_recall.setdefault(match.recall_number, []).append(match)
    devices = len({match.asset_tag for match in matches})

    lines = []
    for group in by_recall.values():
        lines += [describe(group[0].recall), "", "Your devices:"]
        for match in group:
            device = match.device
            where = f", {device.department}" if device.department else ""
            lines.append(f"  - {device.asset_tag}: {device.name} {device.model}".rstrip() + where)
        lines += ["", "-" * 60, ""]
    lines.append("These are automatic matches. Check each device against the FDA notice.")

    email = EmailMessage()
    noun = "device" if devices == 1 else "devices"
    email["Subject"] = f"FDA recall: {devices} {noun} may be affected"
    email["From"] = os.environ.get("ALERT_FROM", "recalls@example.com")
    email["To"] = os.environ.get("ALERT_TO", "biomed@example.com")
    email.set_content("\n".join(lines))
    return email


def describe(recall: Recall) -> str:
    return (
        f"{recall.classification} recall {recall.number}\n"
        f"{recall.firm}\n{recall.product[:300]}\n\nWhy: {recall.reason[:500]}"
    )


def deliver(email: EmailMessage) -> None:
    host = os.environ.get("SMTP_HOST")
    if not host:
        outbox = Path("outbox")
        outbox.mkdir(exist_ok=True)
        (outbox / f"{datetime.now():%Y-%m-%d-%H%M%S}.eml").write_bytes(bytes(email))
        return
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=30) as server:
        server.starttls()
        if user := os.environ.get("SMTP_USER"):
            server.login(user, os.environ["SMTP_PASSWORD"])
        server.send_message(email)
