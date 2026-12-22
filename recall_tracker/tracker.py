"""Saves equipment and recalls, and keeps the matches between them up to date."""

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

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


def save_recalls(session: Session, recalls: list[Recall]) -> None:
    """Saves a full download from the FDA, and forgets recalls older than it covers."""
    save_changes(session, recalls)
    session.add(Check(finished=datetime.now(UTC).replace(tzinfo=None), recalls=len(recalls)))
    update_matches(session, recalls, email_new=True)
    if dates := [recall.reported for recall in recalls if recall.reported]:
        session.execute(delete(Recall).where(Recall.reported < min(dates)))


def save_changes(session: Session, recalls: list[Recall]) -> None:
    """Adds new recalls and updates changed ones.

    The database does the comparing. Reading every saved recall back each day would be
    about 6 GB a month, more than a free database host allows.
    """
    database = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
    insert = database.insert(Recall)
    columns = [column.name for column in Recall.__table__.columns]
    new = {name: insert.excluded[name] for name in columns if name != "number"}
    changed = or_(*(getattr(Recall, name).is_distinct_from(value) for name, value in new.items()))
    session.execute(
        insert.on_conflict_do_update(index_elements=["number"], set_=new, where=changed),
        [{name: getattr(recall, name) for name in columns} for recall in recalls],
    )


def update_matches(session: Session, recalls: Sequence[Recall], email_new: bool) -> None:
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
