"""Build Musnad Imam Ahmad ibn Hanbal as the ninth book in kutub/ (kutub/ahmad/<n>.json, same record format).

Sources:
  1. irsyadulibad/hadits-database (musnad-ahmad.sql, MIT): 26,363 hadith with vocalized Arabic and full Bahasa Indonesia
     translation (Lidwa Pusaka [Narrator] format).
  2. AhmedBaset/hadith-json (db/by_book/the_9_books/ahmed.json, from Sunnah.com / Nasir Khattab): English translation
     for the first seven Companion musnads (1,359 hadith, Abu Bakr through az-Zubair ibn al-'Awwam).
  3. OpenITI/0250AH (0241IbnHanbal.Musnad.ShamAY0033964-ara2, CC BY-NC-SA 4.0): Qurtubah / ar-Risalah edition with
     Companion section headings and Shu'ayb al-Arna'ut's per-hadith gradings (~27,329 verdicts).

Usage:
  python3 tools/build_ahmad.py <dir containing musnad-ahmad.sql, ahmed_en.json, openiti_arnaut.txt>
"""
import collections
import hashlib
import json
import os
import re
import sys

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else '/tmp/ahmad_src'

DIAC = re.compile(r'[\u064B-\u065F\u0670\u06D6-\u06ED\u0640\u200f\u200e]')
def norm_words(t):
    t = DIAC.sub('', t or '')
    t = t.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ٱ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    t = re.sub(r'صلي الله عليه وسلم|ﷺ', '', t)
    t = re.sub(r'[^\u0621-\u064A ]', ' ', t)
    return t.split()

def grams(w, k=4):
    if len(w) < k:
        return {tuple(w)} if w else set()
    return {tuple(w[i:i + k]) for i in range(len(w) - k + 1)}

# ---- Arabic, English, and Indonesian isnad split (same layout & rules as tools/build_kutub.py) ----
def sk(s):
    s = re.sub(r'[^\u0621-\u064A]', '', DIAC.sub('', s or ''))
    return s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ٱ', 'ا').replace('ى', 'ي').replace('ة', 'ه')

def _ar_words(s):
    return re.sub(r'[^\u0621-\u064A\s]', ' ', DIAC.sub('', s or '')).split()

AR_LINKS = {
    'حدثنا', 'حدثني', 'أخبرنا', 'أخبرني', 'اخبرنا', 'اخبرني', 'أنبأنا', 'انبأنا', 'أنبأني', 'انبأني', 'نبأنا',
    'عن', 'سمعت', 'سمع', 'حدثه', 'أخبره', 'اخبره', 'حدثهم', 'ثنا', 'نا', 'أخبرتني', 'حدثتني', 'أخبرتنا', 'حدثتنا',
}
AR_NARR = {
    'جاء', 'جاءت', 'رأيت', 'رأى', 'رايت', 'راى', 'كان', 'كانت', 'كنا', 'كنت', 'سأل', 'سألت', 'سال', 'سالت',
    'خرج', 'خرجنا', 'أتى', 'أتيت', 'اتى', 'اتيت', 'دخل', 'دخلت', 'قام', 'أمر', 'امر', 'نهى', 'بعث', 'أرسل',
    'ارسل', 'لما', 'إذا', 'اذا', 'إن', 'لقد', 'قد', 'مر', 'مررت', 'شهدت', 'صلى', 'صليت', 'بينما', 'بينا',
}
AR_LEAD = {
    'سمعت', 'سمعنا', 'سمع', 'قال', 'قالت', 'قالا', 'عن', 'ان', 'انه', 'انها', 'يقول', 'تقول',
    'يحدث', 'حدثنا', 'اخبرنا', 'حدثني', 'اخبرني',
}

def ar_cut_ahmad(ar):
    """Find Arabic isnad/matn boundary from Lidwa's newline separator, verified with safety checks so no matn word is hidden."""
    nl = ar.find('\n')
    if nl < 0:
        return None
    head = ar[:nl]
    j = nl + 1
    while j < len(ar) and ar[j] in ' \t\r\n':
        j += 1
    if j >= len(ar) or len(sk(ar[j:])) < 6:
        return None
    if '"' in head or '“' in head:
        return None
    w = _ar_words(head)
    if len(w) < 3:
        return None
    k = max([i for i, x in enumerate(w) if x in AR_LINKS] or [-1])
    if k < 0:
        return None
    tail = w[k + 1:]
    if len(tail) <= 14 and not any(x in AR_NARR for x in tail):
        return j
    return None

def ar_prophet(ar, a):
    """Offset of "رسول الله" / "النبي" / "نبي الله" in ar[a:] if only transmission words precede it, else None.
    Preserves "قَالَ" immediately before "رَسُولُ اللَّهِ" / "النَّبِيُّ" so Arabic VSO matns keep their verb."""
    words = [(m.start() + a, m.group()) for m in re.finditer(r'\S+', ar[a:])]
    lead = 0
    for k, (pos, w) in enumerate(words[:6]):
        x = sk(w)
        if not x:
            continue
        nxt = sk(words[k + 1][1]) if k + 1 < len(words) else ''
        if (x == 'رسول' and nxt == 'الله') or x == 'النبي' or (x == 'نبي' and nxt == 'الله'):
            # If the word right before is 'قال' (e.g. "قَالَ رَسُولُ اللَّهِ ﷺ ..."), keep 'قال' in the matn
            if k > 0 and sk(words[k - 1][1]) == 'قال':
                return words[k - 1][0]
            return pos
        if x not in AR_LEAD:
            return None
        lead += 1
        if lead > 3:
            return None
    return None

