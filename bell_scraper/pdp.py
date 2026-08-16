"""Part B: PDP variant scraping.

Colour is the only clickable control on a Bell PDP - see README for why storage isn't.
"""

import re

from playwright.sync_api import Page

from .money import parse_money

PRICE_CHANGE_TIMEOUT_MS = 8000


def discover_color_options(page: Page):
    group = page.locator('ul[data-widget="colorSelector"]').first
    if group.count() == 0:
        return []
    options = group.locator('li[role="radio"]')
    return [options.nth(i) for i in range(options.count())]


def read_storage_badges(page: Page):
    badges = page.locator("ul.list-vertical-separator li.memory")
    count = badges.count()
    labels = [badges.nth(i).inner_text().strip() for i in range(count)]
    return labels or [None]


def read_price_panel(page: Page):
    monthly_el = page.locator(".dd-price-month .dd-price").first
    months_el = page.locator(".dd-price-month .dd-price-note-bottom").first
    down_el = page.locator(".dd-price-down .dd-price").first

    monthly_price = parse_money(monthly_el.inner_text()) if monthly_el.count() else None
    down_payment = parse_money(down_el.inner_text()) if down_el.count() else None

    financing_months = 24
    if months_el.count():
        match = re.search(r"(\d+)\s*month", months_el.inner_text())
        if match:
            financing_months = int(match.group(1))

    return monthly_price, down_payment, financing_months


def read_pricing_breakdown(page: Page):
    """Device price plus the credit/deferred split - see README for the callout wording."""
    full_price_el = page.locator(".apr-price").first
    full_device_price = parse_money(full_price_el.inner_text()) if full_price_el.count() else None

    promotional_credit = None
    deferred_amount = None
    includes_el = page.locator("p:has-text('Includes')").first
    if includes_el.count():
        # aria-hidden spans only - the paragraph's own inner_text() glues visible and
        # screen-reader duplicates together (see DEBUGGING_NOTES).
        amounts = includes_el.locator('span[aria-hidden="true"]')
        values = [parse_money(amounts.nth(i).inner_text()) for i in range(amounts.count())]
        values = [v for v in values if v is not None]
        if len(values) >= 2:
            promotional_credit, deferred_amount = values[0], values[1]
        elif len(values) == 1:
            promotional_credit, deferred_amount = 0.0, values[0]

    deferred_or_flex_amount = -deferred_amount if deferred_amount is not None else None
    return full_device_price, promotional_credit, deferred_or_flex_amount


def scrape_pdp_variants(page: Page, product: dict) -> list[dict]:
    """One record per attempted (colour, storage) combination for a single product."""
    variants = []
    color_options = discover_color_options(page)

    if not color_options:
        # Still worth one record for whatever the page shows by default rather than
        # returning nothing for the product.
        return [_read_current_variant(page, product, colour=None)]

    color_count = len(color_options)
    for i in range(color_count):
        # Re-locate on every iteration: the page updates in place after each click, so a
        # locator captured before a previous click can point at a detached/stale element.
        group = page.locator('ul[data-widget="colorSelector"]').first
        option = group.locator('li[role="radio"]').nth(i)
        colour = option.get_attribute("title")
        is_default = option.get_attribute("aria-checked") == "true"

        if not is_default:
            try:
                option.click(timeout=5000)
            except Exception as exc:
                variants.append(
                    _blank_variant(product, colour, error=f"could not click colour option '{colour}': {exc}")
                )
                continue

            try:
                # aria-checked, not the price text - colour often doesn't change the
                # price at all (see DEBUGGING_NOTES), so waiting on price would
                # misreport a good selection as a stale-value failure.
                page.wait_for_function(
                    """(i) => {
                        const opts = document.querySelectorAll('ul[data-widget="colorSelector"] li[role="radio"]');
                        return opts[i] && opts[i].getAttribute('aria-checked') === 'true';
                    }""",
                    arg=i,
                    timeout=PRICE_CHANGE_TIMEOUT_MS,
                )
            except Exception:
                variants.append(
                    _blank_variant(
                        product, colour, error="colour selection did not register after clicking (swatch never became checked)"
                    )
                )
                continue
        # The default colour is skipped above because clicking an already-active swatch
        # fires no update, so the wait would sit there until it times out.

        storage_labels = read_storage_badges(page)
        monthly_price, down_payment, financing_months = read_price_panel(page)
        full_device_price, promotional_credit, deferred_or_flex_amount = read_pricing_breakdown(page)

        for idx, storage in enumerate(storage_labels):
            errors = []
            if idx == 0:
                variant_monthly_price = monthly_price
                availability_status = "available" if monthly_price is not None else "unknown"
                if monthly_price is None:
                    errors.append("could not extract monthly price for this colour")
            else:
                # Only one price is shown per colour and it covers the cheapest badge,
                # so the higher capacities are real options with no reachable price.
                variant_monthly_price = None
                availability_status = "unknown"
                errors.append(
                    "storage is not an independently selectable control on this PDP, "
                    "only the cheapest capacity is priced, so this combination was "
                    "attempted but could not be priced"
                )

            variants.append(
                {
                    "partner": "bell",
                    "source_type": "pdp_variant",
                    "source_url": product.get("pdp_url"),
                    "product_name": product.get("product_name"),
                    "brand": product.get("brand"),
                    "colour": colour,
                    "storage": storage,
                    "monthly_price": variant_monthly_price,
                    "full_device_price": full_device_price,
                    "down_payment": down_payment,
                    "financing_months": financing_months,
                    "promotional_credit": promotional_credit,
                    "deferred_or_flex_amount": deferred_or_flex_amount,
                    "availability_status": availability_status,
                    "errors": errors,
                }
            )

    return variants


def _read_current_variant(page, product, colour):
    storage_labels = read_storage_badges(page)
    monthly_price, down_payment, financing_months = read_price_panel(page)
    full_device_price, promotional_credit, deferred_or_flex_amount = read_pricing_breakdown(page)
    errors = [] if monthly_price is not None else ["could not extract monthly price"]
    return {
        "partner": "bell",
        "source_type": "pdp_variant",
        "source_url": product.get("pdp_url"),
        "product_name": product.get("product_name"),
        "brand": product.get("brand"),
        "colour": colour,
        "storage": storage_labels[0] if storage_labels else None,
        "monthly_price": monthly_price,
        "full_device_price": full_device_price,
        "down_payment": down_payment,
        "financing_months": financing_months,
        "promotional_credit": promotional_credit,
        "deferred_or_flex_amount": deferred_or_flex_amount,
        "availability_status": "available" if monthly_price is not None else "unknown",
        "errors": errors,
    }


def _blank_variant(product, colour, error):
    return {
        "partner": "bell",
        "source_type": "pdp_variant",
        "source_url": product.get("pdp_url"),
        "product_name": product.get("product_name"),
        "brand": product.get("brand"),
        "colour": colour,
        "storage": None,
        "monthly_price": None,
        "full_device_price": None,
        "down_payment": None,
        "financing_months": None,
        "promotional_credit": None,
        "deferred_or_flex_amount": None,
        "availability_status": "unknown",
        "errors": [error],
    }
