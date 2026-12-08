"""
Alignment diagnostics on which tokens are unmatched.

Information from the Perseus Ancient Greek Dependency Treebank file: 
v2.1/Greek/texts/tlg0012.tlg002.perseus-grc1.tb.xml

Usage:
    python diagnose_align.py --treebank tlg0012.tlg002.perseus-grc1.tb.xml
    python diagnose_align.py --treebank ... --show ἀμύμων   # inspect one lemma

Outputs (in --out, default diag_out/):
    lemmatized/book{N}_sections.jsonl  original records plus greek_lemmas,
                                       greek_postags, greek_tb (sentence:word ids)
    section_rates.csv                  unmatched rate per section
    section_rates.png                  histogram 
    lemma_unmatched.csv                unmatched rate per lemma
    pos_unmatched.csv                  unmatched rate per part of speech
"""
import argparse
import csv
import difflib
import glob
import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

POS_NAMES = {
    "n": "noun", "v": "verb", "a": "adjective",
    "d": "adverb", "l": "article", "g": "particle", "c": "conjunction",
    "r": "preposition", "p": "pronoun", "m": "numeral", "i": "interjection",
    "e": "exclamation", "x": "irregular", None: "no treebank match",
}
CONTENT = {"noun", "verb", "participle", "adjective"}


# ---------- treebank ----------

def match_key(form):
    t = unicodedata.normalize("NFD", form)
    t = re.sub("[\u0313\u2019'\u1fbd\u02bc]$", "\u02bc", t) 
    t = t.replace("\u0300", "\u0301")                        
    return unicodedata.normalize("NFC", t).lower()


def bare(form):
    t = unicodedata.normalize("NFD", match_key(form))
    return "".join(c for c in t if c.isalpha())


def load_treebank(path):
    lines = defaultdict(list)
    for sent in etree.parse(str(path)).iter("sentence"):
        for w in sent.iter("word"):
            if w.get("artificial") or (w.get("postag") or "u").startswith("u"):
                continue
            m = re.search(r":(\d+)\.(\d+)$", w.get("cite") or "")
            if m:
                lines[(int(m[1]), int(m[2]))].append(
                    (w.get("form"), w.get("lemma"), w.get("postag"),
                     f"{sent.get('id')}:{w.get('id')}"))
    return lines


def attach_lemmas(section, tb_lines):
    """Fill greek_lemmas / greek_postags / greek_tb, parallel to greek_tokens.
    Unmatched tokens get 'None'. Returns how many tokens were matched."""
    ours = section["greek_tokens"]
    tb = [w for n in range(section["start"], section["end"] + 1)
          for w in tb_lines.get((section["book"], n), [])]
    lemmas, tags, refs = [None] * len(ours), [None] * len(ours), [None] * len(ours)

    def put(i, entries):
        lemmas[i] = "+".join(e[1] for e in entries)
        tags[i] = entries[-1][2] 
        refs[i] = ",".join(e[3] for e in entries)

    a = [match_key(x) for x in ours]
    b = [match_key(w[0]) for w in tb]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                put(i1 + k, [tb[j1 + k]])
        elif op == "replace":
            if i2 - i1 == j2 - j1: 
                for k in range(i2 - i1):
                    if bare(ours[i1 + k]) == bare(tb[j1 + k][0]):
                        put(i1 + k, [tb[j1 + k]])
            elif i2 - i1 == 1 and "".join(b[j1:j2]) == a[i1]:
                put(i1, tb[j1:j2])  
    section["greek_lemmas"], section["greek_postags"], section["greek_tb"] = \
        lemmas, tags, refs
    return sum(l is not None for l in lemmas)

