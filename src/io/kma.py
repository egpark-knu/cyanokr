"""KMA (Korea Meteorological Administration) ASOS hourly loader.

Ground-truth cross-check for the ERA5 reanalysis met-forcing (see
``src.io.era5``). The paper's claim is that meteorology is fixed to
observation-driven ERA5 + ASOS and never tuned post-hoc; this module
pulls the ASOS side of that claim.

Endpoint: KMA Open API Hub (<https://apihub.kma.go.kr>) -- free
registration, no subscription fee, key issued per-user and not per-
endpoint. The key is stored at ``~/.mas/kma_apihub_key.txt`` (one line,
no whitespace).

We target ASOS rather than the denser AWS network because:

  * ASOS stations are hand-maintained (higher homogeneity).
  * ASOS carries continuous long-term records back to the 1960s-1990s;
    AWS is younger and noisier.
  * The paper's §3.2 cross-check is primary-source comparison, not
    dense-grid interpolation; one reliable point per dam is sufficient.

Nearest ASOS station per Tier A dam (verified against the KMA station
master list):

    soyang    -> Chuncheon (101)
    chungju   -> Chungju   (127)
    daecheong -> Cheongju  (131)
    andong    -> Andong    (136)
    yongdam   -> Jangsu    (248)
"""
from __future__ import annotations

import io
import logging
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import requests

logger = logging.getLogger("cyanokr.io.kma")

# KMA Open API Hub ASOS hourly endpoint. ``kma_sfctm3.php`` is the
# *range* hourly endpoint (24 rows per station per day); its sibling
# ``kma_sfctm2.php`` returns only a single timestamp and is unsuitable
# for time-series fetches. Verified live 2026-04-14.
_ENDPOINT = "https://apihub.kma.go.kr/api/typ01/url/kma_sfctm3.php"
_DEFAULT_KEYFILE = Path.home() / ".mas" / "kma_apihub_key.txt"

# Tier A dam -> nearest ASOS stn_id mapping (verified 2026-04-14 against
# the KMA station master list at https://apihub.kma.go.kr/doc).
TIER_A_ASOS_STATION: dict[str, int] = {
    "soyang":    101,  # Chuncheon
    "chungju":   127,  # Chungju
    "daecheong": 131,  # Cheongju (Daejeon ASOS 133 is an alternative)
    "andong":    136,  # Andong
    "yongdam":   248,  # Jangsu (Jeonju 146 is an alternative)
}


def load_api_key(keyfile: Path = _DEFAULT_KEYFILE) -> str:
    """Read the KMA APIHub key from ``~/.mas/kma_apihub_key.txt``."""
    if not keyfile.exists():
        raise FileNotFoundError(
            f"KMA APIHub key file missing at {keyfile}. "
            f"Register at https://apihub.kma.go.kr and save the key on "
            f"one line to that path (chmod 600)."
        )
    return keyfile.read_text().strip()


def _fmt_yyyymmddhh(d: date, hour: int) -> str:
    return f"{d.year:04d}{d.month:02d}{d.day:02d}{hour:02d}00"


