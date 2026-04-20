"""Helpers for applying Gate 2 perturbations to GLM/AED2 runtime inputs."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

AED2_GROUPS = ("cyano", "green", "diatom")

NUTRIENT_INFLOW_COLUMNS = frozenset(
    {
        "NIT_amm",
        "NIT_nit",
        "PHS_frp",
        "PHS_frp_ads",
        "OGM_don",
        "OGM_pon",
        "OGM_dop",
        "OGM_pop",
        "OGM_donr",
        "OGM_dopr",
    }
)

_PHYTO_ROW_TO_MULTIPLIERS = {
    "R_growth": {
        "cyano": "cyano_rmax_mult",
        "green": "chloro_rmax_mult",
        "diatom": "diatom_rmax_mult",
    },
    "K_N": {group: "half_sat_N_mult" for group in AED2_GROUPS},
    "K_P": {group: "half_sat_P_mult" for group in AED2_GROUPS},
    "R_resp": {group: "respiration_mult" for group in AED2_GROUPS},
    "w_p": {group: "sedimentation_mult" for group in AED2_GROUPS},
}


def _parse_phyto_csv(path: Path) -> tuple[list[str], list[tuple[str, list[float]]]]:
    lines = [line.rstrip("\n") for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"AED2 phytoplankton CSV is empty: {path}")
    header = [token.strip().strip("'") for token in lines[0].split(",")]
    rows: list[tuple[str, list[float]]] = []
    for line in lines[1:]:
        parts = [token.strip() for token in line.split(",")]
        name = parts[0].strip().strip("'")
        values = [float(token) for token in parts[1:]]
        rows.append((name, values))
    return header, rows


def _format_phyto_csv(header: list[str], rows: list[tuple[str, list[float]]]) -> str:
    out = [",".join([f" '{header[0]}'"] + [f"'{col}'" for col in header[1:]])]
    for name, values in rows:
        out.append(",".join([f" '{name}'"] + [_format_float(value) for value in values]))
    return "\n".join(out) + "\n"


def _format_float(value: float) -> str:
    rounded = round(float(value), 12)
    text = f"{rounded:.12f}".rstrip("0").rstrip(".")
    if "." not in text:
        text += ".0"
    return text


def apply_aed2_multipliers(path: Path, params: dict[str, float]) -> None:
    """Apply multiplicative BOA perturbations to ``aed/aed_phyto_pars.csv``.

    CRITICAL (2026-04-18): Only modifies the specific cell values being
    perturbed; all other lines are preserved byte-for-byte. The AED2
    Fortran CSV parser requires integer formatting for method-selector
    flags (fT_Method, lightModel, simDINUptake, etc.); a full
    read-reformat-write cycle converts these to float and crashes the binary.
    """
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    if not lines:
        raise ValueError(f"AED2 phytoplankton CSV is empty: {path}")
    header_tokens = [t.strip().strip("'") for t in lines[0].split(",")]
    group_index = {g: header_tokens.index(g) - 1 for g in AED2_GROUPS if g in header_tokens}

    new_lines = [lines[0]]
    for line in lines[1:]:
        parts = [t.strip() for t in line.split(",")]
        row_name = parts[0].strip().strip("'")
        mapping = _PHYTO_ROW_TO_MULTIPLIERS.get(row_name)
        if mapping:
            for group, param_name in mapping.items():
                if param_name not in params or group not in group_index:
                    continue
                idx = group_index[group] + 1
                old_val = float(parts[idx])
                new_val = old_val * float(params[param_name])
                parts[idx] = f"{new_val:.6g}"
            new_lines.append(",".join(parts) + ("\n" if line.endswith("\n") else ""))
        else:
            new_lines.append(line)
    path.write_text("".join(new_lines), encoding="utf-8")


def scale_inflow_nutrients(inflow_df: pd.DataFrame, nutrient_inflow_mult: float) -> pd.DataFrame:
    """Scale nutrient-bearing inflow tracers while leaving physical BCs untouched."""
    out = inflow_df.copy()
    multiplier = float(nutrient_inflow_mult)
    for col in out.columns:
        if col in NUTRIENT_INFLOW_COLUMNS:
            out[col] = out[col].astype(float) * multiplier
    return out
