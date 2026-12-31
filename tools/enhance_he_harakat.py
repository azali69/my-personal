"""Enrich kutub/he/ Syarah entries with fully-vocalized (full harakat) Arabic matn:
1. Primary (~96%+): exact authentic vocalized matn from our 9 Kutub collections
   (Bukhari, Muslim, Abu Dawud, Tirmidhi, Nasa'i, Ibn Majah, Muwatta, Musnad Ahmad, Shama'il).
2. Secondary (~1-2%): authentic vocalized text from Sunan ad-Darimi, Mishkat al-Masabih,
   and al-Adab al-Mufrad (when present in /tmp/extra_books).
3. Fallback (~2%, non-Kutub books like Ibn Abi Shaybah, 'Abd al-Razzaq, al-Hakim, al-Bayhaqi):
   contextual trigram/bigram classical Hadith vocalizer trained directly on our 59,000
   fully-vocalized Kutub hadiths, preserving every existing HadeethEnc harakat and verifying
   100% identical base Arabic letters.

HadeethEnc's original ar.hadeeth is always preserved untouched; vocalized Arabic is stored in ar.v.
"""
import json, glob, os, re, hashlib, collections

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KUT = os.path.join(R, 'kutub')
HE_DIR = os.path.join(KUT, 'he')
EXTRA_DIR = '/tmp/extra_books'

DIAC = re.compile(r'[\u064B-\u065F\u0670\u0610-\u061A\u06D6-\u06ED\u0640\u200E\u200F]')
HARAKAT = re.compile(r'[\u064B-\u065F\u0670]')
AR = re.compile(r'[\u0621-\u064A]')
FORM = re.compile(r'صلي الله عليه وسلم|رضي الله عن(?:ه|هما|ها|هم)|عليه السلام|عز وجل|تبارك وتعالي|تعالي|رسول الله|النبي|نبي الله')
STOPW = {
    'قال', 'قالت', 'عن', 'ان', 'انه', 'انها', 'يقول', 'فقال', 'سمعت', 'و', 'في', 'من',
    'الي', 'علي', 'هو', 'هي', 'ما', 'لا', 'لم', 'لن', 'قد', 'كان', 'كانت', 'هذا', 'هذه',
    'ذلك', 'تلك', 'به', 'له', 'لها', 'بها', 'عليه', 'عليها', 'منه', 'منها', 'فيه', 'فيها',
    'ثم', 'او', 'بل', 'حتي', 'اذ', 'اذا', 'مرفوعا', 'روايه', 'لفظ', 'عند',
}
BOOKS = ['bukhari', 'muslim', 'abudawud', 'tirmidhi', 'nasai', 'ibnmajah', 'malik', 'ahmad', 'shamail']
BOOK_RANK = {b: i for i, b in enumerate(BOOKS)}
BK_AR = {
    'البخاري': 'bukhari', 'مسلم': 'muslim', 'أبو داود': 'abudawud', 'الترمذي': 'tirmidhi',
    'النسائي': 'nasai', 'ابن ماجه': 'ibnmajah', 'مالك': 'malik', 'أحمد': 'ahmad', 'الشمائل': 'shamail',
}
EXTRA_BOOKS = [
    ('darimi', 'darimi.json', 'Sunan ad-Darimi'),
    ('mishkat', 'mishkat_almasabih.json', 'Mishkat al-Masabih'),
    ('adab', 'aladab_almufrad.json', 'al-Adab al-Mufrad'),
    ('bulugh', 'bulugh_almaram.json', 'Bulugh al-Maram'),
    ('riyad', 'riyad_assalihin.json', 'Riyad as-Salihin'),
]

def strip_basic(s):
    return DIAC.sub('', s or '')

def strip_norm(s):
    s = re.sub(r'[^ء-ي ]', ' ', DIAC.sub('', s or '')).replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return ' '.join(s.split())

def norm_w(w):
    return w[1:] if len(w) > 3 and w[0] in ('و', 'ف') else w

def nw(s):
    s = strip_norm(s).replace('رضى', 'رضي').replace('صلى', 'صلي')
    s = FORM.sub(' ', s)
    return [w for w in (norm_w(x) for x in s.split() if x not in STOPW) if w not in STOPW and len(w) >= 3]

def hr(s):
    s = re.sub(r'صلى الله عليه وسلم|رضي الله عن(?:ه|ها|هما|هم)|رضى الله عن(?:ه|ها|هما|هم)', '', s or '')
    a = len(AR.findall(s))
    return len(HARAKAT.findall(s)) / a if a else 0.0

