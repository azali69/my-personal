"""Build exact hadith-number -> Maktabah Syamilah (shamela.ws/book/<id>/<page>) maps
for all 9 Kutub + Fath al-Bari (1673) + Syarah an-Nawawi (1711).

Input: /tmp/shamela_books/<key>/pages.jsonl (from AuthenticIlm/Shamela4_Full_DB, MIT)
Output: kutub/shamela/<book>.json + updated 'shamela' hashes in kutub/books2.json.
"""
import collections, glob, hashlib, json, os, re

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KUT = os.path.join(R, 'kutub')
OUT_DIR = os.path.join(KUT, 'shamela')
SH_DIR = '/tmp/shamela_books'
os.makedirs(OUT_DIR, exist_ok=True)

TR = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
DIAC = re.compile(r'[\u064B-\u065F\u0670\u0610-\u061A\u06D6-\u06ED\u0640\u200E\u200F]')
STOPW = {
    'قال', 'قالت', 'عن', 'ان', 'انه', 'انها', 'يقول', 'فقال', 'سمعت', 'في', 'من',
    'الي', 'علي', 'هو', 'هي', 'ما', 'لا', 'لم', 'لن', 'قد', 'كان', 'كانت', 'هذا',
    'هذه', 'ذلك', 'تلك', 'به', 'له', 'لها', 'بها', 'عليه', 'عليها', 'منه', 'منها',
    'فيه', 'فيها', 'ثم', 'او', 'بل', 'حتي', 'اذ', 'اذا', 'حدثنا', 'اخبرنا', 'انبانا',
    'حدثني', 'اخبرني', 'رسول', 'الله', 'صلي', 'وسلم', 'النبي', 'رضي', 'عنه', 'عنهم',
    'عنها', 'عنهما', 'بن', 'ابن', 'ابو', 'ابي', 'ابا', 'عبد',
}

def strip_html(s):
    return re.sub(r'<[^>]+>', '', s or '').translate(TR)

def norm_words(s):
    s = re.sub(r'[^ء-ي ]', ' ', DIAC.sub('', s or '')).replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return [w for w in s.split() if len(w) >= 3 and w not in STOPW]

def load_shamela_sorted(key):
    meta = json.load(open(os.path.join(SH_DIR, key, 'book_metadata.json'), encoding='utf8'))
    rows = []
    for line in open(os.path.join(SH_DIR, key, 'pages.jsonl'), encoding='utf8'):
        r = json.loads(line)
        rows.append((int(r['shamela_page_id']), strip_html(r.get('body'))))
    rows.sort(key=lambda x: x[0])
    return int(meta['shamela_id']), rows

def load_local_hadiths(book):
    items = []  # list of (num_int, ar_text)
    for f in sorted(glob.glob(os.path.join(KUT, book, '*.json'))):
        if f.endswith('std.json'):
            continue
        d = json.load(open(f, encoding='utf8'))
        if not isinstance(d, dict) or 'h' not in d:
            continue
        for h in d['h']:
            items.append((int(h[0]), h[2] or ''))
    items.sort(key=lambda x: x[0])
    return items

def fill_monotonic_gaps(pmap, target_nums, max_gap=8):
    """Fill rare missing hadith numbers (e.g. merged commentary or unnumbered sub-chain)
    using the nearest preceding mapped number when bounded closely on both sides."""
    filled = dict(pmap)
    keys = sorted(pmap.keys())
    if not keys:
        return filled
    import bisect
    for n in target_nums:
        if n in filled:
            continue
        idx = bisect.bisect_left(keys, n)
        prev_k = keys[idx - 1] if idx > 0 else None
        next_k = keys[idx] if idx < len(keys) else None
        if prev_k is not None and n - prev_k <= max_gap:
            filled[n] = pmap[prev_k]
        elif next_k is not None and next_k - n <= max_gap:
            filled[n] = pmap[next_k]
    return filled

