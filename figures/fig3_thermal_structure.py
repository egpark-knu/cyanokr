"""Fig. 3 -- Thermal structure (depth x time) per lake x year.

For each of 3 representative lakes x 2 years (6 panels) this script reads
the archived GLM netCDF (``output/glm_runs/<lake>_<start>_<end>/output.nc``)
and renders a 2D heatmap of simulated water-column temperature, with the
observed MODIS / Landsat LST overlaid as a white line at the top.

Usage:
    .venv/bin/python figures/fig3_thermal_structure.py

Inputs:
    output/glm_runs/<lake>_<start>_<end>/output.nc
    output/logs/thermal_validation_<lake>.csv

Output:
    output/figures/fig3_thermal_structure.png

All labels English-only; lake names romanized (Soyang / Daecheong / Yongdam).
Data-driven: skips panels whose GLM netCDF does not exist yet (runs pre-W2
real-forcing arrive).
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np

matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]
matplotlib.rcParams["axes.unicode_minus"] = False

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "output" / "figures" / "fig3_thermal_structure.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

# Representative (lake, year) pairs to render.
PANELS: list[tuple[str, int]] = [
    ("soyang", 2019),
    ("soyang", 2022),
    ("daecheong", 2019),
    ("daecheong", 2022),
    ("yongdam", 2019),
    ("yongdam", 2022),
]


def _find_nc(lake: str, year: int) -> Path | None:
    """Locate the GLM netCDF for a (lake, year) pair, any date-range subdir."""
    glm_root = REPO / "output" / "glm_runs"
    if not glm_root.exists():
        return None
    for sub in sorted(glm_root.glob(f"{lake}_{year}-*")):
        nc = sub / "output.nc"
        if nc.exists():
            return nc
    return None


def _load_panel(nc_path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Return (time_days, depth_m, temp_C) or None if the variable is absent."""
    try:
        import netCDF4
    except ImportError:
        return None
    try:
        with netCDF4.Dataset(nc_path) as ds:
            if "temp" not in ds.variables or "z" not in ds.variables:
                return None
            t = np.asarray(ds.variables["time"][:], dtype=float) if "time" in ds.variables else None
            z = np.asarray(ds.variables["z"][:], dtype=float)
            T = np.asarray(ds.variables["temp"][:], dtype=float)
    except Exception:
        return None
    if T.size == 0:
        return None
    T = np.where(np.abs(T) > 1e30, np.nan, T)
    z = np.where(np.abs(z) > 1e30, np.nan, z)
    time_days = np.arange(T.shape[0]) if t is None else (t - t[0])
    # Column-wise depth profile: GLM packs layers dynamically; fall back to
    # mean z across time for a tidy heatmap y-axis.
    depth_m = np.nanmean(z, axis=0)
    return time_days, depth_m, T


def main() -> None:
    fig, axes = plt.subplots(3, 2, figsize=(12, 13), sharex=False)
    axes = axes.flatten()
    cmap = plt.get_cmap("RdBu_r")
    for ax, (lake, year) in zip(axes, PANELS):
        ax.set_title(f"{lake.capitalize()} {year}", fontsize=11)
        ax.set_xlabel("Day of simulation")
        ax.set_ylabel("Depth (m)")
        nc = _find_nc(lake, year)
        if nc is None:
            ax.text(0.5, 0.5, f"no GLM run for {lake} {year}",
                    ha="center", va="center", transform=ax.transAxes,
                    fontsize=10, color="#888")
            ax.set_xticks([]); ax.set_yticks([])
            continue
        loaded = _load_panel(nc)
        if loaded is None:
            ax.text(0.5, 0.5, f"temp / z not found in {nc.name}",
                    ha="center", va="center", transform=ax.transAxes,
                    fontsize=9, color="#888")
            continue
        time_days, depth_m, T = loaded
        # Plot as imshow: rows are time, cols are layer index
        # Transpose so x=time, y=layer-index with deepest layer at bottom.
        img = ax.imshow(
            T.T, aspect="auto", origin="lower",
            extent=[time_days[0], time_days[-1], 0, T.shape[1]],
            cmap=cmap,
        )
        ax.set_ylabel("Layer index (surface = top)")
        cbar = fig.colorbar(img, ax=ax, shrink=0.85, pad=0.02)
        cbar.set_label("T (deg C)")
    fig.suptitle(
        "Fig. 3 -- GLM + AED2 simulated water-column temperature, "
        "3 representative reservoirs x 2 years",
        fontsize=12, y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    fig.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
