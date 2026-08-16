"""CLI entrypoint. See README for the full command."""

import argparse
import json
import os
import sys

from bell_scraper.browser import dismiss_overlays, goto_with_retry, launch_browser
from bell_scraper.listing import discover_products
from bell_scraper.pdp import discover_color_options, scrape_pdp_variants
from bell_scraper.pricing import evaluate_variant_pricing


def slugify(name: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


def run(listing_url, limit, pdp_count, output_dir, cdp_endpoint=None):
    os.makedirs(output_dir, exist_ok=True)
    screenshots_dir = "screenshots"
    os.makedirs(screenshots_dir, exist_ok=True)

    playwright, browser, context, page, cleanup = launch_browser(cdp_endpoint=cdp_endpoint)

    try:
        print(f"Discovering products from {listing_url} ...")
        products = discover_products(page, listing_url=listing_url, limit=limit)
        print(f"Found {len(products)} products.")

        listing_path = os.path.join(output_dir, "bell_listing.json")
        with open(listing_path, "w", encoding="utf-8") as f:
            json.dump(products, f, indent=2, ensure_ascii=False)
        print(f"Wrote {listing_path}")

        variants = collect_variants(page, products, pdp_count, screenshots_dir)

        variants_path = os.path.join(output_dir, "bell_variants.json")
        with open(variants_path, "w", encoding="utf-8") as f:
            json.dump(variants, f, indent=2, ensure_ascii=False)
        print(f"Wrote {variants_path}")

    finally:
        cleanup()


def collect_variants(page, products, pdp_count, screenshots_dir):
    """Take products in discovery order and keep the first pdp_count with a colour
    selector. Anything with a dead PDP or no options falls through to the next
    candidate."""
    variants = []
    selected = 0

    for product in products:
        if selected >= pdp_count:
            break
        if not product.get("pdp_url"):
            continue

        try:
            goto_with_retry(page, product["pdp_url"])
            dismiss_overlays(page)
            page.wait_for_selector('ul[data-widget="colorSelector"], .dd-price-wrap', timeout=20000)
        except Exception as exc:
            print(f"  Skipping {product['product_name']}: PDP failed to load ({exc})")
            continue

        color_options = discover_color_options(page)
        if len(color_options) < 2:
            print(f"  Skipping {product['product_name']}: no configurable colour options found")
            continue

        selected += 1
        slug = slugify(product["product_name"])
        print(f"  Scraping variants for {product['product_name']} ({len(color_options)} colours) ...")

        page.screenshot(path=os.path.join(screenshots_dir, f"{slug}_base.png"))

        try:
            product_variants = scrape_pdp_variants(page, product)
        except Exception as exc:
            product_variants = [
                {
                    "partner": "bell",
                    "source_type": "pdp_variant",
                    "source_url": product["pdp_url"],
                    "product_name": product["product_name"],
                    "brand": product["brand"],
                    "colour": None,
                    "storage": None,
                    "monthly_price": None,
                    "full_device_price": None,
                    "down_payment": None,
                    "financing_months": None,
                    "promotional_credit": None,
                    "deferred_or_flex_amount": None,
                    "availability_status": "unknown",
                    "errors": [f"unhandled error scraping variants: {exc}"],
                }
            ]

        page.screenshot(path=os.path.join(screenshots_dir, f"{slug}_variant.png"))

        for variant in product_variants:
            pricing_fields = evaluate_variant_pricing(variant, product.get("listing_monthly_price"))
            variant.update(pricing_fields)
            # Pop-and-reassign keeps errors last, matching the spec's field order.
            variant["errors"] = variant.pop("errors")
            variants.append(variant)

    return variants


def main():
    parser = argparse.ArgumentParser(description="Bell Canada smartphone scraper")
    parser.add_argument(
        "--listing-url",
        default="https://www.bell.ca/Mobility/Smartphones_and_mobile_internet_devices",
    )
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--pdp-count", type=int, default=2)
    parser.add_argument("--output-dir", default="outputs")
    parser.add_argument(
        "--cdp-endpoint",
        default=None,
        help="attach to an already-running Chrome (e.g. http://localhost:9222) instead of "
        "the default of launching one automatically - see DEBUGGING_NOTES.md",
    )
    args = parser.parse_args()

    try:
        run(
            listing_url=args.listing_url,
            limit=args.limit,
            pdp_count=args.pdp_count,
            output_dir=args.output_dir,
            cdp_endpoint=args.cdp_endpoint,
        )
    except Exception as exc:
        # No listing means nothing to isolate - the one place a failure ends the run.
        print(f"Run failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
