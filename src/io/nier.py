"""NIER Water Environment Information System -- water-quality OpenAPI loader.

Endpoint (verified live 2026-04-14 after data.go.kr dataset 15118794
subscription approval, PI confirmation):

    http://apis.data.go.kr/1480523/WaterQualityService/getWaterMeasuringList

Operations exposed by the service (this module uses the first):

  1. getWaterMeasuringList         -- per-station discrete water-quality measurements
  2. getSgisDrinkWaterList         -- public drinking-water facilities
  3. getRealTimeWaterQualityList   -- automated real-time gauges
  4. getRadioActiveMaterList       -- radioactive materials network
  5. getWaterMeasuringListMavg     -- monthly-averaged water-quality

Authentication: a single data.go.kr ServiceKey authorises every endpoint
that the underlying account is subscribed to. The decoded form is stored
in ``~/.mas/datagokr_keys.json`` (see :func:`load_service_key`); the API
requires the URL-encoded form on the wire.

Response field map (subset):

    PT_NO      -- station code (primary key for tier-A discovery)
    PT_NM      -- station name (Korean glyphs)
    ADDR       -- station address (Korean glyphs)
    LAT_DGR/MIN/SEC, LON_DGR/MIN/SEC -- station coordinates (DMS)
    WMCYMD     -- measurement date (YYYY.MM.DD)
    WMYR / WMOD / WMWK -- measurement year / month / week-within-month
    ITEM_DOC   -- dissolved oxygen (mg/L)
    ITEM_TN    -- total nitrogen (mg/L)
    ITEM_TP    -- total phosphorus (mg/L)
    ITEM_CLOA  -- chlorophyll-a (mg/L; reservoir-monitoring stations only)
    ITEM_TEMP  -- water temperature (degC)
    ITEM_PH    -- pH
    ITEM_BOD / ITEM_COD / ITEM_TOC -- BOD / COD / TOC (mg/L)
    ITEM_EC    -- electrical conductivity (uS/cm)
    ITEM_SS    -- suspended solids (mg/L)
"""
from __future__ import annotations

import json
import logging
import urllib.parse
from datetime import date
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests

logger = logging.getLogger("cyanokr.io.nier")

ENDPOINT = "http://apis.data.go.kr/1480523/WaterQualityService/getWaterMeasuringList"
DEFAULT_KEYFILE = Path.home() / ".mas" / "datagokr_keys.json"

# Canonical column order for downstream callers (GLM/AED2 calibration consumers).
# ITEM_CLOA in the NIER OpenAPI is reported in micrograms-per-litre (despite some
# data.go.kr metadata that mis-labels the column as "mg/L"). 1 ug/L = 1 mg/m^3,
# so chla_mg_m3 receives the raw value with no scaling. Verified 2026-04-14
# against Daecheongdam-1 (3008B40) Jun-Sep 2023 -- raw values 4-25 are typical
# Caution-band chl-a, whereas a literal mg/L reading would be physically
# impossible (4-25 mg/L = 4,000-25,000 mg/m^3, far beyond Bloom).
NUMERIC_FIELDS_BY_NAME = {
    "do_mg_l":    "ITEM_DOC",
    "tn_mg_l":    "ITEM_TN",
    "tp_mg_l":    "ITEM_TP",
    "chla_mg_m3": "ITEM_CLOA",
    "temp_c":     "ITEM_TEMP",
    "ph":         "ITEM_PH",
    "bod_mg_l":   "ITEM_BOD",
    "cod_mg_l":   "ITEM_COD",
    "toc_mg_l":   "ITEM_TOC",
    "ec_us_cm":   "ITEM_EC",
    "ss_mg_l":    "ITEM_SS",
}


def load_service_key(keyfile: Path = DEFAULT_KEYFILE) -> str:
    """Read the data.go.kr ServiceKey (decoded form) from the canonical file."""
    if not keyfile.exists():
        raise FileNotFoundError(
            f"data.go.kr ServiceKey file missing at {keyfile}. "
            f"Run the PI's 'data.go.kr 활용신청' first."
        )
    with keyfile.open() as fh:
        payload = json.load(fh)
    key = payload.get("decoded") or payload.get("encoded")
    if not key:
        raise KeyError(f"{keyfile} has no 'decoded' or 'encoded' ServiceKey field")
    return key


def _to_float(raw) -> float | None:
    if raw is None:
        return None
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _dms_to_decimal(dgr, minute, sec) -> float | None:
    if dgr is None or minute is None or sec is None:
        return None
    return float(dgr) + float(minute) / 60.0 + float(sec) / 3600.0


def _normalise_record(item: dict) -> dict:
    """Convert one NIER API row into the CyanoKR canonical schema."""
    out: dict = {
        "station_code":  item.get("PT_NO"),
        "station_name":  item.get("PT_NM"),
        "address":       item.get("ADDR"),
        "org_name":      item.get("ORG_NM"),
        "date":          item.get("WMCYMD"),    # YYYY.MM.DD
        "year":          _to_float(item.get("WMYR")),
        "month":         _to_float(item.get("WMOD")),
        "week_in_month": item.get("WMWK"),
        "depth_m":       _to_float(item.get("WMDEP")),  # 0/1 m at surface; 45/90 at deep for dam-axis profiles
        "lat_wgs84":     _dms_to_decimal(item.get("LAT_DGR"), item.get("LAT_MIN"), item.get("LAT_SEC")),
        "lon_wgs84":     _dms_to_decimal(item.get("LON_DGR"), item.get("LON_MIN"), item.get("LON_SEC")),
    }
    for canonical, item_key in NUMERIC_FIELDS_BY_NAME.items():
        out[canonical] = _to_float(item.get(item_key))
    # ITEM_CLOA is ug/L (== mg/m^3); no scaling needed.
    return out


