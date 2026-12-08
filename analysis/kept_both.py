"""
Compares adjective uses for two translators at a time, deafult Butler/Murray

Writes kept_both.csv: one row per use, both words and their categories
       kept_both.xlsx: one sheet, Greek word by Greek word: what Butler wrote vs
       what Murray wrote for it, how many times, and who it described. 
Prints:
  1. per gender: how many different words each translator used, and how often
     they chose the same word
  2. per gender and translator: how the words fall into categories
     (role/title, courage, beauty, ...), from the CATEGORY table below
  3. words not in CATEGORY yet
"""

import csv
import sys
from collections import Counter, defaultdict

from analysis.side_by_side import FILES, load, name_of, who, word

NAMES = ("Butler", "Murray")  

OUT = "kept_both.csv"
OUT_XLSX = "kept_both.xlsx"

CATEGORY = {
    # social role or title instead of a quality
    "lady": "role/title", "queen": "role/title", "wedded": "role/title",
    # endurance, faithfulness, propriety
    "long-suffering": "endurance/fidelity", "constancy": "endurance/fidelity",
    "constant": "endurance/fidelity", "faithful": "endurance/fidelity",
    "staid": "propriety", "grave": "propriety", "chaste": "propriety",
    "shamefaced": "propriety", "shame": "propriety",
    # courage and strength
    "brave": "courage/strength", "valiant": "courage/strength", "mighty": "courage/strength",
    # looks
    "fair": "beauty", "lovely": "beauty", "comely": "beauty", "beautiful": "beauty",
    "good-looking": "beauty", "handsome": "beauty", "fine-looking": "beauty",
    "imposing": "beauty", "fair-tressed": "beauty", "fair-haired": "beauty",
    "white-armed": "beauty",
    # mind
    "wise": "mind", "of many wiles": "mind", "of many devices": "mind",
    "crafty-minded": "mind",
    # respect and honor
    "honored": "respect", "revered": "respect", "venerable": "respect",
    "respected": "respect", "respect": "respect", "honorable": "respect",
    "respectable": "respect", "reverend": "respect", "reverence": "respect",
    "valued": "respect", "honor": "respect", "trust": "respect", "trusty": "respect",
    "remarkable": "respect", "august": "respect", "glorious": "respect",
    "illustrious": "respect", "renowned": "respect", "famous": "respect",
    # divinity
    "divine": "divine", "godlike": "divine", "goodly": "divine",
    "sprung from zeus": "divine", "zeus-born": "divine",
    # general goodness
    "noble": "general praise", "excellent": "general praise", "excellence": "general praise",
    "good": "general praise", "blameless": "general praise", "worth": "general praise",
    "peerless": "general praise",
    "lordly": "general praise",
    # words that first appear in Pope
    "royal": "role/title", "princess": "role/title", "first in sway": "role/title",
    "rightful": "role/title",
    "suffering": "endurance/fidelity", "firm of soul": "endurance/fidelity",
    "virtuous": "propriety", "virtue": "propriety", "spotless": "propriety",
    "martial": "courage/strength",
    "graceful": "beauty", "bright": "beauty", "beauteous": "beauty", "beauty": "beauty",
    "radiant": "beauty",
    "prudent": "mind", "much-experienced": "mind", "wisest of mankind": "mind",
    "wisdom": "mind", "various counsels": "mind", "by arts refined": "mind",
    "with art": "mind", "sage": "mind",
    "loved": "respect", "honoured": "respect", "dignity": "respect", "homage": "respect",
    "magic power": "divine",
    "great": "general praise", "matchless": "general praise", "worthy": "general praise",
    "generous": "general praise", "dear": "general praise", "chosen": "general praise",
    "nobler": "general praise", "faultless": "general praise",
    # feeling and temper: a mood or manner in place of a quality
    "sad": "feeling/temper", "pensive": "feeling/temper", "mournful": "feeling/temper",
    "dubious": "feeling/temper", "serene": "feeling/temper", "sedate": "feeling/temper",
    "mild": "feeling/temper", "affable": "feeling/temper",
    "young": "other", "haughty": "other",
    # words that first appear in Bryant and Cowper
    "sagacious": "mind", "discreet": "mind", "ever-wise": "mind", "shrewd": "mind",
    "for wiles renowned": "mind", "versed in wiles": "mind", "versed in many wiles": "mind",
    "man of many wiles": "mind", "wise devices": "mind", "eminent in shrewd devices": "mind",
    "man of forecast": "mind", "for wisdom famed": "mind", "famed for deepest wisdom": "mind",
    "for wisdom famed and artifice": "mind", "artful": "mind", "wary": "mind", "wary, wise": "mind",
    "bright-haired": "beauty", "amber-haired": "beauty", "golden-haired": "beauty",
    "amber locks": "beauty", "golden locks": "beauty", "yellow locks": "beauty",
    "amber-tressed": "beauty", "with redundant locks": "beauty", "loveliest": "beauty",
    "sightlier": "beauty", "goodliest": "beauty", "noblest in form": "beauty",
    "nobler mien": "beauty", "noble presence": "beauty", "majestic": "beauty", "stately": "beauty",
    "noblest": "general praise", "noble-minded": "general praise", "eminent": "general praise",
    "exalted": "general praise", "well-qualitied": "general praise", "well-graced": "general praise",
    "gracious": "respect", "worthy of awe": "respect", "highest in my esteem": "respect",
    "courteous": "respect",
    "all-divine": "divine", "divinest": "divine", "awful": "divine",
    "nobly born": "role/title", "highborn": "role/title", "queenly": "role/title",
    "princes": "role/title",
    "gallant": "courage/strength", "dauntless": "courage/strength", "heroic": "courage/strength",
    "heroes": "courage/strength",
    "modest": "propriety", "modestly": "propriety", "bashful": "propriety",
}


