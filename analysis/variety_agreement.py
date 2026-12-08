"""
computes:

1. word variety per translator and gender (all groups together, then by group)
     kept        uses the translator kept (a word for the adjective)
     distinct@10 different words per 10 kept uses (averaged over random samples,
                 so groups with more uses don't look more varied)
     top, share  the most common word and its share of the kept uses
     greek@10    the same measure for Homer's Greek adjectives on exactly those
                 kept uses: Homer's own variety, as a baseline
     ratio       distinct@10 / greek@10. Above 1: the translator varies more than
                 Homer (one Greek epithet, many English words). 1: as varied as Homer.
   Blank when there are fewer than 10 kept uses.

2. agreement per pair of translators (all uses, then by gender)
     same K/D       share of uses where both kept it or both dropped it
     by chance      the same K/D share expected if the two decided independently,
                    from each one's kept rate. Compare same K/D with this: two
                    translators who both drop most adjectives agree a lot by chance.
     both kept      uses kept by both
     same word      of those, share where they chose the same word
     same category  of those, share where the words are in the same category
                    (CATEGORY table in kept_both.py; words not in it are left out)
Writes variety.csv and agreement.csv.
"""

import csv
import sys
from itertools import combinations

from analyze_checks import variety
from analysis.kept_both import CATEGORY
from analysis.side_by_side import FILES, GROUPS, load, name_of, word

K = 10


def norm(w):
    """British and American spellings count as the same word (honoured = honored)."""
    return w.replace("our", "or") if w.endswith(("our", "oured", "ours")) else w


def at_k(words):
    v = variety(words, K)
    return v, v[f"distinct_at_{K}"]


def variety_rows(names, T, keys):
    out = []
    for g in ["all"] + GROUPS:
        for gen in ("male", "female"):
            rs = [k for k in keys if (g == "all" or T[0][k]["group"] == g)
                  and T[0][k]["gender"] == gen]
            if not rs:
                continue
            for n, t in zip(names, T):
                kept = [k for k in rs if t[k]["check"] == "K"]
                v, eng = at_k([norm(word(t[k])) for k in kept])
                _, grk = at_k([t[k]["lemma"] for k in kept])
                out.append({"group": g, "gender": gen, "translator": n, "uses": len(rs),
                            "kept": len(kept), f"distinct@{K}": eng, "top": v["top"],
                            "share": v["top_share"], f"greek@{K}": grk,
                            "ratio": round(eng / grk, 2) if eng != "" and grk else ""})
    return out


def pct(a, b):
    return round(a / b, 2) if b else ""


def agreement_rows(names, T, keys):
    out = []
    for (i, a), (j, b) in combinations(enumerate(names), 2):
        for gen in ("all", "male", "female"):
            rs = [k for k in keys if gen == "all" or T[0][k]["gender"] == gen]
            same_call = sum(T[i][k]["check"] == T[j][k]["check"] for k in rs)
            ka = sum(T[i][k]["check"] == "K" for k in rs) / len(rs)
            kb = sum(T[j][k]["check"] == "K" for k in rs) / len(rs)
            both = [k for k in rs if T[i][k]["check"] == "K" and T[j][k]["check"] == "K"]
            wa = {k: norm(word(T[i][k])) for k in both}
            wb = {k: norm(word(T[j][k])) for k in both}
            same_word = sum(wa[k] == wb[k] for k in both)
            cat = [k for k in both if wa[k] in CATEGORY and wb[k] in CATEGORY]
            same_cat = sum(CATEGORY[wa[k]] == CATEGORY[wb[k]] for k in cat)
            out.append({"pair": f"{a}-{b}", "gender": gen, "uses": len(rs),
                        "same K/D": pct(same_call, len(rs)),
                        "by chance": round(ka * kb + (1 - ka) * (1 - kb), 2),
                        "both kept": len(both),
                        "same word": pct(same_word, len(both)),
                        "categorized": len(cat), "same category": pct(same_cat, len(cat)),
                        # raw counts, so the Excel sheet can show its working
                        "same K/D n": same_call, "kept by first": round(ka * len(rs)),
                        "kept by second": round(kb * len(rs)), "same word n": same_word,
                        "same category n": same_cat})
    return out


def show(f, percent=False):
    if f == "":
        return ""
    return f"{f:.0%}" if percent else f"{f:.2f}" if isinstance(f, float) else str(f)


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    files = sys.argv[1:] if len(sys.argv) >= 3 else FILES
    names = [name_of(f) for f in files]
    T = [load(f) for f in files]
    keys = [k for k in sorted(set.intersection(*(set(t) for t in T)))  # sorted: same numbers every run
            if all(t[k]["check"] in ("K", "D") for t in T)]
    print(f"{len(keys)} Greek uses checked in all {len(names)} checklists\n")

    var = variety_rows(names, T, keys)
    print(f"1. WORD VARIETY (kept uses; distinct@{K} = different words per {K} uses)")
    print(f"  {'group':<15}{'gender':<8}{'translator':<11}{'kept':>5}{'distinct@10':>13}"
          f"{'greek@10':>10}{'ratio':>7}   top word (share)")
    prev = None
    for r in var:
        if (r["group"], r["gender"]) != prev and prev:
            print()
        prev = (r["group"], r["gender"])
        top = f"{r['top']} ({r['share']:.0%})" if r["top"] else ""
        print(f"  {r['group']:<15}{r['gender']:<8}{r['translator']:<11}{r['kept']:>5}"
              f"{show(r[f'distinct@{K}']):>13}{show(r[f'greek@{K}']):>10}{show(r['ratio']):>7}   {top}")

    agr = agreement_rows(names, T, keys)
    print("\n2. AGREEMENT BETWEEN TRANSLATORS")
    print(f"  {'pair':<15}{'gender':<8}{'uses':>5}{'same K/D':>10}{'by chance':>11}{'both kept':>11}"
          f"{'same word':>11}{'same category':>15}")
    for r in agr:
        print(f"  {r['pair']:<15}{r['gender']:<8}{r['uses']:>5}{show(r['same K/D'], 1):>10}"
              f"{show(r['by chance'], 1):>11}{r['both kept']:>11}{show(r['same word'], 1):>11}"
              f"{show(r['same category'], 1):>9} (of {r['categorized']})")

    write_csv("variety.csv", var)
    write_csv("agreement.csv", agr)
    print("\nwrote variety.csv and agreement.csv")


if __name__ == "__main__":
    main()
