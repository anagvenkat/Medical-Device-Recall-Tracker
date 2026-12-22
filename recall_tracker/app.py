"""The web page."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import selectinload

from .db import Base, Check, Device, Match, Recall, Session, SetupError, engine
from .inventory import PUBLIC_DEMO, SAMPLE, BadFile, read_inventory
from .matching import LIKELY
from .tracker import replace_devices, update_matches

log = logging.getLogger("uvicorn.error")
HERE = Path(__file__).parent
MAX_UPLOAD = 5_000_000
FIRST = 25  # How many recalls the page shows before "Show all".
CLASSES = {
    "Class I": "Could cause serious harm or death",
    "Class II": "Could cause temporary or reversible harm",
    "Class III": "Unlikely to cause harm",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        Base.metadata.create_all(engine)
    except (SetupError, OperationalError) as error:
        log.error("Starting without a database: %s", error)  # Each page explains the problem.
    yield


app = FastAPI(title="Medical Device Recall Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(HERE / "templates")


@app.exception_handler(SetupError)
@app.exception_handler(OperationalError)
def database_problem(request: Request, error: Exception):
    log.error("Database problem: %s", error)
    if isinstance(error, SetupError):
        message = str(error)
    elif "password authentication failed" in str(error):
        message = "The database refused the password in DATABASE_URL."
    else:
        message = "The database could not be reached. Try again in a minute."
    return PlainTextResponse(message, status_code=503)


@app.get("/")
def home(request: Request, show: str = "likely", closed: bool = False, full: bool = False):
    response = page(request, show, closed, full)
    if PUBLIC_DEMO:
        # The data changes once a day, so let the host reuse each page for six hours.
        response.headers["Cache-Control"] = "public, s-maxage=21600"
    return response


@app.post("/")
def upload(request: Request, file: UploadFile):
    if PUBLIC_DEMO:
        return page(request, error="Uploads are turned off on this public demo.", status_code=403)
    content = file.file.read(MAX_UPLOAD + 1)
    try:
        if len(content) > MAX_UPLOAD:
            raise BadFile("The file is larger than 5 MB.")
        devices, skipped = read_inventory(file.filename or "", content)
    except BadFile as error:
        return page(request, error=str(error), status_code=400)
    with Session.begin() as session:
        replace_devices(session, devices)
        # The person is about to see these matches, so they don't need an email.
        update_matches(session, session.scalars(select(Recall)).all(), email_new=False)
    return page(request, uploaded=file.filename, skipped=skipped)


@app.get("/sample_inventory.csv")
def sample():
    return FileResponse(SAMPLE, filename="sample_inventory.csv", media_type="text/csv")


def page(request, show="likely", closed=False, full=False, status_code=200, **message):
    with Session() as session:
        query = select(Match).options(selectinload(Match.device), selectinload(Match.recall))
        matches = list(session.scalars(query))
        if not closed:
            matches = [m for m in matches if m.recall.status == "Ongoing"]
        likely = [m for m in matches if m.score >= LIKELY]
        possible = [m for m in matches if m.score < LIKELY]
        shown = possible if show == "possible" else likely
        groups = group_by_recall(shown)
        context = {
            "groups": groups if full else groups[:FIRST],
            "hidden": 0 if full else max(len(groups) - FIRST, 0),
            "show": show,
            "closed": closed,
            "likely": len({m.recall_number for m in likely}),
            "possible": len({m.recall_number for m in possible}),
            "affected": len({m.asset_tag for m in likely}),
            "devices": session.scalar(select(func.count()).select_from(Device)),
            "check": session.scalar(select(Check).order_by(Check.id.desc()).limit(1)),
            "classes": CLASSES,
            "demo": PUBLIC_DEMO,
            **message,
        }
        return templates.TemplateResponse(request, "home.html", context, status_code=status_code)


def group_by_recall(matches: list[Match]) -> list[list[Match]]:
    """The most dangerous recalls first, then the surest matches, then the newest."""
    groups: dict[str, list[Match]] = {}
    for match in sorted(matches, key=lambda m: (-m.score, m.asset_tag)):
        groups.setdefault(match.recall_number, []).append(match)

    def order(group):
        recall = group[0].recall
        newest_first = -recall.reported.toordinal() if recall.reported else 0
        return (recall.classification or "Z", -group[0].score, newest_first, recall.number)

    return sorted(groups.values(), key=order)
