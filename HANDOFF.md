# CyanoKR Manuscript Handoff Document
> Last updated: 2026-04-19
> Status: Strengthened manuscript ready for Ecological Informatics (Elsevier). EMS desk reject (ENVSOFT-D-26-01150) resolved — resubmitting to EI with framework/software focus.
> Target: Ecological Informatics (Elsevier, IF ~5.8)
> Key changes from EMS version: 4-arm→2-arm, defensive tone removed, framework/software contribution emphasized, Table 5 values verified against CSV data, title reframed.

## Current State

### Manuscript
- Title: "CyanoKR: An LLM-agent framework for cyanobacterial bloom early warning in Korean multi-purpose reservoirs"
- Authors: Eungyu Park, Taeyu Kim, Jangwon Park (KNU + GeoAI Alignment)
- Target journal: Environmental Modelling & Software (Elsevier)
- Word count: ~10,000 (body text)
- Sections: Abstract, 1-Introduction, 2-Methods, 3-Data, 4-Results, 5-Discussion, 6-Conclusion, Acknowledgements, Data Availability, Declarations, References

### Submission Package (`submission/`)
- `CyanoKR_manuscript.docx` - Main manuscript (TNR 12pt, double-spaced, line numbers)
- `cover_letter.docx` - EMS editor letter
- `Supplementary_Material.docx` - Supplementary item list
- `Fig1-5.png` - High-resolution figures
- `supplementary/` - 14 CSV data files (S1-S10)

### MD Source Files (`manuscript/`)
- `00_abstract_template.md` through `08_declarations.md`
- `references.md` - 24 references, EMS format
- `cover_letter.md`

## Key Results
1. Thermal RMSE 3.91 deg C (Landsat aggregate, 5 lakes, Jun-Sep 2024)
2. Per-lake rmax calibration: chl-a RMSE 1.0-20.3 mg/m3
3. Daecheong 3-day Warning lead time (2024-08-14 event)
4. LLM vs BOA: mean +0.91 vs +0.86, median +0.44 vs +0.75 (N=15)
5. 3DVAR nudge wins 14/15 on single-channel thermal (negative finding)
6. Lake Erie I/O portability demonstrated

## Critical Bug Fixed
- glmpy wrapper: sim.run() overwrites patched AED2 CSV via internal prepare_all_inputs()
- CSV rewriter: integer method-selector flags converted to float, crashing AED2 Fortran parser
- Fix: direct GLM binary invocation + original formatting preservation
- Impact: enabled all 5-lake calibration and revealed LLM-BOA exploration-exploitation tradeoff

## BoN Review Summary (3 independent reviewers)
- Reviewer 1 (structure): 6 CRITICAL -> all fixed (RMSE inconsistency, table citations, KGE removed)
- Reviewer 2 (scientific): 3 CRITICAL -> all fixed (stale delta, storage range, orphan refs)
- Reviewer 3 (journal): 3 CRITICAL -> all fixed (Acknowledgements, units, acronyms)

## Quality Checks Passed
- All `^` converted to Unicode superscripts
- All code-style names converted to academic prose
- All `[cite:]` converted to (Author, Year)
- All external file paths removed (-> Supplementary/Data Availability)
- follow-on study: 0 mentions (consolidated)
- C1/C2/C3 format -> standard "objectives threefold" format
- Table 1-5: all cited in body, all have descriptive captions
- Fig. 1-5: all cited in body, all have descriptive captions
- References: 24 entries, 0 orphans, hanging indent applied
- AI declaration: Elsevier official template
- MCP citation: Anthropic, 2024 (consistent with arXiv convention)

## How to Rebuild DOCX
```bash
# 1. Merge MD files
cd manuscript/
cat 00_abstract_template.md > /tmp/merged.md
for f in 01_introduction_draft.md 02_methods_draft.md 03_data_section_draft.md \
         04_results_template.md 05_discussion_template.md 06_conclusion.md \
         07_figures_tables.md 08_declarations.md references.md; do
    echo -e "\n\n" >> /tmp/merged.md
    cat "$f" >> /tmp/merged.md
done

# 2. Generate DOCX
python3 ~/.../paper_to_docx.py --input /tmp/merged.md --output submission/CyanoKR_manuscript.docx

# 3. Post-process (title center, heading left, table captions, ref hanging indent)
python3 post_process_docx.py  # see inline script in session history
```

## For Reviewer Response
If a revision is requested, the key files to modify are:
- `manuscript/04_results_template.md` - Results (most likely target)
- `manuscript/05_discussion_template.md` - Discussion/Limitations
- `manuscript/01_introduction_draft.md` - Claims/objectives
- `output/logs/` - Source data for all reported statistics

## Archive
- `archive/glm_ensemble_runs/` - 50 Daecheong GLM ensemble run directories (cyanokr_daecheong_*)
- `archive/gate2_soyang_run_listing.txt` - Directory listing of 451 deleted Soyang GLM perturbation runs (28GB, deleted 2026-04-19)

## Deleted (recoverable by re-running)
- `tmp/gate2_glm_runs/soyang/` - 451 dirs, 307 output.nc files, 28GB total
  - BOA arm runs: `2024-MM-DD_iter_NN` (15 dates x 10 iters = 150 runs)
  - LLM arm runs: `llm_arm_2024-MM-DD_iter_NN` (150 runs)
  - LLM replay (post-fix): `llm_replay_2024-MM-DD_iter_NN` (150 runs)
  - All results already extracted to `output/logs/*.csv` (S5-S7 supplementary tables)
  - To regenerate: run `src/analysis/gate2_boa_runner.py` and `src/analysis/llm_arm_runner.py`

## Known Remaining Issues (non-blocking)
- Long sentences (57 over 40 words) - could be split for readability
- "provisional-pending-replication" tag on Section 4.4 - unconventional language
- Supplementary S2 (NDCI correction log) referenced but actual CSV not in supplementary/