EN_PROPHET = re.compile(r"Allah's (?:Messenger|Apostle)|[Tt]he Prophet|(?:the )?Messenger of Allah|Allah's Prophet")
def en_prophet(en, e):
    m = EN_PROPHET.search(en, e, e + 60)
    if not m:
        return None
    lead = en[e:m.start()]
    words = re.findall(r"[A-Za-z']+", lead)
    ok = all(w.lower() in {'i', 'we', 'heard', 'that', 'said', 'say', 'he', 'she', 'narrated'} for w in words)
    return m.start() if len(words) <= 4 and ok and not re.search('["“(]', lead) else None

BR = re.compile(r'\[[^\]]{1,80}\]')
CHAIN_WORDS = set("""telah menceritakan meneritakan menceritakannya bercerita mengabarkan mengkabarkan mengabarinya memberitakan
menuturkan mengatakan kepada kapada kami kepadaku kepadanya mereka berdua aku saya dari dan
berkata katanya keduanya mereka semuanya yaitu yakni ia dia beliau bahwa bahwasanya bahwasannya bawasanya mendengar mendengarnya pernah
juga sama lafazh lafadz haditsnya hadits hadis ini dengan isnad sanad jalur lain lainnya sebelumnya masih melalui periwayatan seperti seperri
yang menyebutkan riwayat meriwayatkan diriwayatkan ibnu bin binti abu ummu
radliallahu radhiallahu radhiyallahu radliyallahu radliyallhu anhu anha anhuma radliyallahu'anhu radliyallhu'anhu radhiyallahu'anhu radliallahu'anhu ta'ala namanya adalah
abdullah abdurrahman ahmad ahmd hanbal hambal imam ayahku bapakku di hadapan dihadapan membaca membacakan dibacakan perawi kitab dalam pada""".split())
ID_LEAD = set("""telah menceritakan meneritakan bercerita mengabarkan mengkabarkan memberitakan menuturkan mengatakan mengabarinya menceritakannya
kepada kapada kepadanya kami kepadaku kepada mereka berdua aku saya dari dan berkata katanya keduanya ia dia beliau bahwa bahwasanya bahwasannya bawasanya
sesungguhnya mendengar mendengarnya pernah diatas atas di mimbar""".split())
KINSHIP_NARRATORS = {
    'ayahnya', 'bapaknya', 'kakeknya', 'ibunya', 'pamannya', 'saudaranya', 'istrinya',
    'neneknya', 'bibinya', 'putranya', 'anaknya', 'ayahku', 'bapakku', 'suaminya', 'cucunya',
}
GENERIC_NARRATORS = {'seseorang', 'seorang', 'mereka', 'beberapa', 'sebagian', 'orang', 'laki-laki', 'wanita', 'perempuan', 'lelaki'}

def id_cut(t):
    """Return (cut_index, last_bracketed_narrator) for Indonesian chain, or (None, None)."""
    ms = list(BR.finditer(t))
    if not ms or ms[0].start() > 140:
        return None, None
    lead_seg = t[:ms[0].start()]
    if '"' in lead_seg or '“' in lead_seg:
        return None, None
    lead_toks = [w.strip(",.;:'-()").lower() for w in lead_seg.split() if w.strip(",.;:'-()")]
    if any(w not in CHAIN_WORDS and not w.startswith(('radl', 'radh')) for w in lead_toks):
        return None, None
    end = ms[0].end()
    last_m = ms[0]
    chain_n = 1
    for m in ms[1:]:
        gap = t[end:m.start()]
        words = [w.strip(",.;:'-()").lower() for w in gap.split()]
        if '"' in gap or '“' in gap or len(gap) > 120 or any(w and w not in CHAIN_WORDS and not w.startswith(('radl', 'radh')) for w in words):
            break
        end = m.end()
        last_m = m
        chain_n += 1
    if chain_n == 1 and not any(w in ('menceritakan', 'bercerita', 'mengabarkan', 'mengkabarkan', 'meneritakan', 'dari') for w in lead_toks):
        return None, None
    rest = t[end:]
    mm = re.match(
        r"^[\s,;:]*(?:(?:radliallahu|radhiyallahu|radliyallahu|radliyallhu)\s*'?\s*anh(?:u|uma|a|um)\b)?[\s,;:]*"
        r"(?:(?:dia|ia|beliau)\b)?\s*"
        r"(?:(?:berkata|mengatakan|menuturkan|bahwasanya|bahwasannya|bahwa)\b)?[\s,;:]*",
        rest, re.I
    )
    j = end + (mm.end() if mm else 0)
    if 0 < j < len(t) and t[j - 1].isalnum() and t[j].isalnum():
        return None, None
    if '"' in t[:j] or '“' in t[:j]:
        return None, None
    if j >= len(t) - 15:
        return None, None
    return j, last_m.group(0)[1:-1].strip()

