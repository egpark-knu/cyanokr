"""Smoke test: Verify GLM installation works end-to-end via glm-py.

Uses bundled sparkling_lake example simulation to confirm:
  1. glm-py can load a .glmpy archive
  2. GLM binary runs
  3. Output netCDF is written

Run:
    cd /Users/eungyupark/Dropbox/myproj/dev_260414_reservoir
    .venv/bin/python notebooks/01_smoke_test_glm.py
"""
from __future__ import annotations
import os
import shutil
import tempfile
from pathlib import Path
from importlib import resources

import glmpy
from glmpy.simulation import GLMSim, glmpy_glm_path, GLM_VERSION

print("=" * 60)
print("GLM-py Smoke Test")
print("=" * 60)
print(f"GLM version: {GLM_VERSION}")
print(f"GLM binary: {glmpy_glm_path()}")
assert glmpy_glm_path() is not None, "GLM binary not found"

# Locate bundled example
bundled = Path(glmpy.__file__).parent / "data" / "example_sims" / "sparkling_lake.glmpy"
assert bundled.exists(), f"Bundle not found: {bundled}"
print(f"Example: {bundled.name} ({bundled.stat().st_size / 1024:.1f} KB)")

# Temp working dir
workdir = Path(tempfile.mkdtemp(prefix="glm_smoke_"))
print(f"Working dir: {workdir}")

try:
    # Load simulation from bundled archive (using from_file; .glmpy is zip archive)
    sim = GLMSim.from_file(str(bundled), str(workdir / "sparkling"))
    print(f"Loaded sim: {type(sim).__name__}")
    sim_dir = sim.get_sim_dir() if callable(getattr(sim, 'get_sim_dir', None)) else (workdir / "sparkling")
    print(f"Sim dir: {sim_dir}")

    # Run
    print("\nRunning GLM...")
    result = sim.run()
    print(f"Run finished. Return code: {result if isinstance(result, int) else 'ok'}")

    # Verify outputs
    output_dir = Path(sim.sim_dir_path) / "output" if hasattr(sim, 'sim_dir_path') else workdir / "sparkling" / "output"
    nc_files = list(output_dir.glob("*.nc"))
    print(f"Output netCDFs: {[f.name for f in nc_files]}")
    assert nc_files, "No .nc output"

    # Peek at first netCDF
    import netCDF4
    with netCDF4.Dataset(nc_files[0]) as ds:
        print(f"Variables: {list(ds.variables.keys())[:10]}...")
        if "time" in ds.variables:
            print(f"Time steps: {len(ds.variables['time'])}")

    print("\n✅ SMOKE TEST PASS")
finally:
    # Clean up temp
    shutil.rmtree(workdir, ignore_errors=True)
    print(f"Cleaned: {workdir}")
