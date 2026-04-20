# CyanoKR Makefile — one-command reproducibility.
#
# Usage:
#   make smoke                              # run W1 smoke tests
#   make glm LAKE=soyang START=2018-07-01 STOP=2018-08-01
#   make decide LAKE=soyang DATE=2018-08-15 [VARIANT=scripted|llm]
#   make validate                            # full thermal validation across 5 lakes
#   make fetch                               # real-forcing harvest (requires creds)
#   make reproduce LAKE=soyang DATE=2024-07-10   # regenerate a specific audit-log decision from cold start

PY    := .venv/bin/python
LAKE  ?= soyang
DATE  ?= 2018-08-15
START ?= 2018-07-01
STOP  ?= 2018-08-01
VARIANT ?= scripted

.PHONY: help smoke glm decide validate fetch reproduce clean test figures audit_compute audit_bounds bibtex

help:
	@echo "CyanoKR targets:"
	@echo "  make smoke          — run 4 bundled smoke-test notebooks"
	@echo "  make test           — run regression test suite (expected 10/10)"
	@echo "  make glm            — single GLM run (LAKE, START, STOP)"
	@echo "  make decide         — one agent decision (LAKE, DATE, VARIANT)"
	@echo "  make validate       — thermal validation across 5 lakes"
	@echo "  make fetch          — fetch real forcing (ERA5 + K-water) — needs creds"
	@echo "  make reproduce      — regenerate a specific decision from cold start"
	@echo "  make clean          — remove ephemeral GLM sim directories"
	@echo "  make figures        — render Fig 2-10 from source scripts"
	@echo "  make audit_compute  — N=100 ensemble feasibility audit (stratified ensemble claim)"
	@echo "  make audit_bounds   — perturbation-bounds placeholder gate (fails if PLACEHOLDER remains)"
	@echo "  make bibtex         — regenerate references.bib from manuscript/references.md"

smoke:
	$(PY) notebooks/01_smoke_test_glm.py
	$(PY) notebooks/02_end_to_end_smoke.py
	$(PY) notebooks/03_probe_auto_station_coverage.py
	$(PY) notebooks/04_full_agent_loop_demo.py
	$(PY) notebooks/05_triple_arm_ablation_demo.py
	$(PY) notebooks/06_w2_dryrun_smoke.py

w2_dryrun:
	$(PY) notebooks/06_w2_dryrun_smoke.py

test:
	$(PY) -m tests.test_regression

glm:
	$(PY) -c "from datetime import date; from src.glm_runner.wrapper import run_glm_for_lake; \
	r = run_glm_for_lake('$(LAKE)', date.fromisoformat('$(START)'), date.fromisoformat('$(STOP)')); \
	print(f'{r.lake}: {r.n_timesteps} steps, T_surf {r.surface_temp_init_c:.1f}->{r.surface_temp_final_c:.1f}°C')"

decide:
	CYANOKR_AGENT_VARIANT=$(VARIANT) $(PY) -m src.agent.mcp_driver --lake $(LAKE) --date $(DATE) --variant $(VARIANT)

validate:
	bash scripts/02_validate_thermal_all_lakes.sh

fetch:
	bash scripts/01_fetch_real_forcing.sh

reproduce: decide
	@echo "Check output/logs/agent_decisions.jsonl for the reproduced record"

clean:
	@find /tmp -maxdepth 1 -type d -name 'cyanokr_*' -exec rm -rf {} + 2>/dev/null || true
	@find /tmp -maxdepth 1 -type d -name 'falling_creek_reservoir' -exec rm -rf {} + 2>/dev/null || true
	@echo "Cleaned ephemeral sim directories."

figures:
	@for f in figures/fig2_study_area.py figures/fig3_thermal_structure.py \
	         figures/fig4_thermal_skill.py figures/fig5_chla_timeseries.py \
	         figures/fig6_alert_timeline.py figures/fig7_leadtime_violin.py \
	         figures/fig8_llm_vs_scripted_scatter.py \
	         figures/fig9_sensitivity_tornado.py \
	         figures/fig10_transferability_heatmap.py; do \
	    echo "--- running $$f ---"; \
	    $(PY) $$f || echo "  [WARN] $$f failed, continuing"; \
	done
	@echo "Fig 1 A and B are PaperBanana outputs (see output/figures/fig1_framework_A.png and _B.png)"

audit_compute:
	$(PY) -m src.analysis.ensemble_compute_audit

audit_anchors:
	$(PY) -m src.analysis.anchor_audit

audit_bounds:
	$(PY) scripts/audit_bounds.py

bibtex:
	$(PY) scripts/regenerate_bibtex.py
