# Codex Reviewer-2 Critique -- 2026-04-14 16:57

> Codex (GPT-5.4 high via tmux agents:codex-1), reviewer posture, reject
> default. Read Abstract + Intro + Methods + Data + Discussion + PAPER_PLAN.md
> + docs/REVIEWER_DEFENSES.md and produced a structured critique.
> Verdict: **Reject**.

---

## 1. LLM-mediated adaptive recalibration vs FLARE

> The manuscript's central novelty claim remains too close to FLARE. The
> Introduction says the novelty is that "the choice of what to re-fit is
> made by natural-language reasoning" (`manuscript/01_introduction_draft.md:18`),
> but FLARE already used GLM with daily EnKF updates of both states and
> selected parameters. The delta here is a controller heuristic, not a new
> scientific class of model-observation coupling.

**Implication**: Contribution C1 needs to be re-framed as an *operational
controller* that sits on top of a physics-based DA system, unless the authors
can show a formal decision problem or failure mode where LLM control dominates
parameter/state DA.

## 2. Triple-arm ablation -- SOP is not a fair ceiling

> The triple-arm ablation is not yet convincing. The SOP arm is defended as
> "not authored by this paper" (`manuscript/01_introduction_draft.md:22`),
> but a transliterated SOP is still a low-ceiling rule system that lacks the
> model-based look-ahead the LLM arm is allowed to use. That makes the
> comparison vulnerable to "baseline constrained to lose by construction."

**Implication**: Need a fourth arm with the same tool budget as the LLM but
driven by a non-LLM adaptive controller -- expert-authored rule system,
Bayesian optimization, rule search, or human-operator replay.

## 3. Lake Erie does not establish transferability

> The Lake Erie section does not establish transferability.
> `manuscript/05_discussion_template.md:22` claims the framework was
> "applied unchanged," but the plan file requires new loaders, new lake
> config, and a swapped taxonomy module. That is framework porting by the
> authors, not a clean demonstration that the method transfers.

**Implication**: Remove the word "unchanged" from the Lake Erie claim and
present Erie as a ported feasibility vignette, unless an external team or
zero-code transfer is shown.

## 4. Weakest single sentence

> `manuscript/05_discussion_template.md:22`: "It refutes only the objection
> that the test-bed constitutes replication rather than transferability."
> One case study with changed I/O and changed taxonomy does not refute that
> objection.

## 5. Missing entirely (Water Research reviewer will demand)

- Reservoir-specific validation of Sentinel-2 NDCI against in-situ chl-a
- Event-count sufficiency and class balance per lake and alert level
  (without it, F1 and lead-time claims are uninterpretable)
- Calibration identifiability and uncertainty treatment for AED2 parameters
  inherited from Falling Creek and recalibrated per lake
- A reproducibility protocol for the LLM arm: model version, prompt lock,
  seed / determinism policy, retry policy, tool-call budget, backend
  sensitivity
- Real external validation beyond one author-ported case study

The draft is also visibly not review-ready: placeholder citations, unfilled
numbers, and template-only claims remain.

## 6. Rating

**Reject.**

---

## Recommended actions (verbatim)

1. Reframe contribution 1 as an operational controller layered on top of
   physics-based DA, unless the authors can show a formal decision problem
   or failure mode where LLM control dominates parameter/state DA.
2. Add a fairer baseline family: expert-authored non-LLM adaptive
   controller, Bayesian optimization / rule search, or human-operator
   replay. The current SOP arm is insufficient on its own.
3. Remove the word "unchanged" from the Lake Erie claim and present Erie as
   a ported feasibility vignette unless an external team or zero-code
   transfer is shown.
4. Add reservoir-specific validation of Sentinel-2 NDCI against in-situ
   chlorophyll, site / event count table, and uncertainty / sensitivity
   analysis for recalibration choices.
5. Do not submit before the placeholder citations and template claims are
   replaced by executed evidence.
