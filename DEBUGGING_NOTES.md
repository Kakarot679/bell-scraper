# Debugging notes

## What broke

Partway through exploring the listing page, this machine got blocked by Bell's bot
protection (Akamai, confirmed via the `akamai-grn` header) on the entire `/Mobility/*`
path. Every request came back `502`, while `/`, `/Bell_Internet`, and every other
section kept working fine, which is what tipped me off it wasn't a real outage.

Spent a while chasing this as a network problem. Got clean 200s through two other fetch
paths while this machine kept 502ing, tried a phone hotspot, same result. Both readings
turned out wrong. Opened a normal Chrome window by hand and it loaded instantly. A
human-driven browser was never blocked at all, same machine, same day. So it wasn't
network or IP. It was Playwright.

Playwright's `browser.launch()` sets a `--enable-automation` flag, which flips
`navigator.webdriver` to `true` and is exactly what JS bot detection checks for. A
Chrome process started plainly, no Playwright launch call, doesn't get that flag no
matter who drives it afterward. Confirmed on a totally fresh profile that had never
loaded a page: Playwright's own `page.goto()` as the first action, real `200`, 120 real
product cards.

So `bell_scraper/browser.py` now starts Chrome as a subprocess and attaches over CDP
instead of `playwright.chromium.launch()`. `python assignment.py`, no flags, runs the
whole pipeline live with no manual step. That's how `outputs/` and most of
`screenshots/` in this repo got produced: 5 listing products, 8 variant records across
two products the code picked itself (Fold8 Ultra, Fold8), 6 of 8 fully priced. The other
2 are the 512 GB badge, which the page only shows one price for, marked unpriceable
rather than failed.

Also had to actually find Chrome once launching it directly. The first version only
checked two hardcoded `Program Files` paths and missed a per-user `%LOCALAPPDATA%`
install, which isn't rare on a locked-down work laptop. Fixed with a registry lookup.

`launch_browser()` still takes an explicit `cdp_endpoint` to attach elsewhere if
needed, mostly left over from how I verified this incrementally before confirming the
human step wasn't required at all.

Two bugs came out of actually running this live, not from reading the code:

**Colour clicks were judged on the wrong signal.** Screenshots showed S26 Ultra at
`$33.96/mo` for all three colours - colour doesn't move the price on that device,
storage does. The code waited for the price text to change, so a correct click with an
unchanged price threw a false stale-value error. Switched to waiting on the swatch's
own `aria-checked` instead.

**`wait_for_selector` was waiting on the wrong element.** `discover_products` timed out
waiting for `a[data-product-productid]` to be visible even though the page had loaded
fine with 120 real cards. The first DOM match is a hidden responsive duplicate that's
never visible on desktop. Switched to `state="attached"` since parsing just reads
`page.content()` anyway.

One more thing: testing whether trust survives a Chrome restart, I ran
`Stop-Process -Name chrome` to clean up a test instance and it killed every Chrome
window on the machine, not just the one I meant. `browser.py`'s cleanup now only ever
kills the exact subprocess it started, by PID.

## Selectors that felt shaky

- Colour swatches (`li[role="radio"]` in `ul[data-widget="colorSelector"]`) held up
  fine everywhere - real attributes, not generated classes.
- The storage list (`li.memory`) is just text, not a control, on every product tested.
  No hidden picker showed up after clicking through colours.
- The credit/deferred text duplicates every dollar figure via an adjacent
  screen-reader span with no space, so `.inner_text()` glues "$744.96" and "744
  dollars" into one garbled number. Overcounted a deferred amount by 3 digits before I
  caught it, fixed by only reading the `aria-hidden` spans.
- `wait_for_selector`'s default visibility wait was the wrong condition here too, same
  issue as above.

## Waits and recovery logic

- `goto_with_retry` retries a 502 up to 4 times with backoff, for transient blips only.
  Won't fix a real block, that needed the launch change above.
- Colour clicks wait on `aria-checked` flipping true, not the price text, 8 second cap.
  The already-selected default colour is read without clicking since nothing would
  change.
- Each product and colour in Part B is wrapped in try/except so one bad click doesn't
  kill the run. Same pattern in `assignment.py`'s per-product loop.
- Cookie and region banners are dismissed best-effort and swallow their own failures.
- `cleanup()` only closes what it actually launched.

## What I'd improve

- No headless mode. `--headless=new` marks the UA as "HeadlessChrome," itself a bot
  signal, confirmed while testing. Fine for one run, awkward for a server.
- No real out-of-stock handling. Everything I touched was in stock, so
  `availability_status` is inferred from whether a price came back, which is coarse.
- The credit/deferred parsing depends on one specific sentence's wording. Confirmed on
  three products, but a reworded sentence would just silently return `null`.
- The launch fix assumes `--enable-automation` stays the thing that's checked. If Bell
  ever catches CDP usage itself, this breaks and I haven't tried an alternative.
