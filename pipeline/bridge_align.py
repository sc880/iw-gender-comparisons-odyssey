"""
Line up a translation that has no Greek line numbers (Pope, Cowper, Bryant) with
the Greek, using Murray as a bridge so every line inherits Murray's Greek line numbers.

How the matching works:
  - Each translation line is represented by its content words plus those of
    the lines around it (WINDOW), after mapping Latin names to Greek ones
    (Ulysses -> Odysseus, Minerva -> Athena, Jove -> Zeus, ...).
  - Each Murray section is represented by its content words, weighted so rare
    words (names, "cauldron") count more than common ones.
  - The lines are then assigned to sections in order (a translation never goes
    backwards), choosing the assignment with the most shared vocabulary, with
    a pull toward the diagonal (line 30% of the way through the book -> a
    section about 30% through) and a penalty for skipping sections.

Usage:
    python bridge_align.py --translation Odyssey_Pope.epub --murray murray/align_out \
                           --outdir align_out_pope

Inputs: a Wikisource EPUB or .html/.xhtml files.
Outputs (in --outdir):
    book{N}_sections.jsonl  Murray's Greek line ranges, each with the new
                            translation's lines ("english", "lines")
    book{N}_lines.tsv       every translation line with its Greek line range
"""

import argparse
import json
import math
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

WINDOW = 2            
POS_WEIGHT = 2.5      

POS_WEIGHTS = (0.3, 1.0, 2.5, 6.0)
SKIP_PENALTY = 0.15  

XHTML = "{http://www.w3.org/1999/xhtml}"

NAME_MAP = {
    "ulysses": "odysseus", "minerva": "athena", "pallas": "athena", "jove": "zeus",
    "jupiter": "zeus", "mercury": "hermes", "neptune": "poseidon", "juno": "hera",
    "venus": "aphrodite", "diana": "artemis", "phoebus": "apollo", "vulcan": "hephaestus",
    "mars": "ares", "saturn": "cronos", "saturnius": "cronos", "atrides": "atreus",
    "grecians": "achaeans", "grecian": "achaean", "greeks": "achaeans", "greece": "achaea",
    "argives": "achaeans", "ilion": "troy", "ilium": "troy", "euryclea": "eurycleia",
    "pisenor": "peisenor", "sol": "helios", "proserpine": "persephone",
    "aurora": "dawn", "ceres": "demeter", "latona": "leto", "hercules": "heracles",
    "ajax": "aias", "achilles": "achilles", "ocean": "oceanus", "laertiades": "laertes",
    "tydides": "tydeus", "pelides": "achilles", "atreides": "atreus",
}
SYNONYMS = {
    "suitor": "wooer", "suitors": "wooers", "bard": "minstrel", "bards": "minstrel",
    "dome": "hall", "domes": "hall", "sire": "father", "sires": "father",
    "virgin": "maid", "main": "sea", "ocean": "sea", "flood": "sea", "waves": "sea",
    "wave": "sea", "steeds": "horses", "banquet": "feast",
}

STOP = set("""
a an the and or but nor if then than so as at by for from in into of on onto to with
without within upon unto over under through about above below after before again
against all any both each few more most other some such no not only own same too very
can will just should now is are was were be been being have has had having do does
did doing would could might must shall may i me my mine myself we us our ours you your
yours he him his himself she her hers herself it its itself they them their theirs
what which who whom whose this that these those here there when where why how
thou thee thy thine ye hath doth art shalt wilt dost didst hast canst o oh thus yet
ere lo whilst while till until also even still forth one ever never every many much
let said say says spake spoke answer answered made make came come went go
""".split())


