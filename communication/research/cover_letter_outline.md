# Cover Letter Outline — CyanoKR

> Target: Environmental Modelling & Software (EMS) or Journal of Hydrology
> Prepared: 2026-04-18

## Dear Editor,

We submit "CyanoKR: An LLM-Agent Decision-Support Framework for Cyanobacterial HAB Early Warning in Korean Reservoirs" for consideration as an Original Research Article in [Environmental Modelling & Software / Journal of Hydrology].

## Why this paper matters (2-3 sentences)

Existing LLM-water applications leave the physics model outside the agent's reasoning loop. CyanoKR is the first framework where an LLM agent serves as an operational controller ON TOP of a coupled lake model (GLM+AED2), critiquing and re-running the simulation against multi-source satellite and in-situ observations through a Model Context Protocol interface. This bridges the gap between process-based DA and AI-driven decision support for HAB management.

## Key contributions

1. **Framework architecture**: MCP-based tool interface that is model-agnostic and taxonomy-swappable (demonstrated via Lake Erie CyAN porting)
2. **Honest scope**: Single-lake proof-of-concept at Soyang with thermal validation across 5 reservoirs. The AED2 biogeochemical default-parameter transfer failure (3–30× chl-a overestimation at non-Soyang lakes) is disclosed as negative evidence, not hidden.
3. **Null findings reported as such**: LLM ≈ BOA on thermal perturbation (Δ = −0.045 °C); 3DVAR-nudge outperforms LLM on single-channel thermal (14/15 decisions) — confirming that the LLM's value is in multi-channel reasoning, not single-channel bias correction.
4. **Reproducibility**: Code, configurations, audit logs, and a pre-registered git tag released under Apache-2.0.

## What this paper is NOT

- Not a 5-lake validated operational system (biogeochem calibration is follow-on scope)
- Not a claim that LLMs beat classical DA (the null + negative findings delimit the advantage)
- Not a black-box AI prediction paper (every decision is ensemble-posterior with traceable tool calls)

## Suggested reviewers

[TO FILL — domain experts in: GLM/AED2 modeling, LLM-agent applications in environmental science, Korean reservoir management]

## No conflicts of interest to declare.

Sincerely,
[Authors]
