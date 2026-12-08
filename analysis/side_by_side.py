"""
Line up hand-checked checklists row by row: the
same Greek adjective in the same line, with each translator's K/D and word.
Only Greek uses found in every checklist are compared.

Writes:
  side_by_side.xlsx          one row per Greek use: who it describes, each
                             translator's choice, and their passages
  adjective_consistency.csv  per adjective and gender: how often each translator
                             kept it, how many different words they used, top word
Prints:
  1. kept rates by group, gender and translator (only rows checked in all)
  2. δῖος split into men / mortal women / goddesses
  3. a few examples per group where the translators differ
"""

import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FILES = ["butler/checklist.xlsx", "murray/checklist.xlsx", "pope/checklist.xlsx",
         "bryant/checklist.xlsx", "cowper/checklist.xlsx"]
OUT_XLSX = "side_by_side.xlsx"
OUT_CSV = "adjective_consistency.csv"
GROUPS = ["mind", "praise_godlike", "praise_noble", "respect", "appearance"]
DIVINE_MARKERS = ("goddess", "nymph", "Athena")  


def load(path):
    ws = load_workbook(path, read_only=True)["Check"]
    rows = list(ws.iter_rows(values_only=True))
    h = [str(x) for x in rows[0]]
    out = {}
    for vals in rows[1:]:
        r = {k: ("" if v is None else str(v)) for k, v in zip(h, vals)}
        out[(r["book"], r["cite"], r["form"])] = r
    return out


def name_of(path):
    """butler/checklist.xlsx -> Butler; checklist_pope.xlsx -> Pope."""
    p = Path(path)
    if p.parent.name not in ("", "."):
        return p.parent.name.title()
    return p.stem.replace("checklist", "").strip("_- ").title() or p.stem


def word(r):
    """Translator's word ('' if dropped), from the notes before the first ';'."""
    return r["notes"].split(";")[0].strip().lower() if r["check"] == "K" else ""


def who(*rs):
    """Who the adjective describes, from the notes after the first ';'."""
    for r in rs:
        parts = [p.strip() for p in r["notes"].split(";")[1:] if p.strip()]
        if parts:
            return parts[0]
    return ""


def category(gender, who_text):
    if gender == "male":
        return "men"
    if any(m in who_text for m in DIVINE_MARKERS):
        return "goddesses/nymphs"
    return "mortal women"


