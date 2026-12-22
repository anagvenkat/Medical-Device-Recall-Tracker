"""Downloads device recalls from openFDA: https://open.fda.gov/apis/device/enforcement/"""

import os
import re
from datetime import date, datetime

import httpx

from .db import Recall

URL = "https://api.fda.gov/device/enforcement.json"
PAGE = 1000  # The most openFDA returns at once.
YEARS = int(os.environ.get("RECALL_YEARS", "5"))


def fetch_recalls(client: httpx.Client, today: date, years: int = YEARS) -> list[Recall]:
    """Every device recall reported in the last few calendar years.

    It asks one year at a time because openFDA won't page past 26,000 results.
    """
    found = {}
    for year in range(today.year - years + 1, today.year + 1):
        skip = 0
        while True:
            params = {
                "search": f"report_date:[{year}0101 TO {year}1231]",
                "sort": "report_date:asc",
                "limit": PAGE,
                "skip": skip,
            }
            if key := os.environ.get("OPENFDA_API_KEY"):
                params["api_key"] = key
            response = client.get(URL, params=params)
            if response.status_code == 404:  # openFDA's answer when nothing matches.
                break
            response.raise_for_status()
            page = response.json()
            for record in page["results"]:
                found[record["recall_number"]] = parse(record)
            skip += PAGE
            if skip >= page["meta"]["results"]["total"]:
                break
    return list(found.values())


def parse(record: dict) -> Recall:
    reported = record.get("report_date")
    return Recall(
        number=record["recall_number"],
        firm=record.get("recalling_firm", ""),
        product=clean(record.get("product_description")),
        codes=clean(f"{record.get('code_info') or ''} {record.get('more_code_info') or ''}"),
        reason=clean(record.get("reason_for_recall")),
        classification=record.get("classification", ""),
        status=record.get("status", ""),
        reported=datetime.strptime(reported, "%Y%m%d").date() if reported else None,
    )


def clean(text: str | None) -> str:
    """Removes the characters that openFDA has in place of trademark signs and odd symbols."""
    return re.sub("Â?¿|\x00", "", text or "").strip()
