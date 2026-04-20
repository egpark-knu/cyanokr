"""Fig. 6 -- Alert-level timeline per lake (Gantt-style, three rows per lake).

For each lake, three horizontal rows show alert-level assignments as
coloured bars over 2018-2024:
  Row 1 = observed KAAS transitions from `data/interim/algae_alerts.csv`
  Row 2 = scripted baseline (v1 pre-registered) predicted alert level
  Row 3 = LLM agent predicted alert level

Reads the audit log JSONL (`output/logs/agent_decisions.jsonl`) and
ground-truth CSV. Missing data -> hatched gray.

Output: output/figures/fig6_alert_timeline.png (300 dpi)
English-only labels.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import pandas as pd

matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]
matplotlib.rcParams["axes.unicode_minus"] = False

REPO = Path(__file__).resolve().parent.parent
AUDIT = REPO / "output" / "logs" / "agent_decisions.jsonl"
GT = REPO / "data" / "interim" / "algae_alerts.csv"
OUT = REPO / "output" / "figures" / "fig6_alert_timeline.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

LAKES = ["soyang", "chungju", "daecheong", "andong", "yongdam"]
LEVEL_COLOR = {
    "none":    "#e0e0e0",
    "Caution": "#fcd94b",
    "Warning": "#f69449",
    "Bloom":   "#c94d4d",
}
LEVEL_ORDER = ["none", "Caution", "Warning", "Bloom"]


def _load_audit_log() -> pd.DataFrame:
    if not AUDIT.exists():
        return pd.DataFrame()
    rows = []
    with AUDIT.open() as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    if "decision_date" in df.columns:
        df["decision_date"] = pd.to_datetime(df["decision_date"], errors="coerce")
    return df


def _load_ground_truth() -> pd.DataFrame:
    if not GT.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(GT)
        df["date_from"] = pd.to_datetime(df.get("date_from"), errors="coerce")
        df["date_to"] = pd.to_datetime(df.get("date_to"), errors="coerce")
        return df
    except Exception:
        return pd.DataFrame()


def _draw_row(ax: plt.Axes, y: float, segments: list[tuple[pd.Timestamp, pd.Timestamp, str]],
              height: float = 0.8) -> None:
    """Draw coloured segments at vertical position y."""
    for start, end, level in segments:
        color = LEVEL_COLOR.get(level, "#ccc")
        ax.barh(y, (end - start).days if end > start else 1,
                left=start, height=height, color=color, edgecolor="#333",
                linewidth=0.3)


def main() -> None:
    audit = _load_audit_log()
    gt = _load_ground_truth()

    fig, axes = plt.subplots(len(LAKES), 1, figsize=(13, 2.0 * len(LAKES)), sharex=True)
    if len(LAKES) == 1:
        axes = [axes]

    for ax, lake in zip(axes, LAKES):
        # Row labels: y=0 LLM, y=1 scripted_v1, y=2 observed truth
        gt_lake = gt[gt["lake"] == lake] if not gt.empty and "lake" in gt.columns else pd.DataFrame()
        gt_segments = [
            (row["date_from"], row["date_to"], row["level"])
            for _, row in gt_lake.iterrows()
            if pd.notna(row.get("date_from")) and pd.notna(row.get("date_to"))
        ] if not gt_lake.empty else []
        _draw_row(ax, 2.0, gt_segments)

        for variant, y in [("scripted_v1", 1.0), ("llm", 0.0)]:
            if audit.empty:
                continue
            sub = audit[(audit.get("lake") == lake) & (audit.get("agent_variant") == variant)]
            sub = sub.dropna(subset=["decision_date"])
            # Collapse consecutive same-level runs into segments
            sub = sub.sort_values("decision_date")
            segs = []
            prev_lvl = None
            prev_start = None
            for _, row in sub.iterrows():
                lvl = row.get("predicted_level", "none")
                if lvl != prev_lvl:
                    if prev_lvl is not None:
                        segs.append((prev_start, row["decision_date"], prev_lvl))
                    prev_lvl = lvl
                    prev_start = row["decision_date"]
            if prev_lvl is not None and prev_start is not None and not sub.empty:
                segs.append((prev_start, sub["decision_date"].iloc[-1] + pd.Timedelta(days=1), prev_lvl))
            _draw_row(ax, y, segs)

        ax.set_yticks([0.0, 1.0, 2.0])
        ax.set_yticklabels(["LLM", "Scripted v1", "Observed (truth)"])
        ax.set_ylim(-0.6, 2.6)
        ax.set_title(lake.capitalize(), loc="left", fontsize=11)
        ax.grid(True, axis="x", linestyle=":", linewidth=0.3, alpha=0.6)

        # If no data for anything, add placeholder text
        if audit.empty and gt.empty:
            ax.text(0.5, 0.5, "audit log + ground-truth CSV pending (W2)",
                    transform=ax.transAxes, ha="center", va="center",
                    color="#888", fontsize=10)

    # Legend
    handles = [mpatches.Patch(color=LEVEL_COLOR[lvl], label=lvl) for lvl in LEVEL_ORDER]
    axes[0].legend(handles=handles, loc="upper right", fontsize=9, frameon=True, ncol=4)

    fig.suptitle(
        "Fig. 6 -- KAAS alert-level timelines (observed / scripted v1 / LLM), 2018-2024",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
