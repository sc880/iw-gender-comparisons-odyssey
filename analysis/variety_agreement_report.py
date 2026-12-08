"""
Turn variety.csv and agreement.csv into
  variety_agreement.xlsx   two tables, with the percentages and ratios as
                           formulas over the counts, plus a sheet with both charts
  variety.png              how much more varied each translator is than Homer
  agreement.png            when both translators kept an adjective, how often
                           they chose the same word / the same kind of word
"""

import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

OUT_XLSX = "variety_agreement.xlsx"
GROUPS = ["all", "mind", "praise_godlike", "praise_noble", "respect", "appearance"]
GENDER = {"male": "men", "female": "women"}

COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
MARKERS = ["o", "s", "^", "D", "v"] 
ORDER = ["Butler", "Murray", "Pope", "Bryant", "Cowper"]  
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
NEUTRAL = "#a8a7a0"


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    return float(x) if x not in ("", None) else None


def style_axes(ax):
    ax.set_facecolor(SURFACE)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, length=0, labelsize=9)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


# ---------- charts ----------

def by_translator_chart(cells, names, groups, measures, path, title, subtitle, group_name):
    """Small multiples: one column of panels per translator (in that translator's
    color), one row per group, men and women joined by a line. Hollow marker =
    men, filled = women, so each translator's gender gap is the line's length.
    cells: dicts with translator, group, gender and the measure keys.
    measures: dicts with key, label, and optional ref (dashed line), xmin, xmax."""
    get = {(c["translator"], c["group"], c["gender"]): c for c in cells}
    fig, axes = plt.subplots(len(measures), len(names), dpi=200, sharey=True, squeeze=False,
                             figsize=(1.9 * len(names) + 1.9, 0.38 * len(groups) * len(measures) + 1.9))
    for m, meas in enumerate(measures):
        vals = [c[meas["key"]] for c in cells if isinstance(c.get(meas["key"]), (int, float))]
        lo = meas.get("xmin", 0)
        hi = meas.get("xmax", max(vals + [meas.get("ref") or 0]) * 1.08)
        for i, n in enumerate(names):
            ax = axes[m][i]
            c = ORDER.index(n) if n in ORDER else i   # same color for a translator in every chart
            style_axes(ax)
            pad = 0.04 * (hi - lo)                  # so markers at 0 aren't cut in half
            ax.set_xlim(lo - pad, hi + pad)
            ax.locator_params(axis="x", nbins=3)
            if meas.get("ref") is not None:
                ax.axvline(meas["ref"], color=INK2, linewidth=1, linestyle=(0, (3, 3)), zorder=1)
            for y, g in enumerate(groups):
                men, women = (get.get((n, g, gen), {}).get(meas["key"]) for gen in ("male", "female"))
                if isinstance(men, (int, float)) and isinstance(women, (int, float)):
                    ax.plot([men, women], [y, y], color=COLORS[c], linewidth=1.2, alpha=0.5, zorder=2)
                if isinstance(men, (int, float)):
                    ax.scatter(men, y, s=46, facecolor=SURFACE, edgecolor=COLORS[c],
                               marker=MARKERS[c], linewidth=1.6, zorder=3)
                if isinstance(women, (int, float)):
                    ax.scatter(women, y, s=46, color=COLORS[c], marker=MARKERS[c],
                               edgecolor=COLORS[c], linewidth=1.6, zorder=3)
            if m == 0:
                ax.set_title(n, fontsize=10, fontweight="bold", color=COLORS[c], loc="left")
        if len(measures) > 1:                   # one row of panels: the subtitle says it
            axes[m][0].set_ylabel(meas["label"], color=INK2, fontsize=8.5)
    axes[0][0].set_yticks(range(len(groups)))
    axes[0][0].set_yticklabels([group_name(g) for g in groups], color=INK, fontsize=9)
    axes[0][0].set_ylim(len(groups) - 0.5, -0.5)
    key = [plt.Line2D([], [], marker="o", linestyle="", markerfacecolor=SURFACE,
                      markeredgecolor=INK2, markeredgewidth=1.6, markersize=7, label="men"),
           plt.Line2D([], [], marker="o", linestyle="", color=INK2, markersize=7, label="women")]
    fig.legend(handles=key, loc="upper right", ncol=2, frameon=False, fontsize=9,
               bbox_to_anchor=(0.99, 0.985))
    fig.suptitle(title, x=0.02, y=0.985, ha="left", fontsize=12, fontweight="bold", color=INK)
    width, height = fig.get_size_inches()
    fig.text(0.02, 1 - 0.42 / height, subtitle, fontsize=8.5, color=INK2, va="top")
    # margins in inches: title + subtitle + panel names on top, group names on the left
    left = (1.35 + (0.35 if len(measures) > 1 else 0)) / width
    fig.subplots_adjust(left=left, right=0.98, top=1 - 1.2 / height, bottom=0.4 / height,
                        wspace=0.12, hspace=0.3)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def variety_chart(var, path):
    names = list(dict.fromkeys(r["translator"] for r in var))
    cells = [dict(r, ratio=num(r["ratio"])) for r in var]
    groups = [g for g in GROUPS if any(r["group"] == g for r in var)]
    by_translator_chart(
        cells, names, groups, [{"key": "ratio", "label": "English ÷ Greek variety", "ref": 1}],
        path, "How much more varied than Homer is each translator?",
        "Different English words per 10 kept uses, divided by Homer's for the same uses. Dashed "
        "line at 1: as varied as Homer.\nHollow = men, filled = women; a long line is a big "
        "gender difference. Missing marker: fewer than 10 kept uses.",
        lambda g: "all groups" if g == "all" else g.replace("_", " "))


