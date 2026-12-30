"""HadeethEnc.com explanations for the hadith in the app and the standalone Syarah library.

Input: directory produced by tools/fetch_hadeethenc.py (hadeethenc.json, cats-{en,id,ms}.json, cat_map.json).
Output:
  kutub/he/<k>.json           all BM/BI/ENG HadeethEnc entries (k = id % 32):
                              'ar' keeps the Arabic hadith text, attribution & grade only (no Arabic commentary);
                              'ms', 'id', 'en' keep full HadeethEnc commentary unchanged (terms: credit, no changes).
  kutub/he/index.json         compact browse/search index (categories, subcategories, book links, titles, Arabic preview).
  tools/hadeethenc_map.json   {"<book>:<number>": [HadeethEnc ids]}
  kutub/<book>/<sec>.json     updates h[8] links in place across all Kutub books (including Musnad Ahmad).
  kutub/books2.json           refreshes section 'v' hashes and 'he' shard + index hashes.

Usage: python3 build_hadeethenc.py <raw-dir> <kutub-dir>"""
import json, re, glob, os, sys, hashlib, collections

RAW_ARG, KUT = sys.argv[1], sys.argv[2]
if os.path.isdir(RAW_ARG):
    RAW_DIR = RAW_ARG
    RAW_JSON = os.path.join(RAW_DIR, 'hadeethenc.json')
else:
    RAW_DIR = os.path.dirname(os.path.abspath(RAW_ARG))
    RAW_JSON = RAW_ARG

DIAC = re.compile('[ً-ٰٟۖ-ۭـ‏‎]')
FORM = re.compile(r'صلي الله عليه وسلم|رضي الله عن(?:ه|هما|ها|هم)|عز وجل|تبارك وتعالي|تعالي|رسول الله|النبي|نبي الله')
STOPW = {'قال', 'قالت', 'عن', 'ان', 'انه', 'يقول', 'فقال', 'سمعت', 'و', 'في', 'من'}

def nw(s):
    s = re.sub(r'[^ء-ي ]', ' ', DIAC.sub('', s or '')).replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    s = FORM.sub(' ', ' '.join(s.split()).replace('رضى', 'رضي').replace('صلى', 'صلي'))
    return [w for w in s.split() if w not in STOPW]

BK = {
    'البخاري': 'bukhari',
    'مسلم': 'muslim',
    'أبو داود': 'abudawud',
    'الترمذي': 'tirmidhi',
    'النسائي': 'nasai',
    'ابن ماجه': 'ibnmajah',
    'مالك': 'malik',
    'أحمد': 'ahmad',
    'الشمائل': 'shamail',
}

def books_from_attr(attr):
    attr = attr or ''
    s = {'bukhari', 'muslim'} if 'متفق عليه' in attr else set()
    return s | {v for k, v in BK.items() if k in attr}

d = json.load(open(RAW_JSON, encoding='utf8'))
cat_map_path = os.path.join(RAW_DIR, 'cat_map.json')
cat_map = json.load(open(cat_map_path, encoding='utf8')) if os.path.exists(cat_map_path) else {}

# Load category metadata across languages
cats_by_lang = {}
for L in ('en', 'id', 'ms'):
    p = os.path.join(RAW_DIR, f'cats-{L}.json')
    if os.path.exists(p):
        cats_by_lang[L] = {str(c['id']): c for c in json.load(open(p, encoding='utf8'))}
    else:
        cats_by_lang[L] = {}

all_cat_ids = set().union(*(m.keys() for m in cats_by_lang.values()))
parent_of = {}
for cid in all_cat_ids:
    for L in ('en', 'id', 'ms'):
        if cid in cats_by_lang[L]:
            pid = cats_by_lang[L][cid].get('parent_id')
            parent_of[cid] = str(pid) if pid is not None else None
            break

def root_and_sub(cid):
    """Return (root_id, direct_child_of_root_or_None) for a category id."""
    chain = []
    cur = str(cid)
    seen = set()
    while cur and cur not in seen:
        seen.add(cur)
        chain.append(cur)
        cur = parent_of.get(cur)
    if not chain:
        return None, None
    root = chain[-1]
    sub = chain[-2] if len(chain) >= 2 else None
    return root, sub

# 1. Index all Kutub hadiths for matching
idx, full, matn3 = {}, {}, {}
for f in sorted(glob.glob(os.path.join(KUT, '*', '*.json'))):
    b = os.path.basename(os.path.dirname(f))
    if b in ('he', 'rel2'):
        continue
    ix = idx.setdefault(b, collections.defaultdict(set))
    m3 = matn3.setdefault(b, {})
    data = json.load(open(f, encoding='utf8'))
    if not isinstance(data, dict) or 'h' not in data:
        continue
    for h in data['h']:
        w = nw(h[2])
        full.setdefault(b, []).append((h[0], ' ' + ' '.join(w) + ' '))
        c = h[7] if len(h) > 7 and isinstance(h[7], dict) else {}
        if c.get('a'):
            wm = nw(h[2][c['a']:])
            t3 = {' '.join(wm[j:j + 3]) for j in range(len(wm) - 2)}
            if len(t3) >= 8:
                m3[h[0]] = t3
        for j in range(len(w) - 2):
            ix[' '.join(w[j:j + 3])].add(h[0])