def main():
    global NAMES
    first, second = sys.argv[1:3] if len(sys.argv) >= 3 else FILES[:2]
    NAMES = (name_of(first), name_of(second))
    A, B = load(first), load(second)
    rows = []
    for k in A.keys() & B.keys():
        a, b = A[k], B[k]
        if a["check"] == "K" and b["check"] == "K":
            wa, wb = word(a), word(b)
            rows.append({"group": a["group"], "gender": a["gender"], "book": a["book"],
                         "cite": a["cite"], "lemma": a["lemma"], "meaning": a.get("meaning", ""),
                         "who": who(b, a),
                         f"{NAMES[0]}_word": wa, f"{NAMES[1]}_word": wb, "same": wa == wb,
                         f"{NAMES[0]}_category": CATEGORY.get(wa, "?"),
                         f"{NAMES[1]}_category": CATEGORY.get(wb, "?")})
    rows.sort(key=lambda r: (r["gender"], r["group"], int(r["book"]), float(r["cite"])))
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"{len(rows)} uses kept by both translators\n")
    print("1. VARIETY AND AGREEMENT")
    for g in ("male", "female"):
        rs = [r for r in rows if r["gender"] == g]
        print(f"  {g:<7} n={len(rs):>3}   different words: "
              + "   ".join(f"{t} {len({r[f'{t}_word'] for r in rs})}" for t in NAMES)
              + f"   same word: {sum(r['same'] for r in rs)}")

    print("\n2. WORD CATEGORIES (count, share of that translator's kept words)")
    cats = sorted({r[f"{t}_category"] for r in rows for t in NAMES})
    print(f"  {'category':<20}" + "".join(f"{t + ' ' + g[0].upper():>14}"
                                          for t in NAMES for g in ("male", "female")))
    for c in cats:
        cells = []
        for t in NAMES:
            for g in ("male", "female"):
                rs = [r for r in rows if r["gender"] == g]
                n = sum(r[f"{t}_category"] == c for r in rs)
                cells.append(f"{n:>3} ({n / len(rs):>4.0%})" if rs else "")
        print(f"  {c:<20}" + "".join(f"{x:>14}" for x in cells))

    missing = Counter(r[f"{t}_word"] for r in rows for t in NAMES
                      if r[f"{t}_category"] == "?")
    if missing:
        print("\n3. WORDS NOT IN CATEGORY (add them to the table at the top):")
        print("  " + ", ".join(f"{w} ({n})" for w, n in missing.most_common()))
    write_xlsx(A, B, OUT_XLSX)
    print(f"\nwrote {OUT} and {OUT_XLSX}")


def write_xlsx(A, B, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    pairs = defaultdict(lambda: {"n": 0, "who": Counter(), "meaning": ""})
    lemma_total = Counter()
    for k in A.keys() & B.keys():
        a, b = A[k], B[k]
        if a["check"] not in ("K", "D") or b["check"] not in ("K", "D"):
            continue
        key = (a["lemma"], a["gender"], word(a) or "(dropped)", word(b) or "(dropped)")
        p = pairs[key]
        p["n"] += 1
        p["meaning"] = a.get("meaning", "")
        w = who(b, a)
        if w:
            p["who"][w] += 1
        lemma_total[a["lemma"]] += 1
    order = sorted(pairs, key=lambda k: (-lemma_total[k[0]], k[0], k[1] != "male", -pairs[k]["n"]))

    font = Font(name="Arial", size=11)
    greek = Font(name="Arial", size=12, bold=True)
    grey = Font(name="Arial", size=11, italic=True, color="808080")
    head = PatternFill("solid", start_color="D9E1F2")
    same = PatternFill("solid", start_color="E2EFDA")
    line = Border(top=Side(style="thin", color="808080"))

    wb = Workbook()
    ws = wb.active
    ws.title = f"{NAMES[0]} vs {NAMES[1]}"
    cols = ["Greek word", "meaning", "describes", NAMES[0], NAMES[1], "times", "who"]
    ws.append(cols)
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=1, column=i)
        cell.font, cell.fill = Font(name="Arial", size=11, bold=True), head
    widths = [16, 30, 11, 22, 22, 7, 45]
    for i, wd in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = wd

    prev = None
    for k in order:
        lemma, gender, wa, wb_ = k
        p = pairs[k]
        first = lemma != prev
        who_text = ", ".join(f"{x} ({n})" if n > 1 else x for x, n in p["who"].most_common())
        ws.append([lemma if first else "", p["meaning"] if first else "",
                   "men" if gender == "male" else "women", wa, wb_, p["n"], who_text])
        r = ws.max_row
        for c in range(1, len(cols) + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = font
            cell.alignment = Alignment(vertical="top", wrap_text=(c == 7))
            if first:
                cell.border = line
        ws.cell(row=r, column=1).font = greek
        for c, w in ((4, wa), (5, wb_)):
            if w == "(dropped)":
                ws.cell(row=r, column=c).font = grey
        if wa == wb_:
            for c in (4, 5):
                ws.cell(row=r, column=c).fill = same
        ws.cell(row=r, column=6).alignment = Alignment(horizontal="center", vertical="top")
        prev = lemma
    ws.freeze_panes = "B2"
    wb.save(path)

if __name__ == "__main__":
    main()