def agreement_chart(agr, path):
    """For the uses both translators kept: how often they chose the same word, and
    how often the same kind of word (same category in CATEGORY, kept_both.py).
    Hollow = men, filled = women. Keep-or-drop agreement is left out: the drop
    calls are the least reliable part of the data (see the workbook for them)."""
    pairs = list(dict.fromkeys(r["pair"] for r in agr))
    get = lambda p, g, k: num(next(r[k] for r in agr if r["pair"] == p and r["gender"] == g))
    fig, axes = plt.subplots(1, 2, figsize=(9, 1.9 + 0.42 * len(pairs)), dpi=200, sharey=True)
    for ax, key, title in ((axes[0], "same word", "Same word"),
                           (axes[1], "same category", "Same kind of word")):
        style_axes(ax)
        ax.set_xlim(-0.04, 1.04)
        ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1))
        for y, p in enumerate(pairs):
            men, women = get(p, "male", key), get(p, "female", key)
            if men is not None and women is not None:
                ax.plot([men, women], [y, y], color=NEUTRAL, linewidth=1.2, zorder=2)
            if men is not None:
                ax.scatter(men, y, s=46, facecolor=SURFACE, edgecolor=INK2, linewidth=1.6, zorder=3)
            if women is not None:
                ax.scatter(women, y, s=46, color=INK2, zorder=3)
        ax.set_title(title, loc="left", fontsize=10, fontweight="bold", color=INK)
    axes[0].set_yticks(range(len(pairs)))
    axes[0].set_yticklabels([p.replace("-", " – ") for p in pairs], color=INK, fontsize=9)
    axes[0].set_ylim(len(pairs) - 0.5, -0.5)
    key = [plt.Line2D([], [], marker="o", linestyle="", markerfacecolor=SURFACE,
                      markeredgecolor=INK2, markeredgewidth=1.6, markersize=7, label="men"),
           plt.Line2D([], [], marker="o", linestyle="", color=INK2, markersize=7, label="women")]
    fig.legend(handles=key, loc="upper right", ncol=2, frameon=False, fontsize=9,
               bbox_to_anchor=(0.99, 0.99))
    height = fig.get_size_inches()[1]
    fig.suptitle("When two translators both keep an adjective, do they agree?", x=0.02,
                 y=1 - 0.12 / height, ha="left", fontsize=12, fontweight="bold", color=INK)
    fig.text(0.02, 1 - 0.42 / height, "Of the uses both kept: same English word (left), or "
             "words of the same kind, e.g. wise / prudent (right).\nHollow = men, filled = women. "
             "Counts are in the Agreement sheet of variety_agreement.xlsx.",
             fontsize=8.5, color=INK2, va="top")
    fig.subplots_adjust(left=1.45 / 9, right=0.98, top=1 - 1.15 / height, bottom=0.45 / height,
                        wspace=0.1)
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
    ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{ws.max_row}"


