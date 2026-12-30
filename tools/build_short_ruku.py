"""Build quran/short_ruku.json: shorter contextual passages (~1,126 blocks, avg ~69 words / ~7.6 Mushaf lines)
designed for Hafazan (memorization) with intact meaning and context.

Open sources combined transparently:
  1. Quranic Universal Library (QUL / Tarteel, qul.tarteel.ai/ayah_themes): 1,049 contextual ayah themes
     with English headings — used for Surahs where QUL provides fine passage splits (73 surahs, including
     Al-Baqarah, Ali 'Imran, An-Nisa', Al-Ma'idah, Yusuf, Al-Kahf, Ya-Sin, etc.).
  2. mohammed-2-5/islamic-library-data (quran/quran_segments.json, open Islamic app dataset): used for the
     41 medium/short surahs (mostly Juz 26-30, plus Al-Hijr, As-Sajdah, Sad, Fussilat, Az-Zukhruf, Al-Jathiyah,
     Al-Fath, Al-Hujurat, Qaf, Adh-Dhariyat, At-Tur, An-Najm, Al-Qamar, Ar-Rahman, Al-Waqi'ah, Al-Hadid,
     Al-Mujadilah, Al-Mulk, An-Naba', Al-Mutaffifin, Al-Buruj, Al-'Alaq, etc.) where QUL falls back to
     long ruku'-sized blocks or omits surah endings (54:45-55, 55:56-78).

Usage:
  python3 tools/build_short_ruku.py <dir containing qul_themes_clean.json and quran_segments.json>
"""
import json
import os
import re
import sys

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else '/tmp/short_ruku_src'