def pos_name(tag):
    if tag and tag[0] == "v" and len(tag) > 4 and tag[4] == "p":
        return "participle"  
    return POS_NAMES.get(tag[0] if tag else None, "other")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aligned", type=Path, default=Path("align_out"))
    ap.add_argument("--treebank", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("diag_out"))
    ap.add_argument("--min-count", type=int, default=10,
                    help="minimum occurrences for a lemma to be ranked")
    ap.add_argument("--show", help="print unmatched occurrences of this lemma")
    args = ap.parse_args()

    tb_lines = load_treebank(args.treebank)
    sections = []
    for path in sorted(glob.glob(str(args.aligned / "book*_sections.jsonl")),
                       key=lambda p: int(re.search(r"book(\d+)_", p)[1])):
        with open(path, encoding="utf-8") as f:
            sections += [json.loads(line) for line in f]
    sections = [s for s in sections if s.get("links") is not None]

    matched = sum(attach_lemmas(s, tb_lines) for s in sections)
    total = sum(len(s["greek_tokens"]) for s in sections)
    print(f"Treebank lemmas attached to {matched}/{total} Greek tokens "
          f"({matched/total:.1%}); the rest are grouped by word form.\n")

    lem_dir = args.out / "lemmatized"
    lem_dir.mkdir(parents=True, exist_ok=True)
    by_book = defaultdict(list)
    for s in sections:
        by_book[s["book"]].append(s)
    for book, recs in by_book.items():
        with (lem_dir / f"book{book}_sections.jsonl").open("w", encoding="utf-8") as f:
            for s in recs:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")

    # Check 1: unmatched rate per section
    rows = []
    for s in sections:
        g = s["greek_tokens"]
        aligned = {i for i, _ in s["links"]}
        rows.append({
            "book": s["book"], "start": s["start"], "end": s["end"],
            "greek_words": len(g), "english_words": len(s["english_tokens"]),
            "eng_per_greek": round(len(s["english_tokens"]) / len(g), 2),
            "split": "split" in s,
            "unmatched_rate": round(1 - len(aligned) / len(g), 3),
        })
    with (args.out / "section_rates.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)

    rates = [r["unmatched_rate"] for r in rows]
    q = statistics.quantiles(rates, n=10)
    print("CHECK 1: unmatched rate per section")
    print(f"  median {statistics.median(rates):.0%}, middle 80% between "
          f"{q[0]:.0%} and {q[-1]:.0%}, max {max(rates):.0%}")
    for flag in (False, True):
        sub = [r["unmatched_rate"] for r in rows if r["split"] == flag]
        if sub:
            print(f"  {'split' if flag else 'unsplit'} sections: n={len(sub)}, "
                  f"median {statistics.median(sub):.0%}")
    print("  10 worst sections (book.start-end, rate, English words per Greek word):")
    for r in sorted(rows, key=lambda r: -r["unmatched_rate"])[:10]:
        print(f"    {r['book']}.{r['start']}-{r['end']:<6} {r['unmatched_rate']:.0%}"
              f"   eng/greek={r['eng_per_greek']}")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.hist(rates, bins=40)
        plt.xlabel("share of Greek tokens unmatched")
        plt.ylabel("sections")
        plt.title("Unmatched rate per section")
        plt.savefig(args.out / "section_rates.png", dpi=150)
        print(f"  histogram: {args.out / 'section_rates.png'}")
    except ImportError:
        print("  (pip install matplotlib for the histogram)")

    # Check 2: unmatched rate per lemma, and per part of speech
    seen, missed, pos_of = Counter(), Counter(), defaultdict(Counter)
    pos_seen, pos_missed = Counter(), Counter()
    examples = []
    for s in sections:
        aligned = {i for i, _ in s["links"]}
        for i, form in enumerate(s["greek_tokens"]):
            lemma = s["greek_lemmas"][i] or f"[{form}]"
            pos = pos_name(s["greek_postags"][i])
            seen[lemma] += 1
            pos_of[lemma][pos] += 1
            pos_seen[pos] += 1
            if i not in aligned:
                missed[lemma] += 1
                pos_missed[pos] += 1
                if args.show and lemma == args.show:
                    examples.append((s, i))

    with (args.out / "lemma_unmatched.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["lemma", "pos", "occurrences", "unmatched", "unmatched_rate"])
        for lemma, n in seen.most_common():
            w.writerow([lemma, pos_of[lemma].most_common(1)[0][0], n,
                        missed[lemma], round(missed[lemma] / n, 3)])
    with (args.out / "pos_unmatched.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["pos", "occurrences", "unmatched", "unmatched_rate"])
        for pos, n in pos_seen.most_common():
            w.writerow([pos, n, pos_missed[pos], round(pos_missed[pos] / n, 3)])

    print("\nUnmatched rate by part of speech:")
    for pos, n in sorted(pos_seen.items(), key=lambda kv: -pos_missed[kv[0]] / kv[1]):
        print(f"  {pos:<18} {pos_missed[pos]:>6}/{n:<6} {pos_missed[pos]/n:.0%}")

    def ranked(filter_fn, key):
        rows = [(l, n) for l, n in seen.items()
                if n >= args.min_count and filter_fn(pos_of[l].most_common(1)[0][0])]
        return sorted(rows, key=key)[:25]

    print(f"\nCHECK 2: lemmas unmatched most often (>= {args.min_count} occurrences)")
    print("  By number of unmatched occurrences, any part of speech:")
    for lemma, n in ranked(lambda p: True, key=lambda x: -missed[x[0]]):
        print(f"    {lemma:<18} {missed[lemma]:>5}/{n:<5} {missed[lemma]/n:.0%}  "
              f"{pos_of[lemma].most_common(1)[0][0]}")
    print("  Content words (noun, verb, participle, adjective) by unmatched rate:")
    for lemma, n in ranked(lambda p: p in CONTENT, key=lambda x: -missed[x[0]] / x[1]):
        print(f"    {lemma:<18} {missed[lemma]:>5}/{n:<5} {missed[lemma]/n:.0%}  "
              f"{pos_of[lemma].most_common(1)[0][0]}")

    if args.show:
        print(f"\nUnmatched occurrences of {args.show}: {len(examples)} "
              f"(showing up to 5)")
        for s, i in examples[:5]:
            g = s["greek_tokens"]
            context = " ".join(g[max(0, i - 5):i] + [f"[[{g[i]}]]"] + g[i + 1:i + 6])
            print(f"\n  {s['book']}.{s['start']}-{s['end']}: {context}")
            print(f"  ENGLISH: {s['english']}")

    print(f"\nWrote CSVs and lemmatized records to {args.out}/")


if __name__ == "__main__":
    main()