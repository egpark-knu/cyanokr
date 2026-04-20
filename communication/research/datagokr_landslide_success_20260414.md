# data.go.kr landslide API -- verified working (2026-04-14 19:28)

The user-provided key works against the Forest Service historical
landslide dataset (data.go.kr id `15074816`).

## Spec vs reality

The `NIDR_API_SPEC.md` file the user sent had two mistakes that caused
every probe to 500:

| Spec (wrong) | data.go.kr (right) |
|--------------|--------------------|
| `pastLandSlideInfoService/getPastLandSlideInfoList` | `pastLndslInfoService/pastLndslInfoList` |
| `dsrYear`, `ctprvnNm`, `signguNm` | `lndslDsstrYr`, `ctprvNm`, `sgngNm` |
| Response: `ocrrncDt`, `adres`, `lon`, `lat`, `dmgAr` | Response: `lndslDsstrYr`, `lndslDsstrNm`, `ctprvNm`, `sgngNm`, `epmnNm`, `lndslDmgArea` |

`serviceKey` must be capital-S `ServiceKey`; `type` param is `_type`
with leading underscore.

## Probe result

First successful call (2022, numOfRows=3):

```
resultCode: "00", resultMsg: "NORMAL SERVICE"
totalCount: 454

[0] 제주특별자치도 제주시 한경면, 8.28.~9.6., 0.2 (lndslDmgArea)
[1] 경상북도     포항시 남구 구룡포읍, 8.28.~9.6., 0.05
[2] 경상북도     포항시 남구 구룡포읍, 8.28.~9.6., 0.08
```

## Per-year coverage

| year | totalCount |
|-----:|-----------:|
| 2018 |        131 |
| 2019 |        894 |
| 2020 |      2,348 |
| 2021 |        119 |
| 2022 |        454 |
| 2023 |        798 |
| 2024 |          0 |
| **sum 2018-2023** | **4,744** |

The 2024 zero is consistent with the Forest Service 1-year publication
lag; expect 2024 data to appear mid-2025.

## No coordinates in response

The API returns only administrative-division names
(`ctprvNm` / `sgngNm` / `epmnNm`). Lat/lon must be produced by a
separate geocoder call (Kakao / Naver) on the town name. MAS already
has a Kakao geocoder integration; wiring it into a future
`landslide_kr/io/nidr_loader.py` is a ~20-line job.

## Impact on CyanoKR W2

None. The data.go.kr key activation is endpoint-specific: this key is
registered for dataset 15074816 (Forest landslide), not for K-water
Mydam or NIER Water Environment Information System. CyanoKR's W2
blocker is unchanged and still requires separate activations on the
K-water and NIER datasets.

## Next concrete action for a landslide project

Not started. User has said only "이거 때문에 받은 키야" ("this is the
key I got for this [spec]"); no explicit instruction yet to start a
LandslideKR paper project under `dev_260414_landslide/`. Awaiting that
direction before scaffolding.