def stem(w):
    w = w.lower().replace("’", "'")
    w = re.sub(r"'d$", "ed", w)
    w = w.replace("'", "")
    w = NAME_MAP.get(w, SYNONYMS.get(w, w))
    for suf, rep in (("ies", "y"), ("ing", ""), ("eth", ""), ("est", ""), ("ed", ""),
                     ("es", ""), ("s", ""), ("ly", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: len(w) - len(suf)] + rep
    return w


def content_words(text):
    out = []
    for w in re.findall(r"[A-Za-z’']+", text):
        s = stem(w)
        if len(s) >= 3 and w.lower() not in STOP and s not in STOP:
            out.append(s)
    return out


ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_to_int(s):
    total, prev = 0, 0
    for ch in reversed(s.upper()):
        v = ROMAN[ch]
        total, prev = (total - v, prev) if v < prev else (total + v, v)
    return total


def book_number(doc):
    """Book number from the <title> or the first heading text, or None."""
    title = doc.findtext(f".//{XHTML}title") or ""
    body = " ".join("".join(doc.getroot().itertext()).split())[:3000]
    for text in (title, body):
        m = re.search(r"\bBook\s+([IVXLC]+|\d+)\b", text, re.I)
        if m:
            g = m.group(1)
            return int(g) if g.isdigit() else roman_to_int(g)
    return None


def verse_lines(doc):
    """The poem's lines, without footnote markers or Wikisource page numbers.
    Falls back to sentences of the body's paragraphs for prose translations."""
    root = doc.getroot()
    for bad in root.xpath("//*[local-name()='sup' or local-name()='style' or local-name()='script']"
                          " | //*[contains(@class,'pagenum') or contains(@class,'linenum')"
                          " or contains(@class,'mw-ref') or contains(@class,'reference')]"):
        parent, prev = bad.getparent(), bad.getprevious()
        if bad.tail:  # keep the text that followed the removed element
            if prev is not None:
                prev.tail = (prev.tail or "") + bad.tail
            else:
                parent.text = (parent.text or "") + bad.tail
        parent.remove(bad)
    for br in root.iter(f"{XHTML}br"):
        br.tail = "\n" + (br.tail or "")
    poems = root.xpath("//*[local-name()='div'][contains(@class,'poem')]")
    if not poems:  # Standard Ebooks (Bryant): lines in <p> inside a poem <section>, minus its header
        poems = root.xpath("//*[local-name()='section'][contains(@*[local-name()='type'],'z3998:poem')]"
                           "//*[local-name()='p'][not(ancestor::*[local-name()='header'])]")
    if poems:
        text = "\n".join("".join(p.itertext()) for p in poems)
        lines = [" ".join(l.split()) for l in text.split("\n") if l.strip()]
        lines = [re.sub(r"\s*\d{1,4}$", "", l)  # printed line numbers (Cowper); verse lines never end in digits
                 for l in lines]
        lines = [re.sub(r"\[\)(\w)\]", r"\1", l) for l in lines]  # "El[)a]tus": accent markup
        return [l for l in lines if l and not re.fullmatch(r"BOOK [IVXL]+\.?", l)], "verse lines"
    paras = [" ".join("".join(p.itertext()).split()) for p in root.iter(f"{XHTML}p")]
    text = " ".join(p for p in paras if len(p) > 200)  # skip headings and short notes
    sents = re.split(r"(?<=[.;!?])\s+(?=[\"“‘A-Z])", text)
    return [s for s in sents if s.strip()], "sentences (no verse found)"


def read_translation(path, forced_book=None):
    """{book: [lines]} from an EPUB, an (x)html file, or a folder of them."""
    docs = []
    p = Path(path)
    if p.suffix == ".epub":
        with zipfile.ZipFile(p) as z:
            opf_name = next(n for n in z.namelist() if n.endswith(".opf"))
            opf = etree.fromstring(z.read(opf_name))
            ns = {"o": "http://www.idpf.org/2007/opf"}
            items = {i.get("id"): i.get("href") for i in opf.iterfind(".//o:item", ns)}
            base = opf_name.rsplit("/", 1)[0] + "/" if "/" in opf_name else ""
            for ref in opf.iterfind(".//o:spine/o:itemref", ns):
                href = items[ref.get("idref")]
                if href.endswith(("xhtml", "html", "htm")):
                    docs.append((href, etree.fromstring(z.read(base + href)).getroottree()))
    else:
        files = sorted(p.glob("*.*htm*")) if p.is_dir() else [p]
        docs = [(f.name, etree.parse(str(f), etree.HTMLParser())) for f in files]

    found = []
    for name, doc in docs:
        n = forced_book or book_number(doc)
        lines, kind = verse_lines(doc)
        if n is not None and lines:
            found.append((name, n, lines, kind))
    # In a verse translation, pages without verse are title/licence pages: skip them
    if any(kind == "verse lines" for *_, kind in found):
        found = [f for f in found if f[3] == "verse lines"]
    books = defaultdict(list)
    for name, n, lines, kind in found:
        books[n] += lines
        print(f"  {name}: book {n}, {len(lines)} {kind}")
    return books


def tfidf(docs):
    df = Counter(w for d in docs for w in set(d))
    idf = {w: math.log((len(docs) + 1) / (c + 1)) + 1 for w, c in df.items()}
    return idf


def vector(words, idf):
    v = Counter(w for w in words if w in idf)
    v = {w: c * idf[w] for w, c in v.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {w: x / norm for w, x in v.items()}


def cosine(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())


def align_book(lines, sections, drop=frozenset(), pos_weight=None):
    """Assign each line to one Murray section, in order. Returns a list of
    section indices, one per line. `drop` removes words (for the held-out check)."""
    n, m = len(lines), len(sections)
    pw = POS_WEIGHT if pos_weight is None else pos_weight
    sec_words = [[w for w in content_words(s["english"]) if w not in drop] for s in sections]
    idf = tfidf(sec_words)
    sec_vec = [vector(ws, idf) for ws in sec_words]
    line_words = [[w for w in content_words(l) if w not in drop] for l in lines]
    line_vec = []
    for i in range(n):
        ctx = [w for k in range(max(0, i - WINDOW), min(n, i + WINDOW + 1)) for w in line_words[k]]
        line_vec.append(vector(ctx, idf))

    def score(i, j):
        dev = (j + 0.5) / m - (i + 0.5) / n
        return cosine(line_vec[i], sec_vec[j]) - pw * dev * dev * m

    NEG = -1e18
    dp = [score(0, j) - SKIP_PENALTY * j for j in range(m)]
    back = [[0] * m]
    for i in range(1, n):
        new, ptr = [NEG] * m, [0] * m
        best_far, best_far_j = NEG, -1  
        for j in range(m):
            if j >= 2 and dp[j - 2] + SKIP_PENALTY * (j - 2) > best_far:
                best_far, best_far_j = dp[j - 2] + SKIP_PENALTY * (j - 2), j - 2
            cands = [(dp[j], j)]
            if j >= 1:
                cands.append((dp[j - 1], j - 1))
            if best_far_j >= 0:
                cands.append((best_far - SKIP_PENALTY * (j - 1), best_far_j))
            val, arg = max(cands)
            new[j], ptr[j] = val + score(i, j), arg
        dp = new
        back.append(ptr)
    j = max(range(m), key=lambda k: dp[k] - SKIP_PENALTY * (m - 1 - k))
    path = [0] * n
    for i in range(n - 1, -1, -1):
        path[i] = j
        j = back[i][j]
    return path


NAME_RE = re.compile(r"\b[A-Z][a-z]{3,}\b")


def names_in(text):
    return {stem(w) for w in NAME_RE.findall(text)}


def name_check(lines, sections, path):
    """Share of names in the translation that appear in the assigned Murray
    section or a neighbour. Only names Murray uses somewhere in the book count."""
    murray_names = [names_in(s["english"]) for s in sections]
    known = set().union(*murray_names)
    hits = total = 0
    for i, line in enumerate(lines):
        j = path[i]
        near = set().union(*murray_names[max(0, j - 1): j + 2])
        for nm in names_in(line):
            if nm in known and nm not in STOP:
                total += 1
                hits += nm in near
    return hits, total, known


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--translation", required=True, help="EPUB, html file, or folder")
    ap.add_argument("--murray", type=Path, default=Path("murray/align_out"))
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--book", type=int, help="book number, if it can't be detected")
    args = ap.parse_args()

    print("Reading translation:")
    books = read_translation(args.translation, args.book)
    args.outdir.mkdir(parents=True, exist_ok=True)
    totals = [0, 0, 0, 0]
    for book in sorted(books):
        mpath = args.murray / f"book{book}_sections.jsonl"
        if not mpath.exists():
            print(f"book {book}: no Murray file {mpath}; skipped")
            continue
        sections = [json.loads(l) for l in mpath.open(encoding="utf-8")]
        lines = books[book]

        _, _, known = name_check(lines, sections, [0] * len(lines))
        tried = []
        for pw in POS_WEIGHTS:
            ho = align_book(lines, sections, drop=frozenset(known), pos_weight=pw)
            tried.append((name_check(lines, sections, ho)[0], pw == POS_WEIGHT, pw))
        hh, _, pw = max(tried)
        ht = name_check(lines, sections, [0] * len(lines))[1]
        path = align_book(lines, sections, pos_weight=pw)
        h, t, _ = name_check(lines, sections, path)
        diag = [min(len(sections) - 1, int((i + 0.5) / len(lines) * len(sections)))
                for i in range(len(lines))]
        dh, dt, _ = name_check(lines, sections, diag)
        empty = sum(1 for j in range(len(sections)) if j not in set(path))
        print(f"book {book}: {len(lines)} lines -> {len(sections)} Murray sections "
              f"({empty} sections got no lines)")
        print(f"  name check: {h}/{t} ({h / max(t, 1):.0%})   "
              f"matched without names: {hh}/{ht} ({hh / max(ht, 1):.0%})   "
              f"position only: {dh}/{dt} ({dh / max(dt, 1):.0%})   [position weight {pw}]")
        totals = [totals[0] + h, totals[1] + t, totals[2] + hh, totals[3] + ht]

        by_sec = defaultdict(list)
        for i, j in enumerate(path):
            by_sec[j].append(i)
        with (args.outdir / f"book{book}_sections.jsonl").open("w", encoding="utf-8") as f:
            for j, s in enumerate(sections):
                idx = by_sec.get(j, [])
                f.write(json.dumps({"book": book, "start": s["start"], "end": s["end"],
                                    "english": " / ".join(lines[i] for i in idx),
                                    "lines": [i + 1 for i in idx]},
                                   ensure_ascii=False) + "\n")
        with (args.outdir / f"book{book}_lines.tsv").open("w", encoding="utf-8") as f:
            f.write("book\tline\tgreek_start\tgreek_end\ttext\n")
            for i, line in enumerate(lines):
                s = sections[path[i]]
                f.write(f"{book}\t{i + 1}\t{s['start']}\t{s['end']}\t{line}\n")
    if totals[1]:
        print(f"\nall books: name check {totals[0]}/{totals[1]} ({totals[0] / totals[1]:.0%}); "
              f"matched without names {totals[2]}/{totals[3]} ({totals[2] / max(totals[3], 1):.0%})")
    print(f"wrote {args.outdir}/")


if __name__ == "__main__":
    main()
