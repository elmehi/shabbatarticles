"""
fetch.py — Fetch article HTML from URLs.

Strategy: requests first (fast), Playwright fallback for JS-rendered pages or 403s.
Returns raw bytes so BeautifulSoup can detect encoding from <meta charset> tags,
avoiding requests' ISO-8859-1 default that mangles Hebrew/Unicode.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass
from typing import Optional

import requests

HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/120.0.0.0 Safari/537.36'
    )
}


@dataclass
class FetchResult:
    url: str
    html_bytes: bytes
    via_browser: bool = False


class FetchError(RuntimeError):
    pass


def _fetch_browser(url: str) -> bytes:
    """Fetch a JS-rendered page using Playwright headless Chromium."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise FetchError(
            'Playwright not installed. Run: pip install playwright && playwright install chromium'
        )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url, timeout=30_000, wait_until='domcontentloaded')
            page.wait_for_timeout(3_000)
            html = page.content()
        finally:
            browser.close()
    return html.encode('utf-8')


def fetch_url(url: str, session: Optional[requests.Session] = None) -> FetchResult:
    """
    Fetch a URL and return a FetchResult.

    Tries requests first. Falls back to Playwright when:
    - HTTP 4xx/5xx response
    - Response is too short to contain a real article (<500 bytes of text)
    """
    getter = session or requests
    html_bytes: Optional[bytes] = None
    via_browser = False
    requests_exc: Optional[Exception] = None

    try:
        resp = getter.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        html_bytes = resp.content
    except requests.exceptions.RequestException as exc:
        requests_exc = exc
        print(f'    (HTTP error {exc}, trying browser: {url.split("/")[-1][:40]})',
              flush=True)

    # Playwright fallback for missing or too-short responses
    if html_bytes is not None and len(html_bytes) < 500:
        print(f'    (response too short ({len(html_bytes)}B), trying browser: '
              f'{url.split("/")[-1][:40]})', flush=True)
        html_bytes = None

    if html_bytes is None:
        try:
            html_bytes = _fetch_browser(url)
            via_browser = True
        except Exception as exc:
            raise FetchError(
                f'Both requests and browser failed for {url}: browser={exc}'
            ) from (requests_exc or exc)

    return FetchResult(url=url, html_bytes=html_bytes, via_browser=via_browser)


def fetch_many(
    urls: list[str],
    max_workers: int = 4,
    timeout_per_article: int = 45,
) -> list[tuple[int, str, Optional[FetchResult], Optional[Exception]]]:
    """
    Fetch multiple URLs in parallel.

    Returns list of (original_index, url, result_or_None, error_or_None),
    sorted by original index.
    """
    results = []

    def _fetch(idx_url: tuple[int, str]):
        idx, url = idx_url
        # Each thread gets its own request (Session is not thread-safe)
        result = fetch_url(url)
        return idx, url, result, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_fetch, (i, u)): (i, u)
            for i, u in enumerate(urls)
        }
        for future in concurrent.futures.as_completed(futures):
            idx, url = futures[future]
            try:
                i, u, res, _ = future.result(timeout=timeout_per_article)
                results.append((i, u, res, None))
                print(f'  [{i+1}/{len(urls)}] OK  {u.split("/")[-1][:50]}', flush=True)
            except concurrent.futures.TimeoutError:
                exc = TimeoutError(f'Timed out after {timeout_per_article}s')
                results.append((idx, url, None, exc))
                print(f'  [{idx+1}/{len(urls)}] TIMEOUT {url.split("/")[-1][:50]}',
                      flush=True)
            except Exception as exc:
                results.append((idx, url, None, exc))
                print(f'  [{idx+1}/{len(urls)}] FAIL {url.split("/")[-1][:50]} — {exc}',
                      flush=True)

    results.sort(key=lambda x: x[0])
    return results
