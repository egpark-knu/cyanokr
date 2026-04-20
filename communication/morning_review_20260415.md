# Morning Review Brief — 2026-04-15 01:55 KST

> 사용자가 07:00 KST에 깨어나 overnight 결과를 리뷰할 때 빠른 읽기를 위한 구조화 요약.
> 상세 근거는 각 항목의 cross-reference 파일에 있음.

## TL;DR (30 seconds)

- **W2 real-forcing phase 완전 종료**. 5개 Tier A reservoir의 thermal-skill 표가 cluster-accepted draws로 만들어졌고, manuscript §2.3/§3.7.1/§4.1/§5.5/S1 전체가 솔직한 숫자와 정직한 한계 공시로 일관성 있게 엮임.
- **18+ commits this session**, sleep-phase polish phase에서 6 commit 추가 (v0.9.7c~g + recovery).
- **Codex W3 review NEEDS_FIX → APPROVED 사이클 완료**. Gemini 병렬 수치-일관성 감사도 수행. 모든 수정 사항 반영됨.
- **주요 honest downgrade 3건**: Landsat NSE>0은 5 lakes 중 **2개(Soyang/Andong)**만, Chungju는 riverine-only NIER coverage의 provisional flag (N=11, r=0.26), Daecheong는 −3.63°C bias + ~50% physical-cluster acceptance rate.
- **다음 단계 결정 대기**: W3 (NDCI + chl-a) 또는 W4 (four-arm ablation). 사용자 승인 필요.

## Sleep-phase 6건 커밋 요약

| Commit | 무엇 | 왜 중요한가 |
|--------|------|------------|
| `f4abbb4` v0.9.7c | Results §4.1 populated + honest rewrite | [NUM] placeholder → real v0.9.7-cluster 숫자. NSE>0 2/5 lakes 정직 보고, Chungju-outlier 식별 (Daecheong 아님) |
| `61a2b0c` v0.9.7d | Supplementary S1 ERA5 vs KMA ASOS | §3.2 "observation-anchored forcing" 주장의 primary-source audit. 5 lakes × 122 days, Pearson r ≥ 0.93, |bias| ≤ 1.13°C |
| `b504585` v0.9.7e | §3.7.1 Per-lake synthesis | morphometry × monitoring × skill × cluster-acceptance × KAAS tier를 1 paragraph/lake로 압축. Andong의 Ministry-vs-NGO 상황도 명시 |
| `dbd12cf` v0.9.7f | Fig. 4 thermal-skill bar chart | 4-panel (RMSE/bias/NSE/KGE) × 2 sensors (Landsat/MODIS grouped) × 5 lakes. sensor sign 반전 시각적으로 drill-down 가능 |
| `cd742ad` v0.9.7g | Codex W3 review fixes + §5.5 | 3 causal-claim 약화 (Codex 지적) + §5.5 Limitations에 GLM non-det 추가 (이전엔 §2.3에만 있었음) |
| `114d1f4` | recovery.md 최신화 | append-only Session Learnings에 4건 추가 |

## 핵심 숫자 표 (Jun-Sep 2024, v0.9.7-cluster, cluster-accepted draws)

| Lake | Landsat RMSE | Landsat bias | Landsat r | Landsat NSE | MODIS RMSE | MODIS bias | Cluster acc. |
|------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Soyang | 2.32°C | −0.97 | 0.69 | **+0.27** | 3.39 | +1.05 | 100% |
| Chungju | 5.74°C | −2.32 | 0.26⚠ | −0.28 | 3.25 | +0.42 | ~100% |
| Daecheong | 4.58°C | −3.63⚠ | 0.73 | −0.28 | 3.37 | +0.85 | ~50% |
| Andong | 2.99°C | −2.03 | 0.87 | **+0.47** | 2.65 | +0.22 | 20% |
| Yongdam | 3.90°C | −3.42 | 0.87 | −0.06 | 3.18 | −0.51 | 30% |
| **Aggregate** | **3.91°C** | — | — | **2/5 >0** | **3.17°C** | **+0.41** (mean) | — |

(Source: `output/logs/thermal_skill_table.csv`)

## ERA5-ASOS crosscheck (S1)

| Lake | bias (ERA5−ASOS) | RMSE | Pearson r | n_days |
|------|:---:|:---:|:---:|:---:|
| Soyang | −1.06°C | 1.41 | 0.949 | 122 |
| Chungju | −0.78 | 1.11 | 0.962 | 122 |
| Daecheong | −1.03 | 1.27 | 0.964 | 122 |
| Andong | −0.14 | 0.84 | 0.960 | 122 |
| Yongdam | +1.13 | 1.53 | 0.930 | 122 |

(Source: `output/logs/asos_vs_era5_summary.csv`; figure `output/figs/figS1_asos_vs_era5.png`)

## Codex W3 review 결과

