"""
Build a blind spot-check of the checklists Claude filled in.

Picks SAMPLE random checked rows (K or D) from each translator's checklist and
writes spotcheck.xlsx:
  How to   instructions
  Check    the rows to check: Greek word, its meaning, who it describes, and the
           translator's passage. Claude's answers are NOT shown here.
  Claude   Claude's K/D and English word for the same rows (hidden sheet;
           fill in Check first, then unhide it if you want to compare row by row)
  Results  fills itself in: how often you and Claude agree, per translator

Run from the main project folder:
    python make_spotcheck.py                          # murray, pope, bryant, cowper
    python make_spotcheck.py pope bryant cowper       # only these
    python make_spotcheck.py butler --out spotcheck_butler.xlsx
Reads <translator>/checklist.xlsx. The sample is fixed by SEED, so rerunning
gives the same rows.
"""

import random
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

TRANSLATORS = ["murray", "pope", "bryant", "cowper"]
SAMPLE = 30
SEED = 1
OUT = "spotcheck.xlsx"

FONT, BOLD = Font(name="Arial", size=11), Font(name="Arial", size=11, bold=True)
YELLOW = PatternFill("solid", start_color="FFF2CC")
BLUE = PatternFill("solid", start_color="D9E1F2")


def load(path):
    ws = load_workbook(path, read_only=True)["Check"]
    rows = ws.iter_rows(values_only=True)
    header = [str(h) for h in next(rows)]
    out = []
    for r in rows:
        d = {k: ("" if v is None else str(v)) for k, v in zip(header, r)}
        d["check"] = d["check"].strip().upper()
        if d["check"] in ("K", "D"):
            out.append(d)
    return out


def word(notes):
    """The English word Claude recorded: notes before the first ';'."""
    return notes.split(";")[0].strip()


