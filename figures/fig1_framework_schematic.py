"""Fig. 1 — CyanoKR Framework Schematic

LLM orchestrator at centre; five tool clusters around it: physics (GLM+AED2),
satellite (Sentinel-2 NDCI, Landsat/MODIS LST), in-situ (K-water Mydam, NIER
water quality), policy (KAAS), audit log. Arrows both ways to show
iteration (critique → rerun).

No real data needed — pure schematic.

Output: output/figures/fig1_framework_schematic.png
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

# Korean font registration (use 'sans-serif' and supply fallback stack so
# Korean glyphs fall through to the first available KR font)
matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = [
    "Apple SD Gothic Neo", "AppleGothic", "Nanum Gothic",
    "DejaVu Sans", "Arial",
]
matplotlib.rcParams["axes.unicode_minus"] = False

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "output" / "figures" / "fig1_framework_schematic.png"
OUT.parent.mkdir(parents=True, exist_ok=True)


def _box(ax, x, y, w, h, text, face="#e8f1fb", edge="#1f4e79", weight="bold", fontsize=10):
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                          linewidth=1.8, edgecolor=edge, facecolor=face)
    ax.add_patch(box)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fontsize, weight=weight, color=edge)


def _arrow(ax, x0, y0, x1, y1, color="#555555", linewidth=1.5, bidir=False):
    style = "-|>" if not bidir else "<|-|>"
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style,
                                   mutation_scale=14, color=color, linewidth=linewidth))


def main() -> None:
    fig, ax = plt.subplots(figsize=(11, 8))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 8)
    ax.axis("off")

    # Title
    ax.text(5, 7.65, "CyanoKR framework — LLM-mediated adaptive recalibration in the bloom-alert loop",
            ha="center", fontsize=13, weight="bold", color="#1f4e79")

    # Central orchestrator
    _box(ax, 3.8, 3.4, 2.4, 1.2, "LLM-agent\norchestrator",
         face="#fff3cd", edge="#856404", fontsize=12)

    # Physics tool (top)
    _box(ax, 3.8, 5.4, 2.4, 1.0, "GLM+AED2\n(physics)", face="#d6e9c6", edge="#2d572c")

    # Satellite cluster (left)
    _box(ax, 0.2, 5.4, 2.6, 1.0, "Sentinel-2 NDCI\n(chl-a proxy)", face="#cde8fa", edge="#1f4e79")
    _box(ax, 0.2, 3.9, 2.6, 1.0, "MODIS + Landsat LST\n(surface temperature)", face="#cde8fa", edge="#1f4e79")

    # In-situ / ops (right)
    _box(ax, 7.2, 5.4, 2.6, 1.0, "K-water Mydam\n(reservoir operations)", face="#f8d7da", edge="#721c24")
    _box(ax, 7.2, 3.9, 2.6, 1.0, "NIER water-quality network\n(in-situ chl-a, N, P)", face="#f8d7da", edge="#721c24")

    # Policy (bottom)
    _box(ax, 3.8, 1.7, 2.4, 1.0, "KAAS taxonomy\nCaution / Warning / Bloom", face="#e2d4f0", edge="#4b2e83")

    # Audit log (bottom-right)
    _box(ax, 7.2, 1.7, 2.6, 1.0, "Audit log (JSONL)\n— tool calls, rationale —", face="#f2f2f2", edge="#444")

    # Forcing (bottom-left)
    _box(ax, 0.2, 1.7, 2.6, 1.0, "ERA5 forcing\n(met inputs)", face="#cde8fa", edge="#1f4e79")

    # Arrows: orchestrator <-> every tool (bidirectional except audit which is one-way)
    # To physics (up)
    _arrow(ax, 5.0, 4.6, 5.0, 5.4, bidir=True, color="#2d572c", linewidth=2)
    # To satellite chl-a
    _arrow(ax, 3.9, 4.2, 2.8, 5.4, bidir=True, color="#1f4e79")
    # To LST
    _arrow(ax, 3.9, 3.9, 2.8, 4.4, bidir=True, color="#1f4e79")
    # To K-water
    _arrow(ax, 6.1, 4.2, 7.2, 5.4, bidir=True, color="#721c24")
    # To NIER
    _arrow(ax, 6.1, 3.9, 7.2, 4.4, bidir=True, color="#721c24")
    # To policy (down)
    _arrow(ax, 5.0, 3.4, 5.0, 2.7, bidir=True, color="#4b2e83", linewidth=2)
    # Audit (one-way, always written)
    _arrow(ax, 6.2, 3.5, 7.2, 2.2, bidir=False, color="#444", linewidth=1.5)
    # Forcing → physics (dashed informative)
    ax.plot([1.5, 4.0], [2.7, 5.4], linestyle="--", color="#1f4e79", alpha=0.45, linewidth=1.2)

    # Iteration annotation
    ax.text(5.0, 6.85,
            "iterate: critique forecast vs. observation → rerun when residual exceeds tolerance",
            ha="center", fontsize=9.5, style="italic", color="#666")

    # Legend for arrow semantics
    ax.text(0.2, 0.8, "→ single-direction data/action", fontsize=9, color="#444")
    ax.text(0.2, 0.5, "↔ bidirectional tool call + response", fontsize=9, color="#444")
    ax.text(0.2, 0.2, "-- dashed: forcing-data ingress", fontsize=9, color="#666")

    plt.tight_layout()
    plt.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
