"""Fig. 2 - Study-area map with lat/lon coordinates.

Five Tier A reservoirs annotated on a Korean peninsula basemap with:
  - Natural Earth country + coastline polygons
  - Four major river basins (Han / Nakdong / Geum / Seomjin) overlayed from
    dev_gis_korea `Major_River_Basin.gpkg` (if available)
  - Lake markers sized by reservoir storage volume (Mm^3)
  - Lake-code labels in English (romanized dam names)

Coordinates: WGS84 lat/lon (per user directive). No projected CRS.
No Korean characters anywhere in rendered figure.

Output: output/figures/fig2_study_area.png (300 dpi)
"""
from __future__ import annotations

from pathlib import Path

import cartopy.crs as ccrs
import cartopy.feature as cfeature
import matplotlib
import matplotlib.pyplot as plt
import yaml

# English-only fonts
matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]
matplotlib.rcParams["axes.unicode_minus"] = False

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "configs" / "lakes_tier_A.yaml"
BASIN_PATH = Path("/Users/eungyupark/Dropbox/GeoAI/01_2026_project/00_demo/dev_gis_korea/geodata/Major_River_Basin.gpkg")
OUT = REPO / "output" / "figures" / "fig2_study_area.png"
OUT.parent.mkdir(parents=True, exist_ok=True)


def main() -> None:
    cfg = yaml.safe_load(CONFIG.read_text())["lakes"]

    fig = plt.figure(figsize=(10, 11))
    ax = plt.axes(projection=ccrs.PlateCarree())  # lat/lon, WGS84
    ax.set_extent([124.8, 131.2, 33.0, 39.0], crs=ccrs.PlateCarree())

    # Natural Earth base
    ax.add_feature(cfeature.LAND, facecolor="#f5f5f0", edgecolor="none")
    ax.add_feature(cfeature.OCEAN, facecolor="#e3f2fd", edgecolor="none")
    ax.add_feature(cfeature.COASTLINE, linewidth=0.6, edgecolor="#555")
    ax.add_feature(cfeature.BORDERS, linestyle="--", linewidth=0.5, edgecolor="#888")

    # Major river basins (optional, only if shapefile exists)
    if BASIN_PATH.exists():
        try:
            import geopandas as gpd
            basins = gpd.read_file(BASIN_PATH)
            basins = basins.to_crs("EPSG:4326")
            basins.boundary.plot(
                ax=ax, transform=ccrs.PlateCarree(),
                linewidth=0.8, edgecolor="#6d8f3f", alpha=0.55,
            )
        except Exception as e:
            print(f"  ⚠ basin overlay skipped: {e}")

    # Plot each Tier A lake
    marker_colors = {
        "soyang":    "#d9534f",
        "chungju":   "#f0ad4e",
        "daecheong": "#5bc0de",
        "andong":    "#5cb85c",
        "yongdam":   "#9b59b6",
    }

    for lake_key, lake in cfg.items():
        color = marker_colors.get(lake_key, "#555")
        # Size ∝ sqrt(capacity) for visual legibility
        size = 50 + (lake["capacity_Mm3"]) ** 0.5 * 5
        ax.scatter(
            lake["lon"], lake["lat"],
            s=size, color=color, edgecolor="black", linewidth=1.2,
            transform=ccrs.PlateCarree(),
            zorder=5,
        )
        # Label (English only)
        ax.annotate(
            f"{lake['name_en']}\n"
            f"{lake['capacity_Mm3']} Mm^3 | {lake['max_depth_m']} m",
            xy=(lake["lon"], lake["lat"]),
            xytext=(8, 8),
            textcoords="offset points",
            fontsize=9,
            color="#222",
            weight="bold",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor=color, alpha=0.85, linewidth=1.3),
            transform=ccrs.PlateCarree(),
            zorder=6,
        )

    # Lat/lon grid in decimal degrees (per user directive for geographic coords)
    gl = ax.gridlines(
        crs=ccrs.PlateCarree(),
        draw_labels=True,
        linewidth=0.4, color="gray", alpha=0.6, linestyle=":",
    )
    gl.top_labels = False
    gl.right_labels = False
    gl.xlabel_style = {"size": 10, "color": "#333"}
    gl.ylabel_style = {"size": 10, "color": "#333"}

    ax.set_title(
        "Tier A multi-purpose reservoirs — CyanoKR test-bed\n"
        "coordinates in WGS84 lat/lon",
        fontsize=12, pad=14, color="#1f4e79",
    )

    # North arrow (simple)
    ax.annotate("N", xy=(125.5, 38.5), xytext=(125.5, 38.2),
                 arrowprops=dict(facecolor="black", width=2, headwidth=9),
                 ha="center", fontsize=11, weight="bold",
                 transform=ccrs.PlateCarree())

    # Scale reference (approximate — cartopy doesn't have a cartopy-native scalebar)
    ax.text(125.2, 33.3, "0        100        200 km",
             fontsize=9, color="#444", transform=ccrs.PlateCarree())
    ax.plot([125.2, 126.1], [33.2, 33.2], "k-", lw=2, transform=ccrs.PlateCarree())

    plt.savefig(OUT, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
