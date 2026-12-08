"""
Word-align an XML version of an English translation of the Odyssey
with the original Greek text using the UGARIT grc-alignment model via SimAlign.

Setup:
    pip install lxml simalign transformers torch

Usage:
    python align_odyssey.py --butler tlg0012.tlg002.perseus-eng4.xml \
                            --greek  tlg0012.tlg002.perseus-grc2.xml --books all
    # add --dry-run to check sectioning and coverage without loading model

Outputs (in --outdir):
    book{N}_sections.jsonl  one record per section: line range, tokens, links
    book{N}_links.tsv       one row per link
"""
import argparse
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from lxml import etree

NS = {"t": "http://www.tei-c.org/ns/1.0"}
MODEL = "UGARIT/grc-alignment"
MAX_SUBWORDS = 500    # XLM-R limit is 512 including special tokens
CHUNK_SUBWORDS = 440  # target size when splitting (leaves room for one more line)

# Words keep internal elision marks (ἀλλ’, ’tis); punctuation is dropped.
WORD_RE = re.compile(r"[\w’'᾽]+")


def tokenize(text):
    return WORD_RE.findall(text)


# ---------- extraction ----------

@lru_cache(maxsize=None)
def _english_tree(path):
    """Parse once and mark up terms and line milestones."""
    tree = etree.parse(str(path))
    etree.strip_elements(tree, "{http://www.tei-c.org/ns/1.0}note", with_tail=False)
    for term in tree.iterfind(".//t:term", NS):
        term.text = f"§{term.text or ''}§"
    for m in tree.iterfind(".//t:milestone[@unit='line']", NS):
        m.tail = f" @@LINE{m.get('n')}@@ " + (m.tail or "")
    return tree


@lru_cache(maxsize=None)
def _greek_tree(path):
    return etree.parse(str(path))


def english_sections(path, book):
    """Return [(start_line, text, revision_terms)] for one book, split at
    Greek-line milestones."""
    tree = _english_tree(path)
    div = tree.find(f".//t:div[@subtype='book'][@n='{book}']", NS)
    if div is None:
        raise SystemExit(f"Book {book} not found in {path}")
    text = " ".join("".join(div.itertext()).split())
    text = re.sub(r"\[[^\]]*§[^\]]*\]", "", text)  # bracketed glosses
    text = text.replace("[", "").replace("]", "")   # English insertions
    parts = re.split(r"@@LINE(\d+)@@", text)  # parts[0] is the <head>, skipped
    sections = []
    for n, chunk in zip(parts[1::2], parts[2::2]):
        terms = re.findall(r"§([^§]*)§", chunk)
        chunk = " ".join(chunk.replace("§", "").split())
        chunk = re.sub(r"\s+([,.;:!?])", r"\1", chunk)
        # A marker can sit just before a final "." -- fold such scraps into the
        # previous section (build_pairs extends its line range automatically).
        if WORD_RE.search(chunk):
            sections.append((int(n), chunk, terms))
    return fix_milestones(sections, book)


def fix_milestones(sections, book):
    """Fold out-of-order milestones into the previous section."""
    out = []
    for i, (n, text, terms) in enumerate(sections):
        nxt = sections[i + 1][0] if i + 1 < len(sections) else None
        bad = out and (n <= out[-1][0] or (nxt is not None and out[-1][0] < nxt < n))
        if bad:
            print(f"  note: book {book}: milestone {n} out of order after "
                  f"{out[-1][0]}; merged into that section")
            prev_n, prev_text, prev_terms = out[-1]
            out[-1] = (prev_n, prev_text + " " + text, prev_terms + terms)
        else:
            out.append((n, text, terms))
    return out


def greek_lines(path, book):
    """Return {line_number: text} for one book."""
    tree = _greek_tree(path)
    div = tree.find(f".//t:div[@subtype='book'][@n='{book}']", NS)
    if div is None:
        raise SystemExit(f"Book {book} not found in {path}")
    return {
        int(l.get("n")): " ".join("".join(l.itertext()).split())
        for l in div.iterfind(".//t:l", NS)
    }


