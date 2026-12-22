"""Reads a hospital's equipment list from a CSV or Excel file."""

import csv
import io
import os
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from .db import Device


def is_on(setting: str, default: bool) -> bool:
    value = setting.strip(" \t\r\n'\"").lower()
    return default if value not in ("true", "false") else value == "true"


SAMPLE = Path(__file__).parent.parent / "data" / "sample_inventory.csv"
# On a public site, show only the made-up list and accept no uploads.
# Vercel sites are public, so there it is on unless PUBLIC_DEMO is set to false.
PUBLIC_DEMO = is_on(os.environ.get("PUBLIC_DEMO", ""), default="VERCEL" in os.environ)

# The headings we accept for each field, because every hospital names them differently.
HEADINGS = {
    "asset_tag": ["asset tag", "asset", "asset id", "asset number", "tag", "equipment id", "id"],
    "manufacturer": ["manufacturer", "mfr", "make", "vendor", "brand"],
    "name": ["device name", "name", "device", "description", "equipment", "device description"],
    "model": ["model", "model number", "model no", "model #"],
    "serial": ["serial", "serial number", "serial no", "serial #", "sn", "s/n"],
    "department": ["department", "dept", "location", "unit"],
}
REQUIRED = ["asset_tag", "manufacturer", "name"]


class BadFile(Exception):
    """The file can't be used. The message is shown to the person who uploaded it."""


def read_inventory(filename: str, content: bytes) -> tuple[list[Device], list[str]]:
    """Returns the devices, and a note about each row that was skipped."""
    rows = read_rows(filename, content)
    if not rows:
        raise BadFile("The file is empty.")
    columns = find_columns(rows[0])
    missing = [HEADINGS[field][0] for field in REQUIRED if field not in columns]
    if missing:
        raise BadFile(f"The first row needs a column for: {', '.join(missing)}.")

    devices, skipped = {}, []
    for number, row in enumerate(rows[1:], start=2):
        if not any(row):
            continue
        values = {f: row[i] if i < len(row) else "" for f, i in columns.items()}
        empty = [HEADINGS[field][0] for field in REQUIRED if not values[field]]
        if empty:
            skipped.append(f"Row {number} has no {' or '.join(empty)}.")
        elif values["asset_tag"] in devices:
            skipped.append(f"Row {number} repeats asset tag {values['asset_tag']}.")
        else:
            devices[values["asset_tag"]] = Device(**values)
    if not devices:
        raise BadFile("The file has no complete rows under its headings.")
    return list(devices.values()), skipped


def find_columns(headings: list[str]) -> dict[str, int]:
    columns = {}
    for index, heading in enumerate(headings):
        cleaned = " ".join(heading.lower().replace("_", " ").replace(".", "").split())
        for field, names in HEADINGS.items():
            if cleaned in names and field not in columns:
                columns[field] = index
    return columns


def read_rows(filename: str, content: bytes) -> list[list[str]]:
    if filename.lower().endswith(".xlsx"):
        try:
            sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
            return [[clean(cell) for cell in row] for row in sheet.iter_rows(values_only=True)]
        except (zipfile.BadZipFile, KeyError, ValueError, IndexError) as error:
            raise BadFile("That Excel file couldn't be opened.") from error
    if filename.lower().endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252", errors="replace")  # Excel's older CSV format.
        return [[clean(cell) for cell in row] for row in csv.reader(io.StringIO(text))]
    raise BadFile("Upload a .csv or .xlsx file.")


def clean(cell: object) -> str:
    if isinstance(cell, float) and cell.is_integer():
        cell = int(cell)  # Excel stores the model number 8100 as 8100.0.
    return "" if cell is None else str(cell).strip()
