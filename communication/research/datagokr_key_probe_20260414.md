# data.go.kr key probe -- 2026-04-14 19:22

## Key received

User-provided data.go.kr service key (one pair, encoded + decoded form) via Telegram 2026-04-14 19:18.  User's stated subscription: 산림청_과거산사태 정보 (Forest Service historical landslide dataset).  User asserts "이걸로 data.go.kr 다 된다는데" — the single key authorises all subscribed datasets on the user's account.

Key stored at `/Users/eungyupark/.mas/datagokr_keys.json` (chmod 600). Not committed to git (covered by the project-root `.gitignore`).

## Probe results

Seven endpoints tried (both encoded and decoded key forms; both `requests.get` params and direct-URL concatenation):

| Endpoint | Status | Body |
|----------|-------:|------|
| Forest Service `SansatService/getSansatList` | 500 | "Unexpected errors" |
| Forest Service `SansatInfoService2/getSansatInfoList` | 500 | "Unexpected errors" |
| Forest Service `mtngAprchService/getMntDsstrLctnInfo` | 500 | "Unexpected errors" |
| K-water `B500001/rwis/waterQualityService/list` | 404 | "API not found" |
| K-water `B500001/waterFlowAvcnService/getWamisBaseDm` | 500 | "Unexpected errors" |
| K-water `B500001/ArpltnInforInqireSvc` | 500 | "Unexpected errors" |
| NIER `1480523/WaterQualityService/getWaterMeasuringList` | 403 | "Forbidden" |
| NIER `nier-water-quality/getWaterQualityMeasuredValueList` | 200 | `resultCode: 12` (NO OPENAPI SERVICE ERROR) |

## Interpretation

- **Key is valid at the auth layer** (no `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` = code 30; no plain 401).
- **Endpoint URLs I tried are wrong**. data.go.kr serves a generic HTML "Unexpected errors" page at 500 for mis-addressed endpoints as well as for genuinely broken requests; this makes blind guessing ineffective. `resultCode: 12` on the NIER path simply confirms that endpoint requires a different path for this key's subscription.
- **403 Forbidden on one NIER path** = the key is known to the server but that specific service is not on this key's activation list.

## What is needed to unblock W2

One "활용신청 상세기능정보" screenshot or copy-paste from data.go.kr user console that shows:

1. The exact `호출 URL / End Point` for the subscribed service (e.g. `http://apis.data.go.kr/B500001/rwis/waterQualityService/getWaterQualityList`).
2. The `요청변수 / Request Parameters` for that service (e.g. `pageNo`, `numOfRows`, `beginDt`, `damCd`, `_type`).

With that one reference URL, the pattern generalises for every subscribed service on the same account and W2 (`src/io/kwater.py`, `src/io/nier.py`, `src/io/watershed_export_sigma.py`) unblocks immediately.

## Status

- Key: stored, valid at auth layer, not yet proven against any specific service.
- W2: still blocked pending the endpoint URL(s) for Forest Service 산사태 (confirmed subscription) and K-water Mydam / NIER Water Environment (stated subscription).
- Action: Telegram back to user with the diagnostic above and a request for one subscription-detail URL.
