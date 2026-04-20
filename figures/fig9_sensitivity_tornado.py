"""Fig. 9 -- Parameter sensitivity tornado per lake.

For each lake, a horizontal bar tornado shows each GLM+AED2 parameter's
sensitivity (max minus min of RMSE when varied within its ecologically-
bounded prior). Highlights universal vs site-specific drivers.

Data source:
  output/logs/sensitivity_<lake>.csv
    columns: parameter, rmse_at_min, rmse_at_max, range

Output: output/figures/fig9_sensitivity_tornado.png (300 dpi)
English-only labels. Missing CSV -> hatched placeholder panel.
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
OUT = REPO / "output" / "figures" / "fig9_sensitivity_tornado.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

LAKES = ["soyang", "chungju", "daecheong", "andong", "yongdam"]


def _load_csv(lake: str) -> pd.DataFrame | None:
    p = LOGS / f"sensitivity_{lake}.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
        if "parameter" not in df.columns:
            return None
        if "range" not in df.columns and {"rmse_at_min", "rmse_at_max"}.issubset(df.columns):
            df["range"] = (df["rmse_at_max"] - df["rmse_at_min"]).abs()
        return df.sort_values("range", ascending=True)
    except Exception:
        return None


def main() -> None:
    fig, axes = plt.subplots(1, len(LAKES), figsize=(14, 7), sharey=False)
    if len(LAKES) == 1:
        axes = [axes]
    for ax, lake in zip(axes, LAKES):
        ax.set_title(lake.capitalize(), fontsize=11)
        df = _load_csv(lake)
        if df is None or df.empty:
            ax.text(0.5, 0.5, "pending W2",
                    ha="center", va="center", transform=ax.transAxes,
                    color="#888", fontsize=10)
            ax.set_yticks([]); ax.set_xticks([])
            continue
        y = np.arange(len(df))
        ax.barh(y, df["range"], color="#5bc0de", edgecolor="#333", linewidth=0.3)
        ax.set_yticks(y)
        ax.set_yticklabels(df["parameter"], fontsize=8)
        ax.set_xlabel("RMSE range (deg C)")
        ax.grid(True, axis="x", linestyle=":", linewidth=0.3, alpha=0.6)
    fig.suptitle(
        "Fig. 9 -- AED2 parameter sensitivity tornado (each panel = one Tier A reservoir)",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