def build_pairs(sections, greek):
    """Attach Greek line ranges to english sections and check coverage."""
    last_line = max(greek)
    pairs = []
    for idx, (start, sections, terms) in enumerate(sections):
        end = sections[idx + 1][0] - 1 if idx + 1 < len(sections) else last_line
        lines = [greek[n] for n in range(start, end + 1) if n in greek]
        pairs.append({"start": start, "end": end,
                      "greek": " ".join(lines), "english": sections,
                      "revision_terms": terms, "_lines": lines})

    covered = [n for p in pairs for n in range(p["start"], p["end"] + 1)]
    missing = sorted(set(greek) - set(covered))
    dupes = len(covered) - len(set(covered))
    if missing or dupes or sections[0][0] != min(greek):
        print(f"WARNING coverage: missing={missing[:10]} dupes={dupes} "
              f"first_section_starts={sections[0][0]}")
    else:
        print(f"Coverage OK: lines {min(greek)}-{last_line} in {len(pairs)} sections")
    return pairs


# ---------- alignment ----------

def is_name(tok):
    return tok[:1].isupper()


def load_models(layer, device):
    from simalign import SentenceAligner
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    aligner = SentenceAligner(model=MODEL, token_type="word",
                              matching_methods="i", layer=layer, device=device)
    return tokenizer, aligner


def n_subwords(tokenizer, words):
    return len(tokenizer(" ".join(words))["input_ids"])


def greek_chunks(lines, tokenizer, k):
    """Group whole Greek lines into about k chunks of similar subword size."""
    sizes = [(tokenize(l), n_subwords(tokenizer, tokenize(l)) - 2) for l in lines]
    target = sum(n for _, n in sizes) / k
    chunks, cur, cur_len = [], [], 0
    for words, n in sizes:
        cur, cur_len = cur + words, cur_len + n
        if cur_len >= target and len(chunks) < k - 1:
            chunks.append(cur)
            cur, cur_len = [], 0
    if cur:
        chunks.append(cur)
    return chunks


def english_cut_points(text):
    """Positions in tokenize(text) right after a sentence or clause ends."""
    matches = list(WORD_RE.finditer(text))
    return [k + 1 for k in range(len(matches) - 1)
            if re.search(r"[.;:!?]", text[matches[k].end():matches[k + 1].start()])]


def english_cuts_for(greek_cuts, n_greek, english_text, n_english):
    """Place each English cut at the same relative position as its Greek cut,
    then snap it to the nearest sentence/clause end within 10% of the English."""
    points = english_cut_points(english_text)
    cuts, prev = [], 0
    for gc in greek_cuts:
        target = round(gc / n_greek * n_english)
        near = [x for x in points
                if abs(x - target) <= 0.1 * n_english and x > prev]
        cut = min(near, key=lambda x: abs(x - target)) if near else max(target, prev + 1)
        cuts.append(cut)
        prev = cut
    return cuts


def align_split(p, g, e, lengths, tokenizer, aligner):
    """Align an oversized section chunk by chunk: cut the Greek at line
    boundaries, cut the English at matching positions, align each pair."""
    k = max(math.ceil(n / CHUNK_SUBWORDS) for n in lengths)
    chunks = greek_chunks(p["_lines"], tokenizer, k)
    greek_cuts = [sum(len(c) for c in chunks[:i]) for i in range(1, len(chunks))]
    cuts = [0] + english_cuts_for(greek_cuts, len(g), p["english"], len(e)) + [len(e)]

    links, offset = [], 0
    for c, chunk in enumerate(chunks):
        lo, hi = cuts[c], cuts[c + 1]
        while hi > lo and n_subwords(tokenizer, e[lo:hi]) > MAX_SUBWORDS:
            lo, hi = lo + 1, hi - 1  # rare: trim an over-long slice from both ends
        if n_subwords(tokenizer, chunk) > MAX_SUBWORDS:
            return None, None
        if hi > lo:
            local = aligner.get_word_aligns(chunk, e[lo:hi])["itermax"]
            links += [(offset + i, lo + j) for i, j in local]
        offset += len(chunk)
    return sorted(links), {"chunks": len(chunks), "greek_cuts": greek_cuts,
                           "english_cuts": cuts[1:-1]}