# 2. Match every translated HadeethEnc entry to Kutub books
links = collections.defaultdict(list)       # "book:num" -> [he_id, ...]
he_to_books = collections.defaultdict(list) # he_id -> [(book, num), ...]
stat = collections.Counter()

TR_LANGS = ('ms', 'id', 'en')
valid_ids = []

for i_str, v in sorted(d.items(), key=lambda x: int(x[0])):
    if not any(v.get(L) and (v[L].get('explanation') or v[L].get('hadeeth')) for L in TR_LANGS):
        stat['no_translation'] += 1
        continue
    i_int = int(i_str)
    valid_ids.append(i_int)
    a = v.get('ar')
    if not a or not a.get('hadeeth'):
        continue
    bs = books_from_attr(a.get('attribution', '')) & set(idx)
    if not bs:
        stat['in other books only'] += 1
        continue
    words = [w for s in (re.findall(r'«([^»]+)»', a['hadeeth']) or [a['hadeeth'].split(':', 1)[-1]]) for w in nw(s)]
    hits = []
    if len(words) < 2:
        stat['too short'] += 1
        continue
    if len(words) <= 12:
        q = ' ' + ' '.join(words) + ' '
        hits = [(b, n) for b in bs for n, t in full[b] if q in t]
        if len(hits) > 8:
            hits = []
    else:
        tri = {' '.join(words[j:j + 3]) for j in range(len(words) - 2)}
        hits_set = set()
        for b in bs:
            cnt = collections.Counter(n for t in tri for n in idx[b].get(t, ()))
            m3 = matn3.get(b, {})
            for n, c in cnt.items():
                if c / len(tri) >= 0.85:
                    hits_set.add((b, n))
                elif n in m3 and c >= len(m3[n]) * 0.9:
                    t3 = m3[n]
                    if sum(x in tri for x in t3) / len(t3) >= 0.9:
                        hits_set.add((b, n))
                        stat['by our shorter text'] += 1
        hits = sorted(hits_set)
    stat['linked' if hits else 'not found'] += 1
    seen_bk = {}
    for b, n in sorted(hits):
        links[f'{b}:{n}'].append(i_int)
        if b not in seen_bk:
            seen_bk[b] = n
    # Order preferred primary books first for Syarah -> Kutub jump links
    BOOK_ORD = ['bukhari', 'muslim', 'abudawud', 'tirmidhi', 'nasai', 'ibnmajah', 'malik', 'ahmad', 'shamail']
    he_to_books[i_int] = [[b, seen_bk[b]] for b in BOOK_ORD if b in seen_bk]

print('Match stats:', dict(stat), 'total links:', sum(len(x) for x in links.values()), 'unique hadiths linked:', len(links))
map_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hadeethenc_map.json')
json.dump({k: sorted(set(v)) for k, v in sorted(links.items())}, open(map_path, 'w', encoding='utf8'), separators=(',', ':'))

# 3. Write kutub/he/<0..31>.json (Arabic hadith-only + full BM/BI/ENG commentary)
KEEP_TR = ['title', 'hadeeth', 'attribution', 'grade', 'explanation', 'hints', 'words_meanings', 'hadeeth_intro', 'reference']
KEEP_AR = ['hadeeth', 'attribution', 'grade']

shards = {k: {} for k in range(32)}
lang_counts = collections.Counter()
root_counts = collections.Counter()
sub_counts = collections.Counter()
book_counts = collections.Counter()
index_items = []

