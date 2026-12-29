"""Hisn al-Muslim (hisnmuslim.com API: Arabic, English, transliteration, repeat counts, Arabic audio) and the
MUIS prayer timetable (data.gov.sg, Open Data Licence), kept unchanged apart from the time format (12-hour -> 24-hour)."""
import json, os, re, sys, time, urllib.request, datetime
UA = {'User-Agent': 'Mozilla/5.0 MyPersonalQuran/1.0 (+https://github.com/azali69/my-personal)'}
def parse_json(b):
    try: return json.loads(b, strict=False)
    except json.JSONDecodeError:
        # Upstream typo in hisnmuslim.com/api/en/126.json: missing closing quote before ": ["
        return json.loads(re.sub(r'(\{\s*"[^"\r\n]+)(:\s*\[)', r'\1"\2', b), strict=False)
def get(u, raw=False, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r:
                b = r.read().decode('utf-8-sig'); return b if raw else parse_json(b)
        except Exception as e: print('retry', u, e, file=sys.stderr); time.sleep(3 * (i + 1))
    raise RuntimeError(u)
log = []
# ---------- Hisn al-Muslim ----------
try:
    idx_en = get('http://www.hisnmuslim.com/api/en/husn_en.json')['English']
    idx_ar = {c['ID']: c for c in get('http://www.hisnmuslim.com/api/ar/husn_ar.json')['العربية']}
    chapters = []
    for c in sorted(idx_en, key=lambda c: c['ID']):
        try:
            en = get(f"http://www.hisnmuslim.com/api/en/{c['ID']}.json", tries=3); en = en[list(en)[0]]
            ar = get(f"http://www.hisnmuslim.com/api/ar/{c['ID']}.json"); ar_title = list(ar)[0]; ar = {x['ID']: x for x in ar[ar_title]}
        except Exception as e:
            log.append(f"hisn chapter {c['ID']} ({c['TITLE'].strip()}) not available: {e!r}"); continue
        items = []
        for x in en:
            a = ar.get(x['ID'], {})
            items.append({'id': int(x['ID']), 'ar': (a.get('ARABIC_TEXT') or x.get('ARABIC_TEXT') or '').strip(), 'tl': (x.get('LANGUAGE_ARABIC_TRANSLATED_TEXT') or '').strip(),
                          'en': (x.get('TRANSLATED_TEXT') or '').strip(), 'rep': int(x.get('REPEAT') or 1), 'audio': (x.get('AUDIO') or '').replace('http://', 'https://')})
        chapters.append({'id': c['ID'], 'en': c['TITLE'].strip(), 'ar': ar_title.strip(), 'audio': (c.get('AUDIO_URL') or '').replace('http://', 'https://'), 'items': items})
        time.sleep(0.2)
    os.makedirs('dua', exist_ok=True)
    json.dump({'source': 'https://www.hisnmuslim.com', 'retrieved': datetime.date.today().isoformat(), 'chapters': chapters},
              open('dua/hisn.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    log.append(f'hisn: {len(chapters)} chapters, {sum(len(c["items"]) for c in chapters)} items')
except Exception as e: log.append(f'hisn FAILED {e!r}')
# ---------- MUIS prayer timetable ----------
try:
    coll = list(get('https://api-production.data.gov.sg/v2/public/api/collections/2312/metadata')['data']['collectionMetadata']['childDatasets'])
    # Ensure the published 2027 MUIS timetable dataset is included even if not yet linked to collection 2312
    for extra_ds in ('d_834d4037a006fcf90d5793012bf67ba9',):
        if extra_ds not in coll: coll.append(extra_ds)
    days = {}
    def t24(v, pm):
        h, m = map(int, re.match(r'\s*(\d{1,2})\D+(\d{2})', str(v)).groups())
        if pm and h < 12: h += 12
        return f'{h:02d}:{m:02d}'
    def norm_date(v):
        s = str(v).strip()
        m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', s)
        if m: return f'{m.group(1)}-{m.group(2)}-{m.group(3)}'
        m = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})', s)
        if m: return f'{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}'
        return s[:10]
    for ds in coll:
        off = 0
        try:
            while True:
                r = get(f'https://data.gov.sg/api/action/datastore_search?resource_id={ds}&limit=1000&offset={off}')['result']
                for x in r['records']:
                    kx = {k.strip().lower(): v for k, v in x.items()}
                    if 'subuh' not in kx or 'date' not in kx: break
                    z = str(kx['zohor']); zh = int(re.match(r'\s*(\d{1,2})', z).group(1)); zpm = zh < 11   # Zohor is around 12:xx-13:xx; "01:10" means 13:10
                    days[norm_date(kx['date'])] = [t24(kx['subuh'], False), t24(kx['syuruk'], False), t24(z, zpm), t24(kx['asar'], True), t24(kx['maghrib'], True), t24(kx['isyak'], True)]
                off += len(r['records'])
                time.sleep(1.0)
                if not r['records'] or off >= r.get('total', 0): break
        except Exception as e:
            log.append(f'muis dataset {ds} FAILED: {e!r}')
    if not days: raise RuntimeError('no MUIS prayer records fetched')
    os.makedirs('prayer', exist_ok=True)
    json.dump({'source': 'MUIS, Muslim Prayer Timetable, data.gov.sg (Open Data Licence)', 'datasets': coll, 'retrieved': datetime.date.today().isoformat(),
               'cols': ['Subuh', 'Syuruk', 'Zohor', 'Asar', 'Maghrib', 'Isyak'], 'days': dict(sorted(days.items()))},
              open('prayer/muis.json', 'w'), separators=(',', ':'))
    log.append(f'muis: {len(days)} days, {min(days)} to {max(days)}')
except Exception as e: log.append(f'muis FAILED {e!r}')
os.makedirs('dua', exist_ok=True); open('dua/fetch-log.txt', 'w').write('\n'.join(log) + '\n'); print('\n'.join(log))