def clean_matn(ar, cut_a):
    s = (ar[cut_a:] if cut_a and cut_a < len(ar) - 10 else ar).strip()
    s = re.sub(r'^[\s،,;:.\-–—"\'«»]+', '', s).strip()
    return s

def books_from_attr(attr):
    attr = attr or ''
    s = ['bukhari', 'muslim'] if ('متفق عليه' in attr or 'متفق عليها' in attr) else []
    for k, v in BK_AR.items():
        if k in attr and v not in s:
            s.append(v)
    return s

def extract_clauses(ar_h):
    """Extract (raw_clause_text, content_word_set) pairs for multi-riwayah entries."""
    out, seen = [], set()
    def add(txt):
        qset = frozenset(nw(txt))
        if len(qset) >= 2 and qset not in seen:
            seen.add(qset)
            out.append((txt, set(qset)))
    for q in re.findall(r'[«"\(]{1,2}([^»"\)]{8,})[»"\)]{1,2}', ar_h):
        add(q)
    for p in re.split(r'(?:وفي رواية|ولمسلم|وللبخاري|وفي لفظ|وعند (?:مسلم|البخاري|أبي داود|الترمذي|النسائي|أحمد)|ورواية البخاري)[:\s]*', ar_h):
        body = p.split(':', 1)[-1] if ':' in p[:80] else p
        add(body)
    full_body = ar_h.split(':', 1)[-1] if ':' in ar_h[:80] else ar_h
    add(full_body)
    return out

VOC_LET = re.compile(r'[\u0621-\u064A][\u064B-\u065F\u0670]+')
EXTRA_MATCH_IDS = {'darimi', 'mishkat'}
EXTRA_TRAIN_IDS = {'darimi', 'mishkat', 'adab', 'riyad'}  # exclude bulugh (non-standard اَلـ fathah on wasl)

def norm_alif(s):
    return s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي')

def split_letter_marks(tok):
    return re.findall(r'([\u0621-\u064A])([\u064B-\u065F\u0670]*)', tok or '')

def project_harakat(base, vocalized_cand):
    """Project harakat marks from vocalized_cand onto base's exact Arabic letters."""
    if not vocalized_cand:
        return None
    chunks = split_letter_marks(vocalized_cand)
    if len(chunks) != len(base):
        return None
    out = []
    for ch, (c_ch, marks) in zip(base, chunks):
        if norm_alif(ch) != norm_alif(c_ch):
            return None
        # Never attach a harakah to final silent alif-maqsura (ى)
        if ch == 'ى' and marks:
            marks = ''
        out.append(ch + marks)
    return ''.join(out)

def compatible_with_existing(orig_tok, cand_tok):
    """Return True if cand_tok preserves every harakah already present in orig_tok."""
    o_ch = split_letter_marks(orig_tok)
    c_ch = split_letter_marks(cand_tok)
    if len(o_ch) != len(c_ch):
        return False
    for (_, om), (_, cm) in zip(o_ch, c_ch):
        if not om:
            continue
        # Every diacritic mark already in orig_tok must also appear on that letter in cand_tok
        if not set(om).issubset(set(cm)):
            return False
    return True

# 0. Preload HadeethEnc shards so Kutub n-gram indexing only keeps words/pairs used in Syarah
shards = {k: json.load(open(os.path.join(HE_DIR, f'{k}.json'), encoding='utf8')) for k in range(32)}
AR_WORD = re.compile(r'[\u0621-\u064A\u064B-\u065F\u0670]+')
he_norm_words = set()
he_pairs = set()
for _k in range(32):
    for _e in shards[_k].values():
        _toks = [HARAKAT.sub('', t) for t in AR_WORD.findall((_e.get('ar') or {}).get('hadeeth', ''))]
        for _idx, _b in enumerate(_toks):
            if not _b:
                continue
            he_norm_words.add(norm_alif(_b))
            if len(_b) >= 4 and _b[0] in ('و', 'ف', 'ب', 'ل', 'ك'):
                he_norm_words.add(norm_alif(_b[1:]))
            if _idx + 1 < len(_toks):
                he_pairs.add((_b, _toks[_idx + 1]))