def id_prophet(t, i):
    m = re.compile(r"\b(?:Rasulullah|Nabi)\b").search(t, i, i + 120)
    if not m:
        return None
    lead = t[i:m.start()]
    ws = [w for w in re.split(r"[\s,;:.\-–—']+", lead.lower()) if w]
    ok = all(w in ID_LEAD or w.startswith(('radl', 'radh', 'anhu', 'anha')) for w in ws)
    return m.start() if ok and len(ws) <= 10 and not re.search(r'["“\[]', lead) else None

def by_name(nar):
    s = (nar or '').strip()
    for pat in [
        r"^Narrated\s+(.{2,70}?)\s*:?$",
        r"^It was narrated (?:from|that)\s+(.{2,70}?)\s+(?:said|that)\b.*$",
        r"^(.{2,70}?)\s+(?:reported|narrated)(?: that)?\s*:?$",
    ]:
        m = re.match(pat, s)
        if m:
            return m.group(1).strip(" ,:")
    return None

def narrator_by(en_by, id_last_nar, sec_en):
    """Pick clean narrator name for the 'Narrated by ...' line when SANAD is hidden."""
    if en_by:
        return en_by
    if not id_last_nar:
        return None
    nm = re.sub(r"\s+(?:radliallahu|radhiyallahu|radliyallahu)\s*'?\s*anh(?:u|uma|a|um)\b.*$", '', id_last_nar, flags=re.I).strip(" ,;:-")
    low = nm.lower()
    if not nm or len(nm) > 65:
        return None
    if low in KINSHIP_NARRATORS:
        # Use the Companion's name when this section is a dedicated Companion musnad (e.g. "Musnad Buraydah al-Aslami (RA)")
        m = re.match(r'^Musnad (.+?)\s*\(RA\)', sec_en or '')
        return m.group(1).strip() if m else None
    if any(w in GENERIC_NARRATORS for w in low.split()):
        return None
    return nm

# ---- Parse musnad-ahmad.sql ----
def parse_sql_rows(path):
    text = open(path, encoding='utf-8').read()
    rows = []
    i = 0
    n = len(text)
    while True:
        p = text.find("VALUES\n", i)
        if p < 0:
            p = text.find("VALUES ", i)
        if p < 0:
            break
        i = p + 7
        while i < n:
            while i < n and text[i] in ' \t\r\n,':
                i += 1
            if i >= n or text[i] == ';' or text[i] != '(':
                break
            i += 1
            j = text.find(',', i)
            hid = int(text[i:j].strip())
            i = j + 1
            fields = []
            for _ in range(3):
                while text[i] in ' \t\r\n':
                    i += 1
                assert text[i] == "'", f"Expected quote at {i}"
                i += 1
                buf = []
                while i < n:
                    ch = text[i]
                    if ch == '\\':
                        nxt = text[i + 1]
                        buf.append({'n': '\n', 'r': '\r', 't': '\t'}.get(nxt, nxt))
                        i += 2
                    elif ch == "'":
                        if i + 1 < n and text[i + 1] == "'":
                            buf.append("'")
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        buf.append(ch)
                        i += 1
                fields.append(''.join(buf))
                while i < n and text[i] in ' \t\r\n':
                    i += 1
                if text[i] == ',':
                    i += 1
            assert text[i] == ')', f"Expected ) at {i}"
            i += 1
            rows.append((hid, fields[1].strip(), fields[2].strip()))
    return rows

# ---- Parse OpenITI Shu'ayb al-Arna'ut edition ----
def parse_openiti(path):
    raw = open(path, encoding='utf-8').read()
    body = raw[raw.find('#META#Header#End#'):]
    cur_h1 = cur_h2 = ''
    out = []
    cur_num = None
    cur_lines = []
    cur_grade = ''

    def flush():
        nonlocal cur_num, cur_lines, cur_grade
        if cur_num is not None:
            ar = re.sub(r'\s+', ' ', re.sub(r'ms\d+|PageV\d+P\d+', '', ' '.join(cur_lines))).strip()
            g = re.sub(r'\s+', ' ', re.sub(r'PageV\d+P\d+|ms\d+', '', cur_grade)).strip()
            out.append((cur_num, cur_h1, cur_h2, ar, g))
        cur_num = None
        cur_lines = []
        cur_grade = ''

    for line in body.splitlines():
        if line.startswith('### | '):
            flush()
            h = re.sub(r'^(CHECK|AUTO)\s+', '', line[6:])
            cur_h1 = re.sub(r'\s+', ' ', re.sub(r'PageV\d+P\d+|ms\d+', '', h)).strip(' []()')
        elif line.startswith('### || '):
            flush()
            h = re.sub(r'^(CHECK|AUTO)\s+', '', line[7:])
            cur_h2 = re.sub(r'\s+', ' ', re.sub(r'PageV\d+P\d+|ms\d+', '', h)).strip(' []()')
        elif line.startswith('# تعليق شعيب الأرنؤوط') or line.startswith('~~تعليق شعيب الأرنؤوط'):
            m = re.search(r'تعليق شعيب الأرنؤوط\s*[:：]\s*(.*)', line)
            if m:
                cur_grade = (cur_grade + ' ' + m.group(1)).strip()
        else:
            m = re.match(r'^(?:#|~~)\s*(\d+)\s*-\s*(.*)', line)
            if m:
                flush()
                cur_num = int(m.group(1))
                cur_lines = [m.group(2)]
            elif cur_num is not None:
                if cur_grade and line.startswith('~~'):
                    cur_grade += ' ' + line[2:]
                elif line.startswith(('~~', '# ')):
                    cur_lines.append(line.lstrip('~# '))
    flush()
    return out

