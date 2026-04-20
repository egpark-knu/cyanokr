# High-Impact Journal Targeting — Strategic Review

> 2026-04-16, 약 14:20 KST. 사용자 지시: "이거 high impact journal에 게재 가능할 방향으로 작업해"

## 사용자 요구 해석

현재 target: Water Research (IF ~12). "high impact"를 Nature Water (IF 28) / Nature Comm (17) / ES&T (11) / RSE (13) 등 더 상위 tier로 읽음.

## Codex Strategic Review (2026-04-16 14:13 완료)

### 목표 저널 추천 — **Primary: Water Research 유지 / Alternate: RSE (pivot 시에만)**

> Nature Water / Nature Communications은 **현 상태에서 비현실적**. 이유는 "polish problem이 아니라 evidence problem":
> - field-shaping performance 증거 부족
> - generalizable mechanistic insight 부재
> - broad societal systems contribution 부재

### Top 3 Blockers (ranked)

1. **W3 미실행 (fatal)** — §4.2-4.6 [NUM] placeholder 상태에서는 기여가 과학적으로 증명되지 않음. hindcast chl-a skill + real alert performance가 없으면 claim이 무의미.
2. **Physics substrate 약함** — Landsat RMSE 3.91°C, NSE > 0 at 2/5 lakes only, cluster-retry acceptance 20-30%. 핵심 엔진이 "usable with caveats"로 읽힘, "high-confidence operational science"가 아님.
3. **Novelty는 systems novelty이지 disciplinary novelty 아님** — "LLM controller on GLM+AED2"는 흥미롭지만 top-tier reviewer는 "새로운 환경과학 원리를 무엇을 배웠나"를 묻지 "어떤 워크플로우를 조립했나"를 묻지 않음.

### Thermal miss 재프레임 가능성

> Water Research 범위 내에서는 "known error envelope"로 재프레이밍 가능. 하지만 **더 상위 tier에서는 불가**. moderate model error 존재해도 downstream decision layer가 그 오차에 robust함을 엄밀하게 보이면 논문 살릴 수 있으나, W4 비어 있어 robustness 증명 현재 불가능.

### 가장 큰 레버리지 (next 24h)

1. **§4.2 + §4.3 채우기** — 실제 hindcast chl-a + KAAS alert 숫자로, 불완전해도 real number
2. **4-arm ablation headline 계산** — LLM vs BOA null-finding이 나오면 그걸 그대로 정직하게 보고
3. **Contribution claim 재작성** — "LLM agent"에서 "imperfect physics 하에서의 uncertainty-aware regulatory decision-making"으로. LLM은 policy controller의 하나의 instantiation이지 논문의 raison d'être 아님

### 핵심 Novelty Upgrade

> Stop selling "LLM reasoning" and instead sell **policy-grounded uncertainty arbitration across heterogeneous evidence streams** (satellite + in-situ + dam ops + physics forecasts under explicit error envelopes).
>
> "A scientific decision architecture, not an AI demo."

### 최종 평가

> "Solid Water Research material if W3/W4 land cleanly. Not real top-tier material yet, because the present evidence package is incomplete and the physical-model backbone is still too unstable to support a Nature-tier claim."

## Gemini Strategic Review

진행 중 (RS/Nature 관점). 완료 시 추가.

## Sentinel (codex-98) Quality Gate Review — NEEDS_FIX

### 🚨 Critical
- "Water Research 유지" + "W4 4-arm ablation을 medium-term으로" 조합은 **모순**. 기존 검토(codex_research_004.md)에서 이미 WR 레벨 핵심 결손으로 **fair non-LLM operational benchmark 부재**가 지적됨. 미루면 primary 저널 증거 사슬이 닫히지 않음. **W3와 동급 게이트로 비-LLM adaptive baseline 확보 필수**.

### ⚠️ Warning
- Priority 2 contribution framing upgrade를 W3 evidence 전에 잠그면 "polish before evidence" 자기모순. **W3 결과 + event/site sufficiency + uncertainty treatment 채워진 뒤 lock**.
- Priority 3 §4.3 KAAS precursor는 상위 tier 레버리지로는 한 단계 아래. 병목은 "공정 비교군 부재" 쪽이 더 큼 → Priority 3 → Priority 4로 강등.
- Novelty upgrade 문구가 실제 표/실험/error bound로 구현되지 않으면 문장만 고급화되고 심사 저항은 그대로.

### ✅ Clean
- W3 미실행을 최상위 blocker로 둔 판단은 정합적
- Nature Water 직행 포기는 sunk-cost 차단 측면에서 적절
- physics substrate 약함 / novelty systems-only 자기진단은 증거 상태와 일치

## 실행 계획 v0.2 (Sentinel 반영)

### 단기 (next 24-48h) — **2개 게이트 동시 진행**

**Gate 1 — W3 NDCI × in-situ chl-a matchup**:
- NDCI vs NIER in-situ chl-a matchup per lake (5-lake summer 2024)
- RMSE / Pearson r / slope 산출 → §4.2 [NUM] 채움
- per-lake linear correction (|slope−1| > 0.15 기준)

**Gate 2 — 비-LLM operational benchmark (adaptive_boa 승격)**:
- `src/baselines/adaptive_boa.py` 실행 검증 → 현재 Soyang/Daecheong summer 2024 결정 data에 동작하는지
- 같은 tool budget + perturbation space에서 LLM arm과 matched pair 생성
- 이것 없이는 Water Research primary 타겟의 "LLM이 adaptive control보다 의미 있게 낫다"는 claim 무의미

**Gate 3 (보류) — Contribution framing upgrade**:
- W3 + Gate 2 evidence 들어온 뒤 lock
- Abstract opener 재작성, C1-C3 reframe은 evidence 채운 후

### 중기 (W4 four-arm 본격)

- `scripted_v1_preregistered` tag lock 검증
- `scripted_v2_sop` SOP transliteration
- 4 LLM backend (Sonnet 4.6 / Haiku 4.5 / GPT-5.4 / GPT-5.4-mini) × ensemble
- §4.3 Daecheong-only Tier A headline F1/lead-time 표

### 버리는 것 (정직한 scope 축소)

- Nature Water / Nature Comm 직행 — 증거 부족
- GLM binary rebuild — follow-on 논문
- Lake Erie full bio-calibration — framework I/O portability에 제한 유지
- Priority 3 §4.3 precursor 단독 계산 — 공정 비교군 없이는 레버리지 낮음

- `scripted_v1_preregistered` tag lock 검증
- `scripted_v2_sop` SOP 충실 transliteration
- `adaptive_boa` 동일 tool budget + perturbation space 실행
- 4 LLM backend (Sonnet 4.6 / Haiku 4.5 / GPT-5.4 / GPT-5.4-mini) × ensemble

### 버리는 것 (정직한 scope 축소)

- Nature Water / Nature Comm 직행 시도 — 현재 증거 부족
- GLM binary rebuild — follow-on 논문으로 명시적 scope out
- Lake Erie 완전 bio-calibrated validation — "framework I/O portability"에 그대로 제한

## 즉시 실행 가능 action

1. §4.2 NDCI matchup harness 작성 (src/analysis/ndci_insitu_matchup.py) — W3 entry point
2. Abstract opener draft (repositioning tone) — 사용자 검토용
3. Contribution claim C1-C3 재문장 (upgrade tone) — 사용자 검토용
4. Sentinel (codex-98)에 strategic plan review 요청 — 품질 게이트

사용자 지시 대기:
- 위 plan 승인 후 실행
- 또는 다른 방향 지시
