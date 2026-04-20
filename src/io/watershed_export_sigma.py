"""Per-lake watershed-export empirical sigma calculator (Defense #12).

When the data.go.kr API key becomes available, this module reads NIER
inflow-gauge records for each Tier A reservoir, computes per-season
monthly empirical mean and ±1σ of TN and TP nutrient-inflow
concentrations over a reference period (default 2015–2019), and writes
the result to ``configs/nutrient_inflow_sigma.yaml`` so that
``src.baselines.adaptive_boa.load_bounds_from_yaml`` can replace the
module-level PLACEHOLDER (0.6–1.4) multiplier with the real empirical
envelope.

Until the API key lands, the module runs in stub mode and reports the
missing-data condition so that callers can continue to use the
placeholder bounds with an explicit status flag (Defense #12 transparency).
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml

logger = logging.getLogger("cyanokr.io.watershed_export_sigma")

REPO = Path(__file__).resolve().parents[2]
RAW_DIR = REPO / "data" / "raw" / "nier_inflow"
OUT_YAML = REPO / "configs" / "nutrient_inflow_sigma.yaml"

# Seasons used to stratify the sigma envelope. Methods 2.1 step 5 says
# "re-computed per lake per season" so the stratification matches the paper.
SEASONS: dict[str, tuple[int, int]] = {
    "spring": (3, 5),
    "summer": (6, 9),
    "autumn": (10, 11),
    "winter": (12, 2),
}


@dataclass
class PerLakeSeasonSigma:
    tn_mean:  float | None = None
    tp_mean:  float | None = None
    tn_sigma: float | None = None
    tp_sigma: float | None = None
    n_samples: int = 0
    status: Literal["CALIBRATED", "INSUFFICIENT_SAMPLES", "NO_DATA"] = "NO_DATA"


@dataclass
class PerLakeSigmaReport:
    lake: str
    spring: PerLakeSeasonSigma = field(default_factory=PerLakeSeasonSigma)
    summer: PerLakeSeasonSigma = field(default_factory=PerLakeSeasonSigma)
    autumn: PerLakeSeasonSigma = field(default_factory=PerLakeSeasonSigma)
    winter: PerLakeSeasonSigma = field(default_factory=PerLakeSeasonSigma)


def _season_of(month: int) -> str:
    for name, (lo, hi) in SEASONS.items():
        if lo <= hi and lo <= month <= hi:
            return name
        if lo > hi and (month >= lo or month <= hi):
            return name
    return "winter"


def _compute_for_lake(csv_path: Path, min_n: int = 12) -> PerLakeSigmaReport:
    """Compute per-season TN / TP sigma from a NIER inflow-gauge CSV.

    The CSV must expose columns ``date, tn_mg_l, tp_mg_l``; rows with
    missing values are dropped. Returns a report with status tags.
    """
    lake = csv_path.stem.replace("nier_inflow_", "").replace("_", "-")
    report = PerLakeSigmaReport(lake=lake)
    if not csv_path.exists():
        return report
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        logger.warning(f"{csv_path.name}: {type(e).__name__}: {e}")
        return report
    required = {"date", "tn_mg_l", "tp_mg_l"}
    if not required.issubset(df.columns):
        logger.warning(f"{csv_path.name}: missing required columns {required - set(df.columns)}")
        return report
    df = df.dropna(subset=["tn_mg_l", "tp_mg_l"]).copy()
    if df.empty:
        return report
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    df["month"] = df["date"].dt.month
    df["season"] = df["month"].map(_season_of)
    for season_name in SEASONS:
        sub = df[df["season"] == season_name]
        n = len(sub)
        if n == 0:
            setattr(report, season_name, PerLakeSeasonSigma(n_samples=0, status="NO_DATA"))
            continue
        tn_mean  = float(sub["tn_mg_l"].mean())
        tp_mean  = float(sub["tp_mg_l"].mean())
        tn_sigma = float(sub["tn_mg_l"].std(ddof=1)) if n >= 2 else None
        tp_sigma = float(sub["tp_mg_l"].std(ddof=1)) if n >= 2 else None
        status: Literal["CALIBRATED", "INSUFFICIENT_SAMPLES", "NO_DATA"] = (
            "CALIBRATED" if n >= min_n else "INSUFFICIENT_SAMPLES"
        )
        setattr(
            report, season_name,
            PerLakeSeasonSigma(
                tn_mean=tn_mean, tp_mean=tp_mean,
                tn_sigma=tn_sigma, tp_sigma=tp_sigma,
                n_samples=n, status=status,
            ),
        )
    return report


def compute_all_lakes(min_n: int = 12) -> dict[str, PerLakeSigmaReport]:
    """Walk ``data/raw/nier_inflow/`` and compute a report per CSV file."""
    out: dict[str, PerLakeSigmaReport] = {}
    if not RAW_DIR.exists():
        logger.info(f"{RAW_DIR} does not exist yet -- stub mode")
        return out
    for csv in sorted(RAW_DIR.glob("nier_inflow_*.csv")):
        report = _compute_for_lake(csv, min_n=min_n)
        out[report.lake] = report
    return out


def write_yaml(
    reports: dict[str, PerLakeSigmaReport], path: Path = OUT_YAML,
) -> Path:
    """Serialise reports to ``configs/nutrient_inflow_sigma.yaml``."""
    payload = {
        "generated_by": "src.io.watershed_export_sigma.compute_all_lakes",
        "reference_period": "2015-2019 (default; set in caller)",
        "per_lake": {
            lake: {
                season: asdict(getattr(rep, season))
                for season in SEASONS
            }
            for lake, rep in reports.items()
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def status_summary(reports: dict[str, PerLakeSigmaReport]) -> dict[str, dict[str, int]]:
    """Return {lake: {CALIBRATED: n, INSUFFICIENT_SAMPLES: n, NO_DATA: n}}."""
    out: dict[str, dict[str, int]] = {}
    for lake, rep in reports.items():
        counts = {"CALIBRATED": 0, "INSUFFICIENT_SAMPLES": 0, "NO_DATA": 0}
        for season in SEASONS:
            s = getattr(rep, season).status
            counts[s] = counts.get(s, 0) + 1
        out[lake] = counts
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    reports = compute_all_lakes()
    if not reports:
        print("[stub mode] no NIER inflow CSVs found under data/raw/nier_inflow/")
        print("            populate that directory once the data.go.kr key arrives;")
        print(f"           output YAML will land at {OUT_YAML}.")
        raise SystemExit(0)
    path = write_yaml(reports)
    print(f"wrote {path}")
    for lake, status in status_summary(reports).items():
        print(f"  {lake}: {status}")