# ---- Translate Shu'ayb al-Arna'ut's Arabic verdicts to concise English grading strings ----
def classify_arnaut(g):
    if not g:
        return None
    lead = re.sub(r'^[\s\-:،.]+', '', g.strip())[:110]
    # Pure cross-references without a verdict
    if re.match(r'^(?:هو\s+)?(?:مكرر|انظر)\b', lead):
        return None
    if re.match(r'^(?:حديث\s+)?موضوع\b|إسناده\s+موضوع|موضوع\s+بهذا', lead):
        return "Mawdu'"
    if re.match(r'^(?:إسناده|سنده|حديث)?\s*(?:ضعيف\s+جدا|واه|منكر|باطل|تالف|متروك|مسلسل\s+بالضعفاء)', lead):
        return "Very Da'if"
    if re.match(r'^(?:حديث\s+|مرفوعه\s+|المرفوع\s+منه\s+)?صحيح\s+لغيره', lead):
        return 'Sahih li-ghayrihi'
    if re.match(r'^(?:حديث\s+|مرفوعه\s+|المرفوع\s+منه\s+)?حسن\s+لغيره', lead):
        return 'Hasan li-ghayrihi'
    if re.match(r'^(?:حديث|مرفوعه|المرفوع\s+منه|أثر)?\s*صحيح\b', lead):
        if 'إسناد ضعيف' in lead or 'إسناده ضعيف' in lead:
            return 'Sahih (weak chain)'
        if 'إسناد حسن' in lead or 'إسناده حسن' in lead:
            return 'Sahih (Hasan chain)'
        if 'إسناد قوي' in lead or 'إسناده قوي' in lead:
            return 'Sahih (Strong chain)'
        if 'شرط الشيخين' in lead:
            return 'Sahih (Bukhari & Muslim)'
        if 'شرط البخاري' in lead:
            return 'Sahih (Bukhari)'
        if 'شرط مسلم' in lead:
            return 'Sahih (Muslim)'
        return 'Sahih'
    if re.match(r'^(?:إسناده|سنده|إسناداه|أسانيده|إسناد)\s+(?:صحيح|صحيحان|صحيحة|على\s+شرط)', lead):
        if 'شرط الشيخين' in lead:
            return 'Isnad Sahih (Bukhari & Muslim)'
        if 'شرط البخاري' in lead:
            return 'Isnad Sahih (Bukhari)'
        if 'شرط مسلم' in lead:
            return 'Isnad Sahih (Muslim)'
        return 'Isnad Sahih'
    if re.match(r'^(?:إسناده|سنده|حديث)?\s*قوي\b', lead):
        return 'Isnad Strong (Qawi)'
    if re.match(r'^(?:حديث|مرفوعه|المرفوع\s+منه|أثر)?\s*حسن\b', lead):
        if 'إسناد ضعيف' in lead or 'إسناده ضعيف' in lead:
            return 'Hasan (weak chain)'
        return 'Hasan'
    if re.match(r'^(?:إسناده|سنده|إسناداه)\s+حسن', lead):
        return 'Isnad Hasan'
    if re.match(r'^(?:إسناده|سنده|إسناداه)?\s*جيد\b', lead):
        return 'Isnad Jayyid (Good)'
    if re.match(r'^(?:إسناده|حديث)\s+محتمل\s+للتحسين', lead):
        return 'Hasan (probable)'
    if re.match(r'^(?:إسناده|سنده|إسناد|حديث|أثر)?\s*(?:ضعيف|منقطع|مرسل|مجهول|مضطرب|معلول|فيه\s+ضعف|موقوف\s+ضعيف)', lead):
        return "Da'if"
    if re.match(r'^رجاله\s+ثقات', lead):
        return 'Isnad Sahih (trustworthy narrators)'
    if re.match(r'^موقوف', lead):
        return 'Mawquf'
    return None

