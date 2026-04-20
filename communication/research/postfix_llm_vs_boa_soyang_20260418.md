# Soyang POSTFIX LLM vs BOA Comparison (2026-04-18)

- Scope: `postfix-replication:single-backend-claude-sonnet-46`
- LLM replay source: `output/logs/llm_arm_matched_pair_soyang_claude_sonnet_46_2024-06-01_2024-09-30.csv`
- BOA artifact: `output/logs/gate2_boa_matched_pair_soyang_POSTFIX_2024-06-01_2024-09-30.csv`

## Summary

| Arm | mean_delta | median_delta | cluster_acceptance_rate | fraction_improved | bounds_violation_count |
| --- | ---: | ---: | ---: | ---: | ---: |
| LLM POSTFIX | 0.9106 | 0.4392 | 0.7500 | 0.9333 | 0 |
| BOA POSTFIX | 0.8586 | 0.7505 | 0.7692 | 1.0000 | 0 |

## Direct gaps (LLM - BOA)

- `mean_delta`: `+0.0520 C`
- `median_delta`: `-0.3113 C`
- `cluster_acceptance_rate`: `-0.0192`
- `fraction_improved`: `-0.0667`

## Interpretation

The pre-fix null finding (`Delta = -0.045 C`) is not preserved numerically under the POSTFIX replay. Post-fix Soyang remains a close comparison rather than a decisive LLM advantage: the LLM arm is slightly better on mean delta, worse on median delta, slightly worse on cluster acceptance, and worse on fraction improved.
