"""Browser setup, plus the banners every Bell page puts in the way.

Default launch avoids Playwright's own browser.launch() - see DEBUGGING_NOTES.md for
why that matters here.
"""

import os
import platform
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

from playwright.sync_api import Page, sync_playwright

LISTING_URL = "https://www.bell.ca/Mobility/Smartphones_and_mobile_internet_devices"


def _find_chrome():
    """Registry lookup first - Chrome isn't always under Program Files."""
    found = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("chromium")
    if found:
        return found

    if platform.system() == "Windows":
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                key = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
                path, _ = winreg.QueryValueEx(key, "")
                if os.path.exists(path):
                    return path
            except OSError:
                pass

        for template in (
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
        ):
            path = os.path.expandvars(template)
            if os.path.exists(path):
                return path
    else:
        for path in (
            "/usr/bin/google-chrome",
            "/usr/bin/chromium-browser",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ):
            if os.path.exists(path):
                return path

    raise RuntimeError(
        "Could not find a Chrome executable - checked PATH, the Windows registry, and "
        "common install locations. Install Chrome, or point _find_chrome() in "
        "bell_scraper/browser.py at it directly."
    )


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


def _wait_for_debug_port(port, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"http://localhost:{port}/json/version", timeout=1)
            return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Chrome's debug port {port} never came up within {timeout}s")


def launch_browser(cdp_endpoint=None):
    """Returns (playwright, browser, context, page, cleanup) - always call cleanup()."""
    playwright = sync_playwright().start()

    if cdp_endpoint:
        browser = playwright.chromium.connect_over_cdp(cdp_endpoint)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()

        def cleanup():
            playwright.stop()

        return playwright, browser, context, page, cleanup

    # No headless option - --headless=new is itself a detectable bot signal (see
    # DEBUGGING_NOTES.md), so always a visible window.
    profile_dir = tempfile.mkdtemp(prefix="bell-scraper-profile-")
    port = _free_port()
    chrome_process = subprocess.Popen(
        [
            _find_chrome(),
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
        ]
    )
    _wait_for_debug_port(port)

    browser = playwright.chromium.connect_over_cdp(f"http://localhost:{port}")
    context = (
        browser.contexts[0]
        if browser.contexts
        else browser.new_context(viewport={"width": 1400, "height": 1000}, locale="en-CA")
    )
    page = context.pages[0] if context.pages else context.new_page()

    def cleanup():
        try:
            browser.close()
        except Exception:
            pass
        chrome_process.terminate()
        try:
            chrome_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            chrome_process.kill()
        playwright.stop()
        shutil.rmtree(profile_dir, ignore_errors=True)

    return playwright, browser, context, page, cleanup


def goto_with_retry(page: Page, url: str, max_attempts=4, backoff_seconds=10):
    """Covers a transient 502 blip, not a sustained block - see DEBUGGING_NOTES.md."""
    last_status = None
    for attempt in range(1, max_attempts + 1):
        response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        last_status = response.status if response else None
        if last_status == 200:
            return response
        if attempt < max_attempts:
            time.sleep(backoff_seconds)
    raise RuntimeError(f"Failed to load {url} after {max_attempts} attempts (last status={last_status})")


def dismiss_overlays(page: Page):
    """Cookie and region banners. Neither reliably appears, depending on existing
    cookies and geo, so both are best-effort."""
    try:
        page.get_by_role("button", name="Accept all cookies").click(timeout=6000)
    except Exception:
        pass
    try:
        # The region banner's close icon has no accessible name, so anchor on the
        # banner text and find the button within that block.
        region_banner = page.locator("text=Your current region").first
        region_banner.locator("xpath=ancestor::*[self::div or self::section][1]").locator(
            "button"
        ).last.click(timeout=3000)
    except Exception:
        pass
