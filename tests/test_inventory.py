import io

import pytest
from openpyxl import Workbook

from recall_tracker.inventory import BadFile, is_on, read_inventory


def test_reads_a_csv_with_the_hospitals_own_headings():
    content = "Asset ID,Mfr,Description,Model No.,Dept\n7,Acme,Pump,FR200,ICU\n".encode("utf-8-sig")
    devices, skipped = read_inventory("list.csv", content)
    assert (devices[0].asset_tag, devices[0].model, devices[0].department) == ("7", "FR200", "ICU")
    assert skipped == []


def test_reads_excel_and_keeps_number_models_whole():
    book = Workbook()
    book.active.append(["Asset Tag", "Manufacturer", "Device Name", "Model"])
    book.active.append([12, "Acme", "Pump", 8100.0])
    file = io.BytesIO()
    book.save(file)
    devices, _ = read_inventory("list.XLSX", file.getvalue())
    assert (devices[0].asset_tag, devices[0].model) == ("12", "8100")


def test_says_which_rows_were_skipped():
    content = b"tag,make,name\n1,Acme,Pump\n1,Acme,Pump\n2,,Pump\n"
    devices, skipped = read_inventory("list.csv", content)
    assert len(devices) == 1
    assert skipped == ["Row 3 repeats asset tag 1.", "Row 4 has no manufacturer."]


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("list.pdf", b"x"),
        ("list.csv", b""),
        ("list.csv", b"tag,name\n1,Pump\n"),
        ("list.csv", b"tag,make,name\n"),
        ("list.xlsx", b"not excel"),
    ],
)
def test_rejects_files_it_cannot_use(name, content):
    with pytest.raises(BadFile):
        read_inventory(name, content)


@pytest.mark.parametrize("setting", ["true", "True", " true ", '"true"'])
def test_demo_setting_forgives_how_it_was_typed(setting):
    assert is_on(setting, default=False)


@pytest.mark.parametrize("setting", ["", "yes please"])
def test_an_unclear_demo_setting_keeps_the_default(setting):
    assert is_on(setting, default=True)
    assert not is_on("false", default=True)
