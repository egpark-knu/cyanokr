"""Fig. 5 -- Chl-a simulation vs observation (5-panel per-lake time series).

One panel per Tier A lake, showing:
  - Modeled surface chl-a from GLM+AED2 (line)
  - Sentinel-2 NDCI-derived chl-a (dots with error bars)
  - Per-lake reservoir NDCI-vs-in-situ validation slope+RMSE as an inset
    (Section 4.2; blocked by real W2 run, so skip inset if data absent)

Data sources:
  output/glm_runs/<lake>_<start>_<end>/output.nc (variable: PHY_tchla)
  output/logs/ndci_timeseries_<lake>.csv        (columns: date, chla_mg_m3, stderr)
  output/logs/ndci_insitu_matchup_<lake>.csv    (columns: date, ndci_chla, insitu_chla)

Output: output/figures/fig5_chla_timeseries.png (300 dpi)

Data-driven: any missing file -> that panel shows a hatched placeholder.
English-only labels.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]
matplotlib.rcParams["axes.unicode_minus"] = False

REPO = Path(__file__).resolve().parent.parent
LOGS = REPO / "output" / "logs"
GLM_ROOT = REPO / "output" / "glm_runs"
OUT = REPO / "output" / "figures" / "fig5_chla_timeseries.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

LAKES = ["soyang", "chungju", "daecheong", "andong", "yongdam"]
LAKE_COLORS = {
    "soyang":    "#d9534f",
    "chungju":   "#f0ad4e",
    "daecheong": "#5bc0de",
    "andong":    "#5cb85c",
    "yongdam":   "#9b59b6",
}


def _find_glm_tchla(lake: str) -> pd.DataFrame | None:
    """Aggregate PHY_tchla across every archived GLM run for this lake."""
    if not GLM_ROOT.exists():
        return None
    try:
        import netCDF4
    except ImportError:
        return None
    rows = []
    for run_dir in sorted(GLM_ROOT.glob(f"{lake}_*")):
        nc = run_dir / "output.nc"
        if not nc.exists():
            continue
        try:
            # Parse the start date from the directory name
            stem = run_dir.name[len(lake) + 1 :]
            start_str = stem.split("_")[0]
            start = pd.Timestamp(start_str)
        except Exception:
            continue
        try:
            with netCDF4.Dataset(nc) as ds:
                if "PHY_tchla" not in ds.variables:
                    continue
                chla = np.asarray(ds.variables["PHY_tchla"][:], dtype=float)
                chla = np.where(np.abs(chla) > 1e30, np.nan, chla)
                if chla.size == 0:
                    continue
                surf = np.nanmax(chla.reshape(chla.shape[0], -1), axis=1)
                for i, v in enumerate(surf):
                    rows.append({"date": start + pd.Timedelta(days=int(i)), "glm_chla": float(v)})
        except Exception:
            continue
    if not rows:
        return None
    return pd.DataFrame(rows).sort_values("date")


def _find_ndci_csv(lake: str) -> pd.DataFrame | None:
    p = LOGS / f"ndci_timeseries_{lake}.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
        df["date"] = pd.to_datetime(df["date"])
        return df
    except Exception:
        return None


def _find_insitu_csv(lake: str) -> pd.DataFrame | None:
    """Per-lake NIER in-situ surface chl-a (written by
    src.analysis.ndci_insitu_matchup)."""
    p = LOGS / f"insitu_chla_{lake}.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
        df["date"] = pd.to_datetime(df["date"])
        return df
    except Exception:
        return None


def main() -> None:
    fig, axes = plt.subplots(5, 1, figsize=(11, 13), sharex=True)
    for ax, lake in zip(axes, LAKES):
        color = LAKE_COLORS[lake]
        glm = _find_glm_tchla(lake)
        ndci = _find_ndci_csv(lake)
        ins = _find_insitu_csv(lake)
        panel_has_data = False
        if glm is not None and not glm.empty:
            ax.plot(glm["date"], glm["glm_chla"], color=color, linewidth=1.1,
                    label="GLM + AED2 modeled")
            panel_has_data = True
        if ndci is not None and not ndci.empty:
            ax.errorbar(
                ndci["date"], ndci["chla_mg_m3"],
                yerr=ndci.get("stderr", 0),
                fmt="o", color="#222", alpha=0.7, markersize=3, elinewidth=0.7,
                label="Sentinel-2 NDCI",
            )
            panel_has_data = True
        if ins is not None and not ins.empty:
            ax.scatter(
                ins["date"], ins["chla_mg_m3"],
                marker="s", color="#c94f3c", s=18, alpha=0.85,
                edgecolors="#222", linewidths=0.4,
                label="NIER in-situ (surface)",
            )
            panel_has_data = True
        # Alert thresholds
        for lvl, thr in [("Caution", 15.0), ("Warning", 25.0), ("Bloom", 100.0)]:
            ax.axhline(thr, color="gray", linestyle=":", linewidth=0.5)
        ax.text(
            0.01, 0.92, f"{lake.capitalize()}",
            transform=ax.transAxes, fontsize=11, weight="bold",
            color=color,
        )
        if not panel_has_data:
            ax.text(0.5, 0.5, "data not yet available (W2 pending)",
                    transform=ax.transAxes, ha="center", va="center",
                    color="#888", fontsize=10)
        ax.set_ylabel("chl-a (mg m^-3)")
        ax.set_ylim(0, 120)
        ax.grid(True, linestyle=":", linewidth=0.3, alpha=0.6)
    axes[-1].set_xlabel("Date")
    axes[0].legend(loc="upper right", fontsize=9, frameon=True)
    fig.suptitle(
        "Fig. 5 -- GLM + AED2 chlorophyll-a vs Sentinel-2 NDCI, five study reservoirs",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
