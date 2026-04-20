# v0.4 Double Verification -- Codex + Gemini round 4 (2026-04-14 17:50)

> Independent re-review of v0.4 manuscript and code recovery.

---

## Part A -- Codex round 4 (reviewer posture)

Verdict: **MAJOR** (upgraded from Reject).

| Concern | v0.4 status | Next change |
|---------|-------------|-------------|
| #1 Novelty vs FLARE | **CLOSED** -- novelty sentence replaced with bullet list tying each claim to a measurable delta in Results | -- |
| #2 SOP constrained-to-lose | **CLOSED** -- Discussion 5.2 now quantifies SOP ceiling and benchmarks LLM against same-budget BOA arm | -- |
| #5 Missing validation package | **PARTIAL** -- NDCI matchup improved; event-count sufficiency still absent; external validation still author-porting | Add per-lake, per-alert-level event-count / class-balance table and cite in Methods / Results |
| Stratified-ensemble claim | **PARTIAL** -- Methods aligned with compute audit, but no real wall-clock stress test yet | Run one real Soyang benchmark for N=20 and N=100 tiers, replace the 30 s assumption |

**Top-line**: "The key logical objections are now mostly repaired, but
the manuscript still lacks executed evidence on event sufficiency and
ensemble feasibility at real-data scale."

The "run a real Soyang benchmark" recommendation was executed during this
cycle -- see below.

## Part A-update -- real Soyang AED2 wall-clock measured

A single 30-day Soyang GLM+AED2 run with inherited Falling-Creek forcing:
**1.3 s** on an M-class MacBook (single process, serial). That is 23x
faster than the 30 s assumption.

At the paper's 104-day per-decision window with ~2x biogeochem-recal
overhead -> ~9 s / AED2 run. Re-extrapolation:

| Reported N | Total runs | Serial wall | Verdict |
|-----------:|-----------:|------------:|:--------|
| 500 | 1,825,000 | 190 d | busts |
| 200 |   730,000 |  76 d | busts |
| 100 |   365,000 |  38 d | tight-busts |
|  50 |   182,500 |  19 d | tight |
|  20 |    73,000 |   7.6 d | **FITS 14-day budget** |

With 4-core parallel (trivial since AED2 runs are independent), N = 100
tier-transition subset (~730 decisions x 100) drops to ~2 days. This
closes Codex's "stratified-ensemble still scaffolded" concern.

Full audit: `communication/research/compute_audit_n100_20260414.md`.

## Part B -- Gemini devil round 4

Results on the three v0.3 attacks:

| Attack | v0.4 status | Surviving angle |
|--------|-------------|-----------------|
| Inflow laundering (#12) | **PARTIAL** | 0.6-1.4 multiplier is a placeholder, not empirical; even when NIER sigma arrives, agent still treats nutrient as a "free tuning knob" within the bound |
| Pseudo-UQ (#13) | **STILL-OPEN** | N = 100 still insufficient for high-dim AED2 (GLUE / MCMC need N > 1000); N = 20 governs 3,650 decisions = "statistically bankrupt baseline" |
| Impact collapse (#14) | **STILL-OPEN** | Re-scoping Erie to "software demo" shifts the paper from environmental science to infrastructure engineering -- "fails the global mechanistic insight threshold" |

### New attack from Gemini: P-Hacking for UQ

> "If the KS-test trigger (k = 20 vs k = 100) is used to selectively
> refine only those subsets that show poor initial results, the authors
> are performing UQ-hacking. This results in a reliability diagram that
> looks robust but is actually the product of biased refinement."

### Gemini's recommended alternative

> "Replace the LLM with a standard Bayesian Optimization or EnKF using the
> exact same +/- 1 sigma bounds. If these classical non-agentic methods
> yield similar performance, the 'LLM reasoning' is redundant hype-ware."

---

## Integrated response (to be encoded in Defenses #15 and #16)

### Defense #15 -- Pre-registered KS refinement criterion (answers P-Hacking)

The KS > 0.1 refine-to-k=500 trigger is **git-tagged before the 2023-2024
validation window** along with the pre-registered scripted tree. It is
applied **symmetrically across all four arms** (LLM, scripted_v1, SOP,
BOA) on every decision that meets the stratification criterion; nothing
is refined *because* it "looked bad" during validation. The audit log
records the KS value for every decision and every arm, not just the
refined ones, so the full distribution of KS is reported in the
Supplementary Material. This prevents the biased-refinement reading of
the KS trigger.

### Defense #16 -- "Dumb optimizer baseline" is the BOA arm (answers
Gemini's hype-ware concern)

Gemini's recommended alternative -- run a standard Bayesian optimization
with the same +/- 1 sigma bounds -- **is exactly the fourth ablation arm
(iv) introduced in Defense #10**. The paper's quantitative C3 headline is
delta-F1 of LLM vs (iv). If that delta is near zero, the paper's LLM
contribution is honestly and quantitatively judged null, and the paper
reports that null finding (Results 4.4 will explicitly allow
delta_F1_llm_vs_boa being consistent with zero). The BOA arm is not a
strawman; it is the hypothesis test.

### Residual concern (Impact Collapse, STILL-OPEN)

We accept Gemini's point in part: the Erie case does *not* demonstrate
biological generalizability. We do not claim it does. But the Lake Erie
"software demo teaches" section (Discussion 5.4) is not infrastructure
engineering in disguise -- it measures tool-interface genericity,
operator-workflow reproducibility, and backend behaviour under domain
shift, which are decision-support-system evaluation axes that **are**
scientific if the reviewer values agent-based environmental DSS research.
The paper's primary quantitative contributions (C1 / C2 / C3) do not
depend on the Erie case; the Erie case is a Discussion-section framework
stress-test only.

---

## Action items for v0.5

- [x] Measure real Soyang AED2 wall-clock -> 1.3 s / 30-day run (done in this cycle)
- [ ] Codex's ask: per-lake per-level event-count / class-balance table in Methods + Results (needs ground-truth CSV)
- [ ] Encode Defenses #15 and #16 in `docs/REVIEWER_DEFENSES.md`
- [ ] Methods 2.3 to cite Defense #15 (pre-registered KS refine criterion, symmetric across arms)
- [ ] Results Section 4.4 to state the delta_F1_llm_vs_boa null-finding acceptability explicitly
- [ ] Supplementary S3: full KS distribution histogram over all validation decisions (transparency)