def mcnemar(b, c):
    """Exact two-sided McNemar test: b = kept only by first, c = only by second."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def main():
    files = sys.argv[1:] if len(sys.argv) >= 3 else FILES
    names = [name_of(f) for f in files]
    T = [load(f) for f in files]
    first = T[0]
    keys = sorted(set.intersection(*(set(t) for t in T)),
                  key=lambda k: (GROUPS.index(first[k]["group"]) if first[k]["group"] in GROUPS else 99,
                                 first[k]["gender"], int(k[0]), float(k[1])))
    rows = []
    for k in keys:
        a = first[k]
        w = who(*[t[k] for t in reversed(T)])
        r = {"group": a["group"], "gender": a["gender"],
             "category": category(a["gender"], w), "who": w,
             "book": a["book"], "cite": a["cite"], "lemma": a["lemma"],
             "meaning": a.get("meaning", ""), "form": a["form"]}
        for n, t in zip(names, T):
            r[f"{n}_check"], r[f"{n}_word"] = t[k]["check"], word(t[k])
        for n, t in zip(names, T):
            r[f"{n}_passage"] = t[k]["butler_section"]
        rows.append(r)
    both = [r for r in rows if all(r[f"{n}_check"] in ("K", "D") for n in names)]
    print(f"{len(rows)} Greek uses in all {len(names)} checklists; {len(both)} checked in all\n")
    if not both:
        for n, f, t in zip(names, files, T):
            done = sum(r["check"] in ("K", "D") for r in t.values())
            print(f"  {f}: {done} of {len(t)} rows checked")
        sys.exit("Nothing to compare: one of these checklists has no K/D checks. "
                 "Is it the unchecked copy?")

    def kept(rs, t):
        return sum(r[f"{t}_check"] == "K" for r in rs)

    # 1. kept rates
    print("1. KEPT RATES (same Greek uses, every translator)")
    print(f"  {'group':<15} {'gender':<7} {'n':>4} " + "".join(f"{n:>12}" for n in names)
          + "   " + "  ".join(f"p {n}" for n in names[1:]))
    for g in GROUPS:
        for gen in ("male", "female"):
            rs = [r for r in both if r["group"] == g and r["gender"] == gen]
            if not rs:
                continue
            cells = "".join(f"{kept(rs, n):>5} ({kept(rs, n) / len(rs):>4.0%})" for n in names)
            ps = []
            for n in names[1:]:
                only_a = sum(r[f"{names[0]}_check"] == "K" and r[f"{n}_check"] == "D" for r in rs)
                only_b = sum(r[f"{names[0]}_check"] == "D" and r[f"{n}_check"] == "K" for r in rs)
                ps.append(f"{mcnemar(only_a, only_b):.3g}")
            print(f"  {g:<15} {gen:<7} {len(rs):>4} {cells}   " + "  ".join(ps))
    print(f"  (p <name>: exact McNemar test, {names[0]} vs that translator on the same uses)")

    # 2. δῖος by who it describes
    print("\n2. δῖος BY WHO IT DESCRIBES")
    for cat in ("men", "mortal women", "goddesses/nymphs"):
        rs = [r for r in both if r["lemma"] == "δῖος" and r["category"] == cat]
        if not rs:
            continue
        print(f"  {cat} (n={len(rs)})")
        for t in names:
            words = Counter(r[f"{t}_word"] or "(dropped)" for r in rs)
            print(f"    {t:<7} kept {kept(rs, t):>2}/{len(rs)}: "
                  + ", ".join(f"{w} {c}" for w, c in words.most_common(5)))

    stats = defaultdict(list)
    for r in both:
        stats[(r["lemma"], r["gender"])].append(r)
    cons = []
    for (lemma, gen), rs in sorted(stats.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        row = {"adjective": lemma, "meaning": rs[0]["meaning"], "group": rs[0]["group"],
               "gender": gen, "n": len(rs)}
        for t in names:
            words = Counter(r[f"{t}_word"] for r in rs if r[f"{t}_word"])
            row[f"{t}_kept"] = f"{kept(rs, t)}/{len(rs)}"
            row[f"{t}_distinct"] = len(words)
            row[f"{t}_top"] = words.most_common(1)[0][0] if words else ""
            row[f"{t}_top_share"] = round(words.most_common(1)[0][1] / sum(words.values()), 2) if words else ""
            row[f"{t}_words"] = " | ".join(f"{w}:{c}" for w, c in words.most_common(5))
        cons.append(row)
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(cons[0].keys()))
        w.writeheader()
        w.writerows(cons)

    # 4. examples where the translators differ
    print("\n3. EXAMPLES WHERE THE TRANSLATORS DIFFER (up to 2 per group and gender)")
    for g in GROUPS:
        for gen in ("male", "female"):
            ex = [r for r in both if r["group"] == g and r["gender"] == gen
                  and len({r[f"{n}_word"] for n in names}) > 1][:2]
            for r in ex:
                print(f"  {g}/{gen} {r['cite']} {r['lemma']} ({r['meaning']}) -> {r['who']}: "
                      + " | ".join(f"{n} {r[f'{n}_word'] or '(dropped)'}" for n in names))

    write_xlsx(rows, OUT_XLSX)
    print(f"\nwrote {OUT_XLSX} and {OUT_CSV}")


def write_xlsx(rows, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Side by side"
    cols = list(rows[0].keys())
    widths = {"group": 15, "gender": 8, "category": 16, "who": 20, "book": 6, "cite": 7,
              "lemma": 13, "meaning": 24, "form": 13}
    font, bold = Font(name="Arial", size=11), Font(name="Arial", size=11, bold=True)
    head = PatternFill("solid", start_color="D9E1F2")
    dropped = PatternFill("solid", start_color="F8CBAD")
    ws.append(cols)
    for r in rows:
        ws.append([r[c] for c in cols])
    for i, c in enumerate(cols, 1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = widths.get(c, 70 if c.endswith("passage") else 14)
        ws.cell(row=1, column=i).font, ws.cell(row=1, column=i).fill = bold, head
        for cell in ws[letter][1:]:
            cell.font = font
            cell.alignment = Alignment(vertical="top", wrap_text=c.endswith("passage"))
            if c.endswith("_check") and cell.value == "D":
                cell.fill = dropped
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


if __name__ == "__main__":
    main()
