"""Download HadeethEnc.com (hadith with explanation): Arabic hadith text plus Malay, Indonesian and English translations & categories.
HadeethEnc terms: credit HadeethEnc.com and do not change the content. Used as-is in the app.
Usage: python3 fetch_hadeethenc.py <out-dir>"""
import json, os, sys, time, urllib.request, concurrent.futures as cf
H = 'https://hadeethenc.com/api/v1'
OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True)
HEADERS = {'User-Agent': 'MyPersonalQuran/1.0 (personal app; credits HadeethEnc.com)'}

def get(path, tries=5):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(H + path, headers=HEADERS), timeout=45) as r:
                return json.loads(r.read().decode('utf8') or 'null')
        except Exception:
            time.sleep(1.5 + 2.5 * k)
    return None

tr_langs = ['ms', 'id', 'en']
ids = {}      # id -> set of available translated langs
cat_of = {}   # id -> set of category ids (from en/id/ms listings)

for L in tr_langs:
    cats = get(f'/categories/list/?language={L}') or []
    json.dump(cats, open(f'{OUT}/cats-{L}.json', 'w'), ensure_ascii=False)
    for c in cats:
        cid = str(c['id'])
        page = 1
        while True:
            d = get(f'/hadeeths/list/?language={L}&category_id={cid}&page={page}&per_page=500')
            if not d or not d.get('data'): break
            for h in d['data']:
                hid = str(h['id'])
                ids.setdefault(hid, set()).add(L)
                cat_of.setdefault(hid, set()).add(cid)
            meta = d.get('meta') or {}
            if int(meta.get('current_page', page)) >= int(meta.get('last_page', page)): break
            page += 1
    print(f'listed {L}: {len(cats)} cats, total unique translated ids={len(ids)}', flush=True)

json.dump({k: sorted(v, key=int) for k, v in cat_of.items()}, open(f'{OUT}/cat_map.json', 'w'), ensure_ascii=False)
print('ids', len(ids), {L: sum(L in v for v in ids.values()) for L in tr_langs}, flush=True)

cache_path = f'{OUT}/hadeethenc.json'
allh = json.load(open(cache_path)) if os.path.exists(cache_path) else {}

def one(i):
    res = dict(allh.get(i, {}))
    need = ['ar'] + [L for L in tr_langs if L in ids[i]]
    for L in need:
        if L in res and res[L]:
            continue
        d = get(f'/hadeeths/one/?language={L}&id={i}')
        if d:
            res[L] = d
        time.sleep(0.02)
    return i, res

todo = sorted(ids, key=int)
done = 0
with cf.ThreadPoolExecutor(12) as ex:
    for i, res in ex.map(one, todo):
        allh[i] = res
        done += 1
        if done % 250 == 0 or done == len(todo):
            print(f'fetched {done}/{len(todo)}', flush=True)
            json.dump(allh, open(cache_path + '.tmp', 'w'), ensure_ascii=False)
            os.replace(cache_path + '.tmp', cache_path)
print('saved', len(allh), flush=True)
