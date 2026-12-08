"""
turn character_profiles.py's summaries into
  agency.png    share of high-agency verbs per character and
                translator, with 95% intervals 
  agency.xlsx  

Reads:
  agency_summary_named.csv   
  agency_summary.csv         
  verbs_check_marked.csv     

"""

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MAIN_RUN, CHECK_RUN = "agency_summary_named.csv", "agency_summary.csv"
CHECKED = "verbs_check_marked.csv"
OUT_PNG, OUT_XLSX = "agency.png", "agency.xlsx"

# Same translator order, colors and shapes as variety.png and agreement.png
TRANSLATORS = ["butler", "murray", "pope", "bryant", "cowper"]
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
MARKERS = ["o", "s", "^", "D", "v"]
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"

# Rows of the chart, in pairs: two men, two women, then everyone by gender
ROWS = ["Odysseus", "Telemachus", "Penelope", "Athena", "all men", "all women"]


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    return float(x) if x not in ("", None) else None


def lookup(rows):
    return {(r["character"], r["translator"]): r for r in rows}


# ---------- figure ----------

def panel(ax, data, title):
    ax.set_facecolor(SURFACE)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, length=0, labelsize=9)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for y in (1.5, 3.5):                        # lines between the pairs of rows
        ax.axhline(y, color=GRID, linewidth=0.8)
    step = 0.15                                 # each translator a little lower than the last
    for i, t in enumerate(TRANSLATORS):
        for y, c in enumerate(ROWS):
            r = data.get((c, t))
            if not r or num(r["high"]) is None:
                continue
            yy = y + (i - 2) * step
            ax.plot([num(r["high_lo"]), num(r["high_hi"])], [yy, yy], color=COLORS[i],
                    linewidth=1.5, solid_capstyle="round", zorder=2)
            ax.scatter(num(r["high"]), yy, s=34, color=COLORS[i], marker=MARKERS[i],
                       edgecolor=SURFACE, linewidth=0.8, zorder=3,
                       label=t.capitalize() if y == 0 else None)
    ax.set_xlim(0.2, 1)                         # dots, not bars: no need to start at 0
    ax.set_xticks([0.2, 0.4, 0.6, 0.8, 1.0])
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.set_title(title, loc="left", fontsize=10, fontweight="bold", color=INK)


def figure(main, check, path):
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 6.2), dpi=200, sharey=True)
    panel(a, main, "Subject is the character's own name or title\n(main result)")
    panel(b, check, "All verbs with a third-person subject\n(more verbs, less accurate)")
    a.set_yticks(range(len(ROWS)))
    a.set_yticklabels(ROWS, color=INK, fontsize=10)
    a.set_ylim(len(ROWS) - 0.5, -0.5)
    for ax in (a, b):
        ax.set_xlabel("share of the character's verbs that are high agency", color=INK2, fontsize=9)
    handles, labels = a.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=5, frameon=False, fontsize=9,
               bbox_to_anchor=(0.5, 0.0))
    fig.suptitle("Do translators show women doing less?", x=0.02, ha="left", fontsize=13,
                 fontweight="bold", color=INK)
    fig.text(0.02, 0.925, "Share of high-agency verbs (Sap et al. 2017 lexicon; speech verbs like "
             "\"replied\" left out), with 95% intervals.\nOverlapping lines mean no clear "
             "difference. Men and women score alike in every translation.",
             fontsize=8.5, color=INK2, va="top")
    fig.subplots_adjust(left=0.11, right=0.98, top=0.8, bottom=0.15, wspace=0.12)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# ---------- workbook ----------

FONT, BOLD = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
NOTE = Font(name="Arial", size=9, italic=True, color="595959")
HEAD = PatternFill("solid", start_color="D9E1F2")