def parse_numbered(rows, mode='dash', min_spid=1, max_num=30000):
    hits = {}
    last_n = 0
    for spid, body in rows:
        if spid < min_spid:
            continue
        if mode == 'muslim':
            for m in re.finditer(r'(?:^|\n|\r)\s*\d+\s*-\s*\((\d+)\)', body):
                n = int(m.group(1))
                if 1 <= n <= 3500 and n not in hits and n >= last_n - 5 and n <= last_n + 100:
                    hits[n] = spid
                    if n > last_n:
                        last_n = n
        elif mode == 'nawawi':
            for m in re.finditer(r'\[(\d+)\]', body):
                n = int(m.group(1))
                if 1 <= n <= 3100 and n not in hits and n >= last_n - 5 and n <= last_n + 200:
                    hits[n] = spid
                    if n > last_n:
                        last_n = n
        elif mode == 'fath':
            # Fath al-Bari: '<num> - ' at start of line, excluding kitab/bab headings
            for m in re.finditer(r'(?:^|\n|\r)\s*(\d+)\s*-\s*(?!كِتَاب|كتاب|بَاب|باب|\d)([^\n\r]{6,})', body):
                n = int(m.group(1))
                if 1 <= n <= 7600 and n not in hits and n >= last_n - 4 and n <= last_n + 80:
                    hits[n] = spid
                    if n > last_n:
                        last_n = n
        else:
            for m in re.finditer(r'(?:^|\n|\r)\s*(\d+)\s*-\s*(?!كِتَاب|كتاب|بَاب|باب|الجزء|المجلد)([^\n\r]{4,})', body):
                n = int(m.group(1))
                if 1 <= n <= max_num and n not in hits and n >= last_n - 5 and n <= last_n + 150:
                    hits[n] = spid
                    if n > last_n:
                        last_n = n
    return hits

