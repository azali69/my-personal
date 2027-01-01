"""Build compact, block-grouped Tafsir Ibn Kathir JSON files into tafsir/{indonesian,english,arabic}_ibnkathir/NNN.json.

Sources:
- English & Arabic: Quran.com / QUL exports via spa5k/tafsir_api
  - en-tafisr-ibn-kathir (Darussalam 10-vol Abridged, supervised by Shaykh Safiur-Rahman al-Mubarakpuri)
  - ar-tafsir-ibn-kathir (Tafsir al-Qur'an al-'Azim, Al-Hafiz Ibn Kathir)
- Bahasa Indonesia: Classic scholarly Indonesian translation (Tafsir Ibnu Katsir) from @renpwn/alquran.js (Qurano.com dataset)

Output schema matches tafsir/indonesian_saadi/NNN.json so the app's existing tafLoad()/pick() handles it directly:
  {"key": "<key>", "sura": <1..114>, "intro": [], "blocks": [[startAyah, endAyah, "", text], ...]}
"""
import datetime
import hashlib
import html as H
import json
import os
import re
import sqlite3

DATA = json.load(open('src/data.json', encoding='utf-8'))
S_COUNTS = [x[5] for x in DATA['S']]  # exact ayah counts for surahs 1..114 (sum = 6236)
assert sum(S_COUNTS) == 6236

RAW_DIR = '/tmp/ik_build'
TODAY = datetime.date.today().isoformat()


def clean_id(t: str) -> str:
    if not t:
        return ''
    t = t.replace('\xad', '')  # remove OCR soft hyphens (e.g. beri\xadkanlah -> berikanlah)
    t = t.replace('\r\n', '\n').replace('\r', '\n')
    t = re.sub(r'<br\s*/?>', '\n', t, flags=re.I)
    t = re.sub(r'</p>', '\n\n', t, flags=re.I)
    t = H.unescape(re.sub(r'</?[a-zA-Z][^>]*>', '', t))
    # In the SQLite source, paragraph breaks were flattened to 2+ spaces.
    # Convert 3+ spaces anywhere, or 2+ spaces after sentence-ending punctuation, into paragraph breaks.
    t = re.sub(r'([.!?:)"”»…])\s{2,}', r'\1\n\n', t)
    t = re.sub(r'[ \t]{3,}', '\n\n', t)
    lines = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in t.split('\n')]
    t = '\n'.join(lines).strip()
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t


def clean_plain(t: str) -> str:
    if not t:
        return ''
    t = t.replace('\xad', '').replace('\r\n', '\n').replace('\r', '\n')
    lines = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in t.split('\n')]
    t = '\n'.join(lines).strip()
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t


def group_contiguous(ayah_texts: dict[int, str], max_a: int) -> list[list]:
    """Group consecutive ayahs sharing identical text into [start, end, '', text] blocks."""
    blocks = []
    for a in range(1, max_a + 1):
        txt = ayah_texts[a]
        if blocks and blocks[-1][3] == txt:
            blocks[-1][1] = a
        else:
            blocks.append([a, a, '', txt])
    return blocks


def resolve_id_xrefs(ayah_texts: dict[int, str], max_a: int) -> dict[int, str]:
    """Resolve explicit 'Lihat tafsir ayat N / sebelumnya / selanjutnya' pointers within the same surah."""
    # Iteratively resolve explicit pointers (max 5 passes to handle chains)
    resolved = dict(ayah_texts)
    for _ in range(5):
        changed = False
        for a in range(1, max_a + 1):
            t = resolved[a].strip()
            if len(t) > 65:
                continue
            target = None
            m_num = re.match(r'^lihat\s+tafsir\s+ayat\s+(\d+)\.?$', t, re.I)
            if m_num:
                target = int(m_num.group(1))
            elif re.match(r'^lihat\s+tafsir\s+ayat\s+sebelumnya\.?$', t, re.I):
                target = a - 1
            elif re.match(r'^lihat\s+tafsir\s+ayat\s+(?:selanjutnya|berikutnya)\.?$', t, re.I):
                target = a + 1
            if target is not None and 1 <= target <= max_a and target != a:
                cand = resolved[target]
                if cand != t and not re.match(r'^lihat\s+tafsir\s+ayat\b', cand, re.I):
                    resolved[a] = cand
                    changed = True
        if not changed:
            break
    return resolved