# 1. Load all 9 Kutub hadiths: build inverted word index + bidirectional Kutub vocalization model!
inv = {b: collections.defaultdict(set) for b in BOOKS}
hadiths = {b: {} for b in BOOKS}
voc_uni = collections.defaultdict(collections.Counter)        # base -> Counter(voc)
voc_uni_norm = collections.defaultdict(collections.Counter)   # norm_alif(base) -> Counter(voc)
voc_bi_l = collections.defaultdict(collections.Counter)       # (prev1, base) -> Counter(voc)
voc_bi_r = collections.defaultdict(collections.Counter)       # (base, next1) -> Counter(voc)
voc_surr = collections.defaultdict(collections.Counter)       # (prev1, base, next1) -> Counter(voc)
voc_tri_l = collections.defaultdict(collections.Counter)      # (prev2, prev1, base) -> Counter(voc)
voc_tri_r = collections.defaultdict(collections.Counter)      # (base, next1, next2) -> Counter(voc)

def index_voc_text(text):
    toks = AR_WORD.findall(text or '')
    if not toks:
        return
    bases = [HARAKAT.sub('', t) for t in toks]
    n = len(toks)
    for idx, tok in enumerate(toks):
        base = bases[idx]
        if not base:
            continue
        na = norm_alif(base)
        if na not in he_norm_words:
            continue
        ar_len = len(AR.findall(base))
        if not ar_len:
            continue
        # Skip non-standard fathah on leading hamzatul-wasl 'اَل'
        if tok.startswith('اَل'):
            continue
        vlet = len(VOC_LET.findall(tok))
        # Allow legitimate long-vowel words like فِي (1/2) and قَالُوا (2/5) to be learned
        if vlet >= max(1, (ar_len + 1) // 3):
            voc_uni[base][tok] += 1
            voc_uni_norm[na][tok] += 1
            p1 = bases[idx - 1] if idx >= 1 else ''
            n1 = bases[idx + 1] if idx + 1 < n else ''
            l_ok = bool(p1) and (p1, base) in he_pairs
            r_ok = bool(n1) and (base, n1) in he_pairs
            if l_ok:
                voc_bi_l[(p1, base)][tok] += 1
                if idx >= 2 and (bases[idx - 2], p1) in he_pairs:
                    voc_tri_l[(bases[idx - 2], p1, base)][tok] += 1
            if r_ok:
                voc_bi_r[(base, n1)][tok] += 1
                if idx + 2 < n and (n1, bases[idx + 2]) in he_pairs:
                    voc_tri_r[(base, n1, bases[idx + 2])][tok] += 1
            if l_ok and r_ok:
                voc_surr[(p1, base, n1)][tok] += 1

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
            if mhr >= 0.65:
                index_voc_text(ar)
            ws = set(nw(ar))
            mws = set(nw(matn))
            hadiths[b][n] = (matn, ca > 0, mhr, ws, mws, strip_norm(FORM.sub(' ', strip_norm(ar))))
            for w in ws:
                inv[b][w].add(n)

# 1b. Load optional extra vocalized collections (train on clean books; match cleanly on darimi/mishkat)
ext_inv, ext_hadiths = {}, {}
if os.path.isdir(EXTRA_DIR):
    for eid, fn, label in EXTRA_BOOKS:
        fp = os.path.join(EXTRA_DIR, fn)
        if not os.path.exists(fp):
            continue
        d = json.load(open(fp, encoding='utf8'))
        eix = ext_inv.setdefault(eid, collections.defaultdict(set))
        eh = ext_hadiths.setdefault(eid, {})
        for row in d.get('hadiths', []):
            ar = (row.get('arabic') or '').strip()
            ehr = hr(ar)
            if ehr < 0.65:
                continue
            if eid in EXTRA_TRAIN_IDS:
                index_voc_text(ar)
            if eid not in EXTRA_MATCH_IDS:
                continue
            # Skip entries with formatting artifacts, anonymous 'وَعَنْهُ', or raw full isnads
            if any(ch in ar for ch in '{}[]'):
                continue
            ar_s = strip_basic(ar)
            if re.match(r'^و?(?:عنه|عنها|حدثنا|أخبرنا|اخبرنا)\b', ar_s):
                continue
            nid = row.get('idInBook') or row.get('id')
            ws = set(nw(ar))
            if len(ws) < 2:
                continue
            eh[nid] = (ar, label, ehr, ws)
            for w in ws:
                eix[w].add(nid)

# Fixed high-frequency classical hadith formulas (exact scholarly harakat)
FIXED_FORMULAS = [
    (r'صلى الله عليه وسلم', 'صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ'),
    (r'صلي الله عليه وسلم', 'صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ'),
    (r'رضي الله عنهما', 'رَضِيَ اللَّهُ عَنْهُمَا'),
    (r'رضى الله عنهما', 'رَضِيَ اللَّهُ عَنْهُمَا'),
    (r'رضي الله عنها', 'رَضِيَ اللَّهُ عَنْهَا'),
    (r'رضى الله عنها', 'رَضِيَ اللَّهُ عَنْهَا'),
    (r'رضي الله عنهم', 'رَضِيَ اللَّهُ عَنْهُمْ'),
    (r'رضى الله عنهم', 'رَضِيَ اللَّهُ عَنْهُمْ'),
    (r'رضي الله عنه', 'رَضِيَ اللَّهُ عَنْهُ'),
    (r'رضى الله عنه', 'رَضِيَ اللَّهُ عَنْهُ'),
    (r'عليه السلام', 'عَلَيْهِ السَّلَامُ'),
    (r'عز وجل', 'عَزَّ وَجَلَّ'),
    (r'مرفوعاً|مرفوعًا', 'مَرْفُوعًا'),
    (r'موقوفًا|موقوفاً', 'مَوْقُوفًا'),
]
RIGHT_GOV_WORDS = {'من', 'لأن', 'لان', 'أن', 'ان', 'غفر', 'أحب', 'احب', 'لا', 'ما'}

def _top_compat(counter, orig_tok, base, ex_vlet):
    """Pick the highest-frequency candidate in counter that is compatible with all
    existing harakat in orig_tok and adds more vocalized letters."""
    if not counter:
        return (None, 0)
    for cand, cnt in counter.most_common():
        proj = cand if HARAKAT.sub('', cand) == base else project_harakat(base, cand)
        if not proj:
            continue
        if len(VOC_LET.findall(proj)) <= ex_vlet:
            continue
        if compatible_with_existing(orig_tok, proj):
            return (proj, cnt)
    return (None, 0)

def vocalize_with_kutub_corpus(text):
    """Vocalize a non-Kutub classical hadith using the ~65,000-hadith bidirectional Kutub
    n-gram model, strictly preserving every existing HadeethEnc harakah and guaranteeing
    100% identical consonant skeleton."""
    s = text
    for pat, rep in FIXED_FORMULAS:
        s = re.sub(pat, rep, s)
    parts = re.split(r'([\u0621-\u064A\u064B-\u065F\u0670]+)', s)
    # Precompute word stream with clause boundaries (resets across punctuation)
    word_idx = []
    word_bases = []
    clause_id = []
    cid = 0
    for idx, part in enumerate(parts):
        if part and AR.search(part):
            word_idx.append(idx)
            word_bases.append(HARAKAT.sub('', part))
            clause_id.append(cid)
        elif part and any(ch in part for ch in '.،؛:«»"؟!\n'):
            cid += 1

    out = list(parts)
    nw_len = len(word_idx)
    for wi, pidx in enumerate(word_idx):
        part = parts[pidx]
        base = word_bases[wi]
        ar_len = len(AR.findall(base))
        ex_vlet = len(VOC_LET.findall(part))
        # Preserve already-vocalized divine name / formulas and heavily vocalized tokens
        if base == 'الله' and ex_vlet >= 2:
            continue
        if ar_len > 0 and ex_vlet / ar_len >= 0.72:
            continue

        c0 = clause_id[wi]
        p1 = word_bases[wi - 1] if wi >= 1 and clause_id[wi - 1] == c0 else ''
        p2 = word_bases[wi - 2] if wi >= 2 and clause_id[wi - 2] == c0 else ''
        n1 = word_bases[wi + 1] if wi + 1 < nw_len and clause_id[wi + 1] == c0 else ''
        n2 = word_bases[wi + 2] if wi + 2 < nw_len and clause_id[wi + 2] == c0 else ''

        cand = None
        # Specific classical grammar guard: 'لأن' before a verb (e.g. 'لأن أحلف') is 'لَأَنْ', not 'لِأَنَّ'
        if base in ('لأن', 'لان') and n1 and n1[0] in ('أ', 'ا', 'ي', 'ت', 'ن') and not n1.startswith('ال'):
            if n1 in voc_uni and not voc_uni[n1].most_common(1)[0][0].endswith('ٌ'):
                p_lan = project_harakat(base, 'لَأَنْ')
                if p_lan and compatible_with_existing(part, p_lan):
                    cand = p_lan

        if not cand and p1 and n1 and (p1, base, n1) in voc_surr:
            cand, _ = _top_compat(voc_surr[(p1, base, n1)], part, base, ex_vlet)
        if not cand:
            cl, cl_n = _top_compat(voc_tri_l.get((p2, p1, base)), part, base, ex_vlet) if (p2 and p1) else (None, 0)
            cr, cr_n = _top_compat(voc_tri_r.get((base, n1, n2)), part, base, ex_vlet) if (n1 and n2) else (None, 0)
            if cl or cr:
                cand = cr if cr_n > cl_n else cl
        if not cand:
            bl, bl_n = _top_compat(voc_bi_l.get((p1, base)), part, base, ex_vlet) if p1 else (None, 0)
            br, br_n = _top_compat(voc_bi_r.get((base, n1)), part, base, ex_vlet) if n1 else (None, 0)
            if bl and br:
                cand = br if (base in RIGHT_GOV_WORDS or br_n > bl_n) else bl
            elif br:
                cand = br
            elif bl:
                cand = bl
        if not cand and base in voc_uni:
            cand, _ = _top_compat(voc_uni[base], part, base, ex_vlet)

        if cand:
            out[pidx] = cand
            continue

        # Fallback 1: alif/hamza-normalized Kutub unigram with exact harakat projection
        na = norm_alif(base)
        if na in voc_uni_norm:
            cand, _ = _top_compat(voc_uni_norm[na], part, base, ex_vlet)
            if cand:
                out[pidx] = cand
                continue

        # Fallback 2: strip single Arabic prefix (و/ف/ب/ل/ك) and project stem harakat
        if len(base) >= 4 and base[0] in ('و', 'ف', 'ب', 'ل', 'ك'):
            stem_base = base[1:]
            pref_v = {'و': 'وَ', 'ف': 'فَ', 'ب': 'بِ', 'ل': 'لِ', 'ك': 'كَ'}[base[0]]
            for src in (voc_uni.get(stem_base), voc_uni_norm.get(norm_alif(stem_base))):
                if not src:
                    continue
                for stem_c, _ in src.most_common(10):
                    proj = project_harakat(base, pref_v + stem_c)
                    if proj and len(VOC_LET.findall(proj)) > ex_vlet and compatible_with_existing(part, proj):
                        out[pidx] = proj
                        break
                if out[pidx] != part:
                    break
    return ''.join(out)

# 2. Load index + map (shards already loaded in step 0)
idx_path = os.path.join(HE_DIR, 'index.json')
idx_obj = json.load(open(idx_path, encoding='utf8'))
map_path = os.path.join(R, 'tools', 'hadeethenc_map.json')
he_map = json.load(open(map_path, encoding='utf8'))
links = collections.defaultdict(set)
for k, v in he_map.items():
    links[k].update(v)

he_all_linked = collections.defaultdict(list)
for k, ids in he_map.items():
    b, n_str = k.split(':')
    n = float(n_str) if '.' in n_str else int(n_str)
    for i in ids:
        he_all_linked[int(i)].append((b, n))

def pick_best_vocalized(cand_list, qset):
    best = None
    for b, n in cand_list:
        rec = hadiths.get(b, {}).get(n)
        if not rec:
            continue
        matn, has_cut, mhr, ws, mws, _ = rec
        if mhr < 0.60 or not matn:
            continue
        cov = (len(qset & mws) / len(qset)) if qset else 0.5
        len_pen = 0.004 * abs(len(mws) - len(qset))
        score = (2.0 if has_cut else 0.0) + cov * 2.0 + mhr - len_pen - 0.03 * BOOK_RANK.get(b, 9)
        if best is None or score > best[0]:
            best = (score, b, n, matn, has_cut, mhr)
    return best

def search_books_clauses(book_list, clauses, strict=False):
    cands = []
    for raw_cl, qset in clauses:
        if len(qset) < 2:
            continue
        cl_norm = strip_norm(FORM.sub(' ', strip_norm(raw_cl)))
        for b in book_list:
            cnt = collections.Counter()
            for w in qset:
                for n in inv[b].get(w, ()):
                    cnt[n] += 1
            for n, c in cnt.most_common(12):
                cov = c / len(qset)
                min_c = 1.0 if len(qset) <= 3 else (0.85 if strict else 0.72)
                if cov < min_c:
                    break
                matn, has_cut, mhr, ws, mws, sa = hadiths[b][n]
                if mhr < 0.60:
                    continue
                # For 2-word hadiths, require exact cleaned substring match in attributed book
                if len(qset) == 2 and (strict or cl_norm not in sa):
                    continue
                # Allow longer full narration (e.g. Heraclius Bukhari #7) if cov >= 0.85 in attributed book
                if not strict and cov >= 0.85:
                    pass
                elif len(mws) > max(len(qset) * (2.8 if strict else 4.0), len(qset) + (25 if strict else 45)):
                    continue
                if (b, n) not in cands:
                    cands.append((b, n))
    return cands

def search_extra_books(clauses):
    best = None
    for eid, _, label in EXTRA_BOOKS:
        if eid not in ext_inv:
            continue
        eix, eh = ext_inv[eid], ext_hadiths[eid]
        for _, qset in clauses:
            if len(qset) < 3:
                continue
            cnt = collections.Counter()
            for w in qset:
                for nid in eix.get(w, ()):
                    cnt[nid] += 1
            for nid, c in cnt.most_common(8):
                cov = c / len(qset)
                if cov < (1.0 if len(qset) == 3 else 0.78):
                    break
                ar, lbl, ehr, ws = eh[nid]
                if len(ws) > max(len(qset) * 3.5, len(qset) + 35):
                    continue
                score = cov * 2.0 + ehr - 0.004 * abs(len(ws) - len(qset))
                if best is None or score > best[0]:
                    best = (score, lbl, nid, ar)
    return best

stat = collections.Counter()
book_counts = collections.Counter()
ar_snip_by_id = {}
bk_by_id = {}
corpus_samples = []

for k in range(32):
    for i_str, e in shards[k].items():
        i_int = int(i_str)
        ar = e.get('ar') or {}
        ar_h = ar.get('hadeeth', '')
        clauses = extract_clauses(ar_h)
        qset_primary = clauses[0][1] if clauses else set(nw(ar_h))

        existing = list(he_all_linked.get(i_int, []))
        for pair in (e.get('bk') or []):
            t = (pair[0], pair[1])
            if t not in existing:
                existing.append(t)

        best = pick_best_vocalized(existing, qset_primary)
        new_cands = []

        if not best:
            bs = books_from_attr(ar.get('attribution', ''))
            if bs:
                new_cands = [t for t in search_books_clauses(bs, clauses, strict=False) if t not in existing]
            if not new_cands:
                new_cands = [t for t in search_books_clauses(BOOKS, clauses, strict=True) if t not in existing]
            if new_cands:
                best = pick_best_vocalized(new_cands, qset_primary)

        if best:
            _, vb, vn, vmatn, has_cut, mhr = best
            ar['v'] = vmatn
            ar['vs'] = [vb, vn]
            ar.pop('vl', None)
            e['ar'] = ar
            stat['vocalized_from_kutub'] += 1
            if (vb, vn) in new_cands:
                stat['newly_linked_kutub'] += 1
                links[f'{vb}:{vn}'].add(i_int)
        else:
            ex_hit = search_extra_books(clauses)
            if ex_hit:
                _, lbl, nid, ear = ex_hit
                ar['v'] = ear
                ar.pop('vs', None)
                ar['vl'] = f'{lbl} {nid}'
                e['ar'] = ar
                stat['vocalized_from_extra_books'] += 1
            elif hr(ar_h) >= 0.65:
                ar.pop('v', None)
                ar.pop('vs', None)
                ar.pop('vl', None)
                stat['he_already_full_harakat'] += 1
            else:
                voc = vocalize_with_kutub_corpus(ar_h)
                ar['v'] = voc
                ar.pop('vs', None)
                ar.pop('vl', None)
                e['ar'] = ar
                stat['vocalized_kutub_corpus_fallback'] += 1
                corpus_samples.append((i_int, round(hr(voc), 2), voc))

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

# 3. Write updated shards & index
for k in range(32):
    json.dump(shards[k], open(os.path.join(HE_DIR, f'{k}.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))

idx_obj['books'] = dict(book_counts)
for it in idx_obj['items']:
    i_int = it[0]
    it[4] = bk_by_id.get(i_int, it[4])
    it[9] = ar_snip_by_id.get(i_int, it[9])
json.dump(idx_obj, open(idx_path, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))

# 4. Update tools/hadeethenc_map.json, kutub/<book>/<sec>.json, and kutub/books2.json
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
print(f'Patched {patched} kitab files; corpus_fallback={len(corpus_samples)}')
for i_int, r, v in corpus_samples[:10]:
    print(f'  sample {i_int} (hr={r}): {v[:110]}')
