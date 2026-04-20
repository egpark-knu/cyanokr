# v0.7 Cycle-4 Queue Status -- 2026-04-14 19:00

> Watchdog priority-task inject with four items (a)-(d). This log
> records immediate actions and blockers.

| Item | Status | Evidence |
|------|--------|----------|
| (a) README / PAPER_PLAN cross-reference to CHECKLIST.md | DONE | README.md intro block + PAPER_PLAN.md §13 'Where to look next' |
| (b) Codex + Gemini round-7 audit of v0.7.2 prose conversion | IN PROGRESS | dispatched to tmux agents:codex-1 and agents:gemini-1 |
| (c) data.go.kr key arrival → watershed σ → audit_bounds green | BLOCKED (external) | waiting on teammate-provided API key; stub already in place at `src/io/watershed_export_sigma.py` |
| (d) Supp S3 / S5 populate from post-W2 data | BLOCKED (W2 dependent) | templates exist at `manuscript/supplementary/S3_ks_distribution_template.md` and `S5_llm_reasoning_traces_template.md` |

## (a) Cross-reference additions

- `README.md` intro block now pointers: SCOPE.md, CHECKLIST.md, PAPER_PLAN.md, docs/W1_ARTIFACTS.md, docs/W2_PRIORITIES.md, docs/REVIEWER_DEFENSES.md.
- `PAPER_PLAN.md` §13 "Where to look next" points external LLM collaborators at CHECKLIST.md, docs/REVIEWER_DEFENSES.md, communication/research/, and the `scripted_v1_preregistered` tag.

## (b) Round-7 dispatch

- Codex (agents:codex-1): asked whether v0.7.x compression dropped any Defense content from rounds 2-6, whether prose conversion hurt clarity, and a new top-line rating.
- Gemini (agents:gemini-1): given the Methods 2.7 post-prose paragraph verbatim, asked whether bullet → prose lost the 5-mechanism structure, and invited to produce one new attack that specifically targets the compressed paper (ambiguity from brevity, scope-creep from phrase removal).

Results will be integrated into Defenses #19+ or flagged as compression-specific residuals.

## (c) / (d) blockers unchanged

(c) NIER inflow-gauge ingest is gated on the data.go.kr API key. The
Python module `src/io/watershed_export_sigma.py` is ready and covered by
a regression test; once `data/raw/nier_inflow/*.csv` is populated, running
`.venv/bin/python -m src.io.watershed_export_sigma` will write
`configs/nutrient_inflow_sigma.yaml` and `make audit_bounds` will return 0.

(d) Supp S3 (KS distribution per arm) and Supp S5 (N = 20 sampled reasoning
traces with scripted_v1 rule-trace counterparts) fill only after W2 real
forcing + full validation runs produce an audit log. Templates already
commit the seed and sampling protocol.

## Next-cycle candidates (once round-7 lands)

- If Codex round-7 flags any Defense content lost in v0.7.x, restore in a
  targeted edit (preserve compression on other paragraphs).
- If Gemini round-7 produces a new compression-specific attack, add
  Defense #19 with a one-sentence manuscript response.
- Consider a README top-level status badge table (Codex rating / Gemini
  severity / regression / Korean audit / bounds audit) for quick visual.
