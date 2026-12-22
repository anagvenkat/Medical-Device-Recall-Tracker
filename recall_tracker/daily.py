"""The daily job: python -m recall_tracker.daily"""

from datetime import date

import httpx

from .alerts import send_alerts
from .db import Base, Session, engine
from .fda import fetch_recalls
from .inventory import PUBLIC_DEMO, SAMPLE, read_inventory
from .tracker import replace_devices, save_recalls


def main() -> None:
    Base.metadata.create_all(engine)
    with httpx.Client(timeout=60) as client:
        recalls = fetch_recalls(client, date.today())
    if not recalls:
        raise SystemExit("openFDA returned no recalls, so nothing was changed.")
    with Session.begin() as session:
        if PUBLIC_DEMO:
            replace_devices(session, read_inventory(SAMPLE.name, SAMPLE.read_bytes())[0])
        save_recalls(session, recalls)
    # A separate transaction, so a mail failure doesn't lose the new recalls.
    with Session.begin() as session:
        alerted = send_alerts(session)
    print(f"Checked {len(recalls)} recalls. New matches emailed: {alerted}.")


if __name__ == "__main__":
    main()
