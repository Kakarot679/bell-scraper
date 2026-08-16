"""Part A parsing, offline - no browser, no network. Fixture is a real saved copy of the
Bell listing page captured during development."""

import os

from bell_scraper.listing import parse_listing_html

FIXTURE = os.path.join(os.path.dirname(__file__), "..", "fixtures", "bell_listing.html")


def _load_products():
    with open(FIXTURE, encoding="utf-8") as f:
        html = f.read()
    return parse_listing_html(html, listing_url="https://www.bell.ca/Mobility/Smartphones_and_mobile_internet_devices")


def test_dedupes_by_product_id_not_title():
    products = _load_products()
    # The fixture page renders each product multiple times (carousel + full grid) - the
    # productid attribute collapses those repeats correctly.
    assert len(products) == 49
    assert len(products) == len(set(p["pdp_url"] for p in products))


def test_certified_pre_owned_keeps_same_titled_products_separate():
    # Bell gives "iPhone 17" and its Certified Pre-Owned counterpart the exact same
    # visible card title - different price, different URL, different productid. This is
    # the concrete case the brief's "don't dedupe on title alone" warning is about: a
    # title-based dedupe would have merged these two real, differently-priced products
    # into one and silently dropped a row.
    products = _load_products()
    iphone17_cards = [p for p in products if p["product_name"] == "iPhone 17"]
    assert len(iphone17_cards) == 2
    assert {p["pdp_url"] for p in iphone17_cards} == {
        "https://www.bell.ca/Mobility/Products/iPhone-17",
        "https://www.bell.ca/Mobility/Products/iPhone-17-Pre-Owned",
    }
    assert {p["listing_monthly_price"] for p in iphone17_cards} == {23.38, 29.21}


def test_first_five_have_expected_fields():
    products = _load_products()[:5]
    assert [p["product_name"] for p in products] == [
        "Samsung Galaxy Z Fold8 Ultra",
        "Samsung Galaxy Z Fold8",
        "Samsung Galaxy Z Flip8",
        "Samsung Galaxy S26 Ultra",
        "Samsung Galaxy S26+",
    ]
    for p in products:
        assert p["partner"] == "bell"
        assert p["source_type"] == "listing"
        assert p["brand"] == "Samsung"
        assert p["pdp_url"].startswith("https://www.bell.ca/Mobility/Products/")
        assert isinstance(p["listing_monthly_price"], float)
        assert p["errors"] == []


def test_known_prices_match_devices_own_pricing_json():
    # Cross-checked against the devicePrice/agreementCredit/deferredAmount JSON Bell
    # embeds in each card's tooltip, rather than only reading the tile.
    products = {p["product_name"]: p for p in _load_products()}
    assert products["Samsung Galaxy Z Fold8 Ultra"]["listing_monthly_price"] == 52.73
    assert products["Samsung Galaxy S26 Ultra"]["listing_monthly_price"] == 33.96


def test_excludes_non_product_cards():
    products = _load_products()
    # Every parsed record must have come from a card with a real product id - nothing
    # from promo tiles or nav links should ever reach the output.
    assert all(p["product_name"] for p in products)
    assert all(p["pdp_url"] for p in products)