def fetch_water_quality(
    station_code: str | None = None,
    start: date | None = None,
    end: date | None = None,
    service_key: str | None = None,
    *,
    pt_no_list: Iterable[str] | None = None,
    wmyr_list: Iterable[int] | None = None,
    wmod_list: Iterable[int] | None = None,
    rows_per_page: int = 100,
    max_pages: int = 50,
    timeout: int = 30,
) -> pd.DataFrame:
    """Fetch NIER water-quality measurements.

    Two ways to call:

    * Single-station legacy: ``fetch_water_quality(station_code, start, end, service_key)``.
      Used by the W2 dry-run smoke and any v0.4-era call sites.

    * Native: pass ``pt_no_list`` / ``wmyr_list`` / ``wmod_list`` directly,
      forwarded to the API as ``ptNoList`` / ``wmyrList`` / ``wmodList``.

    Returns a pandas DataFrame in the CyanoKR canonical schema (see
    :data:`NUMERIC_FIELDS_BY_NAME`). Empty DataFrame on no matches.
    """
    if service_key is None:
        service_key = load_service_key()

    if station_code is not None:
        pt_no_list = [station_code]
    if start is not None and end is not None and wmyr_list is None:
        wmyr_list = list(range(start.year, end.year + 1))

    base_params: dict[str, str] = {
        "serviceKey": urllib.parse.quote(service_key, safe=""),
        "resultType": "json",
        "numOfRows":  str(rows_per_page),
    }
    if pt_no_list:
        base_params["ptNoList"] = ",".join(pt_no_list)
    if wmyr_list:
        base_params["wmyrList"] = ",".join(str(y) for y in wmyr_list)
    if wmod_list:
        base_params["wmodList"] = ",".join(f"{m:02d}" for m in wmod_list)

    rows: list[dict] = []
    for page in range(1, max_pages + 1):
        params = dict(base_params, pageNo=str(page))
        url = ENDPOINT + "?" + "&".join(f"{k}={v}" for k, v in params.items())
        try:
            resp = requests.get(url, timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            logger.error("NIER API call failed (page %d): %s", page, exc)
            break

        envelope = payload.get("getWaterMeasuringList", {})
        header = envelope.get("header", {})
        if header.get("code") not in (None, "00"):
            logger.error("NIER API returned non-success header: %s", header)
            break
        items = envelope.get("item", [])
        if isinstance(items, dict):
            items = [items]
        if not items:
            break
        for it in items:
            rows.append(_normalise_record(it))
        if len(items) < rows_per_page:
            break

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    if start is not None or end is not None:
        df["_date_obj"] = pd.to_datetime(df["date"], format="%Y.%m.%d", errors="coerce")
        if start is not None:
            df = df[df["_date_obj"] >= pd.Timestamp(start)]
        if end is not None:
            df = df[df["_date_obj"] <= pd.Timestamp(end)]
        df = df.drop(columns=["_date_obj"])
    return df.reset_index(drop=True)


def discover_stations_by_address(
    keyword: str,
    *,
    wmyr_list: Iterable[int] = (2023,),
    rows_per_page: int = 100,
    max_pages: int = 200,
    service_key: str | None = None,
    timeout: int = 30,
) -> pd.DataFrame:
    """Iterate the API and return distinct stations whose ``ADDR`` or ``PT_NM`` contains ``keyword``.

    Used to map Tier A reservoir names (소양, 충주, 대청, 안동, 용담) to the
    ``PT_NO`` codes used for measurement queries. The API does not provide a
    geographic-bbox filter, so we scan one calendar year and post-filter.
    """
    if service_key is None:
        service_key = load_service_key()
    base_params: dict[str, str] = {
        "serviceKey": urllib.parse.quote(service_key, safe=""),
        "resultType": "json",
        "numOfRows":  str(rows_per_page),
        "wmyrList":   ",".join(str(y) for y in wmyr_list),
    }
    seen: dict[str, dict] = {}
    for page in range(1, max_pages + 1):
        params = dict(base_params, pageNo=str(page))
        url = ENDPOINT + "?" + "&".join(f"{k}={v}" for k, v in params.items())
        try:
            resp = requests.get(url, timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            logger.error("NIER station scan failed (page %d): %s", page, exc)
            break
        items = payload.get("getWaterMeasuringList", {}).get("item", [])
        if isinstance(items, dict):
            items = [items]
        if not items:
            break
        for it in items:
            addr = it.get("ADDR") or ""
            name = it.get("PT_NM") or ""
            if keyword in addr or keyword in name:
                code = it.get("PT_NO")
                if code and code not in seen:
                    seen[code] = {
                        "station_code": code,
                        "station_name": name,
                        "address": addr,
                        "lat_wgs84": _dms_to_decimal(it.get("LAT_DGR"), it.get("LAT_MIN"), it.get("LAT_SEC")),
                        "lon_wgs84": _dms_to_decimal(it.get("LON_DGR"), it.get("LON_MIN"), it.get("LON_SEC")),
                        "org_name": it.get("ORG_NM"),
                    }
        if len(items) < rows_per_page:
            break
    return pd.DataFrame.from_records(list(seen.values()))


# Backward-compatibility alias kept for the W2 dry-run notebook + legacy importers.
TIER_A_NIER_STATIONS: dict[str, list[tuple[str, str | None]]] = {}
