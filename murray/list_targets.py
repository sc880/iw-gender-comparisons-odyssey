"""
List the words that adjectives describe, most common first, for hand labelling.

Reads adj_instances.csv 

Output: targets_to_label.xlsx
"""

import csv
import glob
import json
import os
from collections import Counter, defaultdict

ADJ_CSV = "adj_instances.csv"
SECTIONS_DIR = "diag_out/lemmatized"
OUT = "targets_to_label.csv"
OUT_XLSX = "targets_to_label.xlsx"

RESOLVED = {"attributive", "predicative", "substantive"}

# Small English words the aligner often links by accident
ENGLISH_STOP = {"the", "a", "an", "of", "to", "in", "and", "with", "his", "her",
                "their", "my", "your", "its", "that", "this", "these", "those"}

# Pronoun-like and quantity adjectives ("this", "other", "all", "my", "many") to skip
SKIP_ADJ = {
    "οὗτος", "ἐκεῖνος", "ὅδε", "αὐτός", "ἄλλος", "πᾶς", "ἅπας", "σύμπας",
    "ἕκαστος", "ἀμφότερος", "ὅσος", "τόσος", "τοσοῦτος", "οἷος", "τοῖος",
    "τοιοῦτος", "ὁποῖος", "ἐμός", "σός", "ἡμέτερος", "ὑμέτερος", "σφέτερος",
    "σφός", "ἑός", "ὅς", "πολύς", "ἀλλήλων", "ἕτερος",
}


def english_for_each_greek_word(sections_dir):
    gloss = defaultdict(list)
    for path in glob.glob(os.path.join(sections_dir, "**", "*.jsonl"), recursive=True):
        with open(path, encoding="utf-8") as f:
            for line in f:
                sec = json.loads(line)
                eng = sec["english_tokens"]
                g_to_e = defaultdict(list)
                for g, e in sec["links"]:
                    g_to_e[g].append(eng[e])
                for gi, keys in enumerate(sec.get("greek_tb") or []):
                    for key in (keys or "").split(","):  
                        if key and g_to_e.get(gi):
                            gloss[key] += g_to_e[gi]
    return gloss


def write_xlsx(rows, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Targets"
    cols = list(rows[0].keys())
    widths = {"rank": 6, "target_lemma": 16, "count": 7, "cum_share": 10, "pos": 5,
              "genders": 18, "english": 34, "top_adjectives": 34,
              "substantive_share": 11, "label": 8, "god": 6}
    font, bold = Font(name="Arial", size=11), Font(name="Arial", size=11, bold=True)
    fill_in = PatternFill("solid", start_color="FFF2CC")
    header_fill = PatternFill("solid", start_color="D9E1F2")

    ws.append(cols)
    for r in rows:
        ws.append([r[c] for c in cols])
    for i, c in enumerate(cols, 1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = widths.get(c, 12)
        head = ws.cell(row=1, column=i)
        head.font, head.fill = bold, header_fill
        head.alignment = Alignment(horizontal="center", wrap_text=True)
        for cell in ws[letter][1:]:
            cell.font = font
            if c in ("label", "god"):
                cell.fill = fill_in
                cell.alignment = Alignment(horizontal="center")
            if c == "cum_share":
                cell.number_format = "0%"
    ws.freeze_panes = "C2"         
    ws.auto_filter.ref = ws.dimensions

    n = len(rows) + 1
    label_col = get_column_letter(cols.index("label") + 1)
    god_col = get_column_letter(cols.index("god") + 1)
    dv_label = DataValidation(type="list", formula1='"M,F,P,G,N,?"', allow_blank=True)
    dv_god = DataValidation(type="list", formula1='"y"', allow_blank=True)
    ws.add_data_validation(dv_label)
    ws.add_data_validation(dv_god)
    dv_label.add(f"{label_col}2:{label_col}{n}")
    dv_god.add(f"{god_col}2:{god_col}{n}")

    legend = wb.create_sheet("How to label")
    legend.column_dimensions["A"].width = 10
    legend.column_dimensions["B"].width = 70
    lines = [
        ("Fill in the yellow columns (label, god) on the Targets sheet.", ""),
        ("", ""),
        ("label", "meaning"),
        ("M", "a male person (e.g. Ὀδυσσεύς)"),
        ("F", "a female person (e.g. Ἀθήνη)"),
        ("P", "a word for people whose gender varies; use each row's grammatical gender (e.g. ἄνθρωπος)"),
        ("G", "generic or mixed people, not a specific gender (e.g. ἄνθρωπος 'people', λαός 'the people')"),
        ("N", "not a person (e.g. ἔγχος 'spear', ναῦς 'ship')"),
        ("?", "unsure, or a pronoun pointing to different people each time (ὅς, ἐκεῖνος)"),
        ("", ""),
        ("god", "y if a god or goddess (e.g. Ἀθήνη: label F, god y); otherwise leave blank"),
    ]
    for a, b in lines:
        legend.append([a, b])
    for row in legend.iter_rows():
        for cell in row:
            cell.font = font
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in (legend["A1"], legend["A3"], legend["B3"], legend["A11"]):
        cell.font = bold
    wb.save(path)


def main():
    gloss = english_for_each_greek_word(SECTIONS_DIR)

    count = Counter()
    pos = defaultdict(Counter)
    gender = defaultdict(Counter)
    english = defaultdict(Counter)
    adjs = defaultdict(Counter)
    methods = defaultdict(Counter)

    with open(ADJ_CSV, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["target_method"] in RESOLVED and r["lemma"] not in SKIP_ADJ]

    for r in rows:
        t = r["target_lemma"]
        count[t] += 1
        pos[t][r["target_pos"]] += 1
        gender[t][r["target_gender"] or "?"] += 1
        adjs[t][r["lemma"]] += 1
        methods[t][r["target_method"]] += 1
        for w in gloss.get(r["target_key"], []):
            if w.lower() not in ENGLISH_STOP:
                english[t][w.lower()] += 1

    total = sum(count.values())
    cum = 0
    out_rows = []
    for rank, (t, n) in enumerate(count.most_common(), 1):
        cum += n
        fmt = lambda c, k=3: " ".join(f"{w}:{m}" for w, m in c.most_common(k))
        out_rows.append({
            "rank": rank,
            "target_lemma": t,
            "count": n,
            "cum_share": round(cum / total, 3),
            "pos": pos[t].most_common(1)[0][0],
            "genders": fmt(gender[t]),
            "english": fmt(english[t], 4),
            "top_adjectives": fmt(adjs[t]),
            "substantive_share": round(methods[t]["substantive"] / n, 2),
            "label": "",   
            "god": "",    
        })

    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:  
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)

    print(f"{len(rows)} resolved adjective rows, {len(out_rows)} distinct target words")
    for share in (0.5, 0.7, 0.8, 0.9):
        k = next(r["rank"] for r in out_rows if r["cum_share"] >= share)
        print(f"  labeling the top {k:>4} targets covers {share:.0%} of rows")
    write_xlsx(out_rows, OUT_XLSX)
    print(f"wrote {OUT} and {OUT_XLSX}")


if __name__ == "__main__":
    main()