"""Enrich kutub/he/ Syarah entries with authentic fully-vocalized (full harakat) Arabic matn
from the matched Kutub books (Bukhari, Muslim, Sunan, Muwatta, Musnad Ahmad, Shama'il),
expand high-confidence Kutub links, trim kutub/he/index.json for fast offline startup,
and refresh kutub/<book>/<sec>.json h[8] links + kutub/books2.json hashes.

HadeethEnc's original ar.hadeeth is preserved untouched; the vocalized Kutub matn is stored
separately in ar.v with its exact Kutub source in ar.vs = [book_id, hadith_num].
"""
import json, glob, os, re, hashlib, collections

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KUT = os.path.join(R, 'kutub')
HE_DIR = os.path.join(KUT, 'he')

DIAC = re.compile(r'[\u064B-\u065F\u0670\u0610-\u061A\u06D6-\u06ED\u0640\u200E\u200F]')
AR = re.compile(r'[\u0621-\u064A]')
FORM = re.compile(r'صلي الله عليه وسلم|رضي الله عن(?:ه|هما|ها|هم)|عز وجل|تبارك وتعالي|تعالي|رسول الله|النبي|نبي الله')
STOPW = {
    'قال', 'قالت', 'عن', 'ان', 'انه', 'انها', 'يقول', 'فقال', 'سمعت', 'و', 'في', 'من',
    'الي', 'علي', 'هو', 'هي', 'ما', 'لا', 'لم', 'لن', 'قد', 'كان', 'كانت', 'هذا', 'هذه',
    'ذلك', 'تلك', 'به', 'له', 'لها', 'بها', 'عليه', 'عليها', 'منه', 'منها', 'فيه', 'فيها',
    'ثم', 'او', 'بل', 'حتي', 'اذ', 'اذا', 'مرفوعا',
}
BOOKS = ['bukhari', 'muslim', 'abudawud', 'tirmidhi', 'nasai', 'ibnmajah', 'malik', 'ahmad', 'shamail']
BOOK_RANK = {b: i for i, b in enumerate(BOOKS)}
BK_AR = {
    'البخاري': 'bukhari', 'مسلم': 'muslim', 'أبو داود': 'abudawud', 'الترمذي': 'tirmidhi',
    'النسائي': 'nasai', 'ابن ماجه': 'ibnmajah', 'مالك': 'malik', 'أحمد': 'ahmad', 'الشمائل': 'shamail',
}

def norm_w(w):
    return w[1:] if len(w) > 3 and w[0] in ('و', 'ف') else w

def nw(s):
    s = re.sub(r'[^ء-ي ]', ' ', DIAC.sub('', s or '')).replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    s = FORM.sub(' ', ' '.join(s.split()).replace('رضى', 'رضي').replace('صلى', 'صلي'))
    return [w for w in (norm_w(x) for x in s.split() if x not in STOPW) if w not in STOPW and len(w) >= 3]

def hr(s):
    a = len(AR.findall(s or ''))
    return len(DIAC.findall(s or '')) / a if a else 0.0

def clean_matn(ar, cut_a):
    s = (ar[cut_a:] if cut_a and cut_a < len(ar) - 10 else ar).strip()
    s = re.sub(r'^[\s،,;:.\-–—"\'«»]+', '', s).strip()
    return s

def books_from_attr(attr):
    attr = attr or ''
    s = ['bukhari', 'muslim'] if 'متفق عليه' in attr else []
    for k, v in BK_AR.items():
        if k in attr and v not in s:
            s.append(v)
    return s

# 1. Load all Kutub hadiths and build inverted word index
inv = {b: collections.defaultdict(set) for b in BOOKS}
hadiths = {b: {} for b in BOOKS}

for b in BOOKS:
    for f in sorted(glob.glob(os.path.join(KUT, b, '*.json'))):
        d = json.load(open(f, encoding='utf8'))
        if not isinstance(d, dict) or 'h' not in d:
            continue
        for h in d['h']:
            n = h[0]
            ar = h[2] or ''
            cut = h[7] if len(h) > 7 and isinstance(h[7], dict) else {}
            ca = cut.get('a', 0) or 0
            matn = clean_matn(ar, ca)
            mhr = hr(matn)
            ws = set(nw(ar))
            mws = set(nw(matn))
            hadiths[b][n] = (matn, ca > 0, mhr, ws, mws)
            for w in ws:
                inv[b][w].add(n)

# 2. Load existing shards + index + map
shards = {}
for k in range(32):
    shards[k] = json.load(open(os.path.join(HE_DIR, f'{k}.json'), encoding='utf8'))

idx_path = os.path.join(HE_DIR, 'index.json')
idx_obj = json.load(open(idx_path, encoding='utf8'))
map_path = os.path.join(R, 'tools', 'hadeethenc_map.json')
he_map = json.load(open(map_path, encoding='utf8'))
links = collections.defaultdict(set)
for k, v in he_map.items():
    links[k].update(v)

# Reverse map from existing links so we can consider ALL matched hadiths per HE entry
he_all_linked = collections.defaultdict(list)
for k, ids in he_map.items():
    b, n_str = k.split(':')
    n = float(n_str) if '.' in n_str else int(n_str)
    for i in ids:
        he_all_linked[int(i)].append((b, n))

def pick_best_vocalized(cand_list, qset):
    """Pick the cleanest, highest-harakat, closest-length vocalized matn from candidate (b, n) pairs."""
    best = None
    for b, n in cand_list:
        rec = hadiths.get(b, {}).get(n)
        if not rec:
            continue
        matn, has_cut, mhr, ws, mws = rec
        if mhr < 0.45 or not matn:
            continue
        cov = (len(qset & mws) / len(qset)) if qset else 0.5
        len_pen = 0.004 * abs(len(mws) - len(qset))
        score = (2.0 if has_cut else 0.0) + cov * 2.0 + mhr - len_pen - 0.03 * BOOK_RANK.get(b, 9)
        if best is None or score > best[0]:
            best = (score, b, n, matn, has_cut, mhr)
    return best

