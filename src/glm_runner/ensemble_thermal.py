"""Ensemble-mode thermal-skill harness for deep GLM-non-deterministic lakes.

v0.9.5e root-caused the Daecheong/Andong T_surf non-determinism to the
bundled glmpy libgomp build: floating-point reduction order in GLM's
thermal solver is thread-ordering-sensitive, and even with
``OMP_NUM_THREADS=1`` the remaining numerical sensitivity produces a
small-discrete cluster of outcomes on steep-thermocline deep reservoirs.

Paper narrative (Methods §2.1 step 7 + Defense #8) already prescribes an
N-member ensemble posterior for agent decisions, so the pragmatic
response is to report the THERMAL skill over N runs rather than relying
on a single draw. This module runs ``run_glm_for_lake`` N times in
fresh subprocesses, aggregates the N surface-T time series, and scores
mean + CI against satellite LST.

Usage:
    python -m src.glm_runner.ensemble_thermal daecheong 2024-06-01 2024-09-30 --n 30
"""
from __future__ import annotations

import argparse
import json
import logging
import statistics
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

logger = logging.getLogger("cyanokr.glm_runner.ensemble_thermal")
REPO_ROOT = Path(__file__).resolve().parents[2]

_LAKE_LATLON = {
    "soyang":    (37.9493, 127.8169),
    "chungju":   (36.9931, 128.0017),
    "daecheong": (36.4850, 127.4792),
    "andong":    (36.5748, 128.7828),
    "yongdam":   (35.9439, 127.5339),
}


def _single_run_subprocess(lake: str, start: date, stop: date, run_id: int) -> pd.DataFrame | None:
    """Run GLM in a fresh Python subprocess; return the daily surface-T DataFrame or None on failure."""
    code = f"""
import json, sys
from datetime import date
from src.glm_runner.wrapper import run_glm_for_lake
from src.analysis.thermal_validation import _extract_glm_surface_t_daily
try:
    r = run_glm_for_lake({lake!r}, date.fromisoformat({start.isoformat()!r}), date.fromisoformat({stop.isoformat()!r}))
    df = _extract_glm_surface_t_daily(r.output_nc)
    print('__JSON_START__')
    print(json.dumps({{'dates': [d.strftime('%Y-%m-%d') for d in df['date']], 'glm_surf_c': df['glm_t_c'].tolist()}}))
    print('__JSON_END__')
except Exception as e:
    print(f'ERR: {{e}}', file=sys.stderr)
    sys.exit(1)
"""
    cp = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=300,
    )
    if cp.returncode != 0:
        logger.warning("run %d failed: %s", run_id, cp.stderr[-500:])
        return None
    try:
        start_i = cp.stdout.index("__JSON_START__") + len("__JSON_START__")
        end_i = cp.stdout.index("__JSON_END__")
        payload = json.loads(cp.stdout[start_i:end_i].strip())
        df = pd.DataFrame({"date": pd.to_datetime(payload["dates"]), "glm_surf_c": payload["glm_surf_c"]})
        return df
    except Exception as e:  # noqa: BLE001
        logger.warning("run %d parse failed: %s", run_id, e)
        return None


def run_ensemble(lake: str, start: date, stop: date, n: int = 30) -> pd.DataFrame:
    """Return a long DataFrame with (run_id, date, glm_surf_c)."""
    rows: list[pd.DataFrame] = []
    for i in range(n):
        logger.info("ensemble %d/%d", i + 1, n)
        df = _single_run_subprocess(lake, start, stop, i)
        if df is None:
            continue
        df = df.copy()
        df["run_id"] = i
        rows.append(df)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def aggregate(long_df: pd.DataFrame) -> pd.DataFrame:
    """Per-date mean / 2.5-97.5 pct across runs."""
    if long_df.empty:
        return long_df
    def _agg(g):
        vals = g["glm_surf_c"].values
        return pd.Series({
            "glm_surf_c_mean":   float(np.mean(vals)),
            "glm_surf_c_median": float(np.median(vals)),
            "glm_surf_c_p025":   float(np.percentile(vals, 2.5)),
            "glm_surf_c_p975":   float(np.percentile(vals, 97.5)),
            "glm_surf_c_std":    float(np.std(vals, ddof=1) if len(vals) > 1 else 0.0),
            "n":                 int(len(vals)),
        })
    return long_df.groupby("date").apply(_agg).reset_index()


