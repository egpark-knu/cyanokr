# CDS (ECMWF Climate Data Store) API setup -- info for PI / team to forward

## Why this is the only remaining external blocker

CyanoKR W2 calibration needs hourly ERA5 reanalysis met-forcing (T2m,
dewpoint, U10/V10 wind, SSRD shortwave, STRD longwave, total precipitation,
surface pressure) at each of the five Tier A reservoir centroids for
2018-01-01 .. 2024-12-31. The fetcher is implemented at
`src/io/era5.py` and orchestrated by
`scripts/01_fetch_real_forcing.sh`. With the NIER OpenAPI now live, ERA5
is the **only** missing input. K-water (WAMIS keyless) and NIER (data.go.kr
ServiceKey already in `~/.mas/datagokr_keys.json`) work end-to-end --
verified for Soyang 2024-08-01..15 in commit ``v0.8.1``.

## What needs to happen (~10 minutes, free)

1. **Register**: <https://cds.climate.copernicus.eu/user/register>
   (Korean academic emails accepted; no payment.)
2. **Accept the ERA5 license** at the dataset page
   <https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels>
   (button is on the right column near "Download data").
3. **Copy the API key** from <https://cds.climate.copernicus.eu/profile>
   ("API Token" section). It looks like
   ``<UID>:<long-hex-string>``.
4. **Create `~/.cdsapirc`** on the same machine that runs
   `scripts/01_fetch_real_forcing.sh` with exactly these two lines:

   ```text
   url: https://cds.climate.copernicus.eu/api
   key: <UID>:<your-API-token>
   ```

   (No quotes, no extra whitespace.)

5. **Sanity check** (PI or team can run this; takes 30 seconds):

   ```bash
   cd ~/Dropbox/myproj/dev_260414_reservoir
   .venv/bin/python -c "from src.io.era5 import check_credentials; print('CDS creds OK:', check_credentials())"
   ```

   Should print ``CDS creds OK: True``.

6. **First real fetch** (this is the only step that needs network bandwidth;
   ~5-30 minutes per lake depending on CDS queue):

   ```bash
   bash scripts/01_fetch_real_forcing.sh                  # all 5 lakes 2018-2024
   # or test one lake first:
   bash scripts/01_fetch_real_forcing.sh soyang 2018-01-01 2024-12-31
   ```

   On success, every lake gets:
   - `data/raw/era5/<lake>_<start>_<end>.nc` (full ERA5 hourly NetCDF)
   - `data/processed/<lake>/met.csv` (daily-aggregated GLM met forcing)
   - `data/processed/<lake>/dam_ops.csv` (WAMIS keyless K-water)
   - `data/processed/<lake>/nier_wq.csv` (NIER chl-a / TN / TP / DO)

## Why the team should do this and not me

The CDS UI requires interactive license acceptance per Copernicus terms; an
agent cannot click through that. Once the `~/.cdsapirc` file exists, every
subsequent run is fully automated. The same file also unblocks any other
ECMWF dataset the team may want later (ERA5-Land, CAMS, Sentinel-3 OLCI
chl-a re-analysis, etc.).

## What I will NOT do without this file

- I refuse to scrape ERA5 from third-party mirrors (license-incompatible).
- I will not fall back to coarser reanalysis products without an explicit
  decision because that would break the "meteorology never tuned post-hoc"
  promise in Methods §2.1 step 5 of the manuscript.

## Provenance

- This document was generated 2026-04-14 ~20:50 KST after CyanoKR
  v0.8.1 (commit on `master`). NIER subscription approval landed the same
  evening; ERA5 (CDS) is now the only outstanding external dependency.
