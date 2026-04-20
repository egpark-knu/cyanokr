# NIER Historical Inflow-Gauge Smoke Test — 2026-04-15 02:05 KST

## Why this note exists

`communication/research/v07_cycle4_status_20260414.md` item (c) was
documented as:

> (c) data.go.kr key arrival → watershed σ → audit_bounds green
> Status: BLOCKED (external) — waiting on teammate-provided API key;
> stub already in place at `src/io/watershed_export_sigma.py`

The data.go.kr ServiceKey was confirmed live in the 14 April
afternoon session and now drives the `src/io/nier.py` loader that
produced the v0.9.7 thermal-skill table against NIER in-reservoir
B-coded stations. Sleep-phase watchdog (02:00 KST) re-checked item
(c) and smoke-tested the historical-data path — the API **does**
serve the 2015-2019 reference window required by Methods §2.1 step 5
(nutrient-inflow ±1σ bound, watershed-export empirical distribution).

## Smoke-test result (2026-04-15 01:58 KST)

Station `1012A30` (소양강1, Inje Sagumi-gyo — upstream Soyang River,
2015-01-01 to 2019-12-31):

```
rows:        60
year span:   2015 to 2019
tn_mg_l:     54 non-null
tp_mg_l:     54 non-null
chla_mg_m3:  54 non-null   (bonus — chl-a also present)
```

Cadence ≈ 1 record / month, matching the published NIER grab cadence.
90 % completeness for TN/TP, fully sufficient for a ±1σ envelope per
season (typically 12-16 samples per season over 5 years).

## Item (c) is unblocked — but needs a scientific decision

`src/io/watershed_export_sigma.py` is ready: give it a CSV at
`data/raw/nier_inflow/nier_inflow_<lake>.csv` with columns
`date, tn_mg_l, tp_mg_l`, and it writes
`configs/nutrient_inflow_sigma.yaml` per-lake per-season.

The scientific question the sleep-phase agent cannot answer alone:

> **For each Tier A reservoir, which A-coded NIER station best
> represents watershed-export at the reservoir inflow?**

Candidate A-coded stations (screened from
`nier_station_discovery_20260414.json`; keyword-only matches flagged):

| Lake | Plausible inflow candidates | False positives (exclude) |
|---|---|---|
| Soyang | `1012A30` 소양강1 (인제 사구미교, upstream Soyang R.), `1012A40` 소양강2 (춘천 세월교) | `3301A10`/`A15` (전북 완주 소양천 — different basin) |
| Chungju | `1003A70` 제천천5, `1003A71` 제천천4, `1003A72` 동달천 (upstream tributaries) | `1003A74` 충주댐 (dam axis, in-reservoir); `1003A75`/`A85` (downstream of dam) |
| Daecheong | — NONE obviously upstream-inflow among the 2 A-coded stations | `3008A40` 대청댐 (dam axis), `3008A52` 대청 (downstream) |
| Andong | `2002A33` 용계천, `2002A37`/`A40`/`A50` 반변천, `2001A60` 안동1 | `1018A36` 중랑천 (서울 — different basin), `2003A10`/`A12` (downstream of dam) |
| Yongdam | `3002A40` 용담 (전북 진안군 송풍리 — in-basin) | `1007A63`/`A90` 용담천/가정천 (경기도 양평), `1022A10` 한탄강1 (경기도 포천) |

## What the sleep-phase agent did NOT do

- Did not pick a single station per lake (requires watershed area /
  discharge data to weight upstream tributaries or select the most
  hydrologically representative gauge).
- Did not pull the 2015-2019 TN/TP records for all 5 lakes (one smoke
  test on Soyang only; scaling up without the station-selection
  decision would waste pulls that might be redone).
- Did not populate `data/raw/nier_inflow/` (that write is contingent
  on station selection).
- Did not touch `configs/nutrient_inflow_sigma.yaml` or
  `configs/perturbation_bounds.yaml`.
- Did not run `src/io/watershed_export_sigma.py`.
- Did not touch `audit_bounds` or any regression test.

## Suggested morning action

1. User reviews this candidate list + overrides selections if needed.
2. Claude (morning session) pulls 2015-2019 for the selected stations
   and populates `data/raw/nier_inflow/`.
3. `src/io/watershed_export_sigma.py` computes
   `configs/nutrient_inflow_sigma.yaml`.
4. If acceptance criteria pass (CALIBRATED on all 4 seasons at
   ≥ 12 samples each), promote the computed σ into
   `configs/perturbation_bounds.yaml` (replace `PLACEHOLDER` 0.6-1.4
   multiplier with the real ±1σ envelope).
5. Re-run `make audit_bounds` and confirm green.

## Daecheong special case

No A-coded upstream inflow station in the discovery probe. Options:
(a) widen the probe beyond the v0.7 basin-keyword filter; (b) use
Geum-basin upstream station (3001/3003/... code ranges) even if not
directly in the Daecheong sub-basin; (c) accept that Daecheong has to
inherit a broader Geum-watershed σ rather than a Daecheong-specific
one. The paper's Defense #12 anchor already accepts cross-basin
empirical borrowing with a transparency flag, so (c) is defensible
but should be an explicit user decision.
