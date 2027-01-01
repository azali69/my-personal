"""Build high-precision per-hadith Asbab Wurud al-Hadith index (kutub/wurud/<book>.json) by parsing
the exact numbered hadith entries of:
  - Imam Jalaluddin as-Suyuti: Al-Luma' fi Asbab Wurud al-Hadith (shamela.ws/book/976, 96 pages)
  - Ibn Hamzah al-Husayni: Al-Bayan wat-Ta'rif fi Asbab Wurud al-Hadith (shamela.ws/book/6000, 637 pages)

Only each entry's actual headline hadith matn (NOT the surrounding commentary/story/isnad) is matched
against the matn of our 9 hadith books (kutub/) for near-100% precision.

Writes:
  kutub/wurud/<book>.json   {"v": 1, "m": {"<hadith_run_num>": [[bookId, page], ...]}}
  Updates kutub/books2.json "wurud" version map.
"""
import collections
import concurrent.futures
import html
import json
import os
import re
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = '/tmp/shamela_wurud_cache'
AR_DIG = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')

BOOKS = [
    (976, 96, "Al-Luma' (as-Suyuti)"),
    (6000, 637, "Al-Bayan wat-Ta'rif (Ibn Hamzah)"),
]

TAG_RE = re.compile(r'<[^>]+>')
NASS_RE = re.compile(r'<div class="nass[^"]*"[^>]*>(.*?)</div>\s*<div class="text-center', re.S)
NASS_FALLBACK_RE = re.compile(r'<div class="nass[^"]*"[^>]*>(.*?)</div>', re.S)
FOOTNOTE_RE = re.compile(r'<p class="hamesh".*$', re.S)
SAW_RE = re.compile(r'صلي\s+الله\s+عليه\s+وسلم')


def norm(t):
    t = re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]', '', t or '')
    t = re.sub(r'[أإآٱ]', 'ا', t).replace('ى', 'ي').replace('ة', 'ه').replace('ؤ', 'و').replace('ئ', 'ي')
    return re.sub(r'[^ء-ي ]', ' ', t).split()


def fetch_page(bid, pg):
    os.makedirs(os.path.join(CACHE_DIR, str(bid)), exist_ok=True)
    cpath = os.path.join(CACHE_DIR, str(bid), f'{pg}.txt')
    if os.path.exists(cpath):
        return bid, pg, open(cpath, encoding='utf-8').read()
    url = f'https://shamela.ws/book/{bid}/{pg}'
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; MyPersonalQuran/1.0)'})
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read().decode('utf-8', 'ignore')
            m = NASS_RE.search(raw) or NASS_FALLBACK_RE.search(raw)
            body = m.group(1) if m else ''
            body = FOOTNOTE_RE.sub('', body)
            body = re.sub(r'<br\s*/?>', '\n', body, flags=re.I)
            body = re.sub(r'</p\s*>', '\n', body, flags=re.I)
            txt = html.unescape(TAG_RE.sub(' ', body))
            txt = re.sub(r'[ \t]+', ' ', txt).strip()
            with open(cpath, 'w', encoding='utf-8') as fp:
                fp.write(txt)
            return bid, pg, txt
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return bid, pg, ''
            time.sleep(0.5 * (attempt + 1))
        except Exception:
            time.sleep(0.5 * (attempt + 1))
    return bid, pg, ''


def page_at(doc, pos):
    pgs = re.findall(r'@@PG:(\d+)@@', doc[:pos])
    return int(pgs[-1]) if pgs else 1