# ---- Classical Musnad section titles (Arabic + English) ----
H1_EN = {
    'مسند العشرة المبشرين بالجنة': 'Musnad of the Ten Promised Paradise',
    'مسند الصحابة بعد العشرة': 'Musnad of Companions After the Ten',
    'مسند أهل البيت': 'Musnad of Ahl al-Bayt',
    'ومن مسند بنى هاشم': 'Musnad of Banu Hashim',
    'مسند المكثرين من الصحابة': 'Musnad of the Prolific Narrators',
    'مسند المكيين': 'Musnad of the Makkans',
    'أول مسند المدنيين': 'Musnad of the Madinans',
    'مسند الشاميين': 'Musnad of the Syrians (ash-Sham)',
    'أول مسند الكوفيين': 'Musnad of the Kufans',
    'مسند الأنصار': 'Musnad of the Ansar',
    'باقي مسند الأنصار': 'Remaining Musnad of the Ansar',
    'مسند القبائل': 'Musnad of the Tribes',
}
H1_AR_CLEAN = {
    'ومن مسند بنى هاشم': 'مسند بني هاشم',
    'أول مسند المدنيين': 'مسند المدنيين',
    'أول مسند الكوفيين': 'مسند الكوفيين',
}

# Major Companion subsections (ordered most-specific first; matched with word boundaries on normalized H2)
COMPANION_PATTERNS = [
    (r'(?:^| )اسماء بنت ابي بكر', "Musnad Asma' bint Abi Bakr (RA)", 'مسند أسماء بنت أبي بكر رضي الله عنهما'),
    (r'(?:^| )حفصه بنت عمر', "Musnad Hafsah bint 'Umar (RA)", 'مسند حفصة بنت عمر رضي الله عنهما'),
    (r'(?:^| )عبد الله بن الزبير', "Musnad 'Abdullah ibn az-Zubair (RA)", 'مسند عبد الله بن الزبير رضي الله عنهما'),
    (r'(?:^| )عبد الله بن عمرو(?: |$)', "Musnad 'Abdullah ibn 'Amr (RA)", 'مسند عبد الله بن عمرو رضي الله عنهما'),
    (r'(?:^| )عبد الله بن عمر(?: |$)', "Musnad 'Abdullah ibn 'Umar (RA)", 'مسند عبد الله بن عمر رضي الله عنهما'),
    (r'^مسند ابي بكر الصديق', 'Musnad Abu Bakr as-Siddiq (RA)', 'مسند أبي بكر الصديق رضي الله عنه'),
    (r'^مسند عمر بن الخطاب', "Musnad 'Umar ibn al-Khattab (RA)", 'مسند عمر بن الخطاب رضي الله عنه'),
    (r'^مسند عثمان بن عفان', "Musnad 'Uthman ibn 'Affan (RA)", 'مسند عثمان بن عفان رضي الله عنه'),
    (r'^(?:ومن )?مسند علي بن ابي طالب', "Musnad 'Ali ibn Abi Talib (RA)", 'مسند علي بن أبي طالب رضي الله عنه'),
    (r'^مسند (?:ابي محمد )?طلحه بن عبيد الله', "Musnad Talhah ibn 'Ubaydillah (RA)", 'مسند طلحة بن عبيد الله رضي الله عنه'),
    (r'^مسند الزبير بن العوام', "Musnad az-Zubair ibn al-'Awwam (RA)", 'مسند الزبير بن العوام رضي الله عنه'),
    (r'^(?:مسند|حديث) سعد بن ابي وقاص', "Musnad Sa'd ibn Abi Waqqas (RA)", 'مسند سعد بن أبي وقاص رضي الله عنه'),
    (r'^(?:مسند|حديث) سعيد بن زيد', "Musnad Sa'id ibn Zayd (RA)", 'مسند سعيد بن زيد رضي الله عنه'),
    (r'^(?:مسند|حديث) عبد الرحمن بن عوف', "Musnad 'Abd ar-Rahman ibn 'Awf (RA)", 'مسند عبد الرحمن بن عوف رضي الله عنه'),
    (r'^(?:مسند|حديث) ابي عبيده بن الجراح', "Musnad Abu 'Ubaydah ibn al-Jarrah (RA)", 'مسند أبي عبيدة بن الجراح رضي الله عنه'),
    (r'(?:^| )عبد الله بن العباس', "Musnad 'Abdullah ibn 'Abbas (RA)", 'مسند عبد الله بن العباس رضي الله عنهما'),
    (r'(?:^| )عبد الل?ه بن مسعود', "Musnad 'Abdullah ibn Mas'ud (RA)", 'مسند عبد الله بن مسعود رضي الله عنه'),
    (r'^مسند ابي هريره', 'Musnad Abu Hurairah (RA)', 'مسند أبي هريرة رضي الله عنه'),
    (r'^مسند ابي سعيد الخدري', "Musnad Abu Sa'id al-Khudri (RA)", 'مسند أبي سعيد الخدري رضي الله عنه'),
    (r'^مسند انس بن مالك', 'Musnad Anas ibn Malik (RA)', 'مسند أنس بن مالك رضي الله عنه'),
    (r'^مسند جابر بن عبد الله', "Musnad Jabir ibn 'Abdillah (RA)", 'مسند جابر بن عبد الله رضي الله عنه'),
    (r'(?:^| )السيده عائشه', "Musnad 'A'ishah (RA)", 'مسند السيدة عائشة رضي الله عنها'),
    (r'^(?:مسند|حديث) ام سلمه', 'Musnad Umm Salamah (RA)', 'مسند أم سلمة رضي الله عنها'),
    (r'ابي بن كعب', "Musnad Ubayy ibn Ka'b (RA)", 'مسند أبي بن كعب رضي الله عنه'),
    (r'معاذ بن جبل', "Musnad Mu'adh ibn Jabal (RA)", 'مسند معاذ بن جبل رضي الله عنه'),
    (r'ابي موسي الاشعري', "Musnad Abu Musa al-Ash'ari (RA)", 'مسند أبي موسى الأشعري رضي الله عنه'),
    (r'البراء بن عازب', "Musnad al-Bara' ibn 'Azib (RA)", 'مسند البراء بن عازب رضي الله عنه'),
    (r'حذيفه بن اليمان', 'Musnad Hudhayfah ibn al-Yaman (RA)', 'مسند حذيفة بن اليمان رضي الله عنه'),
    (r'عمران بن حصين', "Musnad 'Imran ibn Husayn (RA)", 'مسند عمران بن حصين رضي الله عنه'),
    (r'سمره بن جندب', 'Musnad Samurah ibn Jundub (RA)', 'مسند سمرة بن جندب رضي الله عنه'),
    (r'ابي امامه الباهلي', 'Musnad Abu Umamah al-Bahili (RA)', 'مسند أبي أمامة الباهلي رضي الله عنه'),
    (r'جابر بن سمره', 'Musnad Jabir ibn Samurah (RA)', 'مسند جابر بن سمرة رضي الله عنه'),
    (r'عقبه بن (?:عمار|عامر)', "Musnad 'Uqbah ibn 'Amir al-Juhani (RA)", 'مسند عقبة بن عامر الجهني رضي الله عنه'),
    (r'ابي بكره', 'Musnad Abu Bakrah (RA)', 'مسند أبي بكرة رضي الله عنه'),
    (r'ابي قتاده', 'Musnad Abu Qatadah al-Ansari (RA)', 'مسند أبي قتادة الأنصاري رضي الله عنه'),
    (r'بريده الاسلمي', 'Musnad Buraydah al-Aslami (RA)', 'مسند بريدة الأسلمي رضي الله عنه'),
    (r'المغيره بن شعبه', "Musnad al-Mughirah ibn Shu'bah (RA)", 'مسند المغيرة بن شعبة رضي الله عنه'),
    (r'معاويه بن ابي سفيان', "Musnad Mu'awiyah ibn Abi Sufyan (RA)", 'مسند معاوية بن أبي سفيان رضي الله عنه'),
]

