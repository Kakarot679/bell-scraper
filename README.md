# Bell Canada smartphone scraper

Bell's bot protection blocks browsers Playwright launches itself on `/Mobility/*`
(`browser.launch()` sets a `--enable-automation` flag Akamai's detection keys off), but
it never blocks a Chrome process started normally. So `bell_scraper/browser.py` starts
Chrome as a plain subprocess and has Playwright attach to it over CDP instead of
launching it directly. No manual step, no workaround flag, just how the browser gets
started by default now. `python assignment.py`, exactly as documented below, runs the
full pipeline against the live site and is what actually produced everything in
`outputs/` and most of `screenshots/` in this repo. [DEBUGGING_NOTES.md](DEBUGGING_NOTES.md)
has the full diagnosis, including what didn't work before this.

## Setup

```bash
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
playwright install chrome
```

`assignment.py` itself drives your existing installed Chrome directly rather than a
Playwright-managed binary (see below for why). It finds Chrome via `PATH`, the Windows
registry, or common install locations (including a per-user install under
`%LOCALAPPDATA%`, not just a system-wide one under `Program Files`), so a normal Chrome
install should just work without configuration. `playwright install chrome` is still
needed for the test suite, which only ever loads local files and has no reason to avoid
Playwright's normal launch path.

## Run

```bash
python assignment.py --listing-url https://www.bell.ca/Mobility/Smartphones_and_mobile_internet_devices --limit 5 --pdp-count 2 --output-dir outputs
```

All flags have the same defaults shown above, so `python assignment.py` on its own does
the same thing. A visible Chrome window will pop up while it runs. That's expected; see
"What I'd improve" in the debugging note for why there's no headless option.

If you'd rather point it at a Chrome you already have open (for debugging, or on a
machine where the automatic launch doesn't work for some reason), start that Chrome
with `--remote-debugging-port=9222` and pass `--cdp-endpoint http://localhost:9222`.
Not required for normal use, since the default path already avoids the block on its own.

This writes:
- `outputs/bell_listing.json` - the first 5 products discovered on the listing page
- `outputs/bell_variants.json` - every colour/storage combination attempted for the 2
  products (from that list of 5) that turned out to have a real colour selector
- `screenshots/<product>_base.png` and `screenshots/<product>_variant*.png` for those 2
  products

The 2 products picked are whichever the code finds first with a real colour selector,
not chosen by hand. In this repo that's Galaxy Z Fold8 Ultra and Galaxy Z Fold8, matching
`outputs/bell_variants.json`. `screenshots/` also has extra shots for Galaxy S26 Ultra
and Galaxy Z Flip8 (every colour, not just one) left over from manual verification
earlier in development. Real, useful cross-checks, just not the same 2 products the
current JSON tracks. `DEBUGGING_NOTES.md` explains why both exist.

## Tests

```bash
python -m pytest tests/ -v
```

19 tests, all offline, no network calls. `tests/test_listing.py` and
`tests/test_pricing.py` run pure functions against a saved copy of the real listing page
and hand-built variant dicts. `tests/test_pdp_parsing.py` loads saved PDPs from disk
(`file://`, not bell.ca) through a real Playwright browser and runs the actual DOM
readers from `bell_scraper/pdp.py` against them. Two products are covered there because
they word their pricing callout differently and hit different branches of the parser.
What none of it can cover is the click-and-wait variant switching, since that depends on
Bell's live pricing endpoint responding to the click and a static file has nothing to
respond with.

## Repo layout

`assignment.py` is the entrypoint and `bell_scraper/` holds the logic: `browser.py` for
session setup, `listing.py` for Part A, `pdp.py` for Part B, `pricing.py` for Part C,
and `money.py` for the shared number parsing they all use. `tests/` and `fixtures/` are
the offline test suite and the saved pages it runs against.

## Design decisions

### Deduplication identity

Every product card carries `data-product-productid`, a stable GUID, alongside the
visible title. The listing page renders each product multiple times (a "popular"
carousel section, then the full grid, sharing markup). The GUID is what stays constant
across every render, so that's the dedup key rather than the title.

There's a concrete case for this on the page. Bell gives a device and its Certified
Pre-Owned counterpart the exact same visible title: "iPhone 17" at $23.38/mo and
"iPhone 17" at $29.21/mo, two different cards with two different URLs and two different
GUIDs, identical on screen. Deduping on title silently merges them and drops a real
product. `tests/test_listing.py` covers it.

### Money fields

Every price is a plain float in dollars (`52.73`, not `"$52.73"` or `"$52.73/mo."`).
Consistent across listing and variant records. Parsing strips the currency symbol,
commas, and any trailing unit text via `bell_scraper/money.py`.

### Variant discovery and interaction

Colour is the only real interactive control on the PDP. It's a
`<ul data-widget="colorSelector" role="radiogroup">` containing
`<li role="radio" title="..." data-prdid="...">` swatches, and each swatch's `data-prdid`
points at a genuinely different backing product, which I confirmed by comparing those
ids against the listing page's own GUIDs. Storage shows up as plain badge text next to
the price (`<li class="memory">256 GB</li>`) on every product I looked at (Pixel 10,
iPhone 17, Galaxy S26 Ultra, Galaxy Z Flip8). It's informational, not selectable.

Interaction follows the parent-then-child pattern the brief asks for: locate the
`[data-widget="colorSelector"]` group first, then the specific `li[role="radio"]` inside
it. The one already marked `aria-checked="true"` on page load is read directly without
clicking (clicking an already-selected swatch fires no update, so waiting on one there
would just time out for nothing). For every other swatch: click it, then
`wait_for_function` polls that swatch's own `aria-checked` attribute until it flips to
`true`, capped at 8 seconds. No fixed sleeps anywhere.

That wait is on `aria-checked`, not on the price changing, and that's a deliberate fix
after checking two products live by hand: Galaxy S26 Ultra shows `$33.96/mo` for Black,
Cobalt Violet, and Sky Blue alike. Colour doesn't move the price at all on that device,
only storage does. Waiting for the price text to change would have reported every one
of those correct, successful selections as a stale-value failure. `aria-checked` is what
the page itself uses to record that a click was processed, so it stays correct whether
or not the price happens to differ.

If a colour has more than one storage badge, the page only ever shows one price (for the
cheapest badge), so the non-priceable badge still gets its own record with
`monthly_price: null` and an explanatory error instead of being dropped.

### Price reconciliation (Part C)

Reverse-engineered from data Bell exposes, not guessed. The listing page's own pricing
tooltip embeds `devicePrice`, `agreementCredit`, `deferredAmount`, and `monthlyPayment`
as JSON for every card. Checked it against five real products by hand:

```
Galaxy Z Fold8 Ultra: (3265.00 - 649.00 - 1350.50) / 24 = 52.729166... -> $52.73  (matches displayed price)
Galaxy S26 Ultra:     (2300.00 - 740.00 - 744.96)  / 24 = 33.96                  (matches displayed price)
```

So `pricing_consistency_status` checks:

```
financed = full_device_price - down_payment - promotional_credit - abs(deferred_or_flex_amount)
expected_monthly = financed / financing_months
```

against the actual `monthly_price`, within 2 cents. This is deliberately *not*
`monthly_price * financing_months == full_device_price`. The brief warns against that
assumption and the real numbers show why: anything paid or credited up front, plus the
deferred amount parked at the end of the term, all come off the device price before the
remainder gets divided across the months.

Down payment was $0 on every device I saw, so it contributes nothing to the arithmetic
in the actual output. It's in the formula because a financed balance that ignores money
paid up front is wrong on its face, and leaving it out would silently mark every
variant inconsistent the day Bell starts charging one. `tests/test_pricing.py` covers
that case with a hand-built variant since the live data never produced one.

The PDP doesn't expose `agreementCredit` and `deferredAmount` as separate JSON the way
the listing page does, but the "Get a credit of $X" callout spells the split out in
plain text right underneath itself: "Includes $740 agreement credit and $744.96 deferred
amount." for a product with both, or just "Includes $600 deferred amount." when there's
no separate upfront credit (agreement credit is $0 and the clause is dropped entirely).
`read_pricing_breakdown` reads that sentence directly rather than inferring the split
from other numbers on the page. For Galaxy S26 Ultra that gives `promotional_credit =
740.00`, exactly matching the listing page's own `agreementCredit` for the same product.
I checked this against two products with different credit structures (Galaxy S26 Ultra
has a separate upfront credit, iPhone 17 doesn't) and both parse correctly.
`pricing_consistency_note` always shows the actual numbers used, so any future mismatch
is checkable rather than hidden.

`listing_price_match_status` compares a variant's `monthly_price` to that same product's
`listing_monthly_price` from Part A. Only the colour matching the listing page's
default/cheapest configuration should come back `match`. Other colours and storage tiers
legitimately cost more or less, so a `mismatch` there isn't a bug; it's the correct
signal that this variant isn't the one advertised on the listing tile.