def parse_entries(pages):
    entries = []  # (sbook_id, entry_no, pg, matn_words, raw_head)

    # --- Book 976: Imam as-Suyuti's Al-Luma' ---
    s976 = '\n'.join(f'@@PG:{pg}@@\n{pages[(976, pg)]}' for pg in range(1, 97) if (976, pg) in pages)
    ms976 = list(re.finditer(r'\[([٠-٩]+)\]\s*حديث', s976))
    for i, m in enumerate(ms976):
        n = int(m.group(1).translate(AR_DIG))
        pg = page_at(s976, m.start())
        end = ms976[i + 1].start() if i + 1 < len(ms976) else len(s976)
        chunk = re.sub(r'@@PG:\d+@@', ' ', s976[m.start():end])
        # Stop at سبب / السبب
        before_sabab = re.split(r'\b(?:سبب|السبب)\s*:', chunk)[0]
        # Prefer quoted matn inside "..." if present, else after صلى الله عليه وسلم / يقول / قال
        quotes = re.findall(r'["«﴿]([^"»﴾]{10,})["»﴾]', before_sabab)
        if quotes:
            matn_raw = ' '.join(quotes)
        else:
            parts = re.split(r'صلى\s+الله\s+عليه\s+وسلم\s*(?:يقول|قال)?\s*[:،]?', before_sabab, maxsplit=1)
            matn_raw = parts[1] if len(parts) > 1 else before_sabab
        w = norm(matn_raw)
        if len(w) >= 4:
            entries.append((976, n, pg, w, matn_raw.strip()[:120]))

    # Also capture entry 1 in Book 6000 intro/muqaddimah (إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ is on page 3-4 before (١))
    s6000 = '\n'.join(f'@@PG:{pg}@@\n{pages[(6000, pg)]}' for pg in range(1, 638) if (6000, pg) in pages)
    if (6000, 3) in pages and 'بالنيات' in ''.join(norm(pages[(6000, 3)])):
        entries.append((6000, 0, 3, norm('إنما الأعمال بالنيات وإنما لكل امرئ ما نوى'), 'إنما الأعمال بالنيات'))

    # --- Book 6000: Ibn Hamzah's Al-Bayan wat-Ta'rif ---
    ms6000 = list(re.finditer(r'(?:^|\n|\s)\(([٠-٩]+)\)\s+([\u0621-\u064a])', s6000))
    seq = []
    last_n = 0
    for m in ms6000:
        n = int(m.group(1).translate(AR_DIG))
        if last_n < n <= last_n + 6:
            seq.append((n, m.start(), m.end() - 1))
            last_n = n
    for i, (n, start, body_start) in enumerate(seq):
        pg = page_at(s6000, start)
        end = seq[i + 1][1] if i + 1 < len(seq) else min(len(s6000), start + 1200)
        chunk = re.sub(r'@@PG:\d+@@', ' ', s6000[body_start:end])
        # Headline hadith matn runs until citation/cause marker (أخرجه / رواه / سببه / السبب / قال المصنف / أقول)
        head = re.split(r'\s+(?:أخرجه|أخرج|رواه|سببه|السبب|أقول|ذكره|أورده|وسببه|في\s+حديث)\b', chunk, maxsplit=1)[0]
        head = head[:500]
        w = norm(head)
        if len(w) >= 4:
            entries.append((6000, n, pg, w, head.strip()[:120]))

    print(f'Parsed entries: 976={sum(1 for e in entries if e[0]==976)}, 6000={sum(1 for e in entries if e[0]==6000)}')
    return entries


def extract_hadith_matn(h):
    cut = h[7] if len(h) > 7 and isinstance(h[7], dict) else {}
    ar = h[2] or ''
    if cut.get('a'):
        return norm(ar[cut['a']:])
    # Fallback when cut['a'] is absent: take text after last "صلى الله عليه وسلم"
    w = norm(ar)
    joined = ' '.join(w)
    ms = list(SAW_RE.finditer(joined))
    if ms:
        after = joined[ms[-1].end():].split()
        if len(after) >= 4:
            return after
    return w