for i_int in valid_ids:
    i_str = str(i_int)
    raw = d[i_str]
    entry = {}
    if raw.get('ar'):
        ar_clean = {k: raw['ar'][k] for k in KEEP_AR if raw['ar'].get(k)}
        if ar_clean:
            entry['ar'] = ar_clean
            lang_counts['ar'] += 1
    lmask = 0
    for bit, L in ((1, 'ms'), (2, 'id'), (4, 'en')):
        if raw.get(L):
            tr_clean = {k: raw[L][k] for k in KEEP_TR if raw[L].get(k)}
            if tr_clean:
                entry[L] = tr_clean
                lmask |= bit
                lang_counts[L] += 1
    if not lmask:
        continue
    bks = he_to_books.get(i_int, [])
    if bks:
        entry['bk'] = bks
        for b, _ in bks:
            book_counts[b] += 1
    shards[i_int % 32][i_str] = entry

    # Category assignment
    cids = set(cat_map.get(i_str, []))
    for L in ('en', 'id', 'ms'):
        if raw.get(L) and raw[L].get('categories'):
            for c in raw[L]['categories']:
                cids.add(str(c))
    roots, subs = set(), set()
    for cid in cids:
        r, s = root_and_sub(cid)
        if r and r.isdigit():
            roots.add(int(r))
        if s and s.isdigit():
            subs.add(int(s))
    for r in roots:
        root_counts[r] += 1
    for s in subs:
        sub_counts[s] += 1

    tm = (entry.get('ms') or {}).get('title', '')
    ti = (entry.get('id') or {}).get('title', '')
    te = (entry.get('en') or {}).get('title', '')
    gr = (entry.get('en') or entry.get('id') or entry.get('ms') or entry.get('ar') or {}).get('grade', '')
    ar_h = (entry.get('ar') or {}).get('hadeeth', '')
    ar_snip = ar_h[:140] + ('…' if len(ar_h) > 140 else '')

    index_items.append([
        i_int,
        sorted(roots),
        sorted(subs),
        lmask,
        bks,
        tm,
        ti,
        te,
        gr,
        ar_snip,
    ])

he_dir = os.path.join(KUT, 'he')
os.makedirs(he_dir, exist_ok=True)
for k, v in shards.items():
    json.dump(v, open(os.path.join(he_dir, f'{k}.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))

# Build category tree for index.json
cat_tree = []
root_ids = sorted([int(cid) for cid, pid in parent_of.items() if pid is None and cid.isdigit()])
for rid in root_ids:
    rstr = str(rid)
    if root_counts[rid] == 0:
        continue
    subs_list = []
    child_ids = sorted([int(cid) for cid, pid in parent_of.items() if pid == rstr and cid.isdigit()])
    for sid in child_ids:
        sstr = str(sid)
        if sub_counts[sid] == 0:
            continue
        subs_list.append({
            'id': sid,
            'en': (cats_by_lang['en'].get(sstr) or {}).get('title', ''),
            'id_t': (cats_by_lang['id'].get(sstr) or {}).get('title', ''),
            'ms': (cats_by_lang['ms'].get(sstr) or {}).get('title', ''),
            'c': sub_counts[sid],
        })
    cat_tree.append({
        'id': rid,
        'en': (cats_by_lang['en'].get(rstr) or {}).get('title', ''),
        'id_t': (cats_by_lang['id'].get(rstr) or {}).get('title', ''),
        'ms': (cats_by_lang['ms'].get(rstr) or {}).get('title', ''),
        'c': root_counts[rid],
        'subs': subs_list,
    })

index_obj = {
    'source': 'HadeethEnc.com (Encyclopedia of Translated Prophetic Hadiths)',
    'total': len(index_items),
    'langs': dict(lang_counts),
    'books': dict(book_counts),
    'cats': cat_tree,
    'items': index_items,
}
json.dump(index_obj, open(os.path.join(he_dir, 'index.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print('Syarah entries:', len(index_items), 'languages:', dict(lang_counts), 'books:', dict(book_counts))

# 4. Patch h[8] into kutub/<book>/<sec>.json and update kutub/books2.json hashes
b2_path = os.path.join(KUT, 'books2.json')
b2 = json.load(open(b2_path, encoding='utf8'))
patched_files = 0
for bk in b2['books']:
    bid = bk['id']
    for sec in bk['sections']:
        fn = os.path.join(KUT, bid, f'{sec["n"]}.json')
        if not os.path.exists(fn):
            continue
        raw_txt = open(fn, encoding='utf8').read()
        data = json.loads(raw_txt)
        changed = False
        for row in data['h']:
            n = row[0]
            new_he = sorted(set(links.get(f'{bid}:{n}', [])))
            old_he = row[8] if len(row) > 8 else None
            if new_he:
                if len(row) == 8:
                    row.append(new_he)
                    changed = True
                elif len(row) > 8 and old_he != new_he:
                    row[8] = new_he
                    changed = True
            else:
                if len(row) > 8:
                    del row[8:]
                    changed = True
        if changed:
            body = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
            open(fn, 'w', encoding='utf8').write(body)
            sec['v'] = hashlib.sha1(body.encode('utf8')).hexdigest()[:8]
            patched_files += 1

hev = {}
for fn in sorted(glob.glob(os.path.join(he_dir, '*.json'))):
    hev[os.path.basename(fn)[:-5]] = hashlib.sha1(open(fn, 'rb').read()).hexdigest()[:8]
b2['he'] = hev
json.dump(b2, open(b2_path, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print(f'Patched {patched_files} kitab files; updated kutub/books2.json with {len(hev)} he hashes.')
