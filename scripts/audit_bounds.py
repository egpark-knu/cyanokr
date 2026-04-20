"""Audit the perturbation bounds config.

Fails (exit code 1) if any block tagged ``PLACEHOLDER`` would be used in a
paper-reported run, unless the caller passes ``--allow-placeholder`` to
confirm that a non-final run is intended.

Usage:
    # Strict: fail if any PLACEHOLDER remains (for paper-submission gate)
    .venv/bin/python scripts/audit_bounds.py

    # Permissive: allow PLACEHOLDER but warn
    .venv/bin/python scripts/audit_bounds.py --allow-placeholder

The target is wired as ``make audit_bounds`` in the Makefile.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.baselines.adaptive_boa import load_bounds_from_yaml  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit perturbation-bounds config for paper-readiness.")
    parser.add_argument("--allow-placeholder", action="store_true",
                        help="Permit PLACEHOLDER-tagged blocks (non-final runs).")
    args = parser.parse_args()

    bounds, meta = load_bounds_from_yaml()
    print(f"Loaded {len(bounds)} perturbation bounds.")
    print(f"aed2_status   = {meta['aed2_status']}")
    print(f"inflow_status = {meta['inflow_status']}")
    if meta.get("inflow_note"):
        print(f"inflow_note   = {meta['inflow_note'].strip()}")

    placeholder_blocks = [k for k in ("aed2_status", "inflow_status") if meta.get(k) == "PLACEHOLDER"]
    if placeholder_blocks:
        if args.allow_placeholder:
            print(f"[WARN] PLACEHOLDER in: {placeholder_blocks}. Permitted via --allow-placeholder.")
            return 0
        print(f"[FAIL] PLACEHOLDER-tagged blocks present: {placeholder_blocks}.")
        print("       Replace PLACEHOLDER with CALIBRATED before reporting paper numbers,")
        print("       or re-run with --allow-placeholder for a development check.")
        return 1
    print("[OK] all blocks are LITERATURE or CALIBRATED; paper-reportable.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