def notes(ws, lines):
    r = ws.max_row + 2
    for i, line in enumerate(lines):
        ws.cell(row=r + i, column=1, value=line).font = NOTE


def workbook(var, agr, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Variety"
    rows = []
    for i, r in enumerate(var, start=2):
        rows.append([r["group"], GENDER[r["gender"]], r["translator"], int(r["uses"]),
                     int(r["kept"]), num(r["distinct@10"]), num(r["greek@10"]),
                     f'=IF(AND(ISNUMBER(F{i}),ISNUMBER(G{i})),F{i}/G{i},"")',
                     r["top"], num(r["share"])])
    table(ws, ["group", "gender", "translator", "uses", "kept", "distinct@10 (English)",
               "greek@10 (Homer)", "ratio", "top word", "top word share"], rows,
          [16, 8, 11, 7, 7, 12, 12, 8, 18, 10], {"F": "0.00", "G": "0.00", "H": "0.00", "J": "0%"})
    notes(ws, ["uses: Greek uses checked in all checklists. kept: uses this translator kept.",
               "distinct@10: different English words per 10 kept uses (average of random samples). "
               "greek@10: the same for Homer's Greek adjectives on exactly those uses.",
               "ratio = English / Greek. Above 1: more varied than Homer. Blank: fewer than 10 kept uses.",
               "Source: variety_agreement.py, from the hand-checked checklists."])

    ws = wb.create_sheet("Agreement")
    rows = []
    for i, r in enumerate(agr, start=2):
        rows.append([r["pair"], "all" if r["gender"] == "all" else GENDER[r["gender"]],
                     int(r["uses"]), int(r["same K/D n"]), f"=D{i}/C{i}",
                     int(r["kept by first"]), int(r["kept by second"]),
                     f"=(F{i}/C{i})*(G{i}/C{i})+(1-F{i}/C{i})*(1-G{i}/C{i})",
                     int(r["both kept"]), int(r["same word n"]), f'=IF(I{i}>0,J{i}/I{i},"")',
                     int(r["categorized"]), int(r["same category n"]), f'=IF(L{i}>0,M{i}/L{i},"")'])
    table(ws, ["pair", "gender", "uses", "same K/D (n)", "same K/D", "kept by first",
               "kept by second", "by chance", "both kept", "same word (n)", "same word",
               "both words categorized", "same category (n)", "same category"], rows,
          [15, 8, 7, 9, 9, 9, 9, 9, 9, 9, 9, 12, 10, 10],
          {"E": "0%", "H": "0%", "K": "0%", "N": "0%"})
    notes(ws, ["same K/D: both kept or both dropped. by chance: expected if the two decided "
               "independently, from each one's kept rate.",
               "same word / same category: of the uses both kept. Categories come from the "
               "CATEGORY table in kept_both.py; words not in it are left out.",
               "Murray keeps every use, so for any pair with Murray same K/D equals chance."])

    ws = wb.create_sheet("Charts")
    for png, anchor in (("variety.png", "A1"), ("agreement.png", "A34")):
        img = Image(png)
        img.width, img.height = img.width * 0.33, img.height * 0.33
        ws.add_image(img, anchor)
    wb.save(path)


def main():
    var, agr = read("variety.csv"), read("agreement.csv")
    variety_chart(var, "variety.png")
    agreement_chart(agr, "agreement.png")
    workbook(var, agr, OUT_XLSX)
    print(f"wrote variety.png, agreement.png and {OUT_XLSX}")


if __name__ == "__main__":
    main()
