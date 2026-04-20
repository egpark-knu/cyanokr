# Session Recovery — CyanoKR

> 저장: 2026-04-19 06:38 KST (RRM 4 rounds 완료, FINAL DOCX 전송, EMS submission-ready)

## 지금 해야 할 것

**즉시 — Review-Revision Mode (RRM) 시작**

유저 지시: "codex & claude(opus 4.7) & gemini 띄워서 adversarial reviewer role 주고 모두 accept 선언할 때까지 무제한 리뷰-리비젼. EMS로 결정. 내용 형식 포맷 전부. 그림은 멀티모달 검사."

### RRM 설정

```python
from mas.review_revision import enable
from mas.refine_gate import enable as enable_refine
from mas.watchdog import set_priority_task

enable("/Users/eungyupark/Dropbox/myproj/dev_260414_reservoir/manuscript/", max_rounds=999)
enable_refine(objective="EMS submission-ready: 4-reviewer adversarial RRM until all ACCEPT", max_rounds=999, debate_mode=True)
set_priority_task("CyanoKR EMS RRM — 4-reviewer adversarial until all ACCEPT", context="/Users/eungyupark/Dropbox/myproj/dev_260414_reservoir/")
```

### 공격팀 (Reviewer, 메모리 없는 fresh)

1. **codex-2** (새 window, 메모리 없음): adversarial peer reviewer
2. **gemini-2** (새 window, 메모리 없음): adversarial peer reviewer + 수치 검증
3. **claude-2** (새 Claude Code 세션, 메모리 없음): adversarial peer reviewer — 별도 터미널에서 유저가 띄움

### 방어팀 (Author, 현재 context)

1. **claude-1** (orchestrator): 수정 + 방어 논리 작성
2. **codex-1** (기존 context): 수정 지원 + regression 방지
3. **gemini-1** (기존 context): 수정 검증 + 수치 일관성 체크

### 매 Round 프로세스

1. Claude가 manuscript 전체 + figure를 읽고 adversarial self-review
2. codex-1에 /clear → fresh adversarial review prompt 전송 (manuscript 전문 포함)
3. gemini-1에 /clear → fresh adversarial review prompt 전송 (manuscript + figure 포함, 멀티모달)
4. codex-98에 adversarial regression review prompt 전송
5. 4명 verdict 수집: 모두 ACCEPT → 종료. 하나라도 NEEDS_FIX → 수정 후 다음 round.

### 핵심 규칙

- **NEEDS_FIX → 반드시 computation/코딩으로 수정** (말 방어 금지, RULE #-0.5)
- **분량 증가 최소화** — redundancy 줄이기, 적당히 길어지는건 OK
- **Figure 멀티모달 검사** — Read tool로 figure PNG 직접 보고 caption/axis/labels 검증
- **EMS 포맷 완벽 준수** — Times New Roman 12pt, double spacing, line numbers, 1 inch margins
- **De-AI 규칙** — em dash 금지, body bold 최소화, bullet list 산문화

## 현재 Manuscript 상태 (v1.0-rc7)

- **위치**: `/Users/eungyupark/Dropbox/myproj/dev_260414_reservoir/manuscript/`
- **파일**: 00_abstract (164 words) + 01_intro + 02_methods + 03_data + 04_results + 05_discussion
- **총 단어**: ~8000 words body
- **Commits**: 143
- **[NUM]**: 0
- **Forbidden wording**: 0
- **Korean chars**: 0
- **audit_anchors**: 0 CRITICAL
- **make test**: 15/15 PASS

### 핵심 결과 (manuscript에 이미 반영)

1. **5-lake thermal**: aggregate Landsat RMSE 3.91°C (range 2.32-5.74)
2. **5-lake AED2 calibration**: RMSE 1.0 (Andong) to 20.3 (Daecheong)
3. **Daecheong 3-day Warning lead time**: 2024-08-14 documented event
4. **Soyang LLM-vs-BOA**: post-fix exploration-exploitation (LLM mean +0.91 > BOA +0.86, BOA median +0.75 > LLM +0.44)
5. **3DVAR-nudge**: thermal-only nudge 14/15 (negative finding)
6. **Wrapper bug**: glmpy double-prepare + CSV int→float (side note)
7. **Lake Erie**: I/O portability demo

### Figure 상태 (멀티모달 검사 필요)

| Figure | 참조 | 멀티모달 검사 | 상태 |
|--------|------|-------------|------|
| fig1_framework_A/B/schematic | 미참조 (framework) | 필요 | OK (static) |
| fig2_study_area | 미참조 | 필요 | OK (static) |
| fig4_thermal_skill | §4.1 참조 | ✅ 검사 완료 | 수치 일치 확인 |
| fig5_chla_timeseries | §4.2 참조 | 필요 | scope update 필요할 수 있음 |
| fig6-10 | 미참조 | scope 변경으로 제거/교체 대상 | 확인 필요 |

### DOCX 생성

```bash
cd /Users/eungyupark/Dropbox/myproj/dev_260414_reservoir
cat manuscript/0*.md > /tmp/cyanokr_manuscript_merged.md
python3 /Users/eungyupark/mas-project/.claude/skills/paper-to-docx/scripts/paper_to_docx.py \
  --input /tmp/cyanokr_manuscript_merged.md \
  --output /tmp/CyanoKR_FINAL_EMS.docx \
  --journal "Environmental Modelling and Software"
```

## 에이전트 상태

- codex-1: fresh (killed + restarted 05:15 KST)
- gemini-1: fresh (killed + restarted 05:15 KST, ready)
- codex-98: accumulated sentinel (alive)
- codex-99: HP (alive)

## Session Learnings

- [LEARN:verified] glmpy sim.run() 내부에서 prepare_all_inputs() 재호출 → perturbation overwrite. run_glm() 직접 호출로 우회.
- [LEARN:verified] AED2 phyto CSV의 integer method-selector flags (fT_Method, lightModel, simDINUptake)를 float로 변환하면 Fortran parser crash.
- [LEARN:verified] 5-lake AED2 rmax calibration: Soyang default, Daecheong 0.40, Chungju 0.26, Andong 0.25, Yongdam 0.40. rmax 0.20-0.30 구간에 sharp nonlinearity 존재.
- [LEARN:verified] De-AI em dash batch replacement에서 paired em dash → parenthesis 변환 시 문맥 무시하면 broken parens 생성. 수동 검수 필수.
- [LEARN] Refine gate stop hook이 매 응답 차단 → watchdog idle 감지와 충돌. PASS 달성 후 즉시 disable 필요.
