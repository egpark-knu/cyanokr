# data.go.kr subscription request -- NIER Water Environment Information System

Copy-paste ready text for the principal investigator to submit on
data.go.kr. Same account as the landslide key (15074816) is expected;
after approval the same ServiceKey authorises this new endpoint.

## Dataset

- Title: **NIER 물환경정보시스템 수질측정망 자료** (or similar; search "NIER 물환경정보시스템" on data.go.kr)
- Likely dataset ID: `15118794` (verify by searching; NIER publishes multiple water-quality datasets)
- URL: `https://www.data.go.kr/data/15118794/openapi.do` (verify)

## Fields to fill

- **활용목적 (Purpose)**: 학술연구 — 한국 다목적댐 저수지의 LLM-agent 조류경보 의사결정지원 프레임워크 (Water Research 투고). 5개 Tier A 저수지(소양, 충주, 대청, 안동, 용담)의 월별~시간별 수질측정망 chl-a / TN / TP / DO 2018-2024 hindcast가 필요.
- **사용 시스템**: 비영리 연구 목적. 로컬 Python 파이프라인(`src/io/nier.py`). 결과는 GitHub Apache-2.0 공개.
- **일일 트래픽**: 1,000회 이하. 저수지 5개 × 일별 pull × 재시도 버퍼.
- **기간**: 2년.

## Expected endpoint pattern (guess; verify on activation page)

- `http://apis.data.go.kr/1480523/WaterQualityService/...` (NIER agency code 1480523)
- Or `http://apis.data.go.kr/1480000/...` depending on dataset host.
- Exact URL is shown on the user's "활용신청 상세기능정보" page after approval; the `src/io/nier.py` `_NIER_WQ_URL` constant is already set to the canonical pattern and will be updated once the real URL is in hand.

## Post-approval automation

Once the approval email lands:

1. No new key is issued; the existing ServiceKey in `~/.mas/datagokr_keys.json` already authorises the new endpoint.
2. Run `.venv/bin/python -m src.io.watershed_export_sigma` and
   `.venv/bin/python -c "from src.io.nier import fetch_water_quality; ..."` once the real `_NIER_WQ_URL` is confirmed from the activation page.
3. `make audit_bounds` should now return 0 (no PLACEHOLDER remaining).
4. W2 full validation run proceeds.

## Hedge

If approval stalls past five business days (2026-04-21), fall back to
`src/io/nier_water_quality_playwright.py` stub for minimal NIER coverage
(monthly chl-a at each Tier A gauge, attempt only). Codex round-6/7 said
scraping is a "reviewer-visible reproducibility weakness" so it stays a
contingency, not the default.
