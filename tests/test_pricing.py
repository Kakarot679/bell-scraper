"""Part C reconciliation logic, pure functions - no browser, no network."""

from bell_scraper.pricing import evaluate_variant_pricing

BASE_VARIANT = {
    "monthly_price": 33.96,
    "full_device_price": 2300.00,
    "financing_months": 24,
    "promotional_credit": 740.00,
    "deferred_or_flex_amount": -744.96,
}


def test_consistent_and_matching():
    result = evaluate_variant_pricing(BASE_VARIANT, listing_monthly_price=33.96)
    assert result["listing_price_match_status"] == "match"
    assert result["pricing_consistency_status"] == "consistent"


def test_mismatch_against_a_different_listing_price():
    # A higher-storage variant legitimately costs more than the listing's base price -
    # "mismatch" here is the correct, expected result, not a bug.
    result = evaluate_variant_pricing(BASE_VARIANT, listing_monthly_price=28.20)
    assert result["listing_price_match_status"] == "mismatch"
    assert result["pricing_consistency_status"] == "consistent"


def test_inconsistent_when_displayed_price_does_not_reconcile():
    broken = dict(BASE_VARIANT, monthly_price=999.00)
    result = evaluate_variant_pricing(broken, listing_monthly_price=33.96)
    assert result["pricing_consistency_status"] == "inconsistent"
    assert "999.00" in result["pricing_consistency_note"]


def test_unknown_when_required_fields_missing():
    incomplete = dict(BASE_VARIANT, full_device_price=None)
    result = evaluate_variant_pricing(incomplete, listing_monthly_price=33.96)
    assert result["pricing_consistency_status"] == "unknown"
    assert "full_device_price" in result["pricing_consistency_note"]


def test_missing_listing_price_is_unknown_not_mismatch():
    result = evaluate_variant_pricing(BASE_VARIANT, listing_monthly_price=None)
    assert result["listing_price_match_status"] == "unknown"


def test_zero_credit_defaults_do_not_break_reconciliation():
    no_promo = dict(BASE_VARIANT, promotional_credit=None, deferred_or_flex_amount=None)
    no_promo["monthly_price"] = round(2300.00 / 24, 2)
    result = evaluate_variant_pricing(no_promo, listing_monthly_price=None)
    assert result["pricing_consistency_status"] == "consistent"


def test_down_payment_is_subtracted_before_financing():
    # Every Bell device I saw was $0 down, so this case never showed up in the real
    # data. Constructed it by hand because a formula that ignores money paid up front
    # would still pass every test above while being wrong.
    with_down = dict(BASE_VARIANT, down_payment=240.00)
    with_down["monthly_price"] = round((2300.00 - 240.00 - 740.00 - 744.96) / 24, 2)
    result = evaluate_variant_pricing(with_down, listing_monthly_price=None)
    assert result["pricing_consistency_status"] == "consistent"
    assert "$240.00 down" in result["pricing_consistency_note"]


def test_ignoring_a_nonzero_down_payment_is_caught():
    # Same variant, but priced as though the $240 down payment didn't exist. This is
    # exactly what the old formula computed, so it has to come back inconsistent.
    with_down = dict(BASE_VARIANT, down_payment=240.00)
    with_down["monthly_price"] = round((2300.00 - 740.00 - 744.96) / 24, 2)
    result = evaluate_variant_pricing(with_down, listing_monthly_price=None)
    assert result["pricing_consistency_status"] == "inconsistent"