def table(ws, header, rows, widths, formats):
    ws.append(header)
    for c in range(1, len(header) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font, cell.fill = BOLD, HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            cell.font = FONT
            col = get_column_letter(cell.column)
            if col in formats:
                cell.number_format = formats[col]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def notes(ws, lines):
    r = ws.max_row + 2
    for i, line in enumerate(lines):
        ws.cell(row=r + i, column=1, value=line).font = NOTE


def agency_sheet(ws, data):
    rows, i = [], 2
    for c in ROWS:
        for t in TRANSLATORS:
            r = data.get((c, t))
            if not r:
                continue
            rows.append([c, t.capitalize(), int(r["verbs"]), int(r["scored"]),
                         num(r["high"]), num(r["high_lo"]), num(r["high_hi"]),
                         num(r["low"]), num(r["low_lo"]), num(r["low_hi"]),
                         f'=IF(AND(ISNUMBER(E{i}),ISNUMBER(H{i})),E{i}-H{i},"")'])
            i += 1
    pct = "0%"
    table(ws, ["character", "translator", "verbs", "scored by lexicon", "high agency",
               "high: 95% low", "high: 95% high", "low agency", "low: 95% low", "low: 95% high",
               "high − low"], rows, [12, 11, 8, 10, 10, 10, 10, 10, 10, 10, 9],
          {"E": pct, "F": pct, "G": pct, "H": pct, "I": pct, "J": pct, "K": "+0.00;-0.00;0.00"})


def accuracy_sheet(ws, path):
    rows = []
    if Path(path).exists():
        from character_profiles import load_name_map, subject_kind
        names, _ = load_name_map()
        marked = read(path)
        ok = lambda x: x["verb right? (y/n)"] == "y" and x["character right? (y/n)"] == "y"
        for t in TRANSLATORS:
            rs = [x for x in marked if x["translator"] == t]
            named = [x for x in rs if subject_kind(x["subject"], names, x["character"]) == "name"]
            rows.append([t.capitalize(), len(rs), sum(map(ok, rs)), len(named), sum(map(ok, named))])
    for i, r in enumerate(rows, start=2):
        r.insert(3, f'=IF(B{i}>0,C{i}/B{i},"")')
        r.append(f'=IF(E{i}>0,F{i}/E{i},"")')
    n, t = len(rows), len(rows) + 2                     # last translator row, total row
    rows.append(["all", f"=SUM(B2:B{n + 1})", f"=SUM(C2:C{n + 1})", f'=IF(B{t}>0,C{t}/B{t},"")',
                 f"=SUM(E2:E{n + 1})", f"=SUM(F2:F{n + 1})", f'=IF(E{t}>0,F{t}/E{t},"")'])
    table(ws, ["translator", "verbs checked", "correct", "accuracy", "checked, own name as subject",
               "correct", "accuracy, own name"], rows, [11, 9, 9, 9, 14, 9, 12],
          {"D": "0%", "G": "0%"})
    extra = ws.max_row + 2                              # leave one empty row
    ws.cell(row=extra, column=1, value='"my mother" mapped to Penelope (Books 1-2, 16-23)')
    ws.cell(row=extra + 1, column=1, value="merged clusters split by name")
    for r, (checked, right) in ((extra, (27, 24)), (extra + 1, (10, 10))):
        ws.cell(row=r, column=2, value=checked)
        ws.cell(row=r, column=3, value=right)
        ws.cell(row=r, column=4, value=f"=C{r}/B{r}")
    for r in (extra, extra + 1):
        for c in range(1, 5):
            ws.cell(row=r, column=c).font = FONT
        ws.cell(row=r, column=4).number_format = "0%"
    notes(ws, ["Correct = the verb is an action AND it belongs to the character it was given to.",
               "Rows 2-7 are counted from verbs_check_marked.csv (30 random third-person verbs "
               "per translator, marked by hand).",
               'The two rows below them are separate hand checks of the extra rules (counts typed in, '
               'from the check of 27 "my mother" verbs and 10 split-cluster verbs).',
               "Most errors are a 'he' or 'she' given to the wrong person; Cowper's long inverted "
               "sentences without quotation marks cause the most."])


def main():
    main_rows, check_rows = lookup(read(MAIN_RUN)), lookup(read(CHECK_RUN))
    figure(main_rows, check_rows, OUT_PNG)

    wb = Workbook()
    ws = wb.active
    ws.title = "Named subjects (main)"
    agency_sheet(ws, main_rows)
    notes(ws, ["Main result: only verbs whose subject is the character's own name or title "
               "(\"Penelope wept\", \"the queen wept\"), the most accurate group.",
               "high / low agency: share of lexicon-scored verbs labelled agency_pos / agency_neg "
               "in Sap et al. (2017). 95% intervals: 1,000 resamples of whole sentences.",
               "Speech verbs (said, replied, answered, spoke...) are left out: the lexicon scores "
               "them unevenly, so a translator's habit would move the score.",
               "all men / all women: every mapped character of that gender, not just the four "
               "main ones. Source: character_profiles.py --named-only."])
    ws = wb.create_sheet("All third-person (check)")
    agency_sheet(ws, check_rows)
    notes(ws, ["Check run: every verb whose subject is third person (names, titles, he, she), "
               "so more verbs but more mistakes. Source: character_profiles.py."])
    accuracy_sheet(wb.create_sheet("Accuracy"), CHECKED)
    ws = wb.create_sheet("Chart")
    img = Image(OUT_PNG)
    img.width, img.height = 1000, 620
    ws.add_image(img, "A1")
    wb.save(OUT_XLSX)
    print(f"wrote {OUT_PNG} and {OUT_XLSX}")


if __name__ == "__main__":
    main()
