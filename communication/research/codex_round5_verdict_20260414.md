# Codex Round 5 Verdict -- 2026-04-14 18:12

> After v0.5 edits (Table 1 event-count scaffold, perturbation-bounds
> YAML, audit_bounds target, Supplementary S3 template, BibTeX regen),
> Codex was asked to re-verify the two remaining v0.4 PARTIALs:
>   (A) #5 event-count sufficiency + external validation
>   (B) stratified-ensemble wall-clock demonstration

---

## (A) Event-count sufficiency / external validation

**Status**: PARTIAL (still)

> "Table 1 still contains `[NUM]_{n_caution_soyang}` etc. in
> `manuscript/03_data_section_draft.md:62`, and the authors explicitly
> admit that real numbers are blocked on KAAS-archive scrape. External
> validation is also still only author porting, not an independent-site
> biological validation."

**Most efficient next change (per Codex)**:

Populate Table 1 with **real** per-lake / per-level counts and cite the
n < 5 exclusion rule again in Results 4.3.

## (B) Stratified-ensemble wall-clock demonstration

**Status**: CLOSED

> "The stratified-ensemble feasibility claim is now backed by measured
> wall-clock, not hand-waving: 'N = 20 ... 7.6 days' and
> 'Tier-transition ... N = 100 ... ~2 days with 4-core'."

## Top-line rating

**Still reject.** The single blocker is the missing real
event-count / class-balance evidence. It must appear in Table 1 of
Section 3.7 and be tied to the headline-F1 inclusion / exclusion rule in
the Results section.

## Path forward

1. Attempt `src/io/algae_alert_playwright.py` scrape against the NIER
   portal (best-effort, brittle).
2. Complementary: manually seed ~5-10 well-documented KAAS events per
   lake from MOE press-release summaries verified via WebSearch. This
   would un-block Table 1 for a minimum viable event count even before
   the full scrape.
3. Only after (1) or (2) lands: Table 1 NUM -> real numbers; Codex
   re-verification expected to flip (A) to CLOSED.

## Note on external validation residual

"External validation is still only author porting" is accepted as a
genuine residual. The paper does not claim independent-site biological
validation -- only framework I/O portability. A reviewer who refuses to
accept the DSS-evaluation framing of Section 5.4 (the three "software
demo teaches" axes) cannot be appeased without a separate Erie
biological recalibration, which is explicitly scoped as future work in
Discussion 5.4.
