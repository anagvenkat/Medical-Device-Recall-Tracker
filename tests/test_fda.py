from datetime import date

import httpx

from recall_tracker.fda import fetch_recalls


def record(number):
    return {
        "recall_number": number,
        "recalling_firm": "Acme",
        "product_description": "Pump",
        "code_info": "Lot 1",
        "reason_for_recall": "Fault",
        "classification": "Class II",
        "status": "Ongoing",
        "report_date": "20300115",
    }


def test_downloads_every_page_and_copes_with_an_empty_year():
    def answer(request):
        params = request.url.params
        if params["search"] != "report_date:[20300101 TO 20301231]":
            return httpx.Response(404)
        skip = int(params["skip"])
        results = [record(f"Z-{n}") for n in range(skip, min(skip + 1000, 1500))]
        return httpx.Response(200, json={"meta": {"results": {"total": 1500}}, "results": results})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    pages = list(fetch_recalls(client, date(2030, 6, 1), years=2))
    recalls = [recall for page in pages for recall in page]
    assert len(recalls) == 1500
    assert recalls[0].reported == date(2030, 1, 15)
