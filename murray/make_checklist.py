"""
Build a spreadsheet to hand-check adjective linkage rate.

Reads:  group_rows.csv     
Writes: checklist.xlsx     

"""

import csv
import random
from collections import defaultdict

IN_CSV = "group_rows.csv"
OUT = "checklist.xlsx"
SAMPLE_IF_OVER = 80
SAMPLE_SIZE = 20
SEED = 1

PRIORITY = [("praise_godlike", "female"), ("respect", "female"), ("respect", "male"),
            ("appearance", "female"), ("appearance", "male"), ("mind", "female"),
            ("mind", "male"), ("praise_noble", "female"), ("praise_noble", "male"),
            ("praise_godlike", "male")]

MEANING = {
    "πολύμητις": "of many counsels, resourceful", "πολυμήχανος": "resourceful, of many devices",
    "δαΐφρων": "skilled, wise-hearted (or warlike)", "δαίφρων": "skilled, wise-hearted (or warlike)",
    "ποικιλομήτης": "of subtle counsel", "περίφρων": "circumspect, prudent, wise",
    "ἐχέφρων": "prudent, sensible",
    "δῖος": "divine, noble, godlike, illustrious", "ἀντίθεος": "godlike",
    "θεοειδής": "godlike (in looks)", "θεῖος": "divine, godlike", "διογενής": "Zeus-born, noble",
    "διοτρεφής": "Zeus-nurtured, cherished by Zeus",
    "ἀμύμων": "blameless, excellent", "ἐσθλός": "good, brave, noble", "ἀγαθός": "good, brave",
    "κυδάλιμος": "glorious", "φαίδιμος": "shining, glorious", "ἀγλαός": "splendid",
    "ἀγαυός": "noble, proud", "ἴφθιμος": "stalwart, mighty, stately", "μεγαλήτωρ": "great-hearted",
    "μεγάθυμος": "great-hearted", "κλυτός": "famous", "περικλυτός": "renowned",
    "ἀριδείκετος": "illustrious",
    "αἰδοῖος": "revered, respected", "κεδνός": "trusty, careful, dear",
    "πότνια": "lady, queenly, honored", "ἀγακλειτός": "very glorious",
    "καλός": "beautiful, fine", "ξανθός": "fair-haired", "εὐπλόκαμος": "lovely-haired",
    "λευκώλενος": "white-armed",
}

COLS = ["row_id", "group", "gender", "book", "cite", "lemma", "meaning", "form", "target_lemma",
        "target_form", "use_type", "aligned", "english_span", "check", "notes",
        "butler_section"]


def main():
    with open(IN_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for i, r in enumerate(rows):
        r["row_id"] = i
        r["meaning"] = MEANING.get(r["lemma"], "")

    by = defaultdict(list)
    for r in rows:
        by[(r["group"], r["gender"])].append(r)

    rng = random.Random(SEED)
    order = PRIORITY + [k for k in by if k not in PRIORITY]
    picked, summary = [], []
    for key in order:
        rs = by.get(key, [])
        if len(rs) > SAMPLE_IF_OVER:
            rs = rng.sample(rs, SAMPLE_SIZE)
            summary.append(f"  {key[0]:<15} {key[1]:<7} random {len(rs)} of {len(by[key])}")
        elif rs:
            summary.append(f"  {key[0]:<15} {key[1]:<7} all {len(rs)}")
        picked += sorted(rs, key=lambda r: (int(r["book"]), float(r["cite"] or 0)))

    write_xlsx(picked, OUT)
    print(f"wrote {OUT}: {len(picked)} rows to check")
    print("\n".join(summary))


def write_xlsx(rows, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Check"
    widths = {"row_id": 7, "group": 15, "gender": 8, "book": 6, "cite": 7, "lemma": 13, "meaning": 24,
              "form": 13, "target_lemma": 13, "target_form": 13, "use_type": 11,
              "aligned": 8, "english_span": 14, "check": 7, "notes": 22, "butler_section": 90}
    font, bold = Font(name="Arial", size=11), Font(name="Arial", size=11, bold=True)
    yellow = PatternFill("solid", start_color="FFF2CC")
    blue = PatternFill("solid", start_color="D9E1F2")

    ws.append(COLS)
    for r in rows:
        ws.append([r.get(c, "") for c in COLS])
    for i, c in enumerate(COLS, 1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = widths.get(c, 12)
        ws.cell(row=1, column=i).font = bold
        ws.cell(row=1, column=i).fill = blue
        for cell in ws[letter][1:]:
            cell.font = font
            cell.alignment = Alignment(vertical="top", wrap_text=(c == "butler_section"))
            if c in ("check", "notes"):
                cell.fill = yellow
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions

    check_col = get_column_letter(COLS.index("check") + 1)
    dv = DataValidation(type="list", formula1='"K,D"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"{check_col}2:{check_col}{len(rows) + 1}")

    legend = wb.create_sheet("How to check")
    legend.column_dimensions["A"].width = 10
    legend.column_dimensions["B"].width = 90
    for a, b in [
        ("", "Read butler_section and look for the adjective (lemma) describing the person (target_form)."),
        ("", ""),
        ("check", "meaning"),
        ("K", "Kept: Butler translated the adjective somewhere in the passage"),
        ("D", "Dropped: Butler left it out"),
        ("", ""),
        ("notes", "If K: write Butler's word in its plain form ('wise', not 'wisest'), so variants count together."),
        ("", "If one Greek adjective became a phrase, write the key word ('of many counsels' -> 'counsel')."),
        ("", "Anything else (who the person is, odd cases) can go after a semicolon: 'wise; Penelope'."),
    ]:
        legend.append([a, b])
    for row in legend.iter_rows():
        for cell in row:
            cell.font = font
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for ref in ("A3", "B3", "A7"):
        legend[ref].font = bold
    wb.save(path)


if __name__ == "__main__":
    main()