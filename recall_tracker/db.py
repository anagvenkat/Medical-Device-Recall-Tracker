"""The database tables, and the connection to them."""

import os
from datetime import date, datetime

from sqlalchemy import JSON, Engine, ForeignKey, create_engine
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


class Base(DeclarativeBase):
    pass


class Device(Base):
    """One piece of equipment from the hospital's uploaded list."""

    __tablename__ = "devices"
    asset_tag: Mapped[str] = mapped_column(primary_key=True)
    manufacturer: Mapped[str]
    name: Mapped[str]
    model: Mapped[str] = mapped_column(default="")
    serial: Mapped[str] = mapped_column(default="")
    department: Mapped[str] = mapped_column(default="")


class Recall(Base):
    """One product in an FDA recall. A recall of several products has several numbers."""

    __tablename__ = "recalls"
    number: Mapped[str] = mapped_column(primary_key=True)
    firm: Mapped[str]
    product: Mapped[str]
    # Free text: lots, serial numbers, sometimes model numbers. It is most of the database, so it
    # is only read when something uses it.
    codes: Mapped[str] = mapped_column(deferred=True)
    reason: Mapped[str]
    classification: Mapped[str]
    status: Mapped[str]
    reported: Mapped[date | None]


class Match(Base):
    """A device that may be covered by a recall."""

    __tablename__ = "matches"
    asset_tag: Mapped[str] = mapped_column(
        ForeignKey("devices.asset_tag", ondelete="CASCADE"), primary_key=True
    )
    recall_number: Mapped[str] = mapped_column(
        ForeignKey("recalls.number", ondelete="CASCADE"), primary_key=True
    )
    score: Mapped[float]
    reasons: Mapped[list[str]] = mapped_column(JSON)
    needs_email: Mapped[bool]
    device: Mapped[Device] = relationship()
    recall: Mapped[Recall] = relationship()


class Check(Base):
    """A completed download of the FDA's recalls."""

    __tablename__ = "checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    finished: Mapped[datetime]
    recalls: Mapped[int]


class SetupError(Exception):
    """DATABASE_URL needs fixing. The message is safe to show: it never includes the address."""


def connect(url: str) -> Engine:
    url = url.strip()
    if url.startswith("sqlite"):
        return create_engine(url)
    if not url.startswith(("postgresql://", "postgresql+psycopg://", "postgres://")):
        return broken("DATABASE_URL should start with postgresql:// and have nothing before it.")
    # Hosts such as Neon give an address that starts with postgresql:// or postgres://.
    address = url.split("://", 1)[1]
    try:
        return create_engine(
            f"postgresql+psycopg://{address}",
            pool_pre_ping=True,  # Neon drops connections when it goes to sleep.
            connect_args={"prepare_threshold": None},  # Its connection pooler needs this.
        )
    except (ArgumentError, ValueError):
        return broken("DATABASE_URL is not a complete database address.")


def broken(message: str) -> Engine:
    """An engine that explains the problem when used, so the page can start and show it."""

    def refuse():
        raise SetupError(message)

    return create_engine("sqlite://", creator=refuse)


def from_environment() -> Engine:
    url = os.environ.get("DATABASE_URL", "")
    if not url and "VERCEL" in os.environ:  # Vercel can't keep a SQLite file.
        return broken("DATABASE_URL is not set for this deployment.")
    return connect(url or "sqlite:///recalls.db")


engine = from_environment()
Session = sessionmaker(engine)
