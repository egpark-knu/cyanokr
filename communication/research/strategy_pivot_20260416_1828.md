# Strategic Pivot — User Direction 2026-04-16 18:28 KST — **SUPERSEDED 18:32**

> **SUPERSEDED 2026-04-16 18:32 KST** by user message: "아니야.. codex가 더
> 합리적이면 codex 의견 따르자". The 18:28 / 18:29 pivot (agent-front,
> near-nowcasting) is withdrawn in favor of the earlier Codex strategic
> recommendation (policy-grounded uncertainty arbitration architecture,
> hidden-LLM framing, Water Research primary with RSE alternate).
>
> This document is retained as a record of the short-lived pivot, not as
> active direction. Downstream code / manuscript edits continue to honor
> the Codex framing, NOT the pivot below.
>
> **Active authoritative strategy**: see
> `communication/research/high_impact_strategy_20260416.md` (Codex
> recommendation, unchanged since 14:13 KST today). "Agent를 전면에 밀어"
> is NOT the current direction; near-nowcasting horizon adjustment is
> deferred pending Codex review of its compatibility with the
> uncertainty-arbitration framing.
>
> ---
>
> Original content of 18:28 pivot preserved below for audit trail.
>
> ---

## User message (original Korean)

> 너무 높은데 내려고 고생하지 말자.. 적절한데 내고 대신 agent를 전면에 밀지 뭐..
> 에이전트는 높은 저널 잘 안 받아주니까

## Translation and intent

1. **Stop targeting Nature-tier / Nature Water / Nature Communications**.
   Reason stated: AI-agent papers face elevated reviewer resistance at top-
   tier journals.
2. **Submit to an appropriate-tier journal** — Water Research (IF ~12) as
   primary, or a tier below if it accommodates the agent framing better.
3. **Push the AI-agent angle to the front** of the paper instead of hiding
   it behind "physics + decision architecture" framing.

## Direction contrast with earlier Codex guidance

Codex-1 strategic review (2026-04-16 14:13) recommended:
> "Stop selling 'LLM reasoning' and instead sell policy-grounded
> uncertainty arbitration across heterogeneous evidence streams under
> explicit error envelopes. A scientific decision architecture, not an
> AI demo."

User's new direction is the OPPOSITE angle:
- Codex said: hide the LLM, lead with architecture
- User says: lead with the agent, match the journal to that framing

Both can be valid depending on target-journal fit. Codex's advice was
oriented toward Nature-tier ceiling; User's advice is oriented toward
AI-agent-receptive mid-tier journals.

## Target journal revision

Previously (high_impact_strategy_20260416.md):
- Primary: Water Research (IF ~12)
- Alternate: Remote Sensing of Environment (IF ~13)
- Not realistic: Nature Water (IF 28), Nature Communications (IF 17)

Revised (after user pivot):
- **Primary: Water Research** (unchanged ceiling)
- **Alternate candidates that welcome agent framing**:
  - Environmental Modelling & Software (IF ~5-6, explicitly AI/agent friendly)
  - Journal of Hydrology (IF ~6-7, accepts ML/AI papers)
  - ES&T (IF ~11, more skeptical of "just an LLM paper" but open to decision-support systems)
- **Abandoned**: Nature Water / Nature Comm / Nature Sustainability

## Revised contribution framing

Previous (per Codex): "policy-grounded uncertainty arbitration architecture"
Revised (per User): "LLM-agent operational controller for regulator-grounded
cyanobacterial HAB early warning" — agent in the SUBJECT position, not
hidden behind the substrate.

**Further refinement (user message 2026-04-16 18:29)**:
> "에이전트가 수질 near nowcasting 하는걸로"

The framing is specifically **near-nowcasting** for water quality — a
shorter-horizon, more modest, and more defensible claim than 7-day /
14-day forecasting + decision-support. This matches:
- Evidence we actually have (NDCI + in-situ + GLM run for summer 2024)
- What the agent operationally does at each decision date (ingest latest
  observations, critique current-state GLM, propose short-horizon
  reruns)
- The W3 / W4 gap: full 2018-2024 hindcast + 14-day lead-time claims
  can be descoped; a "hours-to-days near-nowcasting" claim is within
  current evidence reach without the full ablation

Abstract opener adjustment (draft for later):
- Drop the "physics + decision architecture" intellectual framing as the
  lead sentence
- Drop the "7-day / 14-day forecast" ambition as the sold outcome
- Lead with "We present CyanoKR, an LLM-agent performing near-nowcasting
  (hourly-to-daily horizon) of reservoir water-quality state under
  regulator-grounded KAAS tiers..."
- Keep C1/C2/C3 novelty claims but tighten their horizon to the near-
  nowcast window (not the 7-day / 14-day the current draft still implies)

The 3DVAR-nudge comparison, four-arm ablation framework, and taxonomy-
portability arguments all survive the near-nowcasting rescoping.

## Impact on in-progress Gate 2 work

None. Gate 2c/d/e observation-only findings stand. The taint manifest and
branch-A verdict remain valid. Nothing in the mechanism investigation was
ceiling-dependent.

What DOES change:
- §4.4 Gate-2 prelude (already scope-limited to Soyang) remains correct
  observation-only — no re-scoping needed
- §1 Introduction's C1/C2/C3 claims survive both framings — no immediate
  rewrite
- Abstract opener + §5 Discussion framing will be revised after Gate 2
  full closure (post-Sentinel/HP review)

## Guardrails under refine-gate continuation

- User direction is a target-journal pivot, not a license to reintroduce
  speculative theorizing.
- "Agent to the front" does NOT override "이상한 이론 밀어붙이지 마".
- Mechanism claims about 3-fixed-T_final repetition remain deferred.
- HP + Sentinel review cycle continues for every manuscript edit.

## Immediate action

1. Log this direction change (this file).
2. Let refine-gate Round 2 continue with Codex review in flight.
3. Do NOT rewrite manuscript framing until Gate 2e Branch A §2.3 update
   is committed and verified.
4. Address the framing shift in Round 3 or later, when agents are free
   and the observation substrate is settled.
