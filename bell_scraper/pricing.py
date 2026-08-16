"""Part C: price validation for a single scraped variant. Formula and worked example
are in the README."""

TOLERANCE = 0.02  # cents of rounding slack


def _close(a, b, tolerance=TOLERANCE):
    return a is not None and b is not None and abs(a - b) <= tolerance


def check_listing_match(monthly_price, listing_monthly_price):
    if monthly_price is None or listing_monthly_price is None:
        return "unknown"
    return "match" if _close(monthly_price, listing_monthly_price) else "mismatch"


def check_pricing_consistency(variant: dict):
    monthly_price = variant.get("monthly_price")
    full_device_price = variant.get("full_device_price")
    financing_months = variant.get("financing_months")
    promotional_credit = variant.get("promotional_credit")
    deferred = variant.get("deferred_or_flex_amount")
    down_payment = variant.get("down_payment")

    missing = [
        name
        for name, value in [
            ("monthly_price", monthly_price),
            ("full_device_price", full_device_price),
            ("financing_months", financing_months),
        ]
        if value is None
    ]
    if missing:
        return "unknown", f"cannot reconcile, missing {', '.join(missing)}"

    # Missing credit/deferred/down payment means $0, not "unknown" - a real value, not
    # a gap in extraction.
    credit = promotional_credit or 0
    deferred_amount = abs(deferred) if deferred is not None else 0
    down = down_payment or 0

    financed = full_device_price - down - credit - deferred_amount
    expected_monthly = financed / financing_months

    breakdown = (
        f"(${full_device_price:.2f} device - ${down:.2f} down - ${credit:.2f} credit "
        f"- ${deferred_amount:.2f} deferred) / {financing_months} mo. = ${expected_monthly:.2f}"
    )

    if _close(monthly_price, expected_monthly):
        return "consistent", f"{breakdown}, matches displayed ${monthly_price:.2f}"

    return "inconsistent", f"{breakdown}, displayed ${monthly_price:.2f} does not reconcile"


def evaluate_variant_pricing(variant: dict, listing_monthly_price) -> dict:
    listing_price_match_status = check_listing_match(variant.get("monthly_price"), listing_monthly_price)
    pricing_consistency_status, pricing_consistency_note = check_pricing_consistency(variant)
    return {
        "listing_price_match_status": listing_price_match_status,
        "pricing_consistency_status": pricing_consistency_status,
        "pricing_consistency_note": pricing_consistency_note,
    }
