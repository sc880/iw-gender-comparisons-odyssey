"""
Cleaned, flat table of every translator's rendering of the
same Greek adjective uses. Reads the hand-checked checklists and keeps the shared set.

One row per Greek use per translator:
  translator, row_id, book, cite       which translator, which Greek use
  lemma, meaning, form, group          the Greek adjective and its quality group
  character, character_note, gender    who it describes 
  check                                K (kept) or D (dropped)
  rendering_raw                        the word from the notes, as written 
  rendering                            cleaned: lowercase, elisions expanded, function words
                                       removed; empty if dropped
  n_words                              number of words in rendering
  meaning_changed, transferred,        flags from the notes (1 = yes)
  title_substituted
  dropped                              1 if D, so dropped uses stay separate from kept ones

Writes flat_table.csv 
"""

import csv
import re
import sys
from collections import Counter

from analysis.side_by_side import FILES, load, name_of

OUT = "flat_table.csv"

FUNCTION_WORDS = {
    "a", "an", "the", "of", "and", "or", "to", "in", "on", "with", "by", "for", "from",
    "at", "as", "o", "oh", "his", "her", "their", "its", "my", "our", "your", "thy",
    "thine", "thou", "that", "who", "whom", "which", "is", "was", "be", "so",
}

ELISIONS = {"o'er": "over", "e'er": "ever", "ne'er": "never", "e'en": "even",
            "heav'n": "heaven", "heav'nly": "heavenly", "pow'r": "power"}


def clean(raw):
    """'Of Many Wiles' -> 'many wiles'; "favour'd" -> 'favoured'."""
    w = raw.lower().strip().strip("\"'“”‘’.,;:!?()")
    w = re.sub(r"\s+", " ", w)
    words = []
    for t in w.split(" "):
        t = ELISIONS.get(t, t)
        t = re.sub(r"(\w)'d$", r"\1ed", t)       
        t = t.strip("\"'“”‘’.,;:!?()")
        if t:
            words.append(t)
    content = [t for t in words if t not in FUNCTION_WORDS]
    return " ".join(content or words) 


def parts(notes):
    return [p.strip() for p in str(notes or "").split(";")]


def who(*rs):
    """Who the adjective describes: the first checklist that says, in the order given."""
    for r in rs:
        p = parts(r["notes"])
        if len(p) > 1 and p[1]:
            return p[1]
    return ""


def split_character(text):
    """'Odysseus (father)' -> ('Odysseus', 'father')."""
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", text)
    return (m.group(1), m.group(2)) if m else (text, "")


def main():
    files = sys.argv[1:] if len(sys.argv) >= 3 else FILES
    names = [name_of(f) for f in files]
    T = [load(f) for f in files]
    keys = [k for k in sorted(set.intersection(*(set(t) for t in T)))
            if all(t[k]["check"] in ("K", "D") for t in T)]

    other_sense = [k for k in keys if any("different sense" in t[k]["notes"] for t in T)]
    keys = [k for k in keys if k not in other_sense]
    print(f"{len(keys)} Greek uses checked in all {len(names)} checklists "
          f"({', '.join(names)}); left out {len(other_sense)} with a different sense: "
          + ", ".join(f"{k[1]} {T[0][k]['lemma']}" for k in other_sense) + "\n")

    rows = []
    for k in keys:
        character, note = split_character(who(*reversed([t[k] for t in T])))
        for n, t in zip(names, T):
            r = t[k]
            raw = parts(r["notes"])[0] if r["check"] == "K" else ""
            notes = r["notes"].lower()
            rendering = clean(raw) if raw else ""
            rows.append({
                "translator": n, "row_id": r.get("row_id", ""), "book": r["book"],
                "cite": r["cite"], "lemma": r["lemma"], "meaning": r.get("meaning", ""),
                "form": r["form"], "group": r["group"], "character": character,
                "character_note": note, "gender": r["gender"], "check": r["check"],
                "rendering_raw": raw, "rendering": rendering,
                "n_words": len(rendering.split()) if rendering else 0,
                "meaning_changed": int("meaning changed" in notes),
                "transferred": int("transferred" in notes),
                "title_substituted": int("title substituted" in notes),
                "dropped": int(r["check"] == "D"),
            })

    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"  {'translator':<11}{'kept':>6}{'dropped':>9}{'multi-word':>12}{'distinct':>10}"
          f"   most common renderings")
    for n in names:
        rs = [r for r in rows if r["translator"] == n]
        kept = [r for r in rs if not r["dropped"]]
        c = Counter(r["rendering"] for r in kept)
        print(f"  {n:<11}{len(kept):>6}{len(rs) - len(kept):>9}"
              f"{sum(r['n_words'] > 1 for r in kept):>12}{len(c):>10}   "
              + ", ".join(f"{w} {x}" for w, x in c.most_common(4)))
    changed = [(r["rendering_raw"], r["rendering"]) for r in rows
               if r["rendering"] and r["rendering"] != r["rendering_raw"].lower()]
    if changed:
        print("\ncleaning changed these renderings (check they look right):")
        for raw, new in sorted(set(changed)):
            print(f"  {raw!r:<34} -> {new!r}")
    print(f"\nwrote {OUT}: {len(rows)} rows ({len(keys)} uses x {len(names)} translators)")


if __name__ == "__main__":
    main()
