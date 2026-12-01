#!/usr/bin/env python3
"""
For each keyword in keywords.txt: search Google, scan result pages until the
target site is found, then click it.

Install once:   pip install -r requirements.txt
Examples:
  python find_site.py                              # all keywords, chrome
  python find_site.py --browser firefox
  python find_site.py --keywords my_other_list.txt --pages 5
  python find_site.py --query "what is DCIM"       # single keyword, ignores file
"""
import argparse
import ctypes
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

import pyautogui
import winocr
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.common.by import By

try:  # make screenshot pixels == mouse pixels on scaled displays
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
pyautogui.FAILSAFE = False  # (move mouse to a corner to abort is disabled; use Ctrl+C)

BROWSERS = ["chrome", "edge", "firefox"]
DEFAULT_DOMAIN = "spectradcim.com"
DEFAULT_SUFFIX = "spectra dcim"
DEFAULT_KEYWORDS = Path(__file__).with_name("keywords.txt")


def load_keywords(path):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]


CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
DEBUG_PORT = 9222
PROFILE_DIR = Path(__file__).with_name("chrome_profile")  # persistent, keeps your logins/cookies


def launch_real_chrome():
    """Start the normal installed Chrome (no 'automated test software' banner)
    and attach to it. Chrome 136+ refuses debugging on the default profile, so
    a dedicated persistent profile folder is used."""
    already = socket.socket().connect_ex(("127.0.0.1", DEBUG_PORT)) == 0
    if not already:
        exe = next((p for p in CHROME_PATHS if os.path.exists(p)), None)
        if not exe:
            raise WebDriverException("chrome.exe not found")
        subprocess.Popen([exe, f"--remote-debugging-port={DEBUG_PORT}",
                          f"--user-data-dir={PROFILE_DIR}", "--start-maximized",
                          "--no-first-run", "--no-default-browser-check", "about:blank"])
        for _ in range(30):
            if socket.socket().connect_ex(("127.0.0.1", DEBUG_PORT)) == 0:
                break
            time.sleep(0.5)
    opts = ChromeOptions()
    opts.debugger_address = f"127.0.0.1:{DEBUG_PORT}"
    return webdriver.Chrome(options=opts)


def make_driver(name):
    if name == "chrome":
        return launch_real_chrome()
    if name == "edge":
        return webdriver.Edge()
    if name == "firefox":
        return webdriver.Firefox()
    raise ValueError(f"Unsupported browser: {name}")


def handle_blockers(driver):
    """Pause if Google shows a captcha / 'unusual traffic' page or consent form."""
    if "google.com/sorry" in driver.current_url or "captcha" in driver.page_source.lower()[:5000]:
        input("  Google is asking for a captcha. Solve it in the browser, then press Enter...")
    for xpath in ("//button[.//div[contains(text(),'Accept all')]]",
                  "//button[contains(.,'Accept all')]"):
        try:
            driver.find_element(By.XPATH, xpath).click()
            time.sleep(1)
            break
        except Exception:
            pass


def real_url(href):
    """Unwrap Google redirect links (/url?q=...) to the destination URL."""
    parsed = urlparse(href)
    if "google." in parsed.netloc and parsed.path == "/url":
        q = parse_qs(parsed.query)
        for key in ("q", "url"):
            if key in q:
                return q[key][0]
    return href


def norm(t):
    return "".join(ch for ch in t.lower() if ch.isalnum())


def ocr_find(domain, debug_name=None):
    """Screenshot the screen, OCR it, return (x, y, text) screen coords of the best
    on-screen text that mentions the target site, or None."""
    img = pyautogui.screenshot()
    if debug_name:
        img.save(debug_name)
    result = winocr.recognize_pil_sync(img, "en")
    key = norm(domain.split(".")[0])  # 'spectradcim'
    top = max(60, int(img.height * 0.08))  # skip only the browser toolbar
    best = None
    seen = []
    for line in result["lines"]:
        text = line["text"]
        seen.append(text)
        n = norm(text)
        if key not in n:
            continue
        r = line["words"][0]["bounding_rect"]
        x, y, h = r["x"], r["y"], r["height"]
        if y < top:
            continue
        cx, cy = x + min(r["width"], 60) / 2 + 5, y + h / 2
        if best is None or h > best[0]:
            best = (h, cx, cy, text)
    print(f"    OCR read {len(seen)} lines; match: {best[3] if best else None}")
    if not best and os.environ.get("OCR_DEBUG"):
        print("    lines:", " | ".join(seen)[:600])
    return best and best[1:]