def search_books(book_list, qset, min_cov, max_mult, max_extra):
    cands = []
    for b in book_list:
        cnt = collections.Counter()
        for w in qset:
            for n in inv[b].get(w, ()):
                cnt[n] += 1
        for n, c in cnt.most_common(12):
            cov = c / len(qset)
            if cov < min_cov:
                break
            matn, has_cut, mhr, ws, mws = hadiths[b][n]
            if mhr < 0.45:
                continue
            if len(mws) > max(len(qset) * max_mult, len(qset) + max_extra):
                continue
            cands.append((b, n))
    return cands

stat = collections.Counter()
book_counts = collections.Counter()
ar_snip_by_id = {}
bk_by_id = {}

for k in range(32):
    for i_str, e in shards[k].items():
        i_int = int(i_str)
        ar = e.get('ar') or {}
        ar_h = ar.get('hadeeth', '')
        quotes = re.findall(r'«([^»]+)»', ar_h)
        body = ' '.join(quotes) if quotes else ar_h.split(':', 1)[-1]
        qset = set(nw(body))

        existing = list(he_all_linked.get(i_int, []))
        for pair in (e.get('bk') or []):
            t = (pair[0], pair[1])
            if t not in existing:
                existing.append(t)

        # Also try matching attributed books if not already linked (or if existing had no vocalized match)
        bs = books_from_attr(ar.get('attribution', ''))
        new_cands = []
        if len(qset) >= 3 and bs:
            # Find matches in attributed books not yet in existing
            found = search_books(bs, qset, 0.80, 3.5, 35)
            for t in found:
                if t not in existing:
                    new_cands.append(t)
        if not existing and not new_cands and len(qset) >= 5:
            found2 = search_books(BOOKS, qset, 0.88, 2.5, 20)
            new_cands.extend(found2)

        all_cands = existing + new_cands
        best = pick_best_vocalized(all_cands, qset)

        if best:
            _, vb, vn, vmatn, has_cut, mhr = best
            ar['v'] = vmatn
            ar['vs'] = [vb, vn]
            e['ar'] = ar
            stat['vocalized_from_kutub'] += 1
            if has_cut:
                stat['with_clean_matn_cut'] += 1
            # Record new high-confidence attributed match into bk and links
            if (vb, vn) in new_cands:
                stat['newly_linked'] += 1
                links[f'{vb}:{vn}'].add(i_int)
        else:
            ar.pop('v', None)
            ar.pop('vs', None)
            if hr(ar_h) >= 0.45:
                stat['he_already_vocalized'] += 1
            else:
                stat['remaining_unvocalized'] += 1

        # Build deduplicated ordered bk list for entry
        seen_b = {}
        for b, n in existing:
            if b not in seen_b:
                seen_b[b] = n
        if best and best[1] not in seen_b:
            seen_b[best[1]] = best[2]
        bks = [[b, seen_b[b]] for b in BOOKS if b in seen_b]
        if bks:
            e['bk'] = bks
            for b, _ in bks:
                book_counts[b] += 1
        bk_by_id[i_int] = bks

        disp = ar.get('v') or ar_h
        ar_snip_by_id[i_int] = disp[:75] + ('…' if len(disp) > 75 else '')

# 3. Write updated shards
for k in range(32):
    json.dump(shards[k], open(os.path.join(HE_DIR, f'{k}.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))

# 4. Update index.json (shorter vocalized ar_snip + updated book links/counts)
idx_obj['books'] = dict(book_counts)
for it in idx_obj['items']:
    i_int = it[0]
    it[4] = bk_by_id.get(i_int, it[4])
    it[9] = ar_snip_by_id.get(i_int, it[9])
json.dump(idx_obj, open(idx_path, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))

# 5. Update tools/hadeethenc_map.json and patch kutub/<book>/<sec>.json + kutub/books2.json
json.dump({k: sorted(v) for k, v in sorted(links.items())}, open(map_path, 'w', encoding='utf8'), separators=(',', ':'))

b2_path = os.path.join(KUT, 'books2.json')
b2 = json.load(open(b2_path, encoding='utf8'))
patched = 0
for bk in b2['books']:
    bid = bk['id']
    for sec in bk['sections']:
        fn = os.path.join(KUT, bid, f'{sec["n"]}.json')
        if not os.path.exists(fn):
            continue
        data = json.load(open(fn, encoding='utf8'))
        changed = False
        for row in data['h']:
            n = row[0]
            new_he = sorted(links.get(f'{bid}:{n}', set()))
            old_he = row[8] if len(row) > 8 else None
            if new_he:
                if len(row) == 8:
                    row.append(new_he)
                    changed = True
                elif len(row) > 8 and old_he != new_he:
                    row[8] = new_he
                    changed = True
        if changed:
            body = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
            open(fn, 'w', encoding='utf8').write(body)
            sec['v'] = hashlib.sha1(body.encode('utf8')).hexdigest()[:8]
            patched += 1

hev = {}
for fn in sorted(glob.glob(os.path.join(HE_DIR, '*.json'))):
    hev[os.path.basename(fn)[:-5]] = hashlib.sha1(open(fn, 'rb').read()).hexdigest()[:8]
b2['he'] = hev
json.dump(b2, open(b2_path, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))

print('Stats:', dict(stat))
print('Books:', dict(book_counts))
print(f'Patched {patched} kitab files; refreshed {len(hev)} he hashes in books2.json.')
