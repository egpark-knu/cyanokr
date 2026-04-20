"""K-water Mydam & Water Resources Information System scraper.

Primary source: https://www.water.or.kr/ (official K-water public API / portal)
Secondary: WAMIS http://www.wamis.go.kr for historical flow / stage / quality.

Because not all data.go.kr keys are guaranteed, this module offers two paths:
  - with_key: requires data.go.kr Encoding/Decoding key (if available)
  - public:   scrapes/public endpoints (no auth)

For reservoir operations (daily storage / inflow / outflow), the WAMIS
endpoints are public JSON and sufficient. We map by K-water dam code.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd
import requests

logger = logging.getLogger("cyanokr.io.kwater")


# K-water multi-purpose dam codes (WAMIS damcd, 7-digit form) -- Tier A
# Source: WAMIS public list at http://www.wamis.go.kr:8080/wamis/openapi/wkd/mn_dammain
# Verified keyless against the `mn_dtdata` endpoint 2026-04-14 (e.g. Soyang
# damcd=1012110 returned 1 095 daily rows with rwl/iqty/tdqty/rf fields).
TIER_A_DAMCD = {
    "soyang":    "1012110",  # Soyang multi-purpose dam, Han river basin
    "chungju":   "1003110",  # Chungju multi-purpose dam, Han river basin
    "daecheong": "3008110",  # Daecheong multi-purpose dam, Geum river basin
    "andong":    "2001110",  # Andong multi-purpose dam, Nakdong river basin
    "yongdam":   "3001110",  # Yongdam multi-purpose dam, Geum river basin
}


# WAMIS public API (no auth key required)
_WAMIS_DAM_OPS_URL = "http://www.wamis.go.kr:8080/wamis/openapi/wkd/mn_dtdata"
# Fields: stdt(YYYYMMDD), eddt, damcd
# Response JSON: {list: [{ymd, rf, iqty, tdqty, sfw, ...}, ...]}


@dataclass
class DamOps:
    date: date
    inflow_m3s: float | None       # inflow (m^3/s)
    outflow_m3s: float | None      # total outflow (m^3/s)
    storage_Mm3: float | None      # reservoir storage (Mm^3)
    level_m: float | None          # water level (m EL)
    rainfall_mm: float | None      # daily basin rainfall (mm)


def fetch_dam_ops_wamis(
    damcd: str,
    start: date,
    end: date,
    timeout: int = 30,
) -> pd.DataFrame:
    """Fetch daily dam operations from WAMIS public JSON API.

    Parameters
    ----------
    damcd : str
        K-water dam code (e.g., '1012' = Soyang).
    start, end : date
        Start/end dates (inclusive).
    timeout : int
        HTTP timeout.

    Returns
    -------
    DataFrame with columns ``date, inflow_m3s, outflow_m3s, storage_Mm3, level_m, rainfall_mm``.
    """
    params = {
        "damcd": damcd,
        "stdt": start.strftime("%Y%m%d"),
        "eddt": end.strftime("%Y%m%d"),
        "output": "json",
    }
    logger.info(f"WAMIS fetch: damcd={damcd}, {start} → {end}")
    resp = requests.get(_WAMIS_DAM_OPS_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    # WAMIS sometimes returns HTML error; try robust JSON parse
    try:
        data = resp.json()
    except json.JSONDecodeError:
        logger.warning(f"WAMIS returned non-JSON (len={len(resp.text)})")
        return pd.DataFrame()
    items = data.get("list", [])
    if not items:
        logger.warning(f"WAMIS empty response for damcd={damcd}")
        return pd.DataFrame()

    def _f(v):
        """Parse WAMIS string/float field to float or None."""
        if v in ("", None, "-"):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    # WAMIS field names verified live 2026-04-14:
    #   obsymd YYYYMMDD | rwl water level (m EL) | iqty inflow (m3/s)
    #   tdqty total discharge (m3/s) | rf basin rainfall (mm)
    # Storage (Mm3) is not in this endpoint; downstream consumers should
    # derive it from the H-A-V table if needed.
    # NOTE: WAMIS ignores the ``stdt`` / ``eddt`` query parameters and always
    # returns the trailing 1,095-day default window. We post-filter here.
    rows = []
    for it in items:
        ymd = it.get("obsymd") or it.get("ymd") or ""
        if len(ymd) != 8:
            continue
        rows.append(
            {
                "date": datetime.strptime(ymd, "%Y%m%d").date(),
                "inflow_m3s": _f(it.get("iqty")),
                "outflow_m3s": _f(it.get("tdqty")),
                "storage_Mm3": _f(it.get("sfw")),  # not present in current API; left for forward-compat
                "level_m": _f(it.get("rwl") or it.get("swl")),
                "rainfall_mm": _f(it.get("rf")),
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    # Post-filter to the requested window (WAMIS ignores stdt/eddt server-side).
    df = df[(df["date"] >= pd.Timestamp(start)) & (df["date"] <= pd.Timestamp(end))]
    return df.sort_values("date").reset_index(drop=True)


def fetch_tier_a(
    lake: str,
    start: date,
    end: date,
) -> pd.DataFrame:
    """Convenience wrapper keyed by Tier A lake name."""
    damcd = TIER_A_DAMCD.get(lake.lower())
    if not damcd:
        raise ValueError(f"Unknown Tier A lake: {lake}")
    return fetch_dam_ops_wamis(damcd, start, end)


# ------------------------------------------------------------------
# data.go.kr K-water multi-purpose dam operations information (API key required)
# Service: https://www.data.go.kr/data/15099049/openapi.do
# ------------------------------------------------------------------

_KWATER_OPS_URL = "https://api.data.go.kr/openapi/multi-purpose-dam-operation-service/getWaterOperationInfo"


def fetch_dam_ops_datagokr(
    damcd: str,
    start: date,
    end: date,
    service_key: str,
    timeout: int = 30,
) -> pd.DataFrame:
    """Fetch from the data.go.kr K-water multi-purpose dam operations API.

    Requires ``service_key`` from https://www.data.go.kr (provided by teammate).
    TIER_A_DAMCD uses full K-water dam code (e.g., '1012110' Soyang).
    """
    params = {
        "serviceKey": service_key,
        "damCode": damcd,
        "startDate": start.strftime("%Y%m%d"),
        "endDate": end.strftime("%Y%m%d"),
        "dataType": "JSON",
        "numOfRows": 1000,
        "pageNo": 1,
    }
    logger.info(f"data.go.kr K-water ops fetch: damcd={damcd}, {start} → {end}")
    try:
        resp = requests.get(_KWATER_OPS_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error(f"K-water API call failed: {e}")
        return pd.DataFrame()

    items = (
        data.get("response", {})
        .get("body", {})
        .get("items", {})
        .get("item", [])
    )
    if not items:
        return pd.DataFrame()

    rows = []
    for it in items:
        rows.append(
            {
                "date": pd.to_datetime(it.get("ymd"), format="%Y%m%d"),
                "inflow_m3s": it.get("inflow"),
                "outflow_m3s": it.get("outflow"),
                "storage_Mm3": it.get("storage"),
                "level_m": it.get("waterLevel"),
                "rainfall_mm": it.get("rainfall"),
            }
        )
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


# Map short names → full damcd for data.go.kr
TIER_A_DAMCD_FULL = {
    "soyang": "1012110",
    "chungju": "1003110",
    "daecheong": "3008110",
    "andong": "2001110",
    "yongdam": "3001110",
}


def load_service_key(name: str = "kwater_dam_ops") -> str | None:
    """Load a data.go.kr service key from ~/.mas/datagokr_keys.json.

    Supports two layouts:

      * Per-endpoint (legacy): ``{"kwater_dam_ops": {"dec": "..."}}`` -- the
        ``name`` argument selects the endpoint entry.
      * Single-account (current; verified 2026-04-14): a flat
        ``{"decoded": "...", "encoded": "..."}`` block. The same key authorises
        every endpoint that the underlying account is subscribed to (Forest
        Service + K-water + NIER), so the ``name`` argument is ignored when
        the flat layout is detected.
    """
    try:
        keys_path = Path.home() / ".mas" / "datagokr_keys.json"
        if not keys_path.exists():
            return None
        data = json.loads(keys_path.read_text())
        # Single-account flat layout takes priority.
        if isinstance(data, dict) and ("decoded" in data or "encoded" in data):
            return data.get("decoded") or data.get("encoded")
        # Legacy per-endpoint layout.
        entry = data.get(name)
        if not entry:
            return None
        return entry.get("dec") or entry.get("decoding") or entry.get("key")
    except Exception as e:
        logger.warning(f"Could not load data.go.kr key '{name}': {e}")
        return None