def main():
    pages = {}
    for bid, max_pg, label in BOOKS:
        t0 = time.time()
        ok = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(fetch_page, bid, pg) for pg in range(1, max_pg + 1)]
            for f in concurrent.futures.as_completed(futs):
                b, pg, txt = f.result()
                if txt.strip():
                    pages[(b, pg)] = txt
                    ok += 1
        print(f'Fetched book {bid} ({label}): {ok}/{max_pg} pages in {time.time()-t0:.1f}s')

    entries = parse_entries(pages)

    # Index 5-word (and 4-word for short headlines) shingles of entry headline matns
    sh5 = collections.defaultdict(list)  # 5-gram -> [entry_idx, ...]
    sh4_short = collections.defaultdict(list)  # full 4-word headline -> [entry_idx, ...]
    for idx, (sbid, eno, pg, w, raw) in enumerate(entries):
        if len(w) == 4:
            sh4_short[tuple(w)].append(idx)
        else:
            seen = set()
            for i in range(len(w) - 4):
                g = tuple(w[i:i + 5])
                if g not in seen:
                    seen.add(g)
                    sh5[g].append(idx)

    # Drop 5-grams shared by too many different entries (formulaic openings)
    sh5 = {g: idxs for g, idxs in sh5.items() if len(idxs) <= 3}

    # Load all 9 hadith books
    b2_path = os.path.join(ROOT, 'kutub', 'books2.json')
    b2 = json.load(open(b2_path, encoding='utf-8'))
    out_dir = os.path.join(ROOT, 'kutub', 'wurud')
    os.makedirs(out_dir, exist_ok=True)

    hadiths = []
    for b in b2['books']:
        bk = b['id']
        for s in b['sections']:
            p = os.path.join(ROOT, 'kutub', bk, f"{s['n']}.json")
            if not os.path.exists(p):
                continue
            for h in json.load(open(p, encoding='utf-8'))['h']:
                w = extract_hadith_matn(h)
                if len(w) >= 4:
                    hadiths.append((bk, h[0], w, h[2] or ''))

    # Count hadith DF of candidate 5-grams to block common boilerplate phrases
    h_df = collections.Counter()
    for _, _, w, _ in hadiths:
        seen = set()
        for i in range(len(w) - 4):
            g = tuple(w[i:i + 5])
            if g in sh5 and g not in seen:
                seen.add(g)
                h_df[g] += 1
        for i in range(len(w) - 3):
            g4 = tuple(w[i:i + 4])
            if g4 in sh4_short and g4 not in seen:
                seen.add(g4)
                h_df[g4] += 1

    good_sh5 = {g: idxs for g, idxs in sh5.items() if 1 <= h_df[g] <= 60}
    good_sh4 = {g: idxs for g, idxs in sh4_short.items() if 1 <= h_df[g] <= 30}
    print(f'Matching {len(hadiths)} hadiths against {len(good_sh5)} rare 5-grams & {len(good_sh4)} short 4-word headlines...')

    by_book = {b['id']: {} for b in b2['books']}
    samples = []
    for bk, num, w, raw_ar in hadiths:
        e_hits = collections.Counter()
        seen_g = set()
        for i in range(len(w) - 4):
            g = tuple(w[i:i + 5])
            if g not in seen_g and g in good_sh5:
                seen_g.add(g)
                for idx in good_sh5[g]:
                    e_hits[idx] += 1
        for i in range(len(w) - 3):
            g4 = tuple(w[i:i + 4])
            if g4 not in seen_g and g4 in good_sh4:
                seen_g.add(g4)
                for idx in good_sh4[g4]:
                    e_hits[idx] += 2  # full 4-word headline exact match

        if not e_hits:
            continue
        best_per_sbook = {}
        for idx, cnt in e_hits.items():
            sbid, eno, pg, ew, eraw = entries[idx]
            # Strict verification:
            # - headline length 4-5: exact full match (cnt >= 1 for 5-word or 2 for 4-word)
            # - headline length >= 6: at least 2 distinct 5-grams (i.e. >= 6 consecutive words or 2 distinct 5-word phrases!)
            needed = 1 if len(ew) <= 5 else 2
            if cnt < needed:
                continue
            prev = best_per_sbook.get(sbid)
            if prev is None or cnt > prev[1]:
                best_per_sbook[sbid] = (pg, cnt, eraw, eno)

        if best_per_sbook:
            res = [[sbid, best_per_sbook[sbid][0]] for sbid in (976, 6000) if sbid in best_per_sbook]
            by_book[bk][str(num)] = res
            if len(samples) < 15 and bk in ('bukhari', 'muslim', 'tirmidhi', 'abudawud'):
                samples.append((bk, num, res, [best_per_sbook[s][2] for s in (976, 6000) if s in best_per_sbook], raw_ar[-120:]))

    total_matched = 0
    wurud_v = {}
    for b in b2['books']:
        bk = b['id']
        m = by_book[bk]
        total_matched += len(m)
        wurud_v[bk] = 1
        out_p = os.path.join(out_dir, f'{bk}.json')
        json.dump({'v': 1, 'm': m}, open(out_p, 'w', encoding='utf-8'), separators=(',', ':'))
        print(f'  {bk:10s}: {len(m):5d} hadiths linked ({os.path.getsize(out_p):6d} bytes)')

    b2['wurud'] = wurud_v
    json.dump(b2, open(b2_path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'\nTOTAL high-precision hadiths linked to Asbab al-Wurud: {total_matched}')
    print('\nSample verified matches (Book #num -> Shamela | Headline vs Hadith):')
    for bk, num, res, heads, hsnip in samples:
        print(f'  {bk} #{num} -> {res}')
        print(f'    ENTRY : {heads[0][:100]}')
        print(f'    HADITH: {hsnip[:100]}')


if __name__ == '__main__':
    main()
