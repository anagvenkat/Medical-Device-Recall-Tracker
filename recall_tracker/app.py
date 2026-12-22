"""The web page."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from .db import Base, Check, Device, Match, Session, engine
from .inventory import BadFile, read_inventory
from .matching import LIKELY
from .tracker import replace_devices

HERE = Path(__file__).parent
SAMPLE = HERE.parent / "data" / "sample_inventory.csv"
MAX_UPLOAD = 5_000_000
FIRST = 25  # How many recalls the page shows before "Show all".
CLASSES = {
    "Class I": "Could cause serious harm or death",
    "Class II": "Could cause temporary or reversible harm",
    "Class III": "Unlikely to cause harm",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Medical Device Recall Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(HERE / "templates")


@app.get("/")
def home(request: Request, show: str = "likely", closed: bool = False, full: bool = False):
    return page(request, show, closed, full)


@app.post("/")
def upload(request: Request, file: UploadFile):
    content = file.file.read(MAX_UPLOAD + 1)
    try:
        if len(content) > MAX_UPLOAD:
            raise BadFile("The file is larger than 5 MB.")
        devices, skipped = read_inventory(file.filename or "", content)
    except BadFile as error:
        return page(request, error=str(error), status_code=400)
    with Session.begin() as session:
        replace_devices(session, devices)
    return page(request, uploaded=file.filename, skipped=skipped)


@app.get("/sample_inventory.csv")
def sample():
    return FileResponse(SAMPLE, filename="sample_inventory.csv", media_type="text/csv")


def page(request, show="likely", closed=False, full=False, status_code=200, **message):
    with Session() as session:
        query = select(Match).options(joinedload(Match.device), joinedload(Match.recall))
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
