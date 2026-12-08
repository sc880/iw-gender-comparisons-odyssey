"""
Essentially kept_both.py but for all five translators. 

Writes: all_words.xlsx
"""

from collections import Counter, defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from analysis.side_by_side import FILES, load, name_of, who, word

OUT_XLSX = "all_words.xlsx"
REFERENCE = "Murray"


def rendering(r):
    """What the translator wrote, '(dropped)', or the word + '*' if the
    meaning changed."""
    if r["check"] != "K":
        return "(dropped)"
    return word(r) + ("*" if "meaning changed" in r["notes"] else "")


def main():
    names = [name_of(f) for f in FILES]
    T = [load(f) for f in FILES]
    keys = [k for k in set.intersection(*(set(t) for t in T))
            if all(t[k]["check"] in ("K", "D") for t in T)]

    rows = defaultdict(lambda: {"n": 0, "who": Counter(), "meaning": ""})
    lemma_total = Counter()
    for k in keys:
        first = T[0][k]
        choices = tuple(rendering(t[k]) for t in T)
        r = rows[(first["lemma"], first["gender"], choices)]
        r["n"] += 1
        r["meaning"] = first.get("meaning", "")
        w = who(*[t[k] for t in reversed(T)])
        if w:
            r["who"][w] += 1
        lemma_total[first["lemma"]] += 1
    order = sorted(rows, key=lambda k: (-lemma_total[k[0]], k[0], k[1] != "male", -rows[k]["n"], k[2]))

    font, bold = Font(name="Arial", size=11), Font(name="Arial", size=11, bold=True)
    greek = Font(name="Arial", size=12, bold=True)
    grey = Font(name="Arial", size=11, italic=True, color="808080")
    changed = Font(name="Arial", size=11, color="C55A11")
    head = PatternFill("solid", start_color="D9E1F2")
    same = PatternFill("solid", start_color="E2EFDA")
    line = Border(top=Side(style="thin", color="808080"))

    wb = Workbook()
    ws = wb.active
    ws.title = "All translators"
    cols = ["Greek word", "meaning", "describes"] + names + ["times", "who"]
    ws.append(cols)
    for i in range(1, len(cols) + 1):
        ws.cell(row=1, column=i).font, ws.cell(row=1, column=i).fill = bold, head
    widths = [16, 30, 11] + [18] * len(names) + [7, 45]
    for i, wd in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = wd
    ref = names.index(REFERENCE) if REFERENCE in names else None
    word_cols = range(4, 4 + len(names))

    prev = None
    for k in order:
        lemma, gender, choices = k
        r = rows[k]
        first = lemma != prev
        who_text = ", ".join(f"{x} ({n})" if n > 1 else x for x, n in r["who"].most_common())
        ws.append([lemma if first else "", r["meaning"] if first else "",
                   "men" if gender == "male" else "women", *choices, r["n"], who_text])
        row = ws.max_row
        for c in range(1, len(cols) + 1):
            cell = ws.cell(row=row, column=c)
            cell.font = font
            cell.alignment = Alignment(vertical="top", wrap_text=(c == len(cols)))
            if first:
                cell.border = line
        ws.cell(row=row, column=1).font = greek
        ws.cell(row=row, column=len(cols) - 1).alignment = Alignment(horizontal="center", vertical="top")
        for c, w in zip(word_cols, choices):
            cell = ws.cell(row=row, column=c)
            if w == "(dropped)":
                cell.font = grey
            elif w.endswith("*"):
                cell.font = changed
            if (ref is not None and c - 4 != ref and w != "(dropped)"
                    and w.rstrip("*") == choices[ref].rstrip("*")):
                cell.fill = same
        prev = lemma
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions

    key = wb.create_sheet("How to read")
    for line_text in [
        "One row per Greek word, gender and set of five English choices; 'times' counts the uses "
        "that share that row, 'who' lists who they describe.",
        "Grey italic (dropped): the translator left the adjective out.",
        f"Green: the same word as {REFERENCE}, who stays closest to the Greek.",
        "Orange, ending in *: kept, but marked 'meaning changed' in that translator's checklist.",
        f"Only uses checked (K or D) in all {len(names)} checklists: {len(keys)} uses.",
        "Butler and Murray were checked by one person, Pope, Bryant and Cowper by another.",
        "Source: all_words.py, from the five checklists."]:
        key.append([line_text])
        key.cell(row=key.max_row, column=1).font = font
    key.column_dimensions["A"].width = 120
    wb.save(OUT_XLSX)
    print(f"{len(keys)} uses checked in all {len(names)} checklists, {len(rows)} rows")
    print(f"wrote {OUT_XLSX}")


if __name__ == "__main__":
    main()