Verdict per section:
- **§4.1**: NEEDS_FIX → 3 causal claim 약화 후 APPROVED
- **§3.7.1**: APPROVED (minor cut 적용)
- **Supplementary S1**: NEEDS_FIX → disclosure/adjustment 경계 명확화 후 APPROVED

적용된 수정 3건:
1. "is not a GLM-side structural error" → "does not by itself imply a GLM-side structural error"
2. Daecheong "offset rather than structural mismatch" → "consistent with dominant offset component, though residual structural error cannot be excluded"
3. S1 "well inside the RMSE band... is designed to absorb" → "these values quantify forcing-side uncertainty and are reported separately from GLM-side thermal skill; no ERA5 bias correction is applied"

## Gemini 수치-일관성 parallel audit

- 주요 CSV-매칭 수치 **PASS** (28 checks 중 25 PASS)
- 3 false positives: Daecheong n(Caution)=8/n(Warning)=3, Yongdam 406m a.s.l., Yongdam 42-day duration. 모두 `§3.7 Table 1` 및 `KMA station master list`에서 verified — Gemini prompt에 raw source 제공하지 않아서 "unsupported" 플래그된 것. **Manuscript 수정 불필요**.

## 열어볼 파일 (리뷰 순서 권장)

1. `manuscript/04_results_template.md:5-7` — §4.1 real-numbers rewrite 체크
2. `output/figures/fig4_thermal_skill.png` — 시각 검증
3. `manuscript/supplementary/S1_era5_vs_asos_crosscheck.md` — 전체 (새로운 섹션)
4. `output/figs/figS1_asos_vs_era5.png` — S1 figure
5. `manuscript/03_data_section_draft.md:86-145` — §3.7.1 (새로운 subsection)
6. `manuscript/05_discussion_template.md:25` — §5.5 마지막 문장 (GLM non-det 인정)
7. `communication/recovery.md` — 종합 상태 + append-only learnings

## 사용자 결정 대기 항목

1. **W3 착수 여부**: NDCI vs NIER in-situ chl-a matchup → §4.2 숫자 populate. 착수 시 `src/io/gee_chla.py` 확장 필요.
2. **W4 ablation 착수 여부**: `scripted_v1_preregistered` tag lock, `scripted_v2_sop` 자동 transliteration, `adaptive_boa` 구현 + 4-backend LLM invocation layer. 가장 큰 미구현 덩어리.
3. **GLM rebuild (physics-focused follow-on)**: cmake 부재로 sleep-phase에서는 deferred. 사용자가 cmake 설치 + 사용자 장비에서 rebuild 원한다면 이 세션 이후 착수.
4. **Chungju demotion 공식화**: §3.7.1에 "provisional" 언급만 있고 Tier 공식 demotion은 아직 안 됨. 사용자 결정 필요.
5. **NIER A-coded inflow station 선택** (cycle-4 item (c) 해제용): 5-lake 별 upstream watershed-inflow 기준 station 선택이 필요함. 후보 + false-positive 스크리닝은 `communication/research/nier_inflow_smoke_test_20260415.md`. 선택만 해주면 σ envelope 계산은 morning 10분.

## 명시적으로 하지 않은 것 (ruthlessly honest)

- §4.2 chl-a 숫자는 [NUM] 그대로 둠 (W3 NDCI + in-situ matchup 없이는 채울 수 없음).
- §4.4 four-arm ablation 숫자 그대로 둠 (W4 미실행).
- Abstract [NUM]_{headline_f1}/[NUM]_{headline_lead} 그대로 둠 (W4 의존).
- Fig. 3 / 5 / 6 / 7 / 8 / 9 / 10 — 각각 해당 phase (W3/W4) 데이터 필요해서 넘어감. figure_plan.md는 그대로.
- `watershed_export_sigma.py` — NIER는 live지만 A-coded inflow 2015-2019 data pull은 W3 scope로 hold (manuscript 영향 범위 넓어서 morning 결정 필요).

## Watchdog 상태

- 남은 시간: ~5h (07:00 KST까지)
- Main Claude: 우선 작업 목록 3항목 + review cycle 완료 후 hold position
- Codex/Gemini: 리뷰 완료 후 idle (재사용 가능)

## Post-sleep-phase 검증 결과 (2026-04-15 04:30 KST)

전체 12-commit sleep-phase batch가 구조적으로 깨끗한지 확인:

```
make audit_anchors → 0 CRITICAL / 0 WARNING
make test          → 15/15 test groups PASS
  live NIER API    → 48 rows, chla 1.0-72.3 mg/m³
  live KMA ASOS    → 24 rows, temp 25.8-32.8 °C
  5 Tier A lakes   → ASOS station mapping intact
```

v0.9.7c~g 매뉴스크립트 편집, Fig. 4 생성기, S1 스크립트, §3.7.1/§5.5 추가, CHECKLIST 솔직 refresh — 전부 기존 regression/anchor 깨지 않음. 사용자가 검토 시 수정·롤백 없이 받아들여도 안전한 상태.
