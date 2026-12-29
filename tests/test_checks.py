from app.checks import check_receipt
from app.extractor import normalize_date, normalize_text, totals_match
from app.schema import LineItem, Receipt


def make_receipt(**overrides) -> Receipt:
    defaults = {
        "company": "ACME STORE",
        "date": "2026-01-15",
        "address": "123 MAIN ST",
        "subtotal": 10.0,
        "tax": 0.0,
        "total": 10.0,
        "line_items": [LineItem(description="Item A", quantity=1, price=10.0)],
    }
    defaults.update(overrides)
    return Receipt(**defaults)


def test_exact_match_passes():
    res = check_receipt(make_receipt())
    assert res["status"] == "PASS"
    assert res["issues"] == []


def test_small_rounding_gap_warns():
    # Real Malaysian 5-sen rounding pattern (33.92 -> 33.90)
    res = check_receipt(
        make_receipt(
            subtotal=33.92,
            tax=None,
            total=33.90,
            line_items=[LineItem(description="Item", quantity=1, price=33.92)],
        )
    )
    assert res["status"] == "WARN"
    assert len(res["issues"]) == 1


def test_large_math_mismatch_fails():
    res = check_receipt(
        make_receipt(
            subtotal=100.0,
            tax=10.0,
            total=125.0,
            line_items=[LineItem(description="Item", quantity=1, price=100.0)],
        )
    )
    assert res["status"] == "FAIL"


def test_warn_never_downgrades_fail():
    # Empty company (FAIL) + small rounding gap (WARN) must stay FAIL
    res = check_receipt(
        make_receipt(
            company="   ",
            subtotal=10.01,
            tax=0.0,
            total=10.00,
            line_items=[LineItem(description="Item", quantity=1, price=10.01)],
        )
    )
    assert res["status"] == "FAIL"


def test_normalize_text_keeps_real_spelling_diff():
    assert normalize_text("NO.53 55,57") == normalize_text("NO.53, 55,57")
    assert normalize_text("BOOK TA .K") != normalize_text("BOOK TALK")


def test_normalize_date_mixed_formats():
    assert normalize_date("25/12/2018") == "2018-12-25"
    assert normalize_date("12-01-19") == "2019-01-12"
    assert normalize_date("18-11-18") == "2018-11-18"
    assert normalize_date("2018-12-25") == "2018-12-25"


def test_totals_match():
    assert totals_match(9.0, "9.00") is True
    assert totals_match(9.02, "9.00") is False


def test_tax_inclusive_receipt_warns_not_fails():
    # Real SROIE pattern: 26.60 incl. 6% GST (1.51) -> total is still 26.60
    res = check_receipt(
        make_receipt(
            subtotal=26.60,
            tax=1.51,
            total=26.60,
            line_items=[LineItem(description="Meal", quantity=1, price=26.60)],
        )
    )
    assert res["status"] == "WARN"
    assert "tax-inclusive" in res["issues"][0]


def test_tax_inclusive_line_items_match_total():
    # Real SROIE pattern: pre-tax subtotal 35.00, tax-inclusive items sum to 37.10 == total
    res = check_receipt(
        make_receipt(
            subtotal=35.00,
            tax=2.10,
            total=37.10,
            line_items=[LineItem(description="Item", quantity=1, price=37.10)],
        )
    )
    assert res["status"] == "PASS"


def test_impossible_tax_still_fails():
    # Tax >= total cannot be a valid tax-inclusive breakdown
    res = check_receipt(
        make_receipt(
            subtotal=20.00,
            tax=25.00,
            total=20.00,
            line_items=[LineItem(description="Item", quantity=1, price=20.00)],
        )
    )
    assert res["status"] == "FAIL"