def norm_title(s):
    return ' '.join(norm_words(s))

def resolve_group(h1, h2):
    nh2 = norm_title(h2)
    for pat, en, ar in COMPANION_PATTERNS:
        if re.search(pat, nh2):
            return (en, ar)
    en1 = H1_EN.get(h1, h1 or 'Musnad Imam Ahmad')
    ar1 = H1_AR_CLEAN.get(h1, h1 or 'مسند الإمام أحمد')
    return (en1, ar1)

def main():
    print('Loading sources from', SRC)
    sql_rows = parse_sql_rows(os.path.join(SRC, 'musnad-ahmad.sql'))
    openiti = parse_openiti(os.path.join(SRC, 'openiti_arnaut.txt'))
    en_data = json.load(open(os.path.join(SRC, 'ahmed_en.json'), encoding='utf-8'))
    print(f'Loaded SQL={len(sql_rows)}, OpenITI={len(openiti)}, EN={len(en_data["hadiths"])}')

    # 1. Align SQL -> OpenITI (for Shu'ayb al-Arna'ut gradings & Companion sections)
    oi_grams = [grams(norm_words(x[3]), 4) for x in openiti]
    inv_oi = collections.defaultdict(list)
    for idx, gs in enumerate(oi_grams):
        for g in gs:
            inv_oi[g].append(idx)

    matched_oi = [None] * len(sql_rows)
    last_oi = 0
    for si, (hid, ar, idn) in enumerate(sql_rows):
        gs = grams(norm_words(ar), 4)
        if not gs:
            continue
        exp = int(si * len(openiti) / len(sql_rows))
        c = collections.Counter()
        for g in gs:
            lst = inv_oi.get(g)
            if lst and len(lst) <= 40:
                for oi in lst:
                    c[oi] += 1
        if not c:
            continue
        best_oi = None
        best_sc = 0.0
        for oi, hits in c.most_common(12):
            ov = hits / max(1, min(len(gs), len(oi_grams[oi])))
            if ov < 0.25:
                continue
            dist = abs(oi - last_oi)
            prox = 0.15 if dist <= 30 else (0.08 if dist <= 250 else (0.03 if abs(oi - exp) <= 1500 else 0.0))
            sc = ov + prox
            if sc > best_sc:
                best_sc = sc
                best_oi = oi
        if best_oi is not None:
            matched_oi[si] = best_oi
            if abs(best_oi - last_oi) <= 500 or abs(best_oi - exp) <= 1500:
                last_oi = best_oi

    # 2. Align AhmedBaset EN (Ch. 1-7) -> SQL rows[:2000]
    sql_head_grams = [grams(norm_words(r[1]), 4) for r in sql_rows[:2000]]
    inv_sql = collections.defaultdict(list)
    for si, gs in enumerate(sql_head_grams):
        for g in gs:
            inv_sql[g].append(si)

    en_by_si = {}
    for h in en_data['hadiths']:
        eng = h.get('english') or {}
        nar = (eng.get('narrator') or '').strip()
        txt = (eng.get('text') or '').strip()
        if not txt:
            continue
        gs = grams(norm_words(h.get('arabic', '')), 4)
        c = collections.Counter()
        for g in gs:
            lst = inv_sql.get(g)
            if lst and len(lst) <= 20:
                for si in lst:
                    c[si] += 1
        best_si = None
        best_sc = 0.0
        for si, hits in c.most_common(10):
            if si in en_by_si:
                continue
            ov = hits / max(1, min(len(gs), len(sql_head_grams[si])))
            if ov < 0.3:
                continue
            prox = 0.1 if abs(si - (h['idInBook'] - 1)) <= 150 else 0.0
            if ov + prox > best_sc:
                best_sc = ov + prox
                best_si = si
        if best_si is not None:
            full_en = (nar + ' ' + txt).strip() if nar else txt
            cut_e = len(nar) + 1 if nar and len(txt) >= 12 else 0
            en_by_si[best_si] = (full_en, cut_e, by_name(nar))

    # 3. Assign monotonic Companion / H1 group to every SQL row (smooth small unmatched gaps)
    raw_groups = [None] * len(sql_rows)
    for si, oi in enumerate(matched_oi):
        if oi is not None:
            raw_groups[si] = resolve_group(openiti[oi][1], openiti[oi][2])
    # Fill None gaps from nearest previous (or next) group
    last_g = ('Musnad Abu Bakr as-Siddiq (RA)', 'مسند أبي بكر الصديق رضي الله عنه')
    for si in range(len(raw_groups)):
        if raw_groups[si] is None:
            raw_groups[si] = last_g
        else:
            last_g = raw_groups[si]
    # Smooth isolated 1-2 hadith spikes caused by cross-book duplicate matches
    for si in range(1, len(raw_groups) - 1):
        if raw_groups[si] != raw_groups[si - 1] and raw_groups[si - 1] == raw_groups[si + 1]:
            raw_groups[si] = raw_groups[si - 1]

    # Build contiguous runs, merging tiny outlier runs (<10 hadith unless one of the Ten)
    runs = []
    for si, grp in enumerate(raw_groups):
        if not runs or runs[-1][0] != grp:
            runs.append([grp, [si]])
        else:
            runs[-1][1].append(si)

    # Merge tiny isolated noise runs (<12 hadith, not part of Ten Promised Paradise) into previous run
    TEN_EN = {
        'Musnad Abu Bakr as-Siddiq (RA)', "Musnad 'Umar ibn al-Khattab (RA)",
        "Musnad 'Uthman ibn 'Affan (RA)", "Musnad 'Ali ibn Abi Talib (RA)",
        "Musnad Talhah ibn 'Ubaydillah (RA)", "Musnad az-Zubair ibn al-'Awwam (RA)",
        "Musnad Sa'd ibn Abi Waqqas (RA)", "Musnad Sa'id ibn Zayd (RA)",
        "Musnad 'Abd ar-Rahman ibn 'Awf (RA)", "Musnad Abu 'Ubaydah ibn al-Jarrah (RA)",
    }
    merged_runs = []
    for grp, idxs in runs:
        if merged_runs and len(idxs) < 12 and grp[0] not in TEN_EN:
            merged_runs[-1][1].extend(idxs)
        elif merged_runs and merged_runs[-1][0] == grp:
            merged_runs[-1][1].extend(idxs)
        else:
            merged_runs.append([grp, list(idxs)])

    # Split large sections (>700 hadith) into balanced Parts so every JSON file stays fast (~0.6-1.1 MB)
    MAX_PER_SEC = 700
    raw_sections = []
    for (en_title, ar_title), idxs in merged_runs:
        if len(idxs) <= MAX_PER_SEC:
            raw_sections.append((en_title, ar_title, idxs))
        else:
            parts = (len(idxs) + MAX_PER_SEC - 1) // MAX_PER_SEC
            chunk = (len(idxs) + parts - 1) // parts
            for pi in range(parts):
                sub = idxs[pi * chunk:(pi + 1) * chunk]
                if sub:
                    raw_sections.append((en_title, ar_title, sub))

    # Number any title that appears multiple times cleanly as (Part 1), (Part 2), ...
    title_totals = collections.Counter(t[0] for t in raw_sections)
    title_seen = collections.Counter()
    final_sections = []
    for en_title, ar_title, idxs in raw_sections:
        if title_totals[en_title] > 1:
            title_seen[en_title] += 1
            k = title_seen[en_title]
            final_sections.append((f'{en_title} (Part {k})', f'{ar_title} ({k})', idxs))
        else:
            final_sections.append((en_title, ar_title, idxs))

    # 4. Write kutub/ahmad/<n>.json files
    out_dir = os.path.join(R, 'kutub', 'ahmad')
    os.makedirs(out_dir, exist_ok=True)
    # Remove any old stale files if rebuilding
    for oldf in os.listdir(out_dir):
        if oldf.endswith('.json'):
            os.remove(os.path.join(out_dir, oldf))

    sections_meta = []
    graded_count = 0
    en_count = 0
    ar_cut_count = 0
    ar_prophet_count = 0
    id_cut_count = 0
    by_count = 0
    max_file_bytes = 0

    for sec_no, (en_title, ar_title, idxs) in enumerate(final_sections, 1):
        recs = []
        for in_sec, si in enumerate(idxs, 1):
            hid, ar, idn = sql_rows[si]
            gr = []
            oi = matched_oi[si]
            if oi is not None and openiti[oi][4]:
                verdict = classify_arnaut(openiti[oi][4])
                if verdict:
                    gr.append(['arn', verdict])
                    graded_count += 1
            en_txt = ''
            en_by = None
            cut = {}
            a_i = ar_cut_ahmad(ar)
            if a_i:
                cut['a'] = a_i
                ar_cut_count += 1
            if si in en_by_si:
                en_txt, cut_e, en_by = en_by_si[si]
                en_count += 1
                if cut_e:
                    cut['e'] = cut_e
            ic, id_last_nar = id_cut(idn)
            if ic:
                cut['i'] = ic
                id_cut_count += 1
            # Align start at the Prophet (SAW) when only transmission words precede it (matching tools/build_kutub.py)
            if cut.get('a'):
                p_a = ar_prophet(ar, cut['a'])
                if p_a is not None:
                    cut['a'] = p_a
                    ar_prophet_count += 1
                    if cut.get('e'):
                        p_e = en_prophet(en_txt, cut['e'])
                        if p_e:
                            cut['e'] = p_e
                    if cut.get('i'):
                        p_i = id_prophet(idn, cut['i'])
                        if p_i:
                            cut['i'] = p_i
            elif cut.get('i'):
                p_i = id_prophet(idn, cut['i'])
                if p_i:
                    cut['i'] = p_i
            if cut.get('a') or cut.get('e') or cut.get('i'):
                by = narrator_by(en_by, id_last_nar, en_title)
                if by:
                    cut['by'] = by
                    by_count += 1
            rec = [hid, in_sec, ar, en_txt, idn, gr, 0, cut if cut else 0]
            recs.append(rec)
        payload = json.dumps({'h': recs}, ensure_ascii=False, separators=(',', ':'))
        fpath = os.path.join(out_dir, f'{sec_no}.json')
        with open(fpath, 'w', encoding='utf-8') as fh:
            fh.write(payload)
        sz = os.path.getsize(fpath)
        if sz > max_file_bytes:
            max_file_bytes = sz
        ns = sorted({int(r[0]) for r in recs})
        runs = []
        for n in ns:
            if runs and n == runs[-1][1] + 1:
                runs[-1][1] = n
            else:
                runs.append([n, n])
        sections_meta.append({
            'n': sec_no,
            'en': en_title,
            'ar': ar_title,
            'first': ns[0],
            'last': ns[-1],
            'count': len(recs),
            'v': hashlib.md5(payload.encode('utf-8')).hexdigest()[:8],
            'r': runs,
        })

    # 5. Update kutub/books2.json (preserving all existing books + shamail, adding ahmad)
    b2_path = os.path.join(R, 'kutub', 'books2.json')
    B = json.load(open(b2_path, encoding='utf-8'))
    ahmad_entry = {
        'id': 'ahmad',
        'ar': 'مسند الإمام أحمد',
        'en': 'Musnad Imam Ahmad',
        'count': sum(s['count'] for s in sections_meta),
        'sections': sections_meta,
    }
    B['books'] = [b for b in B['books'] if b['id'] != 'ahmad'] + [ahmad_entry]
    with open(b2_path, 'w', encoding='utf-8') as fh:
        json.dump(B, fh, ensure_ascii=False, separators=(',', ':'))

    total_bytes = sum(os.path.getsize(os.path.join(out_dir, f)) for f in os.listdir(out_dir) if f.endswith('.json'))
    print(f'Built kutub/ahmad: {len(sections_meta)} sections, {ahmad_entry["count"]} hadith')
    print(f'  Graded (Shuayb al-Arnaut): {graded_count} ({graded_count*100/ahmad_entry["count"]:.1f}%)')
    print(f'  English (Ch. 1-7): {en_count}')
    print(f'  Arabic isnad split: {ar_cut_count} ({ar_cut_count*100/ahmad_entry["count"]:.1f}%, prophet-start: {ar_prophet_count})')
    print(f'  Indonesian isnad split: {id_cut_count} ({id_cut_count*100/ahmad_entry["count"]:.1f}%)')
    print(f'  Narrated-by line: {by_count} ({by_count*100/ahmad_entry["count"]:.1f}%)')
    print(f'  Total size: {total_bytes/1e6:.2f} MB, largest section: {max_file_bytes/1e6:.2f} MB')
    for s in sections_meta[:15]:
        print(f'    {s["n"]:>2}. {s["en"]} ({s["count"]} hadith, #{s["first"]}-#{s["last"]})')

if __name__ == '__main__':
    main()
