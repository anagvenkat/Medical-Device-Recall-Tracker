"""Saves equipment and recalls, and keeps the matches between them up to date."""

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, defer

from .db import Check, Device, Match, Recall
from .matching import Matcher


def replace_devices(session: Session, devices: list[Device]) -> None:
    """Makes the saved equipment the same as the uploaded list."""
    tags = {device.asset_tag for device in devices}
    for tag in set(session.scalars(select(Device.asset_tag))) - tags:
        session.execute(delete(Match).where(Match.asset_tag == tag))
        session.execute(delete(Device).where(Device.asset_tag == tag))
    for device in devices:
        session.merge(device)
    session.flush()
    # The person who uploaded the list is about to see these, so they don't need an email.
    update_matches(session, email_new=False)


def save_recalls(session: Session, pages: Iterable[list[Recall]]) -> int:
    """Saves new and changed recalls, then looks for new matches. Returns how many there were."""
    total = 0
    for page in pages:
        numbers = [recall.number for recall in page]
        # Loading a page's saved copies together saves merge from looking up each one.
        saved = session.scalars(select(Recall).where(Recall.number.in_(numbers))).all()
        for recall in page:
            session.merge(recall)
        session.flush()
        total += len(page)
        del saved
        session.expunge_all()  # Some recalls list millions of serial numbers, so free the memory.
    if total:
        session.add(Check(finished=datetime.now(UTC).replace(tzinfo=None), recalls=total))
        update_matches(session, email_new=True)
    return total


def update_matches(session: Session, email_new: bool) -> None:
    # The codes column is most of the database, so it is only loaded for recalls that need it.
    recalls = session.scalars(select(Recall).options(defer(Recall.codes))).all()
    devices = session.scalars(select(Device)).all()
    matcher = Matcher(recalls, devices)
    old = {(m.asset_tag, m.recall_number): m for m in session.scalars(select(Match))}
    for device in devices:
        for result in matcher.find(device):
            match = old.pop((device.asset_tag, result.recall.number), None)
            if match is None:
                match = Match(
                    asset_tag=device.asset_tag,
                    recall_number=result.recall.number,
                    needs_email=email_new,
                )
                session.add(match)
            match.score = result.score
            match.reasons = result.reasons
    for match in old.values():  # What is left no longer matches.
        session.delete(match)
    session.flush()
