"""Single-pass scan of NIER 2023 records to discover Tier A stations.
One API scan covers all 5 lakes via in-memory keyword matching."""
import sys, json, urllib.parse, requests
from pathlib import Path

with open('/Users/eungyupark/.mas/datagokr_keys.json') as f:
    keys = json.load(f)
key_encoded = urllib.parse.quote(keys['decoded'], safe='')

KEYWORDS = {
    'soyang':    ['소양'],
    'chungju':   ['충주'],
    'daecheong': ['대청'],
    'andong':    ['안동'],
    'yongdam':   ['용담'],
}
ENDPOINT = 'http://apis.data.go.kr/1480523/WaterQualityService/getWaterMeasuringList'

# scan summer 2023 only (Jun-Sep) — bloom season anyway
seen = {lake: {} for lake in KEYWORDS}
ALL_NEAR_LAKE = []
total_seen = 0

for page in range(1, 200):
    params = {
        'serviceKey': key_encoded,
        'resultType': 'json',
        'numOfRows':  '100',
        'pageNo':     str(page),
        'wmyrList':   '2023',
        'wmodList':   '06,07,08,09',
    }
    url = ENDPOINT + '?' + '&'.join(f'{k}={v}' for k, v in params.items())
    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        items = resp.json()['getWaterMeasuringList'].get('item', [])
    except Exception as e:
        print(f'page {page} fail: {e}', file=sys.stderr)
        break
    if not items:
        break
    if isinstance(items, dict):
        items = [items]
    total_seen += len(items)
    for it in items:
        addr = it.get('ADDR') or ''
        name = it.get('PT_NM') or ''
        for lake, kws in KEYWORDS.items():
            for kw in kws:
                if kw in addr or kw in name:
                    code = it.get('PT_NO')
                    if code and code not in seen[lake]:
                        seen[lake][code] = {
                            'station_code': code,
                            'station_name': name,
                            'address':      addr,
                            'lat':          float(it.get('LAT_DGR') or 0) + float(it.get('LAT_MIN') or 0)/60 + float(it.get('LAT_SEC') or 0)/3600,
                            'lon':          float(it.get('LON_DGR') or 0) + float(it.get('LON_MIN') or 0)/60 + float(it.get('LON_SEC') or 0)/3600,
                            'org':          it.get('ORG_NM') or '',
                            'has_chla':     it.get('ITEM_CLOA') is not None,
                        }
                        # tag chla also via downstream sample
    if len(items) < 100:
        break
    if page % 20 == 0:
        print(f'  page {page} scanned (total {total_seen} records, accumulated matches: ' + 
              ' '.join(f'{lake}={len(seen[lake])}' for lake in KEYWORDS) + ')', file=sys.stderr)

print(f'\n=== Total records scanned: {total_seen} ===')
for lake, stations in seen.items():
    n_chla = sum(1 for s in stations.values() if s['has_chla'])
    print(f'\n{lake}: {len(stations)} unique stations ({n_chla} with chl-a in this sample window)')
    # Sort: chla-bearing first, then by name
    rows = sorted(stations.values(), key=lambda r: (not r['has_chla'], r['station_name']))
    for r in rows[:20]:
        chla_tag = '★' if r['has_chla'] else ' '
        print(f'  {chla_tag} {r["station_code"]:>8} {r["station_name"]:<30} | {r["address"][:55]}')

# Persist
out = Path('/tmp/nier_tier_a_discovery.json')
out.write_text(json.dumps(seen, ensure_ascii=False, indent=2))
print(f'\nSaved to {out}')
