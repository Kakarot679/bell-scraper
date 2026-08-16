"""Part A: product discovery.

parse_listing_html() is kept separate from the browser so it can be tested against a
saved page without launching anything.
"""

from bs4 import BeautifulSoup

from .browser import LISTING_URL, dismiss_overlays, goto_with_retry
from .money import parse_money

BASE_URL = "https://www.bell.ca"


def parse_listing_html(html: str, listing_url: str = LISTING_URL) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    anchors = soup.select("a[data-product-productid]")

    seen_ids = set()
    products = []
    for anchor in anchors:
        product_id = anchor.get("data-product-productid")
        if not product_id or product_id in seen_ids:
            # GUID is the only stable id across the carousel/grid/breakpoint duplicates.
            # Title alone isn't enough - see README for the CPO-listing case.
            continue

        product_type = anchor.get("data-product-producttype")
        if product_type and product_type != "WirelessHandset":
            # The Phones tab only renders WirelessHandset, so this never fires today.
            # Keeping it so watches and tablets can't leak in if that changes.
            continue

        seen_ids.add(product_id)
        errors = []

        card = anchor.find_parent("div", class_="card-container") or anchor.parent

        product_name = anchor.get("data-product-title")
        brand = anchor.get("data-product-brand")
        if not product_name:
            errors.append("missing data-product-title on card")
        if not brand:
            errors.append("missing data-product-brand on card")

        href = anchor.get("href")
        pdp_url = None
        if href:
            path = href.split("#")[0]
            pdp_url = path if path.startswith("http") else BASE_URL + path
        else:
            errors.append("no pdp href found on card")

        price_el = card.select_one(".tile-phone-price-dro .tile-phone-subtitle") if card else None
        listing_monthly_price = parse_money(price_el.get_text()) if price_el else None
        if listing_monthly_price is None:
            errors.append("could not extract listing monthly price")

        flag_el = card.select_one(".mobility-device-flag") if card else None
        availability_hint = flag_el.get_text(strip=True) if flag_el else "available"

        products.append(
            {
                "partner": "bell",
                "source_type": "listing",
                "product_name": product_name,
                "brand": brand,
                "listing_url": listing_url,
                "pdp_url": pdp_url,
                "listing_monthly_price": listing_monthly_price,
                "availability_hint": availability_hint,
                "errors": errors,
            }
        )

    return products


def discover_products(page, listing_url=LISTING_URL, limit=5) -> list[dict]:
    goto_with_retry(page, listing_url)
    dismiss_overlays(page)
    # state="attached", not "visible" - see DEBUGGING_NOTES.md.
    page.wait_for_selector("a[data-product-productid]", state="attached", timeout=20000)
    # The grid is server-rendered, so nothing new loads on scroll. This is only here to
    # let the lazy product images resolve before the screenshot.
    page.mouse.wheel(0, 1200)
    page.wait_for_timeout(1000)

    html = page.content()
    all_products = parse_listing_html(html, listing_url)
    return all_products[:limit]
