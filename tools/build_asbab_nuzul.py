"""Build Imam al-Wahidi's Asbab al-Nuzul (English + Arabic) into asbab/.
Sources (via spa5k/tafsir_api on jsDelivr):
  - English: en-asbab-al-nuzul-by-al-wahidi (Mokrane Guezzou / Royal Aal al-Bayt Institute, altafsir.com)
  - Arabic:  ar-asbab-al-nuzul-al-wahidi (Imam 'Ali ibn Ahmad al-Wahidi, d. 468 H / 1076 CE, quranpedia.net)

Writes:
  asbab/en/<NNN>.json  {"s": surah, "blocks": [[a1, a2, text], ...]}
  asbab/ar/<NNN>.json  {"s": surah, "blocks": [[a1, a2, text], ...]}
  asbab/index.json     {"v": 1, "retrieved": "YYYY-MM-DD", "g": [global_ayah_indices...], "en_n": int, "ar_n": int, "surahs": [...]}
"""
import concurrent.futures
import datetime
import html
import json
import os
import re
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q = json.load(open(os.path.join(ROOT, 'tools', 'quran-plain.json')))
GOF = {(x[0], x[1]): i for i, x in enumerate(Q)}
AYAT_PER_SURAH = {}
for x in Q:
    AYAT_PER_SURAH[x[0]] = max(AYAT_PER_SURAH.get(x[0], 0), x[1])

BASE = 'https://raw.githubusercontent.com/spa5k/tafsir_api/main/tafsir'
EDITIONS = {
    'en': 'en-asbab-al-nuzul-by-al-wahidi',
    'ar': 'ar-asbab-al-nuzul-al-wahidi',
}

TAG_RE = re.compile(r'<[^>]+>')
WS_RE = re.compile(r'[ \t]+\n')
NL_RE = re.compile(r'\n{3,}')
# Normalize KFGQPC-incompatible Uthmani marks if present so Amiri renders crisply
BAD_MARKS = {
    '\u0656': '\u0650',  # subscript alef -> kasra
    '\u0657': '\u064f',  # inverted damma -> damma
    '\u065e': '\u064e',  # fatha with two dots -> fatha
    '\u06e1': '\u0652',  # small high dotless head of khah -> sukun
}


def clean_text(t, is_ar=False):
    if not t:
        return ''
    t = html.unescape(t)
    t = re.sub(r'<br\s*/?>', '\n', t, flags=re.I)
    t = re.sub(r'</p\s*>', '\n\n', t, flags=re.I)
    t = TAG_RE.sub('', t)
    t = t.replace('\r\n', '\n').replace('\r', '\n')
    if is_ar:
        for k, v in BAD_MARKS.items():
            t = t.replace(k, v)
    t = WS_RE.sub('\n', t)
    t = NL_RE.sub('\n\n', t)
    return t.strip()


def fetch_surah(lang, slug, su):
    url = f'{BASE}/{slug}/{su}.json'
    req = urllib.request.Request(url, headers={'User-Agent': 'MyPersonalQuran/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return su, []
        raise
    items = raw.get('ayahs', []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    max_a = AYAT_PER_SURAH[su]
    by_ayah = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        a = int(it.get('ayah') or 0)
        if a < 1 or a > max_a:
            continue
        txt = clean_text(it.get('text') or '', is_ar=(lang == 'ar'))
        if not txt:
            continue
        if a in by_ayah:
            if txt not in by_ayah[a]:
                by_ayah[a] += '\n\n' + txt
        else:
            by_ayah[a] = txt

    # Collapse consecutive ayahs with identical text into [a1, a2, text] blocks
    blocks = []
    for a in sorted(by_ayah):
        txt = by_ayah[a]
        if blocks and blocks[-1][1] == a - 1 and blocks[-1][2] == txt:
            blocks[-1][1] = a
        else:
            blocks.append([a, a, txt])
    return su, blocks


def main():
    out_dir = os.path.join(ROOT, 'asbab')
    os.makedirs(os.path.join(out_dir, 'en'), exist_ok=True)
    os.makedirs(os.path.join(out_dir, 'ar'), exist_ok=True)

    g_set = set()
    surah_set = set()
    stats = {}

    for lang, slug in EDITIONS.items():
        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(fetch_surah, lang, slug, su) for su in range(1, 115)]
            for f in concurrent.futures.as_completed(futs):
                su, blocks = f.result()
                if blocks:
                    results[su] = blocks

        total_ayat = 0
        total_blocks = 0
        fffd = 0
        for su in sorted(results):
            blocks = results[su]
            surah_set.add(su)
            total_blocks += len(blocks)
            for a1, a2, txt in blocks:
                if '\ufffd' in txt:
                    fffd += 1
                for a in range(a1, a2 + 1):
                    total_ayat += 1
                    g = GOF.get((su, a))
                    if g is not None:
                        g_set.add(g)
            path = os.path.join(out_dir, lang, f'{su:03d}.json')
            with open(path, 'w', encoding='utf-8') as fp:
                json.dump({'s': su, 'blocks': blocks}, fp, ensure_ascii=False, separators=(',', ':'))

        stats[lang] = {'surahs': len(results), 'ayat': total_ayat, 'blocks': total_blocks, 'fffd': fffd}
        print(f'{lang}: {len(results)} surahs, {total_ayat} ayat ({total_blocks} blocks), fffd={fffd}')

    index = {
        'v': 1,
        'retrieved': datetime.date.today().isoformat(),
        'en_n': stats['en']['ayat'],
        'ar_n': stats['ar']['ayat'],
        'surahs': sorted(surah_set),
        'g': sorted(g_set),
    }
    with open(os.path.join(out_dir, 'index.json'), 'w', encoding='utf-8') as fp:
        json.dump(index, fp, ensure_ascii=False, separators=(',', ':'))
    print(f'Total unique ayat with Asbab al-Nuzul: {len(g_set)} across {len(surah_set)} surahs')


if __name__ == '__main__':
    main()
