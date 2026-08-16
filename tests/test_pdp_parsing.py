"""Part B DOM reading against saved PDPs, no network.

Covers the read side only. The click-and-wait switching needs Bell's pricing endpoint to
answer the click, which a file on disk can't do. Reading is where the selectors are
fragile anyway, so that's the part worth pinning down.
"""

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from bell_scraper.pdp import discover_color_options, read_pricing_breakdown, read_price_panel, read_storage_badges
from bell_scraper.pricing import evaluate_variant_pricing

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        # These tests only ever load a local file, never bell.ca, so Playwright's own
        # launch() (which the live scraper avoids - see bell_scraper/browser.py) is
        # fine here. Needs `playwright install chrome` once, per the README.
        b = p.chromium.launch(channel="chrome")
        yield b
        b.close()


def open_fixture(browser, filename):
    page = browser.new_page()
    page.goto((FIXTURES / filename).resolve().as_uri())
    return page


@pytest.fixture(scope="module")
def pdp_page(browser):
    return open_fixture(browser, "bell_pdp_s26ultra.html")


@pytest.fixture(scope="module")
def iphone_page(browser):
    return open_fixture(browser, "bell_pdp_iphone17.html")


def test_discovers_all_colour_swatches(pdp_page):
    colours = [opt.get_attribute("title") for opt in discover_color_options(pdp_page)]
    assert colours == ["Black", "Cobalt Violet", "Sky Blue"]


def test_reads_storage_badges(pdp_page):
    assert read_storage_badges(pdp_page) == ["256 GB", "512 GB"]


def test_reads_price_panel(pdp_page):
    monthly_price, down_payment, financing_months = read_price_panel(pdp_page)
    assert monthly_price == 33.96
    assert down_payment == 0.0
    assert financing_months == 24


def test_reads_pricing_breakdown(pdp_page):
    full_device_price, promotional_credit, deferred_or_flex_amount = read_pricing_breakdown(pdp_page)
    assert full_device_price == 2300.0
    assert deferred_or_flex_amount == -744.96
    assert promotional_credit == pytest.approx(740.0)


def test_reads_breakdown_when_there_is_no_agreement_credit(iphone_page):
    # iPhone 17 words the callout as "Includes $600 deferred amount." with no agreement
    # credit clause at all, unlike the S26 Ultra which names both figures. Different
    # branch of the parser, so it gets its own real page rather than a mocked one.
    full_device_price, promotional_credit, deferred_or_flex_amount = read_pricing_breakdown(iphone_page)
    assert full_device_price == 1161.0
    assert promotional_credit == 0.0
    assert deferred_or_flex_amount == -600.0


def test_reconciles_a_zero_credit_product_end_to_end(iphone_page):
    # Guards the whole chain on a product with no credit: the $23.38/mo Bell advertises
    # should fall out of the numbers scraped off the same page.
    monthly_price, down_payment, financing_months = read_price_panel(iphone_page)
    full_device_price, promotional_credit, deferred_or_flex_amount = read_pricing_breakdown(iphone_page)
    variant = {
        "monthly_price": monthly_price,
        "full_device_price": full_device_price,
        "down_payment": down_payment,
        "financing_months": financing_months,
        "promotional_credit": promotional_credit,
        "deferred_or_flex_amount": deferred_or_flex_amount,
    }
    result = evaluate_variant_pricing(variant, listing_monthly_price=monthly_price)
    assert result["pricing_consistency_status"] == "consistent"