def style_header(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(row=1, column=i)
        c.font, c.fill = BOLD, BLUE
        c.alignment = Alignment(wrap_text=True, vertical="top")


def main():
    args = sys.argv[1:]
    out = OUT
    if "--out" in args:
        i = args.index("--out")
        out = args[i + 1]
        del args[i:i + 2]
    names = args or TRANSLATORS
    rng = random.Random(SEED)
    picked = []
    for t in names:
        rows = load(f"{t}/checklist.xlsx")
        sample = rng.sample(rows, min(SAMPLE, len(rows)))
        sample.sort(key=lambda r: (int(r["book"]), float(r["cite"].split(".")[-1] or 0)))
        picked += [(t.capitalize(), r) for r in sample]
        print(f"{t:<8} {len(sample)} of {len(rows)} checked rows "
              f"({sum(r['check'] == 'D' for r in sample)} of them marked D by Claude)")
    n = len(picked)
    last = n + 1

    wb = Workbook()

    # ---- How to ----
    how = wb.active
    how.title = "How to"
    how.column_dimensions["A"].width = 100
    for line in [
        "Spot-checking Claude's checklists",
        "",
        "Go to the 'Check' sheet. For each row, read the passage and find the Greek adjective",
        "(column F, meaning in column G) describing the person in column H. Fill in the yellow columns:",
        "  your check     K if the translator rendered the adjective somewhere in the passage, D if not",
        "  your word      if K: the English word, in its plain form ('wise', not 'wisest'),",
        "                 the same way as the checklists' notes",
        "  comment        anything odd (optional)",
        "",
        "Claude's answers are on the hidden 'Claude' sheet. Fill in yours first, so your check stays",
        "independent. The 'Results' sheet fills itself in as you go.",
        "",
        "Word agreement only counts exact matches (ignoring capitals and spaces). If you and Claude",
        "wrote different forms of the same word ('wise' vs 'wisest'), you can unhide 'Claude' afterwards",
        "and mark those rows 'same word? (y/n)' = y on the Check sheet; Results then counts them as agreeing.",
        "",
        "Rules (the same ones used to settle the first spot-check):",
        "  meaning changed     a word in the adjective's place with a different sense counts as K",
        "  two-epithet formula one English word is credited to the Greek word it translates; the other is D",
        "  displaced epithet   the adjective must be on the same mention of the person; a nearby mention is D",
        "",
        "A note on 'describes': in the verse translations, the first line of the passage says who the",
        "row describes and whether they're named nearby. That line was filled in from the Murray checklist.",
    ]:
        how.append([line])
    for row in how.iter_rows():
        for c in row:
            c.font = FONT
    how["A1"].font = Font(name="Arial", size=12, bold=True)

    # ---- Check ----
    cols = ["#", "translator", "book", "line", "group", "Greek word", "meaning", "describes",
            "passage", "your check (K/D)", "your word", "same word? (y/n)", "comment"]
    ws = wb.create_sheet("Check")
    ws.append(cols)
    for i, (t, r) in enumerate(picked, 1):
        describes = f"{r['target_form']} ({r['gender']})"
        ws.append([i, t, int(r["book"]), r["cite"], r["group"], r["lemma"], r["meaning"],
                   describes, r["butler_section"], None, None, None, None])
    style_header(ws, [5, 10, 6, 8, 14, 13, 24, 16, 90, 10, 14, 10, 22])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = FONT
            c.alignment = Alignment(vertical="top", wrap_text=(c.column == 9))
            if c.column in (10, 11, 12, 13):
                c.fill = YELLOW
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    dv = DataValidation(type="list", formula1='"K,D"', allow_blank=True)
    dv_yn = DataValidation(type="list", formula1='"y,n"', allow_blank=True)
    ws.add_data_validation(dv)
    ws.add_data_validation(dv_yn)
    dv.add(f"J2:J{last}")
    dv_yn.add(f"L2:L{last}")

    # ---- Claude (hidden) ----
    cl = wb.create_sheet("Claude")
    cl.append(["#", "translator", "Claude's check", "Claude's word", "Claude's notes"])
    for i, (t, r) in enumerate(picked, 1):
        cl.append([i, t, r["check"], word(r["notes"]) if r["check"] == "K" else "", r["notes"]])
    style_header(cl, [5, 10, 10, 16, 60])
    for row in cl.iter_rows(min_row=2):
        for c in row:
            c.font = FONT
    cl.sheet_state = "hidden"

    # ---- Results ----
    res = wb.create_sheet("Results")
    res.append(["translator", "rows you checked", "same K/D as Claude", "K/D agreement",
                "both kept", "same word", "word agreement"])
    J, K, L = f"Check!$J$2:$J${last}", f"Check!$K$2:$K${last}", f"Check!$L$2:$L${last}"
    B, CC, CD = f"Check!$B$2:$B${last}", f"Claude!$C$2:$C${last}", f"Claude!$D$2:$D${last}"
    for i, t in enumerate([t.capitalize() for t in names] + ["all"], start=2):
        who = f'({B}="{t}")*' if t != "all" else ""
        done = f'{who}({J}<>"")'
        both = f'{done}*({J}="K")*({CC}="K")'
        same = f'(((LOWER(TRIM({K}))=LOWER(TRIM({CD})))+({L}="y"))>0)'
        res.append([t,
                    f"=SUMPRODUCT({done})",
                    f"=SUMPRODUCT({done}*({J}={CC}))",
                    f'=IF(B{i}>0,C{i}/B{i},"")',
                    f"=SUMPRODUCT({both})",
                    f"=SUMPRODUCT({both}*{same})",
                    f'=IF(E{i}>0,F{i}/E{i},"")'])
    style_header(res, [12, 12, 14, 12, 10, 10, 13])
    for row in res.iter_rows(min_row=2):
        for c in row:
            c.font = FONT
            if c.column in (4, 7):
                c.number_format = "0%"
    for c in res[res.max_row]:
        c.font = BOLD
    res.append([])
    res.append(["K/D agreement: share of rows where your K/D matches Claude's."])
    res.append(["Word agreement: among rows you both marked K, share where the English word matches "
                "(exactly, or marked 'same word? = y')."])
    res.append([f"With {SAMPLE} rows per translator, a 95% interval on an agreement rate is roughly "
                "plus or minus 10-15 points."])

    wb.move_sheet("Results", offset=-1)
    wb.active = wb.sheetnames.index("Check")
    wb.save(out)
    print(f"wrote {out}: {n} rows")


if __name__ == "__main__":
    main()