def align(pairs, models):
    tokenizer, aligner = models
    for p in pairs:
        g, e = tokenize(p["greek"]), tokenize(p["english"])
        p["greek_tokens"], p["english_tokens"] = g, e
        lengths = [n_subwords(tokenizer, t) for t in (g, e)]
        p["subwords"] = lengths
        note = ""
        if max(lengths) > MAX_SUBWORDS:
            p["links"], p["split"] = align_split(p, g, e, lengths, tokenizer, aligner)
            if p["links"] is None:
                print(f"  SKIP {p['start']}-{p['end']}: could not split {lengths}")
                continue
            sp = p["split"]
            g_pos = " ".join(f"{c/len(g):.0%}" for c in sp["greek_cuts"])
            e_pos = " ".join(f"{c/len(e):.0%}" for c in sp["english_cuts"])
            note = f"  [split into {sp['chunks']}: Greek cut at {g_pos}, English at {e_pos}]"
        else:
            p["links"] = sorted(aligner.get_word_aligns(g, e)["itermax"])
        aligned = {i for i, _ in p["links"]}
        p["unaligned_greek"] = [w for i, w in enumerate(g) if i not in aligned]
        print(f"  {p['start']:>4}-{p['end']:<4} greek={len(g):>3} eng={len(e):>3} "
              f"aligned={len(aligned)/max(len(g),1):.0%}{note}")


def report(pairs):
    done = [p for p in pairs if p.get("links") is not None]
    g_total = sum(len(p["greek_tokens"]) for p in done)
    g_aligned = sum(len({i for i, _ in p["links"]}) for p in done)
    print(f"\nSections aligned: {len(done)}/{len(pairs)}")
    print(f"Greek tokens aligned: {g_aligned}/{g_total} ({g_aligned/max(g_total,1):.0%})")

    # Sanity check: capitalized Greek words (mostly names) should link to
    # capitalized English words. Low numbers here mean something is off.
    hits = total = 0
    for p in done:
        g, e = p["greek_tokens"], p["english_tokens"]
        targets = {}
        for i, j in p["links"]:
            targets.setdefault(i, []).append(e[j])
        for i, w in enumerate(g):
            if is_name(w) and i in targets:
                total += 1
                hits += any(is_name(t) for t in targets[i])
    if total:
        print(f"Name check: {hits}/{total} capitalized Greek words link to a "
              f"capitalized English word ({hits/total:.0%})")


def write(pairs, outdir, book):
    outdir.mkdir(parents=True, exist_ok=True)
    jsonl = outdir / f"book{book}_sections.jsonl"
    with jsonl.open("w", encoding="utf-8") as f:
        for p in pairs:
            record = {k: v for k, v in p.items() if not k.startswith("_")}
            f.write(json.dumps({"book": book, **record}, ensure_ascii=False) + "\n")
    tsv = outdir / f"book{book}_links.tsv"
    with tsv.open("w", encoding="utf-8") as f:
        f.write("book\tstart\tend\tg_idx\tgreek\te_idx\tenglish\n")
        for p in pairs:
            for i, j in p.get("links") or []:
                f.write(f"{book}\t{p['start']}\t{p['end']}\t{i}\t"
                        f"{p['greek_tokens'][i]}\t{j}\t{p['english_tokens'][j]}\n")
    print(f"Wrote {jsonl} and {tsv}")


def parse_books(spec):
    if spec == "all":
        return list(range(1, 25))
    books = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        books += range(int(a), int(b or a) + 1)
    return books


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--english", "--butler", dest="english", type=Path, required=True,
                    help="English translation XML (Butler or Murray)")
    ap.add_argument("--greek", type=Path, required=True)
    ap.add_argument("--books", default="all", help='"all", "1-6" or "1,5,9"')
    ap.add_argument("--layer", type=int, default=8, help="encoder layer for embeddings")
    ap.add_argument("--device", default="cpu", help='"cpu", or "mps" on Apple silicon')
    ap.add_argument("--outdir", type=Path, default=Path("align_out"))
    ap.add_argument("--force", action="store_true", help="redo books already written")
    ap.add_argument("--dry-run", action="store_true", help="sectioning only, no model")
    args = ap.parse_args()

    models = None if args.dry_run else load_models(args.layer, args.device)
    everything = []
    for book in parse_books(args.books):
        print(f"\n=== Book {book} ===")
        done_file = args.outdir / f"book{book}_sections.jsonl"
        if done_file.exists() and not args.force and not args.dry_run:
            print(f"Already done ({done_file}); skipping. Use --force to redo.")
            with done_file.open(encoding="utf-8") as f:
                everything += [json.loads(line) for line in f]
            continue
        pairs = build_pairs(english_sections(args.english, book),
                            greek_lines(args.greek, book))
        if args.dry_run:
            continue
        align(pairs, models)
        report(pairs)
        write(pairs, args.outdir, book)
        everything += pairs

    if everything:
        print("\n=== All books in this run ===")
        report(everything)


if __name__ == "__main__":
    main()