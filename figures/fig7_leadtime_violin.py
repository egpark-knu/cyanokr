"""Fig. 7 -- Lead-time distribution (violin + boxplot) per alert-level transition.

Rows = alert-level transition type (none->Caution, Caution->Warning, Warning->Bloom).
Columns = agent variant (LLM, scripted_v1, SOP, adaptive_boa).
Each cell = violin + embedded boxplot of lead-time in days (negative = late / missed).

Data source:
  output/logs/leadtime_distribution.csv
    columns: variant, transition, lead_time_days, lake

Missing data -> placeholder with "pending W2" hatched area.

Output: output/figures/fig7_leadtime_violin.png (300 dpi)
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
CSV = REPO / "output" / "logs" / "leadtime_distribution.csv"
OUT = REPO / "output" / "figures" / "fig7_leadtime_violin.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

VARIANTS = ["llm", "scripted_v1", "scripted_v2_sop", "adaptive_boa"]
VARIANT_LABELS = {
    "llm": "LLM agent",
    "scripted_v1": "Scripted v1\n(pre-reg.)",
    "scripted_v2_sop": "SOP-derived",
    "adaptive_boa": "Bayesian-opt",
}
TRANSITIONS = [
    ("none", "Caution"),
    ("Caution", "Warning"),
    ("Warning", "Bloom"),
]
VARIANT_COLORS = {
    "llm":             "#d9534f",
    "scripted_v1":     "#5bc0de",
    "scripted_v2_sop": "#f0ad4e",
    "adaptive_boa":    "#6d8f3f",
}


def _load_df() -> pd.DataFrame:
    if not CSV.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(CSV)
        required = {"variant", "transition", "lead_time_days"}
        if not required.issubset(df.columns):
            return pd.DataFrame()
        return df
    except Exception:
        return pd.DataFrame()


def _transition_key(pair: tuple[str, str]) -> str:
    return f"{pair[0]} -> {pair[1]}"


def main() -> None:
    df = _load_df()
    fig, axes = plt.subplots(len(TRANSITIONS), 1, figsize=(12, 3.2 * len(TRANSITIONS)), sharex=True)
    if len(TRANSITIONS) == 1:
        axes = [axes]

    x = np.arange(len(VARIANTS))

    for ax, t_pair in zip(axes, TRANSITIONS):
        t_key = _transition_key(t_pair)
        ax.set_title(t_key, fontsize=11)
        if df.empty:
            ax.text(0.5, 0.5, f"pending W2: no data for {t_key}",
                    transform=ax.transAxes, ha="center", va="center",
                    color="#888", fontsize=10)
            ax.set_xticks(x)
            ax.set_xticklabels([VARIANT_LABELS[v] for v in VARIANTS])
            continue
        sub_t = df[df["transition"] == t_key]
        values_per_variant = [
            sub_t[sub_t["variant"] == v]["lead_time_days"].dropna().to_numpy()
            for v in VARIANTS
        ]
        # Replace empty arrays with sentinel so violin doesn't crash
        populated = [(i, arr) for i, arr in enumerate(values_per_variant) if arr.size >= 2]
        if populated:
            parts = ax.violinplot(
                [arr for _, arr in populated],
                positions=[i for i, _ in populated],
                widths=0.65, showmedians=False, showextrema=False,
            )
            for i, (pc, (vi, _)) in enumerate(zip(parts["bodies"], populated)):
                pc.set_facecolor(VARIANT_COLORS[VARIANTS[vi]])
                pc.set_alpha(0.7)
                pc.set_edgecolor("#333")
            # Overlaid boxplot
            ax.boxplot(
                [arr for _, arr in populated],
                positions=[i for i, _ in populated],
                widths=0.18, showfliers=False,
                patch_artist=False,
                medianprops={"color": "#222", "linewidth": 1.5},
            )
        for i, arr in enumerate(values_per_variant):
            if arr.size < 2:
                ax.text(i, 0.5, "n<2", ha="center", va="center",
                        color="#aaa", fontsize=8, transform=ax.get_xaxis_transform())
        ax.axhline(0, color="#333", linestyle=":", linewidth=0.7)
        ax.set_xticks(x)
        ax.set_xticklabels([VARIANT_LABELS[v] for v in VARIANTS])
        ax.set_ylabel("Lead time (days)\nnegative = late / missed")
        ax.grid(True, axis="y", linestyle=":", linewidth=0.3, alpha=0.6)

    fig.suptitle(
        "Fig. 7 -- Lead-time distribution per KAAS transition, by agent variant",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