def fetch_asos_hourly(
    stn_id: int,
    start: date,
    end: date,
    api_key: str | None = None,
    timeout: int = 60,
) -> pd.DataFrame:
    """Fetch ASOS hourly observations for ``stn_id`` over ``[start, end]``.

    Returns a DataFrame with one row per hour and the CyanoKR canonical
    columns:

        time         -- pandas Timestamp (hourly)
        stn_id       -- int
        temp_c       -- 2 m air temperature, degrees C
        dewpoint_c   -- 2 m dewpoint, degrees C
        rh_pct       -- relative humidity, %
        wind_dir_deg -- wind direction, degrees
        wind_m_s     -- wind speed, m/s
        rain_mm      -- precipitation, mm/hour
        pressure_hPa -- station pressure (PA), hPa

    ``apihub.kma.go.kr`` returns fixed-width ASCII with a commented header;
    ``disp=1`` requests the display-friendly form. Solar radiation is
    available on a subset of ASOS stations but not on Chuncheon (101) and
    is therefore not included in the canonical schema (callers can pull
    it separately via the kma_sfcdd3 daily endpoint if needed).
    """
    if api_key is None:
        api_key = load_api_key()

    params = {
        "tm1":    _fmt_yyyymmddhh(start, 0),
        "tm2":    _fmt_yyyymmddhh(end, 23),
        "stn":    stn_id,
        "help":   0,
        "disp":   1,
        "authKey": api_key,
    }
    resp = requests.get(_ENDPOINT, params=params, timeout=timeout)
    resp.raise_for_status()
    text = resp.text
    # The APIHub wraps the CSV with ``#START7777`` / ``#7777END`` markers
    # plus a header that begins with ``#``. We strip any line starting
    # with ``#`` and then parse whitespace-separated columns.
    body_lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    if not body_lines:
        logger.warning("KMA ASOS empty response for stn_id=%s %s..%s", stn_id, start, end)
        return pd.DataFrame(columns=["time", "stn_id", "temp_c", "rh_pct", "wind_m_s", "rain_mm", "pressure_hPa", "sw_w_m2"])

    # Typ01 kma_sfctm3 (range hourly) column order, verified live
    # 2026-04-14 against stn 101 (Chuncheon) 2024-08-01..03:
    #   0 YYMMDDHHMI
    #   1 STN
    #   2 WD      -- wind direction (deg)
    #   3 WS      -- wind speed (m/s)
    #   4-6 GST_WD/GST_WS/GST_TM (gust triple)
    #   7 PA      -- local station pressure (hPa)
    #   8 PS      -- sea-level pressure (hPa)
    #   9 PT      -- pressure tendency code
    #   10 PR     -- pressure change
    #   11 TA     -- 2 m air temperature (degC)
    #   12 TD     -- 2 m dewpoint (degC)
    #   13 HM     -- relative humidity (%)
    #   14 PV     -- vapour pressure
    #   15-18 RN  -- rainfall at 4 accumulation windows (mm)
    # Missing-value sentinels: -9, -9.0, -99, -99.0, ...
    rows: list[dict] = []
    for ln in body_lines:
        parts = ln.split()
        if len(parts) < 14:
            continue
        try:
            ts = datetime.strptime(parts[0], "%Y%m%d%H%M")
        except ValueError:
            continue

        def _f(s: str) -> float | None:
            if s in ("", "-", "-9", "-9.0", "-99", "-99.0", "-99.9", "-999", "-999.0", "-9999.0"):
                return None
            try:
                v = float(s)
            except ValueError:
                return None
            if v in (-9.0, -99.0, -99.9, -999.0, -9999.0):
                return None
            return v

        rows.append({
            "time":         ts,
            "stn_id":       int(parts[1]),
            "wind_dir_deg": _f(parts[2]),
            "wind_m_s":     _f(parts[3]),
            "pressure_hPa": _f(parts[7]),
            "temp_c":       _f(parts[11]),
            "dewpoint_c":   _f(parts[12]),
            "rh_pct":       _f(parts[13]),
            "rain_mm":      _f(parts[15]) if len(parts) > 15 else None,
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["time"] = pd.to_datetime(df["time"])
    df = df.sort_values("time").reset_index(drop=True)
    # apihub returns the whole request window; defensively trim.
    df = df[(df["time"] >= pd.Timestamp(start)) & (df["time"] <= pd.Timestamp(end) + pd.Timedelta(hours=23, minutes=59))]
    return df.reset_index(drop=True)


def fetch_asos_for_lake(lake: str, start: date, end: date) -> pd.DataFrame:
    """Convenience wrapper: map Tier A lake name to its nearest ASOS station."""
    stn_id = TIER_A_ASOS_STATION.get(lake)
    if stn_id is None:
        raise KeyError(f"unknown Tier A lake '{lake}'; expected one of {sorted(TIER_A_ASOS_STATION)}")
    return fetch_asos_hourly(stn_id, start, end)


def compare_asos_to_era5_met(asos_df: pd.DataFrame, era5_met_csv: Path) -> pd.DataFrame:
    """Align ASOS hourly temperature to an ERA5 daily met.csv for §3.2 cross-check.

    Returns a per-day DataFrame with columns:

        date, asos_temp_c_daily_mean, era5_temp_c_daily_mean, delta_c

    A ``|delta_c|`` that exceeds a few degrees is a strong signal that the
    ERA5 grid-cell is poorly collocated with the reservoir (e.g. a
    neighbouring mountain pixel). The intent is auditability, not bias
    correction; meteorology is never tuned post-hoc (Methods §2.1 step 5).
    """
    if asos_df.empty:
        return pd.DataFrame(columns=["date", "asos_temp_c_daily_mean", "era5_temp_c_daily_mean", "delta_c"])
    asos = asos_df.set_index("time")["temp_c"].resample("1D").mean()
    era5 = pd.read_csv(era5_met_csv, parse_dates=["time"]).set_index("time")["AirTemp"]
    joined = pd.concat([asos.rename("asos"), era5.rename("era5")], axis=1).dropna()
    return pd.DataFrame({
        "date": joined.index.date,
        "asos_temp_c_daily_mean": joined["asos"].values,
        "era5_temp_c_daily_mean": joined["era5"].values,
        "delta_c": (joined["era5"] - joined["asos"]).values,
    })
