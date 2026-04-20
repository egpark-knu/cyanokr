"""Fig. 8 -- LLM-vs-scripted ablation scatter (the quantitative headline).

Two-panel scatter over (lake, alert-level) pairs:
  (A) scripted F1 (x-axis) vs LLM F1 (y-axis)  -- above y=x => LLM wins
  (B) scripted lead time (x-axis) vs LLM lead time (y-axis)

Each point = one (lake, level) pair; marker shape encodes level.
Annotation: delta-F1 median + 95 percent CI, agreement rate, N paired
decisions (from `ablation.compute_f1_and_lead_time` output).

Data:
  output/logs/ablation_per_lake_level.csv
    columns: lake, level, scripted_f1, llm_f1, boa_f1, scripted_lead_d, llm_lead_d, boa_lead_d, n_paired

Output: output/figures/fig8_llm_vs_scripted_scatter.png (300 dpi)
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
CSV = REPO / "output" / "logs" / "ablation_per_lake_level.csv"
OUT = REPO / "output" / "figures" / "fig8_llm_vs_scripted_scatter.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

LEVEL_MARKER = {"Caution": "o", "Warning": "s", "Bloom": "^"}
LAKE_COLORS = {
    "soyang":    "#d9534f",
    "chungju":   "#f0ad4e",
    "daecheong": "#5bc0de",
    "andong":    "#5cb85c",
    "yongdam":   "#9b59b6",
}


def _placeholder(ax: plt.Axes, title: str) -> None:
    ax.plot([0, 1], [0, 1], "k--", alpha=0.5, linewidth=0.7)
    ax.text(0.5, 0.5, "ablation CSV not yet produced (W2)",
            transform=ax.transAxes, ha="center", va="center",
            color="#888", fontsize=10)
    ax.set_title(title, fontsize=11)
    ax.set_xlabel("scripted_v1")
    ax.set_ylabel("LLM")


def _scatter_panel(ax: plt.Axes, df: pd.DataFrame, x_col: str, y_col: str,
                   title: str, unit_label: str) -> None:
    if df.empty or x_col not in df.columns or y_col not in df.columns:
        _placeholder(ax, title)
        return
    for _, row in df.iterrows():
        color = LAKE_COLORS.get(row.get("lake"), "#666")
        marker = LEVEL_MARKER.get(row.get("level"), "o")
        x = row.get(x_col)
        y = row.get(y_col)
        if pd.isna(x) or pd.isna(y):
            continue
        ax.scatter(x, y, c=color, marker=marker, s=60, alpha=0.85,
                   edgecolors="#222", linewidths=0.7)
    # y = x diagonal
    lo = min(df[x_col].min(), df[y_col].min(), 0.0)
    hi = max(df[x_col].max(), df[y_col].max(), 1.0)
    ax.plot([lo, hi], [lo, hi], "k--", alpha=0.5, linewidth=0.7, label="y = x")
    ax.set_xlabel(f"Scripted v1 {unit_label}")
    ax.set_ylabel(f"LLM agent {unit_label}")
    ax.set_title(title, fontsize=11)
    ax.grid(True, linestyle=":", linewidth=0.3, alpha=0.6)


def _annotate_summary(fig: plt.Figure, df: pd.DataFrame) -> None:
    if df.empty:
        return
    n = int(df.get("n_paired", pd.Series([])).sum()) if "n_paired" in df else len(df)
    if "scripted_f1" in df and "llm_f1" in df:
        delta = (df["llm_f1"] - df["scripted_f1"]).dropna()
        if len(delta):
            med = float(delta.median())
            lo = float(delta.quantile(0.025))
            hi = float(delta.quantile(0.975))
            fig.text(
                0.02, 0.02,
                f"N paired decisions = {n:,}   |   delta-F1 median = {med:+.3f}   |   95 percent CI [{lo:+.3f}, {hi:+.3f}]",
                fontsize=9, color="#222",
            )


def main() -> None:
    if CSV.exists():
        try:
            df = pd.read_csv(CSV)
        except Exception as e:
            print(f"[WARN] CSV load failed: {e}")
            df = pd.DataFrame()
    else:
        df = pd.DataFrame()

    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    _scatter_panel(axes[0], df, "scripted_f1", "llm_f1",
                   "(A) Per-level F1: scripted v1 vs LLM", "F1")
    _scatter_panel(axes[1], df, "scripted_lead_d", "llm_lead_d",
                   "(B) Per-level lead time (d): scripted v1 vs LLM", "lead (d)")
    _annotate_summary(fig, df)

    # Legend for markers (levels) and colors (lakes)
    level_handles = [plt.Line2D([0], [0], marker=m, color="w", markerfacecolor="#666",
                                markersize=9, label=lvl, markeredgecolor="#222")
                     for lvl, m in LEVEL_MARKER.items()]
    lake_handles = [plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=c,
                                markersize=9, label=L.capitalize(), markeredgecolor="#222")
                    for L, c in LAKE_COLORS.items()]
    axes[0].legend(handles=level_handles, loc="lower right", fontsize=8, frameon=True,
                   title="Alert level", title_fontsize=9)
    axes[1].legend(handles=lake_handles, loc="lower right", fontsize=8, frameon=True,
                   title="Lake", title_fontsize=9)

    fig.suptitle(
        "Fig. 8 -- LLM agent vs scripted v1 baseline: per-(lake, level) ablation",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
