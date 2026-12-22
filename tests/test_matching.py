import pytest

from recall_tracker.db import Device
from recall_tracker.matching import LIKELY, POSSIBLE, Matcher, firm_key, same_firm


def device(**changes):
    fields = {
        "asset_tag": "A1",
        "manufacturer": "Acme",
        "name": "Infusion pump",
        "model": "FR200",
        "serial": "",
        "department": "",
    }
    return Device(**(fields | changes))


def score(recall, **changes):
    ours = device(**changes)
    results = Matcher([recall], [ours]).find(ours)
    return results[0].score if results else 0


def test_same_maker_and_model_written_differently_is_likely(make_recall):
    assert LIKELY <= score(make_recall()) < 1


def test_another_model_of_the_same_product_is_only_possible(make_recall):
    assert POSSIBLE <= score(make_recall(), model="FR900") < LIKELY


def test_another_maker_never_matches(make_recall):
    assert score(make_recall(), manufacturer="Globex") == 0


def test_another_product_by_the_same_maker_does_not_match(make_recall):
    assert score(make_recall(), name="Patient monitor", model="PM10") == 0


def test_listed_serial_number_is_certain(make_recall):
    assert score(make_recall(), name="Pump", model="", serial="55001234") == 1


def test_model_number_inside_a_serial_list_is_ignored(make_recall):
    recall = make_recall(product="FlowRight infusion pump", codes="Serials: 8100, 8101")
    assert score(recall, model="8100") < LIKELY


def test_misspellings_and_short_forms_still_count(make_recall):
    recall = make_recall(product="Infusion defibrillator")
    ours = device(name="Infusoin defib", model="")
    found = Matcher([recall], [ours]).find(ours)
    assert "Shared words: infusoin, defib" in found[0].reasons


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        ("GE Healthcare", "GE Medical Systems, LLC"),
        ("Philips", "Philips North America Llc"),
        ("BD", "CareFusion 303, Inc."),
        ("Medtornic", "Medtronic, Inc."),
    ],
)
def test_company_names_that_mean_the_same(ours, theirs):
    assert same_firm(firm_key(ours), firm_key(theirs))
