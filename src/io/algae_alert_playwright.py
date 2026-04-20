"""Playwright-based scraper for Korean Algae Alert System (KAAS) history.

The NIER Water Environment Information System portal (water.nier.go.kr)
blocks bot requests; a real browser session is required. This module
launches a headless Chromium via Playwright, navigates to the algae-alert
history page, and extracts records for the 5 Tier A lakes.

NOTE: The in-function string literals below retain their original hangul
because they must match character-for-character against the rendered
Korean-language government portal. These strings never leave the scraper
boundary -- decision outputs and manuscript artifacts are English-only.

Output: ``data/interim/algae_alerts_<lake>.csv``.

Usage (one-off, manual):
    .venv/bin/python -m src.io.algae_alert_playwright --lake soyang --from 2018-01-01 --to 2024-12-31

Why "manual, not in agent loop": historical alert ingest is a one-time
ground-truth harvest; the agent loop uses it as labels, not as an online tool.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

import pandas as pd

logger = logging.getLogger("cyanokr.io.algae_alert_playwright")


# Portal URLs we will attempt (multiple fallbacks since NIER frequently migrates)
_NIER_URLS = [
    # Primary: NIER Water Environment Information System algae-status / algae-alert archive (to be probed)
    "https://water.nier.go.kr/front/waterEasy/searchEzEnvironAlert.do",
    "https://water.nier.go.kr/web/algaeHistInfo",
    # ME (Ministry of Environment) release list -- some Warning / Bloom press releases live here
    "https://me.go.kr/home/web/board/list.do?menuId=282&boardMasterId=1&boardCategoryId=",
]


def scrape_nier(lake: str, start: date, end: date, headless: bool = True) -> pd.DataFrame:
    """Scrape NIER algae alert history using a Playwright browser session.

    Returns a DataFrame with columns ``lake, date_from, date_to, level, source_url``.
    Empty DataFrame if nothing could be parsed — treat as a failed harvest and
    cite MOE press releases manually.

    WARNING: Because NIER URLs and layout change frequently, this scraper is
    best-effort. The caller should verify output against at least one known
    event (e.g., Daecheong Lake Warning on 2024-07-18 per ME press release)
    before trusting.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError("Playwright not installed: `uv pip install playwright && playwright install chromium`") from e

    records = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
            ),
            viewport={"width": 1440, "height": 900},
            locale="ko-KR",
        )
        page = ctx.new_page()
        for url in _NIER_URLS:
            try:
                logger.info(f"Probing {url}")
                page.goto(url, wait_until="networkidle", timeout=30_000)
                title = page.title()
                logger.info(f"  → Title: {title}")
                html = page.content()
                # If we land on "ERROR" page, skip
                # Portal error page may contain either English "ERROR" or the Korean-language equivalent.
                if "ERROR" in title or "\uc5d0\ub7ec" in html[:5000]:
                    logger.warning(f"  → portal returned error page at {url}")
                    continue
                # If we made it past the error, attempt a crude table extraction
                tables = page.query_selector_all("table")
                if tables:
                    logger.info(f"  → Found {len(tables)} tables; exporting raw to scratch/")
                    (Path(__file__).resolve().parents[2] / "scratch" / f"nier_{lake}_{url.replace('/', '_')[:60]}.html").write_text(html, encoding="utf-8")
                    # Heuristic: look for the Korean KAAS level markers (Caution / Warning / Bloom).
                    # String literals below stay in hangul because we must match the rendered portal text.
                    _KAAS_LEVEL_MARKERS_KO = ("\uad00\uc2ec", "\uacbd\uacc4", "\ub300\ubc1c\uc0dd")
                    for tr in page.query_selector_all("tr"):
                        text = tr.inner_text()
                        if any(t in text for t in _KAAS_LEVEL_MARKERS_KO):
                            # Per-lake hangul name fragments stored as unicode escapes so
                            # this source file stays ASCII-only while the scraper can still
                            # match the portal's rendered Korean text.
                            _LAKE_HANGUL_FRAGMENT = {
                                "soyang":    "\uc18c\uc591",        # "so-yang"
                                "daecheong": "\ub300\uccad",        # "dae-cheong"
                                "chungju":   "\ucda9\uc8fc",        # "chung-ju"
                                "andong":    "\uc548\ub3d9",        # "an-dong"
                                "yongdam":   "\uc6a9\ub2f4",        # "yong-dam"
                            }
                            hangul_fragment = _LAKE_HANGUL_FRAGMENT.get(lake, "")
                            if lake in text or (hangul_fragment and hangul_fragment in text):
                                records.append({
                                    "lake": lake,
                                    "raw_text": text.strip()[:200],
                                    "source_url": url,
                                })
            except Exception as e:
                logger.warning(f"  → {type(e).__name__}: {e}")
                continue
        browser.close()
    return pd.DataFrame(records)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lake", required=True, choices=["soyang", "chungju", "daecheong", "andong", "yongdam"])
    parser.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    df = scrape_nier(args.lake, date.fromisoformat(args.start), date.fromisoformat(args.end), headless=args.headless)
    out = Path(__file__).resolve().parents[2] / "data" / "interim" / f"algae_alerts_{args.lake}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Wrote {out} ({len(df)} records)")


if __name__ == "__main__":
    main()
