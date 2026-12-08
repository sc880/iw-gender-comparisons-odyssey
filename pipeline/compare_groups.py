"""
Group adjectives that describe characters together with the translated English passages.

Reads:  adj_tagged.csv               
        diag_out/lemmatized/       
Writes: group_rows.csv                

Prints, per group and gender: number of uses, how many are epithets, the drop
rate, and most common renderings.
"""

import csv
import glob
import json
import math
import os
from collections import Counter, defaultdict

IN_CSV = "adj_tagged.csv"
SECTIONS_DIR = "diag_out/lemmatized"
OUT = "group_rows.csv"
EXCLUDE_GODS = True

GROUPS = {
    "mind": ["πολύμητις", "πολυμήχανος", "δαΐφρων", "δαίφρων", "ποικιλομήτης",
             "περίφρων", "ἐχέφρων"],
    "praise_godlike": ["δῖος", "ἀντίθεος", "θεοειδής", "θεῖος", "διογενής", "διοτρεφής"],
    "praise_noble": ["ἀμύμων", "ἐσθλός", "ἀγαθός", "κυδάλιμος", "φαίδιμος", "ἀγλαός",
                     "ἀγαυός", "ἴφθιμος", "μεγαλήτωρ", "μεγάθυμος", "κλυτός",
                     "περικλυτός", "ἀριδείκετος"],
    "respect": ["αἰδοῖος", "κεδνός", "πότνια", "ἀγακλειτός"],
    "appearance": ["καλός", "ξανθός", "εὐπλόκαμος", "λευκώλενος"],
}
CONTROL = "control_things"


def fisher_two_sided(a, b, c, d):
    n, row1, col1 = a + b + c + d, a + b, a + c

    def p(x):
        return math.comb(col1, x) * math.comb(n - col1, row1 - x) / math.comb(n, row1)

    observed = p(a)
    lo, hi = max(0, row1 + col1 - n), min(row1, col1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= observed * (1 + 1e-9)))


def section_english(sections_dir):
    """{(book, start): the English for that section}"""
    text = {}
    for path in glob.glob(os.path.join(sections_dir, "**", "*.jsonl"), recursive=True):
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = json.loads(line)
                text[(str(s["book"]), str(s["start"]))] = s.get("english", "")
    return text


def main():
    lemma_to_group = {lem: g for g, lems in GROUPS.items() for lem in lems}

    with open(IN_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    picked = []
    for r in rows:
        if EXCLUDE_GODS and r["is_god"] == "y":
            continue
        if r["referent"] in ("male", "female") and r["lemma"] in lemma_to_group \
                and r["use_type"] in ("epithet", "contextual", "substantive"):
            r["group"], r["gender"] = lemma_to_group[r["lemma"]], r["referent"]
            picked.append(r)
        elif r["referent"] == "not_person" and r["use_type"] in ("epithet", "contextual"):
            r["group"], r["gender"] = CONTROL, "thing"
            picked.append(r)

    by = defaultdict(list)
    for r in picked:
        by[(r["group"], r["gender"])].append(r)

    def dropped(rs):
        return sum(r["aligned"] != "True" for r in rs)

    print(f"{'group':<16} {'gender':<7} {'n':>5} {'epithet':>8} {'dropped':>8}   top renderings")
    for g in list(GROUPS) + [CONTROL]:
        genders = ["thing"] if g == CONTROL else ["male", "female"]
        for gen in genders:
            rs = by.get((g, gen), [])
            if not rs:
                print(f"{g:<16} {gen:<7} {0:>5}")
                continue
            ep = sum(r["use_type"] == "epithet" for r in rs) / len(rs)
            dr = dropped(rs) / len(rs)
            eng = Counter(r["english_span"].lower() for r in rs if r["english_span"])
            top = ", ".join(f"{e} ({c})" for e, c in eng.most_common(4))
            print(f"{g:<16} {gen:<7} {len(rs):>5} {ep:>8.0%} {dr:>8.0%}   {top}")
        if g != CONTROL:
            m, f = by.get((g, "male"), []), by.get((g, "female"), [])
            if m and f:
                p = fisher_two_sided(dropped(m), len(m) - dropped(m),
                                     dropped(f), len(f) - dropped(f))
                print(f"{'':<16} male vs female drop rate: p = {p:.3f}")
                # Same comparison within epithets and within contextual uses,
                # so a gender gap isn't just "one side has more epithets"
                for t in ("epithet", "contextual"):
                    mt = [r for r in m if r["use_type"] == t]
                    ft = [r for r in f if r["use_type"] == t]
                    if mt and ft:
                        print(f"{'':<16}   {t:<10} male {dropped(mt)}/{len(mt)} dropped, "
                              f"female {dropped(ft)}/{len(ft)} dropped")
        print()

    english = section_english(SECTIONS_DIR)
    fields = ["group", "gender", "book", "cite", "lemma", "form", "target_lemma", "target_form",
              "use_type", "aligned", "english_span", "check", "notes", "butler_section"]
    with open(OUT, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in picked:
            if r["group"] == CONTROL:
                continue  
            r["butler_section"] = english.get((r["book"], r["start"]), "")
            r["check"], r["notes"] = "", ""
            w.writerow(r)
    n_check = sum(r["group"] != CONTROL for r in picked)
    print(f"wrote {OUT}: {n_check} rows to check (control group left out)")


if __name__ == "__main__":
    main()