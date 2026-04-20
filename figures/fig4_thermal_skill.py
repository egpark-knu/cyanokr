"""Fig. 4 -- Thermal skill per-lake bar chart (Section 4.1).

Four-panel bar chart (RMSE, bias, NSE, KGE) across the five Tier A
reservoirs. Each lake shows two bars per panel -- Landsat 8/9 ST_B10
and MODIS MOD/MYD11A1 -- to visualise the sensor-dependent bias sign
documented in §4.1 (systematic Landsat cold bias vs near-zero MODIS
offset; see the skin-vs-radiometric-depth discussion there). Period
is Jun-Sep 2024 cluster-accepted draws (v0.9.7-cluster), the only
window with real ERA5 + K-water forcing so far; multi-season panels
are future work.

Source: output/logs/thermal_skill_table.csv (written by
``src.analysis.thermal_skill_table``).

Output: output/figures/fig4_thermal_skill.png (300 dpi).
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
SUMMARY_CSV = REPO / "output" / "logs" / "thermal_skill_table.csv"
OUT = REPO / "output" / "figures" / "fig4_thermal_skill.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

LAKES: list[str] = ["soyang", "chungju", "daecheong", "andong", "yongdam"]
METRIC_KEYS: list[tuple[str, str]] = [
    ("rmse_c",  "RMSE (°C, lower is better)"),
    ("bias_c",  "Bias (°C, closer to 0 is better)"),
    ("nse",     "NSE (higher is better; 0 = observed mean)"),
    ("kge",     "KGE (higher is better; 1 = perfect)"),
]
SENSORS: list[tuple[str, str, str]] = [
    # (col_prefix, display_label, colour)
    ("landsat", "Landsat 8/9",  "#1f77b4"),
    ("modis",   "MODIS day LST", "#d95f02"),
]


def _load_table() -> pd.DataFrame:
    if not SUMMARY_CSV.exists():
        raise FileNotFoundError(
            f"Expected thermal-skill table at {SUMMARY_CSV}. "
            "Run scripts/04_retry_physical_cluster.sh (or individual "
            "src.analysis.thermal_skill_table invocations) first."
        )
    df = pd.read_csv(SUMMARY_CSV)
    # Preserve the canonical lake order.
    df["lake"] = df["lake"].str.lower()
    df = df.set_index("lake").reindex(LAKES)
    return df


def _annotate_bar(ax, x: float, y: float, v: float, metric_key: str) -> None:
    """Place the numeric label on the *outside* of the bar tip.

    For positive bars, text sits just above the top.
    For negative bars, text sits just below the bottom.
    Panel ylims are padded in ``_pad_axes`` so neither placement
    collides with the x-axis tick labels.
    """
    if np.isnan(v):
        return
    if metric_key == "rmse_c":
        pad = 0.12
        txt = f"{v:.2f}"
    elif metric_key == "bias_c":
        pad = 0.12
        txt = f"{v:+.2f}"
    else:  # nse, kge
        pad = 0.04
        txt = f"{v:.2f}"
    if v >= 0:
        ax.text(x, v + pad, txt, ha="center", va="bottom",
                fontsize=8, color="#333")
    else:
        ax.text(x, v - pad, txt, ha="center", va="top",
                fontsize=8, color="#333")


def _pad_axes(ax, vals: np.ndarray, metric_key: str) -> None:
    """Expand the y-limits so labels on negative bars don't collide
    with x-axis tick labels."""
    finite = vals[np.isfinite(vals)]
    if finite.size == 0:
        return
    lo = float(np.nanmin(finite))
    hi = float(np.nanmax(finite))
    if metric_key in ("nse", "kge"):
        pad = 0.18
    else:  # rmse_c, bias_c
        pad = 0.6
    ax.set_ylim(min(lo, 0) - pad, max(hi, 0) + pad)


def main() -> None:
    df = _load_table()

    fig, axes = plt.subplots(2, 2, figsize=(13, 9), sharex=False)
    axes = axes.flatten()

    x = np.arange(len(LAKES), dtype=float)
    bar_w = 0.36

    for ax, (metric_key, metric_label) in zip(axes, METRIC_KEYS):
        combined: list[float] = []
        for i, (prefix, label, colour) in enumerate(SENSORS):
            col = f"{prefix}_{metric_key}"
            if col not in df.columns:
                continue
            vals = df[col].to_numpy(dtype=float)
            combined.extend(vals.tolist())
            xs = x + (i - 0.5) * bar_w
            bars = ax.bar(xs, vals, width=bar_w, color=colour,
                          edgecolor="#222", label=label, linewidth=0.6)
            for xj, vj in zip(xs, vals):
                _annotate_bar(ax, xj, vj, vj, metric_key)

        _pad_axes(ax, np.array(combined, dtype=float), metric_key)
        ax.set_xticks(x)
        ax.set_xticklabels([L.capitalize() for L in LAKES], fontsize=10)
        ax.set_title(metric_label, fontsize=11)
        ax.grid(True, axis="y", linestyle=":", linewidth=0.4, alpha=0.7)
        # Reference lines per metric.
        if metric_key in ("bias_c", "nse"):
            ax.axhline(0.0, color="#555", linestyle="-", linewidth=0.6)
        if metric_key == "kge":
            ax.axhline(1.0, color="#555", linestyle=":", linewidth=0.6)
            ax.axhline(0.0, color="#999", linestyle=":", linewidth=0.4)
        if metric_key == "nse":
            ax.axhline(0.0, color="#555", linestyle="-", linewidth=0.6)

    axes[0].legend(loc="upper right", fontsize=9, frameon=True)

    fig.suptitle(
        "Fig. 4 — GLM + AED2 thermal skill vs satellite LST "
        "(five study reservoirs, Jun\u2013Sep 2024)",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
