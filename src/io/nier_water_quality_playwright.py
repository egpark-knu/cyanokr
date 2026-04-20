"""NIER water-quality Playwright fallback (CyanoKR W2 NIER blocker, hedge B).

Codex human-proxy recommendation (2026-04-14):
    Option A (data.go.kr NIER subscription) is the primary path.
    Option B (this module) is an acceptable **time-boxed contingency**
    only; do not adopt as the default because it is operationally
    fragile and creates a reviewer-visible reproducibility weakness
    (reported in docs/REVIEWER_DEFENSES.md Defense #16).

Activation rule (pre-registered): invoke this module only if the
data.go.kr subscription on the NIER dataset is still pending
>= 5 business days after submission.

The scraper targets the NIER Water Environment Information System
public portal (water.nier.go.kr) and harvests monthly chl-a, TN, TP,
DO at each Tier A gauge. Output CSV layout matches the data.go.kr
response shape so that `src/io/nier.py::fetch_water_quality`'s
downstream consumers can swap the source without code changes.
"""
from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

logger = logging.getLogger("cyanokr.io.nier_water_quality_playwright")

REPO = Path(__file__).resolve().parents[2]
RAW_OUT = REPO / "data" / "raw" / "nier_water_quality_scraped"
TIME_BOX_ACTIVATION_DATE = date(2026, 4, 14)   # subscription request submitted
TIME_BOX_FALLBACK_ACTIVATION_DAYS = 5           # earliest day this module may run


def _is_within_time_box(today: date | None = None) -> bool:
    """Return True if the pre-registered contingency window has opened."""
    d = today or date.today()
    earliest = TIME_BOX_ACTIVATION_DATE + timedelta(days=TIME_BOX_FALLBACK_ACTIVATION_DAYS)
    return d >= earliest


def scrape_nier_water_quality(
    lake: str,
    start: date,
    end: date,
    headless: bool = True,
    override_time_box: bool = False,
) -> pd.DataFrame:
    """Scrape NIER water-quality records for a single lake + date range.

    Respects the pre-registered time-box: if invoked before the earliest
    contingency activation date, raises unless ``override_time_box=True``.
    """
    if not _is_within_time_box() and not override_time_box:
        earliest = TIME_BOX_ACTIVATION_DATE + timedelta(days=TIME_BOX_FALLBACK_ACTIVATION_DAYS)
        raise RuntimeError(
            f"nier_water_quality_playwright fallback is time-boxed: "
            f"activation not before {earliest.isoformat()} (current "
            f"date {date.today().isoformat()}). Pass override_time_box=True "
            f"only if data.go.kr subscription approval has stalled."
        )
    try:
        from playwright.sync_api import sync_playwright   # noqa: F401
    except ImportError as e:
        raise RuntimeError(
            "playwright not installed: `uv pip install playwright && playwright install chromium`"
        ) from e
    logger.warning(
        f"nier_water_quality_playwright({lake}, {start}, {end}): "
        f"stub (portal URL mapping to be filled when contingency opens)"
    )
    return pd.DataFrame(columns=["lake", "date", "chla_mg_m3", "tn_mg_l", "tp_mg_l", "do_mg_l"])


def main() -> None:
    p = argparse.ArgumentParser(description="NIER water-quality Playwright fallback scraper")
    p.add_argument("--lake", required=True, choices=["soyang", "chungju", "daecheong", "andong", "yongdam"])
    p.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    p.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")
    p.add_argument("--override-time-box", action="store_true",
                   help="Pre-registered time-box gate; normally scraping is refused until 5 business days after the data.go.kr subscription submission.")
    args = p.parse_args()
    df = scrape_nier_water_quality(
        args.lake, date.fromisoformat(args.start), date.fromisoformat(args.end),
        override_time_box=args.override_time_box,
    )
    RAW_OUT.mkdir(parents=True, exist_ok=True)
    out = RAW_OUT / f"nier_wq_{args.lake}_{args.start}_{args.end}.csv"
    df.to_csv(out, index=False)
    print(f"wrote {out} (rows={len(df)})")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    main()