def write_edition(key: str, surah_blocks: dict[int, list[list]], meta: dict) -> dict:
    outdir = os.path.join('tafsir', key)
    os.makedirs(outdir, exist_ok=True)
    payloads = []
    total_ayat = 0
    total_blocks = 0
    total_bytes = 0
    for s in range(1, 115):
        blocks = surah_blocks[s]
        # Strict validation: every single ayah 1..S_COUNTS[s-1] must be covered cleanly with no gaps/overlaps
        covered = []
        for b in blocks:
            assert len(b) == 4 and b[0] <= b[1] and isinstance(b[3], str) and b[3].strip(), f"Bad block {key} s={s}: {b[:3]}"
            assert '\xad' not in b[3], f"Soft hyphen left in {key} s={s}"
            assert not re.search(r'</?(?:b|i|font|br|p)\b', b[3], re.I), f"HTML left in {key} s={s}"
            covered.extend(range(b[0], b[1] + 1))
        assert covered == list(range(1, S_COUNTS[s - 1] + 1)), f"Coverage mismatch {key} s={s}: got {len(covered)} expected {S_COUNTS[s-1]}"
        out = {'key': key, 'sura': s, 'intro': [], 'blocks': blocks}
        payload = json.dumps(out, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        with open(os.path.join(outdir, f'{s:03d}.json'), 'wb') as fh:
            fh.write(payload)
        payloads.append(payload)
        total_ayat += len(covered)
        total_blocks += len(blocks)
        total_bytes += len(payload)

    assert total_ayat == 6236, f"{key}: expected 6236 ayat, got {total_ayat}"
    h = hashlib.sha256(b''.join(payloads)).hexdigest()[:16]
    print(f"{key:24s}: {total_ayat} ayat, {total_blocks:4d} blocks, {total_bytes/1024/1024:.2f} MB, hash={h}")
    return {
        'title': meta['title'],
        'by': meta['by'],
        'language': meta['language'],
        'ayat': total_ayat,
        'hash': h,
        'retrieved': TODAY,
        'source': meta['source'],
    }


def build_indonesian():
    con = sqlite3.connect(os.path.join(RAW_DIR, 'alquran.db'))
    rows = con.execute("""
        SELECT a.surah_id, a.ayat, t.text
        FROM ayahs a
        JOIN tafsirs t ON t.ayah_id = a.id AND t.kitab = 'ibnu_katsir'
        ORDER BY a.surah_id, a.ayat
    """).fetchall()
    by_surah = {s: {} for s in range(1, 115)}
    for s, a, t in rows:
        by_surah[s][a] = clean_id(t)
    surah_blocks = {}
    for s in range(1, 115):
        resolved = resolve_id_xrefs(by_surah[s], S_COUNTS[s - 1])
        surah_blocks[s] = group_contiguous(resolved, S_COUNTS[s - 1])
    return write_edition(
        'indonesian_ibnkathir',
        surah_blocks,
        {
            'title': 'Tafsir Ibnu Katsir (Bahasa Indonesia)',
            'by': "Al-Hafiz 'Imaduddin Isma'il bin 'Umar bin Katsir (d. 774 AH / 1373 CE)",
            'language': 'id',
            'source': 'https://github.com/renpwn/alquran.js',
        },
    )


def build_spa5k(key: str, subdir: str, meta: dict):
    surah_blocks = {}
    for s in range(1, 115):
        d = json.load(open(os.path.join(RAW_DIR, subdir, f'{s:03d}.json'), encoding='utf-8'))
        rows = d['ayahs'] if isinstance(d, dict) else d
        by_a = {int(r['ayah']): clean_plain(r.get('text', '')) for r in rows}
        surah_blocks[s] = group_contiguous(by_a, S_COUNTS[s - 1])
    return write_edition(key, surah_blocks, meta)


def main():
    index = json.load(open('tafsir/index.json', encoding='utf-8'))
    index['indonesian_ibnkathir'] = build_indonesian()
    index['english_ibnkathir'] = build_spa5k(
        'english_ibnkathir',
        'en',
        {
            'title': 'Tafsir Ibn Kathir (Abridged, English)',
            'by': "Al-Hafiz Ibn Kathir · Darussalam Abridged (Shaykh Safiur-Rahman al-Mubarakpuri)",
            'language': 'en',
            'source': 'https://qul.tarteel.ai/resources/tafsir/tafsir-ibn-kathir-english',
        },
    )
    index['arabic_ibnkathir'] = build_spa5k(
        'arabic_ibnkathir',
        'ar',
        {
            'title': 'تفسير القرآن العظيم (تفسير ابن كثير)',
            'by': 'الحافظ عماد الدين إسماعيل بن عمر بن كثير (ت 774 هـ)',
            'language': 'ar',
            'source': 'https://quran.com',
        },
    )
    with open('tafsir/index.json', 'w', encoding='utf-8') as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('Updated tafsir/index.json successfully.')


if __name__ == '__main__':
    main()
