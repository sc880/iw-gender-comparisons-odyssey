"""
Build spreadsheet for hand-checking for Bryant, Cowper, and Pope.

Uses the sections written by bridge_align.py. That matching is reliable to
within about one Murray section (5 Greek lines) but can lag where the
translator expands, so each passage covers the matched lines plus CONTEXT
lines on each side (and at least one section each side). Lines matched to the
Greek line's own section are marked with "»".

Run from the main project folder:
    python make_translator_checklist.py --template murray/checklist.xlsx \
        --sections pope/align_out --out pope/checklist.xlsx
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

from pipeline.bridge_align import stem
from make_checklist import write_xlsx

MARGIN = 1   
CONTEXT = 10  
SEARCH = 40   


def spell(w):
    """Greek-style spellings in the notes (Telemakhos, Alkinoos, Eumaios) ->
    the Latin-style ones older translators use (Telemachus, Alcinous, Eumaeus)."""
    w = w.lower().replace("kh", "ch").replace("k", "c").replace("ai", "ae")
    return re.sub(r"os$", "us", w)


def name_key(w):
    return stem(spell(w))


TITLES = {
    "Penelope": ["queen"], "Menelaos": ["Atrides", "Spartan", "king", "monarch"],
    "Agamemnon": ["Atrides"], "Odysseus": ["Laertes", "Ithacus"],
    "Telemakhos": ["prince", "youth"], "Athena": ["goddess", "Minerva", "Pallas"],
    "Calypso": ["nymph", "goddess"], "Circe": ["goddess"], "Nausicaa": ["princess", "maid"],
    "Arete": ["queen"], "Alkinoos": ["king", "monarch"], "Helen": ["queen"],
}


def who(notes):
    """("Penelope", "Penelope") from "wise; Penelope"; (text, None) if no name."""
    parts = [p.strip() for p in str(notes or "").split(";")[1:] if p.strip()]
    if not parts:
        return None, None
    m = re.match(r"([A-Z][a-z]+)", parts[0])
    return parts[0], (m.group(1) if m else None)


def load_sections(folder):
    books = {}
    for f in Path(folder).glob("book*_sections.jsonl"):
        secs = [json.loads(l) for l in f.open(encoding="utf-8")]
        if secs:
            books[secs[0]["book"]] = secs
    return books


def words_of(line):
    return {name_key(w) for w in re.findall(r"[A-Za-z]+", line)}


def passage(secs, line_no, keys=None):
    """The translator's lines around the Greek line, core lines marked.
    With keys (the person's name and titles), returns (text, status): if the
    person isn't in the passage but is within SEARCH lines, the passage is
    extended to reach them. status is "named", "extended" or "not found"."""
    j = next((k for k, s in enumerate(secs) if s["start"] <= line_no <= s["end"]), None)
    if j is None:
        return "", None
    text = {}  
    for s in secs:
        for n, t in zip(s["lines"], s["english"].split(" / ") if s["english"] else []):
            text[n] = t
    if not text:
        return "", None
    core = set(secs[j]["lines"])
    if core:
        lo, hi = min(core), max(core)
    else:  
        nxt = next((secs[k]["lines"][0] for k in range(j, len(secs)) if secs[k]["lines"]),
                   max(text))
        lo = hi = nxt
    near = [n for k in range(max(0, j - MARGIN), min(len(secs), j + MARGIN + 1))
            for n in secs[k]["lines"]]
    lo = max(min(text), min([lo - CONTEXT] + near))
    hi = min(max(text), max([hi + CONTEXT] + near))

    status = None
    if keys:
        hit = lambda n: n in text and keys & words_of(text[n])
        if any(hit(n) for n in range(lo, hi + 1)):
            status = "named"
        else:
            outside = [n for n in range(max(min(text), lo - SEARCH), min(max(text), hi + SEARCH) + 1)
                       if (n < lo or n > hi) and hit(n)]
            if outside:
                n = min(outside, key=lambda x: min(abs(x - lo), abs(x - hi)))
                lo, hi = max(min(text), min(lo, n - 3)), min(max(text), max(hi, n + 3))
                status = "extended"
            else:
                status = "not found"
    out = [("» " if n in core else "   ") + text[n] for n in range(lo, hi + 1) if n in text]
    return f"[lines {lo}-{hi} of the book]\n" + "\n".join(out), status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True, help="an existing checklist.xlsx")
    ap.add_argument("--sections", required=True, help="folder from bridge_align.py")
    ap.add_argument("--out", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if os.path.exists(args.out) and not args.force:
        sys.exit(f"{args.out} already exists and may contain your checks; not overwriting.\n"
                 f"Rename it, or rerun with --force to replace it.")

    ws = load_workbook(args.template, read_only=True)["Check"]
    it = ws.iter_rows(values_only=True)
    header = [str(h) for h in next(it)]
    rows = [{k: ("" if v is None else v) for k, v in zip(header, vals)} for vals in it]
    books = load_sections(args.sections)

    kept, missing = [], Counter()
    named = defaultdict(Counter) 
    for r in rows:
        book = int(r["book"])
        if book not in books:
            missing[book] += 1
            continue
        line_no = int(str(r["cite"]).split(".")[1])
        person, name = who(r["notes"])
        keys = ({name_key(name)} | {name_key(t) for t in TITLES.get(name, [])}) if name else None
        text, status = passage(books[book], line_no, keys)
        if status:
            named[book][status] += 1
            note = {"named": "named in passage",
                    "extended": f"named a little further away; passage extended to include it",
                    "not found": "NOT named nearby: read the passage carefully"}[status]
            text = f"[describes: {person}; {note}]\n" + text
        elif person and text:
            text = f"[describes: {person}]\n" + text
        r["butler_section"] = text
        r["check"] = r["notes"] = r["english_span"] = r["aligned"] = ""
        kept.append(r)

    write_xlsx(kept, args.out)
    print(f"wrote {args.out}: {len(kept)} of {len(rows)} rows "
          f"(books {', '.join(map(str, sorted(books)))})")
    if not named:
        print("no 'who' notes in the template (expected notes like 'wise; Penelope'), so the "
              "named-in-passage check was skipped. Use the Murray checklist with notes as --template.")
    if named:
        print("rows describing a named person: is the person named (or titled) in the passage?")
        print(f"  {'book':<6}{'named':>7}{'extended':>10}{'not found':>11}")
        tot = Counter()
        for b in sorted(named):
            c = named[b]
            tot.update(c)
            print(f"  {b:<6}{c['named']:>7}{c['extended']:>10}{c['not found']:>11}")
        n = sum(tot.values())
        print(f"  {'all':<6}{tot['named']:>7}{tot['extended']:>10}{tot['not found']:>11}"
              f"   ({(tot['named'] + tot['extended']) / n:.0%} named after extending)")
    if missing:
        print("not included yet (no translation for these books): "
              + ", ".join(f"book {b} ({n} rows)" for b, n in sorted(missing.items())))


if __name__ == "__main__":
    main()