# Concise English titles for the 41 surahs using quran_segments.json thematic boundaries
SEG_EN = {
    # 15 Al-Hijr
    (15, 1, 5): "Regret of the disbelievers and Allah's respite",
    (15, 6, 15): "Mockery of the revelation and stubborn hearts",
    (15, 16, 25): "Protection of the heavens and signs in creation",
    (15, 26, 44): "Creation of Adam, arrogance of Iblis, and fate of the misguided",
    (15, 45, 50): "Bliss of the righteous and Allah's vast mercy",
    (15, 51, 60): "Glad tidings to Ibrahim and the decree against Lut's people",
    (15, 61, 77): "Story of Lut and the punishment at dawn",
    (15, 78, 84): "Companions of the Wood and Companions of Al-Hijr",
    (15, 85, 93): "Truth in creation and the Seven Oft-Repeated verses",
    (15, 94, 99): "Proclaiming the message openly and solace for the Prophet",
    # 32 As-Sajdah
    (32, 1, 9): "Majesty of revelation and stages of human creation",
    (32, 10, 14): "Denial of resurrection and the Angel of Death",
    (32, 15, 19): "Qualities of those who prostrate and their hidden reward",
    (32, 20, 22): "Fate of the defiant and the nearer punishment",
    (32, 23, 30): "Scripture of Musa, signs of revival, and the Day of Decision",
    # 38 Sad
    (38, 1, 16): "Stubbornness of the disbelievers and mockery of revelation",
    (38, 17, 26): "Story of Dawud and the test of judgement",
    (38, 27, 29): "Purpose of creation and blessings of the Qur'an",
    (38, 30, 40): "Story of Sulayman and his kingdom",
    (38, 41, 44): "Patience of Ayyub and his relief",
    (38, 45, 48): "Mention of the chosen Prophets",
    (38, 49, 64): "Abode of the righteous and disputes in Hellfire",
    (38, 65, 70): "Reality of the Great News and revelation",
    (38, 71, 88): "Story of Adam and Iblis: the root of arrogance",
    # 41 Fussilat
    (41, 1, 8): "A Book whose verses are clearly detailed",
    (41, 9, 12): "Creation of the earth and heavens in six days",
    (41, 13, 18): "The thunderbolt upon 'Ad and Thamud",
    (41, 19, 25): "Testimony of one's limbs on the Day of Gathering",
    (41, 26, 29): "Disrupting the Qur'an and fate of the polytheists",
    (41, 30, 32): "Angels' glad tidings to those who stand firm",
    (41, 33, 36): "Etiquette of calling to Allah and repelling evil with good",
    (41, 37, 40): "Signs of sun and moon and prostrating to Allah alone",
    (41, 41, 51): "Unassailable Book and man's response to hardship and ease",
    (41, 52, 54): "Allah's signs on the horizons and within ourselves",
    # 43 Az-Zukhruf
    (43, 1, 8): "Majesty of the Clear Book and ruin of past deniers",
    (43, 9, 14): "Blessings of Allah and the supplication for travel",
    (43, 15, 25): "Refuting polytheism and blind imitation of forefathers",
    (43, 26, 35): "Ibrahim's declaration and the true worth of worldly wealth",
    (43, 36, 45): "The devil companion and holding fast to revelation",
    (43, 46, 56): "Musa and Pharaoh: faith against arrogance",
    (43, 57, 66): "Truth about 'Isa (Jesus) and the coming of the Hour",
    (43, 67, 80): "Reward of the righteous and fate of the criminals",
    (43, 81, 89): "Oneness of Allah and turning away in peace",
    # 45 Al-Jathiyah
    (45, 1, 6): "Signs of Allah in the heavens, earth, and living creatures",
    (45, 7, 11): "Woe to every sinful fabricator who mocks the verses",
    (45, 12, 15): "Subjection of the sea and individual accountability",
    (45, 16, 22): "Children of Israel and following the clear Shari'ah",
    (45, 23, 26): "Worshipping desires and those who deny resurrection",
    (45, 27, 35): "Every nation kneeling and regret of the disbelievers",
    (45, 36, 37): "All praise and majesty belong to Allah alone",
    # 48 Al-Fath
    (48, 1, 7): "The clear victory and descent of tranquillity",
    (48, 8, 10): "Mission of the Messenger and the Pledge of Ridwan",
    (48, 11, 17): "Excuses of the Bedouins who stayed behind",
    (48, 18, 21): "Allah's pleasure with the believers and spoils of Khaybar",
    (48, 22, 26): "Events of Hudaybiyyah and the wisdom of the treaty",
    (48, 27, 29): "Fulfilment of the dream and description of the Companions",
    # 49 Al-Hujurat
    (49, 1, 5): "Etiquette in the presence of the Prophet",
    (49, 6, 8): "Verifying news before acting upon it",
    (49, 9, 10): "Reconciling between believers and Islamic brotherhood",
    (49, 11, 12): "Social ethics: avoiding mockery, suspicion, and backbiting",
    (49, 13, 13): "Unity of mankind and honour through taqwa",
    (49, 14, 18): "The difference between outward Islam and true Iman",
    # 50 Qaf
    (50, 1, 11): "Denial of resurrection and signs in sky and earth",
    (50, 12, 15): "Reminder of past nations and the first creation",
    (50, 16, 18): "Allah's nearness and the two recording angels",
    (50, 19, 22): "Agony of death and lifting of the veil",
    (50, 23, 30): "The Reckoning and Hellfire asking for more",
    (50, 31, 35): "Paradise brought near for the righteous",
    (50, 36, 45): "Admonition through the Qur'an and glorifying Allah",
    # 51 Adh-Dhariyat
    (51, 1, 9): "Oaths by the winds that the promise is true",
    (51, 10, 14): "Warning to the liars who doubt the Day of Judgement",
    (51, 15, 19): "Qualities of the righteous who pray at night and give",
    (51, 20, 23): "Signs on earth, within ourselves, and sustenance from heaven",
    (51, 24, 37): "Honoured guests of Ibrahim and the people of Lut",
    (51, 38, 46): "Lessons from Musa, 'Ad, Thamud, and Nuh",
    (51, 47, 51): "Expanding the heaven, spreading the earth, and fleeing to Allah",
    (51, 52, 60): "Purpose of creating jinn and mankind",
    # 52 At-Tur
    (52, 1, 16): "Oaths by Mount Tur and the inevitable punishment",
    (52, 17, 28): "Bliss of the righteous and reunion with their families",
    (52, 29, 43): "Refuting the disbelievers' claims with penetrating questions",
    (52, 44, 49): "Stubbornness of the deniers and patience in glorifying Allah",
    # 53 An-Najm
    (53, 1, 18): "Truthfulness of revelation and the Night Journey (Mi'raj)",
    (53, 19, 30): "Falsehood of idols and following conjecture",
    (53, 31, 32): "Justice of recompense and forgiveness for those who avoid major sins",
    (53, 33, 55): "Scrolls of Musa and Ibrahim and Allah's absolute power",
    (53, 56, 62): "The approaching Hour and command to prostrate to Allah",
    # 54 Al-Qamar
    (54, 1, 8): "Splitting of the moon and turning away of the deniers",
    (54, 9, 17): "People of Nuh and the Flood",
    (54, 18, 22): "People of 'Ad and the furious wind",
    (54, 23, 32): "People of Thamud and the test of the she-camel",
    (54, 33, 40): "People of Lut and the storm of stones",
    (54, 41, 42): "People of Pharaoh rejecting all signs",
    (54, 43, 55): "Fate of the criminals and gardens of the righteous",
    # 55 Ar-Rahman
    (55, 1, 13): "Teaching the Qur'an, cosmic balance, and Allah's favours",
    (55, 14, 25): "Creation of man and jinn and the two meeting seas",
    (55, 26, 30): "All on earth will perish; only the Lord remains",
    (55, 31, 36): "Challenge to mankind and jinn: no escape from Allah's domain",
    (55, 37, 45): "The Day of Judgement and punishment of the guilty",
    (55, 46, 61): "The first two Gardens for those who fear standing before their Lord",
    (55, 62, 78): "Two further Gardens and the majesty of Allah's Name",
    # 56 Al-Waqi'ah
    (56, 1, 9): "The Inevitable Event and division of mankind into three groups",
    (56, 10, 26): "Reward of the Foremost (those brought near)",
    (56, 27, 40): "Reward of the Companions of the Right",
    (56, 41, 56): "Punishment of the Companions of the Left",
    (56, 57, 74): "Proofs of resurrection: creation, crops, water, and fire",
    (56, 75, 82): "Oath by the positions of the stars and the Noble Qur'an",
    (56, 83, 96): "The moment of death and the three outcomes",
    # 57 Al-Hadid
    (57, 1, 6): "All in creation glorifies Allah and His supreme attributes",
    (57, 7, 11): "Call to believe and spend in Allah's cause (a goodly loan)",
    (57, 12, 15): "Light of the believers and darkness of the hypocrites",
    (57, 16, 19): "Humbling of hearts and the true nature of worldly life",
    (57, 20, 24): "Racing to forgiveness and patience with Allah's decree",
    (57, 25, 25): "Sending Messengers with clear proofs, balance, and iron",
    (57, 26, 29): "Lineage of prophethood and Allah's boundless bounty",
    # 58 Al-Mujadilah
    (58, 1, 4): "Ruling on zihar and its expiation",
    (58, 5, 7): "Allah's all-encompassing knowledge of every secret counsel",
    (58, 8, 10): "Etiquette of private conversation (najwa)",
    (58, 11, 11): "Etiquette of gatherings and elevation of people of knowledge",
    (58, 12, 13): "Charity before private consultation with the Prophet",
    (58, 14, 21): "Party of Satan and exposure of the hypocrites",
    (58, 22, 22): "The Party of Allah and loyalty to faith",
    # 61 As-Saff
    (61, 1, 4): "Matching words with deeds and standing in solid ranks",
    (61, 5, 9): "Musa, 'Isa's glad tidings of Ahmad, and triumph of Allah's light",
    (61, 10, 13): "The profitable trade that saves from punishment",
    (61, 14, 14): "Be helpers of Allah like the disciples of 'Isa",
    # 63 Al-Munafiqun
    (63, 1, 4): "Outer appearance and inner reality of the hypocrites",
    (63, 5, 8): "Arrogance of the hypocrites and true honour belonging to Allah",
    (63, 9, 11): "Warning against distraction by wealth and spending before death",
    # 64 At-Taghabun
    (64, 1, 4): "Allah's sovereignty, creation, and complete knowledge",
    (64, 5, 6): "Lessons from earlier nations who rejected their messengers",
    (64, 7, 10): "The Day of Mutual Loss and Gain (Taghabun)",
    (64, 11, 13): "Acceptance of Allah's decree, obedience, and reliance on Him",
    (64, 14, 18): "Trial of family and wealth and the reward of charity",
    # 65 At-Talaq
    (65, 1, 5): "Rulings of divorce, waiting period ('iddah), and taqwa",
    (65, 6, 7): "Housing, maintenance, and nursing during and after 'iddah",
    (65, 8, 11): "Fate of towns that defied Allah's command",
    (65, 12, 12): "Creation of the seven heavens and Allah's encompassing knowledge",
    # 66 At-Tahrim
    (66, 1, 5): "Admonition regarding the Prophet's household",
    (66, 6, 8): "Protecting oneself and one's family, and sincere repentance",
    (66, 9, 9): "Standing firm against disbelievers and hypocrites",
    (66, 10, 12): "Examples of women: wives of Nuh and Lut vs. Asiyah and Maryam",
    # 67 Al-Mulk
    (67, 1, 5): "Majesty of Allah's dominion and perfection of the heavens",
    (67, 6, 12): "Punishment of Hellfire and reward of fearing Allah unseen",
    (67, 13, 15): "Allah's knowledge of secrets and making the earth subservient",
    (67, 16, 22): "Warning of divine punishment and the sign of birds in flight",
    (67, 23, 27): "Blessings of hearing, sight, and hearts, and certainty of the Gathering",
    (67, 28, 30): "Reliance upon the Most Merciful and the sign of flowing water",
    # 68 Al-Qalam
    (68, 1, 7): "Affirmation of the Prophet's exalted character",
    (68, 8, 16): "Traits of the arrogant denier who hinders good",
    (68, 17, 33): "Parable of the Owners of the Garden",
    (68, 34, 43): "Reward of the righteous and humiliation of the guilty",
    (68, 44, 47): "Gradual respite given to those who deny the Qur'an",
    (68, 48, 52): "Patience unlike Yunus (Companion of the Whale) and the universal Reminder",
    # 69 Al-Haqqah
    (69, 1, 12): "The Inevitable Reality and destruction of tyrannical nations",
    (69, 13, 18): "Blowing of the Trumpet and standing exposed before Allah",
    (69, 19, 24): "Companions of the Right receiving their record in joy",
    (69, 25, 37): "Companions of the Left and their regret and punishment",
    (69, 38, 52): "Truthfulness of the Qur'an and glorification of the Lord",
    # 70 Al-Ma'arij
    (70, 1, 7): "Mocking request for punishment and the fifty-thousand-year Day",
    (70, 8, 18): "Terrors of the Day of Judgement when no ransom avails",
    (70, 19, 35): "Restless human nature and the qualities of the steadfast in prayer",
    (70, 36, 44): "Stubbornness of disbelievers and emerging from the graves",
    # 73 Al-Muzzammil
    (73, 1, 9): "Command to stand in night prayer and recite the Qur'an measuredly",
    (73, 10, 19): "Patience with opposition and the lesson of Pharaoh",
    (73, 20, 20): "Easing of night prayer and constancy in salah and zakah",
    # 78 An-Naba'
    (78, 1, 5): "Questioning the Great News of resurrection",
    (78, 6, 16): "Signs of Allah's power in earth, mountains, sleep, and rain",
    (78, 17, 30): "The Day of Decision and punishment of the transgressors",
    (78, 31, 36): "Reward and gardens for the righteous",
    (78, 37, 40): "Awe of the Day of Standing and regret of the disbeliever",
    # 79 An-Nazi'at
    (79, 1, 14): "Oaths by the angels and certainty of the Resurrection",
    (79, 15, 26): "Lesson from Musa and the arrogance of Pharaoh",
    (79, 27, 33): "Creation of the heavens, earth, mountains, and provision",
    (79, 34, 41): "The Great Overwhelming Calamity and the two destinations",
    (79, 42, 46): "Knowledge of the Hour belongs to Allah alone",
    # 80 'Abasa
    (80, 1, 10): "Gentle reminder regarding Ibn Umm Maktum",
    (80, 11, 16): "Honour and nobility of the Qur'an",
    (80, 17, 32): "Man's ingratitude and Allah's blessings in creation and food",
    (80, 33, 42): "The Deafening Blast and radiant vs. darkened faces",
    # 82 Al-Infitar
    (82, 1, 5): "Cleaving of the sky and scattering of the graves",
    (82, 6, 12): "What deceived man about his Generous Lord, and the noble scribes",
    (82, 13, 19): "End of the righteous and the wicked on the Day of Recompense",
    # 83 Al-Mutaffifin
    (83, 1, 6): "Woe to those who cheat in measure and weight",
    (83, 7, 17): "Record of the wicked in Sijjin",
    (83, 18, 28): "Record of the righteous in 'Illiyyin and their bliss",
    (83, 29, 36): "Disbelievers laughing at believers and the reversal of fates",
    # 84 Al-Inshiqaq
    (84, 1, 6): "Splitting of the sky and man's labour toward his Lord",
    (84, 7, 15): "Receiving the record in the right hand vs. behind the back",
    (84, 16, 25): "Stages of life and warning to those who refuse to prostrate",
    # 85 Al-Buruj
    (85, 1, 9): "Story of the People of the Trench (Al-Ukhdud)",
    (85, 10, 11): "Warning to the persecutors and reward of the believers",
    (85, 12, 22): "Allah's mighty grip and the Preserved Tablet",
    # 86 At-Tariq
    (86, 1, 4): "The piercing star and guardian over every soul",
    (86, 5, 10): "Origin of man's creation and power to bring him back",
    (86, 11, 17): "Decisive word of the Qur'an and granting respite to plotters",
    # 87 Al-A'la
    (87, 1, 5): "Glorifying the Most High who creates and proportions",
    (87, 6, 13): "Easing memorization of revelation and giving reminder",
    (87, 14, 19): "Success of purification and the earlier scriptures",
    # 88 Al-Ghashiyah
    (88, 1, 7): "Humbled faces and punishment of Hellfire",
    (88, 8, 16): "Joyful faces and gardens of Paradise",
    (88, 17, 20): "Invitation to reflect on camels, sky, mountains, and earth",
    (88, 21, 26): "The Prophet's role as reminder and Allah's reckoning",
    # 90 Al-Balad
    (90, 1, 10): "Man created in hardship and shown the two paths",
    (90, 11, 20): "Ascending the steep path and Companions of the Right",
    # 92 Al-Layl
    (92, 1, 11): "Striving toward ease through giving vs. hardship through stinginess",
    (92, 12, 21): "Warning of the Blazing Fire and reward of the most righteous",
    # 96 Al-'Alaq
    (96, 1, 5): "First revelation: Read in the name of your Lord",
    (96, 6, 14): "Transgression of man when he thinks himself self-sufficient",
    (96, 15, 19): "Warning to the aggressor and command to prostrate and draw near",
    # 98 Al-Bayyinah
    (98, 1, 5): "The Clear Evidence and sincere worship of Allah",
    (98, 6, 8): "Worst of creation vs. best of creation and their reward",
}