def match_by_text(local_items, rows, min_cov=0.42):
    """Match local hadiths to exact Shamela page IDs via inverted word index + monotonic prior."""
    inv = collections.defaultdict(list)
    page_ws = {}
    spids = [spid for spid, _ in rows]
    max_spid = spids[-1] if spids else 1
    for spid, body in rows:
        ws = set(norm_words(body))
        if not ws:
            continue
        page_ws[spid] = ws
        for w in ws:
            inv[w].append(spid)
    # Drop ultra-common words (>20% of pages) to keep scoring sharp & fast
    cap = max(200, len(rows) // 5)
    inv = {w: ps for w, ps in inv.items() if len(ps) <= cap}

    hits = {}
    total_loc = len(local_items)
    last_spid = None
    for idx, (num, ar) in enumerate(local_items):
        qws = set(norm_words(ar))
        if len(qws) < 3:
            continue
        # Sample up to 24 distinctive words (rarest first) for speed on long hadiths
        qlist = sorted((w for w in qws if w in inv), key=lambda w: len(inv[w]))[:24]
        if len(qlist) < 2:
            continue
        cnt = collections.Counter()
        for w in qlist:
            for sp in inv[w]:
                cnt[sp] += 1
        exp_spid = last_spid if last_spid is not None else int((idx / max(1, total_loc)) * max_spid)
        best = None
        for sp, c in cnt.most_common(12):
            # Also check sp+1 in case hadith spans a page break
            comb = page_ws.get(sp, set()) | page_ws.get(sp + 1, set())
            cov = len(qws & comb) / len(qws)
            if cov < min_cov:
                continue
            dist_pen = abs(sp - exp_spid) / max(1, max_spid)
            score = cov - 0.12 * dist_pen
            if best is None or score > best[0]:
                best = (score, sp, cov)
        if best:
            hits[num] = best[1]
            last_spid = best[1]
    return hits

def audit_overlap(label, local_dict, pmap, rows):
    pm = {spid: set(norm_words(b)) for spid, b in rows}
    checks = [n for n in (1, 10, 100, 500, 1200, 2500, 4000, 6000, 15000, 24000) if n in local_dict and n in pmap]
    ovs = []
    for n in checks:
        lw = set(norm_words(local_dict[n]))
        sp = pmap[n]
        sw = pm.get(sp, set()) | pm.get(sp + 1, set())
        ov = len(lw & sw) / len(lw) if lw else 0
        ovs.append(f'{n}:{ov:.2f}')
    print(f'  verify {label:10s}: {" ".join(ovs)}')

results = {}

# 1. Bukhari (1681) + Fath al-Bari (1673)
loc_b = load_local_hadiths('bukhari')
nums_b = [n for n, _ in loc_b]
b_id, b_rows = load_shamela_sorted('bukhari')
f_id, f_rows = load_shamela_sorted('fath')
b_raw = parse_numbered(b_rows, 'dash', min_spid=8, max_num=7600)
f_raw = parse_numbered(f_rows, 'fath', min_spid=494, max_num=7600)
b_map = fill_monotonic_gaps(b_raw, nums_b, max_gap=6)
f_map = fill_monotonic_gaps(f_raw, nums_b, max_gap=8)
print(f'bukhari: raw={len(b_raw)} filled={len(b_map)}/{len(nums_b)} | fath: raw={len(f_raw)} filled={len(f_map)}/{len(nums_b)}')
audit_overlap('bukhari', dict(loc_b), b_map, b_rows)
audit_overlap('fath', dict(loc_b), f_map, f_rows)
results['bukhari'] = {
    'b': b_id, 'bt': 'Sahih al-Bukhari',
    'f': f_id, 'ft': 'Fath al-Bari',
    'p': {str(k): b_map[k] for k in sorted(b_map)},
    'fp': {str(k): f_map[k] for k in sorted(f_map)},
}

# 2. Muslim (1727) + Syarah an-Nawawi (1711)
std_m = json.load(open(os.path.join(KUT, 'muslim', 'std.json'), encoding='utf8'))['n']
loc_m_raw = dict(load_local_hadiths('muslim'))
loc_m_std = {}
for k_str, v in std_m.items():
    m = re.match(r'^(\d+)a?$', v)
    if m and int(k_str) in loc_m_raw:
        loc_m_std.setdefault(int(m.group(1)), loc_m_raw[int(k_str)])
nums_m = sorted({int(re.match(r'\d+', v).group()) for v in std_m.values() if re.match(r'\d+', v)})
m_id, m_rows = load_shamela_sorted('muslim')
n_id, n_rows = load_shamela_sorted('nawawi')
m_raw = parse_numbered(m_rows, 'muslim', min_spid=1, max_num=3100)
n_raw = parse_numbered(n_rows, 'nawawi', min_spid=50, max_num=3100)
m_map = fill_monotonic_gaps(m_raw, nums_m, max_gap=6)
n_map = fill_monotonic_gaps(n_raw, nums_m, max_gap=15)
print(f'muslim : raw={len(m_raw)} filled={len(m_map)}/{len(nums_m)} | nawawi: raw={len(n_raw)} filled={len(n_map)}/{len(nums_m)}')
audit_overlap('muslim', loc_m_std, m_map, m_rows)
results['muslim'] = {
    'b': m_id, 'bt': 'Sahih Muslim',
    'f': n_id, 'ft': 'Syarah an-Nawawi',
    'p': {str(k): m_map[k] for k in sorted(m_map)},
    'fp': {str(k): n_map[k] for k in sorted(n_map)},
}

# 3. Four Sunan (1-to-1 numbered)
for book, title, min_sp, max_n in [
    ('abudawud', 'Sunan Abi Dawud', 3, 5300),
    ('tirmidhi', "Jami' at-Tirmidhi", 3, 4000),
    ('nasai', "Sunan an-Nasa'i", 108, 5800),
    ('ibnmajah', 'Sunan Ibn Majah', 4, 4400),
]:
    loc = load_local_hadiths(book)
    nums = [n for n, _ in loc]
    sid, rows = load_shamela_sorted(book)
    raw = parse_numbered(rows, 'dash', min_spid=min_sp, max_num=max_n)
    pmap = fill_monotonic_gaps(raw, nums, max_gap=6)
    print(f'{book:8s}: raw={len(raw)} filled={len(pmap)}/{len(nums)}')
    audit_overlap(book, dict(loc), pmap, rows)
    results[book] = {'b': sid, 'bt': title, 'p': {str(k): pmap[k] for k in sorted(pmap)}}

# 4. Text-matched books (Malik 1699, Ahmad 25794, Shama'il 23647)
for book, title, min_cov in [
    ('malik', 'Muwatta Malik', 0.45),
    ('shamail', "Shama'il al-Muhammadiyyah", 0.42),
    ('ahmad', 'Musnad Imam Ahmad', 0.45),
]:
    loc = load_local_hadiths(book)
    nums = [n for n, _ in loc]
    sid, rows = load_shamela_sorted(book)
    raw = match_by_text(loc, rows, min_cov=min_cov)
    pmap = fill_monotonic_gaps(raw, nums, max_gap=4)
    print(f'{book:8s}: text_matched={len(raw)} filled={len(pmap)}/{len(nums)} ({len(pmap)*100/len(nums):.1f}%)')
    audit_overlap(book, dict(loc), pmap, rows)
    results[book] = {'b': sid, 'bt': title, 'p': {str(k): pmap[k] for k in sorted(pmap)}}

# Write per-book compact JSONs and record hashes in kutub/books2.json
sh_hashes = {}
total_bytes = 0
for book, obj in results.items():
    fp = os.path.join(OUT_DIR, f'{book}.json')
    body = json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
    open(fp, 'w', encoding='utf8').write(body)
    sz = len(body.encode('utf8'))
    total_bytes += sz
    sh_hashes[book] = hashlib.sha1(body.encode('utf8')).hexdigest()[:8]
    print(f'  wrote kutub/shamela/{book}.json ({sz//1024} KB, sha1={sh_hashes[book]})')

b2_path = os.path.join(KUT, 'books2.json')
b2 = json.load(open(b2_path, encoding='utf8'))
b2['shamela'] = sh_hashes
json.dump(b2, open(b2_path, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print(f'DONE! Total Shamela maps: {total_bytes//1024} KB across {len(results)} books.')
