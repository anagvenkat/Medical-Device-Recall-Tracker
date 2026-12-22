import os
import tempfile

# Set before the app is imported, so that tests never touch your own recalls.db.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db"
)

import pytest  # noqa: E402

from recall_tracker.db import Base, Recall, engine  # noqa: E402


@pytest.fixture
def database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture
def make_recall():
    """Builds a made-up recall. Tests change only the fields they are about."""

    def make(**changes):
        fields = {
            "number": "Z-0001-2030",
            "firm": "Acme Medical Systems, Inc.",
            "product": "FlowRight infusion pump, Model FR-200",
            "codes": "Serial numbers: 55001234, 55001235",
            "reason": "The battery may fail.",
            "classification": "Class I",
            "status": "Ongoing",
            "reported": None,
        }
        return Recall(**(fields | changes))

    return make
