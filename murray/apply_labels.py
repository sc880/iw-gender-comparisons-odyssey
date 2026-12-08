"""
Applies labels from targets_to_label.xlsx

Reads:
  adj_instances.csv and targets_to_label.xlsx    

Writes:
  adj_labeled.csv          adj_instances + label, referent, is_god

referent is one of:
  male, female       from M/F, or from P plus the row's grammatical gender
  generic            G (mixed or generic people)
  not_person         N, or P on a neuter row
  unknown            ?, or P on a row with no gender marked
  unlabeled         
  no_target          the adjective's target couldn't be found (implied/unresolved)
"""

import csv
import re
import unicodedata
from collections import Counter

ADJ_CSV = "adj_instances.csv"
LABELS = "targets_to_label.xlsx"
OUT = "adj_labeled.csv"

P_GENDER = {"masc": "male", "fem": "female", "neut": "not_person"}
FIXED = {"M": "male", "F": "female", "G": "generic", "N": "not_person", "?": "unknown"}


def norm(lemma):
    t = unicodedata.normalize("NFD", (lemma or "").strip())
    t = re.sub(r"^[^\w]+", "", t) 
    return unicodedata.normalize("NFC", t).casefold()


def read_labels(path):
    if path.endswith(".xlsx"):
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True)["Targets"]
        rows = ws.iter_rows(values_only=True)
        header = [str(h) for h in next(rows)]
        records = [dict(zip(header, r)) for r in rows]
    else:
        with open(path, encoding="utf-8-sig") as f:
            records = list(csv.DictReader(f, delimiter="\t" if path.endswith(".tsv") else ","))

    labels = {}  
    for r in records:
        label = str(r.get("label") or "").strip().upper()
        if not label:
            continue
        god = str(r.get("god") or "").strip().lower() == "y"
        count = int(r.get("count") or 0)
        key = norm(r.get("target_lemma"))
        if key in labels and labels[key][0] != label:
            print(f"  note: '{r.get('target_lemma')}' merges with another row but has a "
                  f"different label ({label} vs {labels[key][0]}); using the more common one")
            if count <= labels[key][2]:
                continue
        if key in labels and labels[key][0] == label:
            god = god or labels[key][1]
            count += labels[key][2]
        labels[key] = (label, god, count)
    return labels


def referent(label, target_gender):
    if label == "P":
        return P_GENDER.get(target_gender, "unknown")
    return FIXED.get(label, "unknown")


def main():
    labels = read_labels(LABELS)
    print(f"{len(labels)} labeled target words")

    with open(ADJ_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    resolved = {"attributive", "predicative", "substantive"}
    for r in rows:
        if r["target_method"] not in resolved:
            r["label"], r["referent"], r["is_god"] = "", "no_target", ""
            continue
        label, god, _ = labels.get(norm(r["target_lemma"]), ("", False, 0))
        r["label"] = label
        r["referent"] = referent(label, r["target_gender"]) if label else "unlabeled"
        r["is_god"] = "y" if god else ""

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    counts = Counter(r["referent"] for r in rows)
    print(f"wrote {OUT}: {len(rows)} rows")
    for k in ("male", "female", "generic", "not_person", "unknown", "unlabeled", "no_target"):
        print(f"  {k:<11} {counts[k]:>6}  ({counts[k] / len(rows):.0%})")
    gods = sum(r["is_god"] == "y" for r in rows)
    print(f"  of which gods/goddesses: {gods}")


if __name__ == "__main__":
    main()