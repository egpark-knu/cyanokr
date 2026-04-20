# Residual Causal-Language Audit — Gemini-1 Independent Review

> Timestamp: 2026-04-16 20:00 KST
> Reviewer: gemini-1 (independent AI peer, not part of prior Codex rounds 1-6)
> Scope: post-Gate 2f observation-only softening discipline

## What was audited

Four files that had been softened over Gate 2c/d/e/f cycles from causal/mechanistic claims to observation-only language:

1. `manuscript/02_methods_draft.md` §2.3 (GLM+AED2, Software-determinism disclosure)
2. `manuscript/04_results_template.md` §4.1 + §4.4 Gate-2 prelude
3. `manuscript/05_discussion_template.md` §5.5 Limitations
4. `CHECKLIST.md` W2 section + Current snapshot

## Gemini-1 verdict

**CLEAN — no residual causal language found. PASS. `[REVIEW:GEMINI:APPROVED]`**

Quoted: "The audited files strictly adhere to the 'observation-only, mechanism deferred' posture. Mechanistic terms like 'thread-order sensitivity' and 'non-determinism' are appropriately qualified as 'initial expectations' that the current observations do not 'confirm or refute.' Forbidden shorthand such as '3-fixed' or 'multi-basin' has been entirely replaced with disciplined observational phrases like 'small set of repeating T_final values,' and all causal attributions are explicitly deferred to future work."

Also noted: the physical-cluster-retry wrapper is correctly described as "a pragmatic mitigation, not a fix," which avoids implying a diagnosed software bug.

## What this means

- The softening discipline applied across Gate 2c→2e→2f rounds held under independent audit
- No paragraph slipped through with a hidden causal claim
- The (c1) provisional-pending-replication scope is structurally protected by the prose itself, not just by §4.4 prelude framing

## What remains gated

- The §4.4 numerical placeholders `[NUM]_{llm_*}` / `[NUM]_{sv1_*}` / etc. remain empty pending codex-1 LLM arm delivery and subsequent integration review
- Gemini-1's audit did NOT cover `CHECKLIST:52` (Watershed-export empirical ±1σ NIER A-code station pending); that is a different open item, not a causal claim
- Future W3/W4 work may introduce new causal language; re-run this audit after any §2.3/§4.1/§4.4/§5.5 edit

## Follow-on

- No fix needed this cycle
- Logged for morning review as independent verification that the softening held across 5 files
