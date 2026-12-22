from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from recall_tracker import alerts, daily
from recall_tracker import app as web
from recall_tracker.app import app
from recall_tracker.db import Session, connect
from recall_tracker.tracker import save_recalls

LIST = b"tag,make,name,model\nA1,Acme,Infusion pump,FR200\nA2,Acme,Infusion pump,FR200\n"


@pytest.fixture
def client(database):
    with TestClient(app) as client:
        yield client


@pytest.fixture
def sent(monkeypatch):
    emails = []
    monkeypatch.setattr(alerts, "deliver", emails.append)
    return emails


def upload(client, content=LIST):
    return client.post("/", files={"file": ("list.csv", content)})


def check(*recalls):
    """What the daily job does after downloading."""
    with Session.begin() as session:
        save_recalls(session, list(recalls))
    with Session.begin() as session:
        return alerts.send_alerts(session)


def test_shows_an_empty_page_before_anything_is_uploaded(client):
    assert "Upload your equipment list" in client.get("/").text


def test_upload_shows_matching_recalls(client, make_recall):
    check(make_recall())
    text = upload(client).text
    assert "FlowRight infusion pump" in text
    assert "2 of your devices" in text


def test_most_dangerous_recall_comes_first(client, make_recall):
    check(make_recall(number="Z-2", classification="Class II"), make_recall(number="Z-1"))
    text = upload(client).text
    assert text.index("FDA notice Z-1") < text.index("FDA notice Z-2")


def test_finished_recalls_are_hidden_until_asked_for(client, make_recall):
    check(make_recall(status="Terminated"))
    upload(client)
    assert "FlowRight" not in client.get("/").text
    assert "FlowRight" in client.get("/?closed=true").text


def test_new_list_replaces_the_old_one(client, make_recall):
    check(make_recall())
    upload(client)
    assert "1 of your devices" in upload(client, LIST.rsplit(b"A2", 1)[0]).text


def test_bad_file_changes_nothing(client):
    upload(client)
    response = upload(client, b"nonsense")
    assert response.status_code == 400
    assert "needs a column for" in response.text
    assert "Replace your equipment list" in response.text


def test_emails_each_new_recall_once(client, make_recall, sent):
    upload(client)
    assert check(make_recall()) == 2
    assert check(make_recall()) == 0
    assert check(make_recall(), make_recall(number="Z-0002-2030")) == 2
    assert len(sent) == 2
    assert "A1: Infusion pump FR200" in sent[0].get_content()


def test_matches_already_seen_at_upload_are_not_emailed(client, make_recall, sent):
    check(make_recall())
    upload(client)
    assert check(make_recall()) == 0


def test_failed_email_is_tried_again(client, make_recall, monkeypatch):
    upload(client)

    def fail(email):
        raise OSError("mail server is down")

    monkeypatch.setattr(alerts, "deliver", fail)
    with pytest.raises(OSError):
        check(make_recall())
    emails = []
    monkeypatch.setattr(alerts, "deliver", emails.append)
    assert check(make_recall()) == 2
    assert len(emails) == 1


def test_a_changed_recall_is_updated(client, make_recall):
    upload(client)
    check(make_recall())
    check(make_recall(reason="The alarm may fail."))
    text = client.get("/").text
    assert "The alarm may fail." in text
    assert "The battery may fail." not in text


def test_recalls_older_than_the_download_are_forgotten(client, make_recall):
    upload(client)
    check(make_recall(number="Z-1", reported=date(2025, 5, 1)))
    check(make_recall(number="Z-2", reported=date(2026, 5, 1)))
    text = upload(client).text
    assert "FDA notice Z-2" in text
    assert "FDA notice Z-1" not in text


def test_public_demo_shows_the_sample_list_and_refuses_uploads(
    client, make_recall, monkeypatch, sent
):
    monkeypatch.setattr(web, "PUBLIC_DEMO", True)
    monkeypatch.setattr(daily, "PUBLIC_DEMO", True)
    recall = make_recall(firm="Hamilton Medical AG", product="Ventilator HAMILTON-C6")
    monkeypatch.setattr(daily, "fetch_recalls", lambda client, today: [recall])
    daily.main()
    assert upload(client).status_code == 403
    response = client.get("/")
    assert "HAMILTON-C6" in response.text
    assert "<form" not in response.text
    assert "s-maxage" in response.headers["cache-control"]


@pytest.mark.parametrize(
    ("address", "message"),
    [
        ("psql 'postgresql://user:secret@host/recalls'", "should start with postgresql://"),
        ("postgresql://user:secret@host:port/recalls", "not a complete database address"),
        ("postgresql://user:secret@127.0.0.1:1/recalls", "could not be reached"),
    ],
)
def test_a_bad_database_address_is_explained_without_revealing_it(address, message, monkeypatch):
    broken = connect(address)
    monkeypatch.setattr(web, "engine", broken)
    monkeypatch.setattr(web, "Session", sessionmaker(broken))
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 503
    assert message in response.text
    assert "secret" not in response.text


def test_accepts_the_address_a_database_host_gives():
    url = connect("postgresql://user:secret@host.example/recalls?sslmode=require").url
    assert (url.drivername, url.host) == ("postgresql+psycopg", "host.example")
