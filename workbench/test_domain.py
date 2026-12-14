from domain import money, reconcile, SAMPLE
import pytest


def test_money():
    assert money("($1,250.50)") == -125050


def test_precision():
    with pytest.raises(ValueError):
        money("0.001")


def test_split():
    r = reconcile(SAMPLE)
    assert r["stores"]["Kitsilano"] == [114000, 114000, 0]


def test_rejected():
    assert any(row["finding"] == "Rejected row" for row in reconcile(SAMPLE)["rows"])


def test_duplicates():
    assert reconcile(SAMPLE)["metrics"]["Duplicates"] == 1


def test_exposure():
    assert reconcile(SAMPLE)["metrics"]["Absolute variance"] == "C$216.00"


def test_import():
    assert (
        reconcile(
            {
                k: v.replace(",", ";") if isinstance(v, str) else v
                for k, v in SAMPLE.items()
            }
        )["stores"]
        == reconcile(SAMPLE)["stores"]
    )


def test_conflicting():
    r = reconcile(SAMPLE | {"bank": SAMPLE["bank"] + "\nP1,Kitsilano,251,2026-12-11,5"})
    assert any(
        x["finding"] == "Conflicting duplicate excluded" and x["issue"]
        for x in r["rows"]
    )


def test_vendor_map():
    from io import StringIO
    from import_csv import adapt

    out = StringIO()
    adapt(StringIO("Shop;ID\nNorth;121\n"), out, {"store": "Shop", "order": "ID"})
    assert "North,121" in out.getvalue()