def human_click(x, y):
    pyautogui.moveTo(x, y, duration=0.6, tween=pyautogui.easeInOutQuad)
    time.sleep(0.3)
    pyautogui.click()


def scroll_down(driver):
    """Scroll one screen via the browser itself (works without window focus).
    Returns False when already at the bottom."""
    before = driver.execute_script("return window.pageYOffset;")
    driver.execute_script("window.scrollBy({top: Math.round(window.innerHeight * 0.7), behavior: 'instant'});")
    time.sleep(1.0)
    after = driver.execute_script("return window.pageYOffset;")
    return after > before


def search_and_click(driver, query, domain, max_pages, dwell):
    for page in range(max_pages):
        driver.get(f"https://www.google.com/search?q={quote_plus(query)}&start={page * 10}")
        time.sleep(2)
        handle_blockers(driver)
        try:
            driver.maximize_window()
        except WebDriverException:
            pass
        driver.execute_script("window.focus();")

        # scan down the page screen by screen with OCR
        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(0.5)
        for step in range(15):
            hit = ocr_find(domain, str(Path(__file__).with_name("last_scan.png")))
            if hit:
                x, y, text = hit
                print(f"  OCR found '{text}' on Google page {page + 1}; clicking at ({int(x)},{int(y)})")
                before = set(driver.window_handles)
                human_click(x, y)
                time.sleep(3)
                new = [h for h in driver.window_handles if h not in before]
                if new:
                    driver.switch_to.window(new[0])
                if domain.split(".")[0] in driver.current_url:
                    time.sleep(dwell)
                    return True
                print("  Click did not land on the site, retrying scan")
                driver.back() if not new else None
            if not scroll_down(driver):
                break  # reached bottom of the page
        print(f"  Page {page + 1}: not found")
    print(f"  '{domain}' not found in the first {max_pages} pages.")
    return False


def run(browser, keywords, domain, max_pages, dwell, suffix):
    print(f"\n=== {browser} ===")
    try:
        driver = make_driver(browser)
    except WebDriverException as e:
        print(f"  Could not start {browser}: {str(e).splitlines()[0]}")
        return

    found = 0
    try:
        for i, kw in enumerate(keywords, 1):
            query = f"{kw} {suffix}".strip()
            print(f"\n[{i}/{len(keywords)}] {query}")
            if search_and_click(driver, query, domain, max_pages, dwell):
                found += 1
        print(f"\n{browser}: found {domain} for {found}/{len(keywords)} keywords.")
    finally:
        driver.quit()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--domain", default=DEFAULT_DOMAIN, help="site to find (default: %(default)s)")
    p.add_argument("--keywords", default=str(DEFAULT_KEYWORDS), help="keywords file, one per line")
    p.add_argument("--query", help="search a single keyword instead of the file")
    p.add_argument("--suffix", default=DEFAULT_SUFFIX, help="text appended to every keyword (default: %(default)r)")
    p.add_argument("--browser", default="chrome", choices=BROWSERS + ["all"])
    p.add_argument("--pages", type=int, default=10, help="max result pages to scan per keyword")
    p.add_argument("--dwell", type=int, default=5, help="seconds to stay on the site after clicking")
    args = p.parse_args()

    keywords = [args.query] if args.query else load_keywords(args.keywords)
    if not keywords:
        sys.exit(f"No keywords found in {args.keywords}")

    targets = BROWSERS if args.browser == "all" else [args.browser]
    for b in targets:
        run(b, keywords, args.domain, args.pages, args.dwell, args.suffix)


if __name__ == "__main__":
    main()
