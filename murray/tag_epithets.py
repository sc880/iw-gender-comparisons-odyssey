"""
Tag each adjective as an epithet or as a contextual use.

Reads:  adj_labeled.csv     
Writes: adj_tagged.csv       adj_labeled + pair_count, use_type
        epithet_pairs.csv    one row per adjective + word pair, for spot-checking

use_type is one of:
  epithet       repeated adjective
  contextual    everything else with a target
  substantive   adjective used as a noun 
  function_word SKIP_ADJ
  no_target     target couldn't be found
"""

import csv
from collections import Counter, defaultdict

from apply_labels import norm      
from list_targets import SKIP_ADJ  

IN_CSV = "adj_labeled.csv"
OUT = "adj_tagged.csv"
PAIRS_OUT = "epithet_pairs.csv"
MIN_REPEATS = 3
EPITHET_TARGET_POS = {"n", "a"}


def use_type(r, pair_count):
    m = r["target_method"]
    if r["lemma"] in SKIP_ADJ:
        return "function_word"
    if m == "substantive":
        return "substantive"
    if m not in ("attributive", "predicative"):
        return "no_target"
    if (m == "attributive" and r["target_pos"] in EPITHET_TARGET_POS
            and pair_count >= MIN_REPEATS):
        return "epithet"
    return "contextual"


def pair_key(r):
    return (r["lemma"], norm(r["target_lemma"]))


def main():
    with open(IN_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    pairs = Counter(pair_key(r) for r in rows
                    if r["target_method"] == "attributive" and r["lemma"] not in SKIP_ADJ)
    for r in rows:
        n = pairs.get(pair_key(r), 0) if r["target_method"] == "attributive" else 0
        r["pair_count"] = n
        r["use_type"] = use_type(r, n)

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    info = defaultdict(lambda: {"n": 0, "aligned": 0, "english": Counter(),
                                "target": "", "referent": Counter(), "type": ""})
    for r in rows:
        if r["target_method"] != "attributive" or r["lemma"] in SKIP_ADJ:
            continue
        d = info[pair_key(r)]
        d["n"] += 1
        d["target"] = d["target"] or r["target_lemma"]
        d["aligned"] += r["aligned"] == "True"
        if r["english_span"]:
            d["english"][r["english_span"].lower()] += 1
        d["referent"][r["referent"]] += 1
        d["type"] = r["use_type"]

    with open(PAIRS_OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["adjective", "target", "count", "use_type", "referent",
                    "aligned_rate", "butler_english"])
        for (adj, _), d in sorted(info.items(), key=lambda kv: -kv[1]["n"]):
            w.writerow([adj, d["target"], d["n"], d["type"],
                        d["referent"].most_common(1)[0][0],
                        round(d["aligned"] / d["n"], 2),
                        " | ".join(f"{e}:{c}" for e, c in d["english"].most_common(3))])

    types = Counter(r["use_type"] for r in rows)
    print(f"wrote {OUT} and {PAIRS_OUT}")
    for k in ("epithet", "contextual", "substantive", "function_word", "no_target"):
        print(f"  {k:<12} {types[k]:>6}  ({types[k] / len(rows):.0%})")

    by_count = Counter(min(n, 5) for n in pairs.values())
    print("\nhow often pairs repeat (attributive uses):")
    for n in range(1, 6):
        label = f"{n}+" if n == 5 else str(n)
        print(f"  seen {label:<2} times: {by_count[n]:>5} pairs")
    print(f"  (pairs seen {MIN_REPEATS}+ times are tagged epithet; change MIN_REPEATS to adjust)")

    print("\ndrop rate (not aligned) by use type and referent:")
    for ref in ("male", "female"):
        for t in ("epithet", "contextual"):
            sub = [r for r in rows if r["referent"] == ref and r["use_type"] == t]
            if sub:
                dropped = sum(r["aligned"] != "True" for r in sub) / len(sub)
                print(f"  {ref:<7} {t:<11} n={len(sub):>5}  dropped {dropped:.0%}")


if __name__ == "__main__":
    main()