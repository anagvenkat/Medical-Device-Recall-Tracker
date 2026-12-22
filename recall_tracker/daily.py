"""The daily job: python -m recall_tracker.daily"""

from datetime import date

import httpx

from .alerts import send_alerts
from .db import Base, Session, engine
from .fda import fetch_recalls
from .tracker import save_recalls


def main() -> None:
    Base.metadata.create_all(engine)
    with httpx.Client(timeout=60) as client, Session.begin() as session:
        total = save_recalls(session, fetch_recalls(client, date.today()))
        if not total:
            raise SystemExit("openFDA returned no recalls, so nothing was changed.")
    # A separate transaction, so a mail failure doesn't lose the new recalls.
    with Session.begin() as session:
        alerted = send_alerts(session)
    print(f"Checked {total} recalls. New matches emailed: {alerted}.")


if __name__ == "__main__":
    main()