def clean_title(t):
    t = re.sub(r'\s+', ' ', (t or '').strip())
    t = re.sub(r'\s+([,.;:?!])', r'\1', t)
    t = re.sub(r'\bAL-Quran\b', "Al-Qur'an", t)
    t = re.sub(r'\bAl-Quran\b', "Al-Qur'an", t)
    # Trim trailing period if short
    if t.endswith('.') and t.count('.') == 1:
        t = t[:-1]
    return t

def main():
    qul = json.load(open(os.path.join(SRC, 'qul_themes_clean.json'), encoding='utf-8'))
    segs_raw = json.load(open(os.path.join(SRC, 'quran_segments.json'), encoding='utf-8'))

    # Load surah metadata & word counts from src/data.json
    D = json.load(open(os.path.join(R, 'src', 'data.json'), encoding='utf-8'))
    S, A = D['S'], D['A']
    w_of = {(a[0], a[1]): len([w for w in a[2].split() if w not in ('۞', '۩')]) for a in A}
    words_in = lambda s, a1, a2: sum(w_of[(s, v)] for v in range(a1, a2 + 1))

    qul_s = {}
    for r in qul:
        qul_s.setdefault(r['s1'], []).append(r)
    seg_s = {x['surah_number']: x['segments'] for x in segs_raw['surahs']}

    out = []
    qul_surahs = seg_surahs = 0
    for sn in range(1, 115):
        cnt = S[sn - 1][5]
        tot_w = words_in(sn, 1, cnt)
        qs = sorted(qul_s.get(sn, []), key=lambda x: x['a1'])
        ss = sorted(seg_s.get(sn, []), key=lambda x: x['start'])

        # Tiny surahs (<55 words, e.g. Al-Fatihah, Ad-Duha..An-Nas) stay a single whole-surah block
        if tot_w < 55:
            qul_surahs += 1
            title = clean_title(qs[0]['theme']) if len(qs) == 1 else clean_title(S[sn - 1][3])
            out.append([sn, 1, cnt, title])
            continue

        q_max_w = max((words_in(sn, r['a1'], r['a2']) for r in qs), default=9999)
        s_max_w = max((words_in(sn, r['start'], r['end']) for r in ss), default=9999)

        if sn in (54, 55) or (len(ss) > len(qs) and s_max_w <= q_max_w):
            seg_surahs += 1
            for r in ss:
                key = (sn, r['start'], r['end'])
                assert key in SEG_EN, f'Missing English title for {key}: {r["theme"]}'
                out.append([sn, r['start'], r['end'], SEG_EN[key]])
        else:
            qul_surahs += 1
            fixed = []
            for idx, r in enumerate(qs):
                a1, a2 = r['a1'], r['a2']
                if idx == 0 and a1 > 1:
                    a1 = 1
                if fixed and a1 > fixed[-1][1] + 1:
                    # 2:134 concludes 2:130-134 (Ibrahim & Ya'qub); 40:61 opens 40:61-68 (Allah's signs)
                    if sn == 2 and a1 == 135:
                        fixed[-1] = (fixed[-1][0], 134, fixed[-1][2])
                    else:
                        a1 = fixed[-1][1] + 1
                fixed.append((a1, a2, clean_title(r['theme'])))
            if fixed[-1][1] < cnt:
                fixed[-1] = (fixed[-1][0], cnt, fixed[-1][2])
            for a1, a2, th in fixed:
                out.append([sn, a1, a2, th])

    # Strict validation: 114 surahs, 6236 ayat, 0 gaps, 0 overlaps, 0 empty titles
    by_sn = {}
    for s, a1, a2, th in out:
        assert th and len(th) >= 3, f'Empty/tiny title for {s}:{a1}-{a2}'
        by_sn.setdefault(s, []).append((a1, a2))
    assert len(by_sn) == 114
    total_ayat = 0
    for sn in range(1, 115):
        cur = 1
        for a1, a2 in by_sn[sn]:
            assert a1 == cur and a2 >= a1, f'Gap/overlap in S{sn}: {a1}-{a2} (expected {cur})'
            total_ayat += a2 - a1 + 1
            cur = a2 + 1
        assert cur - 1 == S[sn - 1][5], f'End mismatch S{sn}: {cur-1} vs {S[sn-1][5]}'
    assert total_ayat == 6236

    out_path = os.path.join(R, 'quran', 'short_ruku.json')
    payload = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    with open(out_path, 'w', encoding='utf-8') as fh:
        fh.write(payload)

    ws = sorted(words_in(s, a1, a2) for s, a1, a2, _ in out)
    print(f'Wrote {out_path}: {len(out)} short ruku blocks ({len(payload)/1024:.1f} KB)')
    print(f'  Sources: QUL={qul_surahs} surahs, islamic-library-data={seg_surahs} surahs')
    print(f'  Block size: avg={sum(ws)/len(ws):.1f}w (~{sum(ws)/len(ws)/9:.1f} Mushaf lines), median={ws[len(ws)//2]}w, p90={ws[int(len(ws)*0.9)]}w, max={max(ws)}w')

if __name__ == '__main__':
    main()
