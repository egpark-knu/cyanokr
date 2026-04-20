"""Fig. 10 -- Transferability heatmap.

5x5 matrix: rows = training lake, columns = evaluation lake.
Value = cross-validation F1 on the evaluation lake with hyper-parameters
fit to the training lake. Diagonal = self-test (upper bound).

Data source:
  output/logs/transferability_matrix.csv
    columns: train_lake, eval_lake, f1

Missing data -> hatched placeholder heatmap. English-only labels.

Output: output/figures/fig10_transferability_heatmap.png (300 dpi)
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
CSV = REPO / "output" / "logs" / "transferability_matrix.csv"
OUT = REPO / "output" / "figures" / "fig10_transferability_heatmap.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

LAKES = ["soyang", "chungju", "daecheong", "andong", "yongdam"]


def _load_matrix() -> np.ndarray | None:
    if not CSV.exists():
        return None
    try:
        df = pd.read_csv(CSV)
        needed = {"train_lake", "eval_lake", "f1"}
        if not needed.issubset(df.columns):
            return None
        mat = np.full((len(LAKES), len(LAKES)), np.nan)
        for _, row in df.iterrows():
            try:
                i = LAKES.index(row["train_lake"])
                j = LAKES.index(row["eval_lake"])
                mat[i, j] = float(row["f1"])
            except (ValueError, KeyError):
                continue
        return mat
    except Exception:
        return None


def main() -> None:
    mat = _load_matrix()
    fig, ax = plt.subplots(figsize=(8, 7))
    if mat is None:
        mat = np.full((len(LAKES), len(LAKES)), np.nan)
        placeholder = True
    else:
        placeholder = False

    im = ax.imshow(mat, vmin=0, vmax=1, cmap="RdYlGn", origin="upper")
    ax.set_xticks(np.arange(len(LAKES)))
    ax.set_yticks(np.arange(len(LAKES)))
    ax.set_xticklabels([L.capitalize() for L in LAKES], rotation=30, ha="right")
    ax.set_yticklabels([L.capitalize() for L in LAKES])
    ax.set_xlabel("Evaluation lake")
    ax.set_ylabel("Training / fit lake")
    for i in range(len(LAKES)):
        for j in range(len(LAKES)):
            v = mat[i, j]
            if np.isnan(v):
                ax.text(j, i, "--", ha="center", va="center",
                        color="#666", fontsize=9)
            else:
                ax.text(j, i, f"{v:.2f}", ha="center", va="center",
                        color="#111", fontsize=10, weight="bold")
    cbar = fig.colorbar(im, ax=ax, shrink=0.85)
    cbar.set_label("F1 (0 = miss, 1 = perfect)")
    title = "Fig. 10 -- Cross-lake transferability F1 matrix (diagonal = self-test)"
    if placeholder:
        title += " [pending W2]"
    ax.set_title(title, fontsize=11, pad=10)
    fig.tight_layout()
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
