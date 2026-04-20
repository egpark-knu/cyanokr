"""Korean Algae Alert System (KAAS) historical data harvester
(algae.go.kr or mirror portals).

Fetches historical level transitions (Caution / Warning / Bloom) for the
Tier A lakes. These serve as **ground truth labels** for evaluating the
agent's predicted alert levels.

Implementation priority:
  1. Scrape NIER Water Environment Information System algae alert archive
  2. Scrape ME press releases (as a Warning / Bloom event corroboration source)

Output: DataFrame[lake, date_from, date_to, level, source]
"""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import pandas as pd

logger = logging.getLogger("cyanokr.io.algae_alert")


# Historical alerts structured cache. Populated either from web scrape or
# manual curation from ME press releases. Below is a *minimal seed* --
# these values were documented in Korean media for well-known events;
# MUST be verified against primary sources before paper submission.
# Marked with source URL placeholders to be filled.
ALERT_SEED_2018_2024 = [
    # Nakdong-basin lakes frequently trigger Caution / Warning events
    # Note: these are reservoir-specific, not weir-specific
    # Format: (lake, date_from, date_to, level, source)
    # TODO: scrape algae.go.kr + cross-check NIER reports
    # This is a stub -- do not use for paper without verification
]


def load_seed() -> pd.DataFrame:
    """Return the seed alert records. CAUTION: placeholder; verify before use."""
    if not ALERT_SEED_2018_2024:
        return pd.DataFrame(columns=["lake", "date_from", "date_to", "level", "source"])
    df = pd.DataFrame(
        ALERT_SEED_2018_2024, columns=["lake", "date_from", "date_to", "level", "source"]
    )
    df["date_from"] = pd.to_datetime(df["date_from"])
    df["date_to"] = pd.to_datetime(df["date_to"])
    return df


def fetch_from_nier_archive(lake: str, start: date, end: date) -> pd.DataFrame:
    """Stub: scrape algae-alert archive from the NIER Water Environment
    Information System.

    Target URL pattern (verified 2026-04-14):
       https://water.nier.go.kr/front/waterEasy/searchEzEnvironAlert.do
    To implement: Playwright or BeautifulSoup session with date range + lake filter.
    """
    logger.warning(f"fetch_from_nier_archive({lake}): stub -- implement scraper")
    return pd.DataFrame(columns=["lake", "date_from", "date_to", "level", "source"])
