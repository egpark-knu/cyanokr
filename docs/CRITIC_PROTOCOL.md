# Codex-Adversarial Critic Protocol

> Established 2026-04-14. Every significant artifact triggers a blocking
> critic pass before the next step. Verbosity is treated as a failure mode.

## When to invoke

| Artifact type | Critic spawn | Wait for verdict |
|---------------|--------------|------------------|
| SCOPE edit | Yes | Yes |
| Intro / Methods / Discussion draft | Yes | Yes |
| New code module (src/**/*.py) | Yes | Yes |
| Figure (after generation) | Yes | Yes |
| Reference addition | No (per-DOI) | — |
| Telegram progress update | No | — |

## Critic prompt template (paste + tailor)

```
You are a Water Research (IF ~12.8) reviewer. Read [FILE] in isolation.
Already addressed (skip these): [LIST_OF_FIXED_CONCERNS].
Find: (a) novelty over-claims, (b) methodological gaps, (c) verbosity.
Report in ≤300 words. Structured as 3 bullets.
Do not suggest adding content. Only cut, sharpen, or kill claims.
```

## Verbosity test

After each draft edit, the orchestrator checks:

- Any paragraph ≥ 7 sentences → cut
- Any sentence ≥ 40 words → split
- Any section with > 2 "explicitly" / "specifically" / "importantly" → remove them
- Any argument that survives only through hedging ("may", "could", "might") → commit or cut

## Spawn pattern

```python
from subprocess import run
run(["claude-code", "subagent", "code-reviewer",
     "--input", artifact_path, "--brief"])
```

(In this conversation the Agent tool with `manuscript-writer` + devil-advocate prompt is used; see REVIEWER_DEFENSES.md for examples.)
