"""
How far apart in meaning are a translator's renderings?

Reads:  flat_table.csv     
        word_vectors.csv  

Each kept rendering becomes one vector: the average of its words'
        vectors.
SPREAD = average cosine distance between every pair of kept uses
        (1 - cosine similarity; 0 = same meaning, higher = further apart).
        Computed two ways:
          per adjective  translator x Greek lemma x gender, if 3+ kept uses
          per group      translator x quality group x gender, if 5+ kept uses
       
Prints the 5 highest- and 5 lowest-spread adjective cases with their renderings.

BASELINE: the average distance between two different renderings from the whole
        table. 

Writes: spread_by_adjective.csv, spread_by_group.csv, spread.png
"""

import csv
import math
from collections import Counter, defaultdict
from itertools import combinations

import numpy as np

TABLE, VECTORS = "flat_table.csv", "word_vectors.csv"
MIN_ADJ, MIN_GROUP = 3, 5
GROUPS = ["mind", "praise_godlike", "praise_noble", "respect", "appearance"]
GENDER = {"male": "men", "female": "women"}


def load_vectors(path):
    vecs = {}
    with open(path, encoding="utf-8") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            vecs[row[0]] = np.array([float(x) for x in row[2:]])
    return vecs


def embed(rendering, vecs):
    """Step 5: average of the word vectors, scaled to length 1."""
    ws = [w for w in rendering.replace("-", " ").split() if w in vecs]
    v = np.mean([vecs[w] for w in ws], axis=0)
    return v / np.linalg.norm(v)


def spread(vs):
    """Average cosine distance over all pairs of uses."""
    return max(0.0, float(np.mean([1 - a @ b for a, b in combinations(vs, 2)])))


def entropy(words):
    n = len(words)
    return -sum(c / n * math.log2(c / n) for c in Counter(words).values()) + 0.0


def cells(rows, key, minimum, vecs):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(key(r).items())].append(r)
    out = []
    for k, rs in groups.items():
        k = dict(k)
        if len(rs) < minimum:
            continue
        words = [r["rendering"] for r in rs]
        out.append({**k, "kept": len(rs),
                    "spread": round(spread([embed(w, vecs) for w in words]), 3),
                    "entropy": round(entropy(words), 2),
                    "distinct": len(set(words)),
                    "renderings": " | ".join(f"{w}:{c}" for w, c in Counter(words).most_common())})
    return out


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def chart(by_group, names, path, baseline):
    import matplotlib
    matplotlib.use("Agg")
    from analysis.variety_agreement_report import by_translator_chart

    by_translator_chart(
        by_group, names, GROUPS,
        [{"key": "entropy", "label": "entropy (bits):\nhow many different words"},
         {"key": "spread", "label": "spread:\nhow different in meaning", "ref": baseline,
          "xmax": 1.05}],
        path, "How varied are each translator's renderings?",
        f"Kept uses only. Hollow = men, filled = women; a long line is a big gender difference. "
        f"Missing marker: fewer than {MIN_GROUP} kept uses.\nDashed line (spread): two different "
        f"words picked at random ({baseline:.2f}).",
        lambda g: g.replace("_", " "))


def main():
    vecs = load_vectors(VECTORS)
    with open(TABLE, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["dropped"] == "0"]
    names = list(dict.fromkeys(r["translator"] for r in rows))
    missing = {w for r in rows for w in r["rendering"].replace("-", " ").split() if w not in vecs}
    if missing:
        print(f"no vector for {sorted(missing)}: rerun cache_vectors.py\n")

    by_adj = cells(rows, lambda r: {"translator": r["translator"], "lemma": r["lemma"],
                                    "meaning": r["meaning"], "group": r["group"],
                                    "gender": r["gender"]}, MIN_ADJ, vecs)
    by_group = cells(rows, lambda r: {"translator": r["translator"], "group": r["group"],
                                      "gender": r["gender"]}, MIN_GROUP, vecs)
    by_adj.sort(key=lambda c: (c["translator"], c["lemma"], c["gender"]))
    by_group.sort(key=lambda c: (GROUPS.index(c["group"]), c["gender"], names.index(c["translator"])))

    print(f"SPREAD BY GROUP (translator x group x gender, {MIN_GROUP}+ kept uses)")
    print(f"  {'group':<15}{'gender':<8}{'translator':<11}{'kept':>5}{'entropy':>9}{'spread':>8}")
    for c in by_group:
        print(f"  {c['group']:<15}{c['gender']:<8}{c['translator']:<11}{c['kept']:>5}"
              f"{c['entropy']:>9.2f}{c['spread']:>8.3f}")

    print(f"\nSPREAD BY ADJECTIVE: {len(by_adj)} cells with {MIN_ADJ}+ kept uses "
          f"({', '.join(f'{n} {sum(c['translator'] == n for c in by_adj)}' for n in names)})")
    # one word every time means spread 0, which needs no checking: rank the rest
    single = [c for c in by_adj if c["distinct"] == 1]
    print(f"  {len(single)} of them always use the same word (spread 0), left out of the ranking")
    ranked = sorted([c for c in by_adj if c["distinct"] > 1], key=lambda c: c["spread"])
    for title, part in (("5 HIGHEST", ranked[::-1][:5]), ("5 LOWEST (2+ different words)", ranked[:5])):
        print(f"\n  {title} (step 7: do these match your reading?)")
        for c in part:
            print(f"    {c['spread']:.3f}  {c['translator']:<7} {c['lemma']} ({c['gender']}, "
                  f"{c['kept']} kept): {c['renderings']}")

    write_csv("spread_by_adjective.csv", by_adj)
    write_csv("spread_by_group.csv", by_group)
    distinct = sorted({r["rendering"] for r in rows})
    baseline = spread([embed(w, vecs) for w in distinct])
    print(f"\nBASELINE: two different renderings picked at random are {baseline:.3f} apart "
          f"({len(distinct)} distinct renderings, all translators)")
    chart(by_group, names, "spread.png", baseline)
    print("\nwrote spread_by_adjective.csv, spread_by_group.csv, spread.png")


if __name__ == "__main__":
    main()