def score_ensemble(mean_df: pd.DataFrame, lake: str, start: date, stop: date) -> dict:
    """Validate per-date mean against MODIS + Landsat LST, return metrics dict."""
    from src.analysis.thermal_validation import validate_thermal
    from src.io.gee_lst import fetch_modis_lst_timeseries, fetch_landsat_lst_timeseries
    from src.io.gee_client import init as ee_init
    import netCDF4
    ee_init()

    modis = fetch_modis_lst_timeseries(*_LAKE_LATLON[lake], start.isoformat(), stop.isoformat())
    modis["date"] = pd.to_datetime(modis["date"])
    modis_daily = modis.groupby("date", as_index=False)["lst_c"].mean()
    landsat = fetch_landsat_lst_timeseries(*_LAKE_LATLON[lake], start.isoformat(), stop.isoformat())
    landsat["date"] = pd.to_datetime(landsat["date"])
    landsat_daily = landsat.groupby("date", as_index=False)["lst_c"].mean()

    # Synthetic netCDF wrapper: validate_thermal expects a netCDF; emit daily mean as a 1-layer NC.
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".nc", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    with netCDF4.Dataset(tmp_path, "w") as ds:
        ds.createDimension("time", len(mean_df))
        ds.createDimension("z", 1)
        tv = ds.createVariable("time", "f8", ("time",))
        tv.units = "days since 1970-01-01 00:00:00"
        tv[:] = (mean_df["date"].values - np.datetime64("1970-01-01")).astype("timedelta64[D]").astype(float)
        temp = ds.createVariable("temp", "f8", ("time", "z"))
        temp[:] = mean_df["glm_surf_c_mean"].values.reshape(-1, 1)
    try:
        r_m = validate_thermal(lake, tmp_path, modis_daily)
        r_l = validate_thermal(lake, tmp_path, landsat_daily)
    finally:
        tmp_path.unlink(missing_ok=True)

    return {
        "modis":   {"n_matched": r_m.n_matched, "rmse_c": r_m.rmse_c, "bias_c": r_m.bias_c,
                     "pearson_r": r_m.pearson_r, "nse": r_m.nse, "kge": r_m.kge},
        "landsat": {"n_matched": r_l.n_matched, "rmse_c": r_l.rmse_c, "bias_c": r_l.bias_c,
                     "pearson_r": r_l.pearson_r, "nse": r_l.nse, "kge": r_l.kge},
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("lake", choices=list(_LAKE_LATLON))
    p.add_argument("start")
    p.add_argument("stop")
    p.add_argument("--n", type=int, default=30)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")

    start = date.fromisoformat(args.start)
    stop  = date.fromisoformat(args.stop)

    long_df = run_ensemble(args.lake, start, stop, n=args.n)
    if long_df.empty:
        print("No valid runs collected.")
        sys.exit(1)

    mean_df = aggregate(long_df)
    skill = score_ensemble(mean_df, args.lake, start, stop)

    out_dir = REPO_ROOT / "output" / "logs"
    out_dir.mkdir(parents=True, exist_ok=True)
    mean_df.to_csv(out_dir / f"ensemble_thermal_{args.lake}_{start}_{stop}_N{args.n}.csv", index=False)
    (out_dir / f"ensemble_thermal_{args.lake}_{start}_{stop}_N{args.n}.json").write_text(json.dumps({
        "lake": args.lake, "start": args.start, "stop": args.stop, "n_requested": args.n,
        "n_successful": int(long_df["run_id"].nunique()),
        "landsat": skill["landsat"], "modis": skill["modis"],
    }, indent=2))
    print(f"ensemble N={long_df['run_id'].nunique()} of {args.n} requested")
    print(f"Landsat: {skill['landsat']}")
    print(f"MODIS:   {skill['modis']}")


if __name__ == "__main__":
    main()
