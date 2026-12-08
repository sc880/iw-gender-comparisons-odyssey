"""
Prep Odyssey translations for whole-text embedding.

Input : texts
Output: books.csv            one row per (translator, book, version)
                             version = "clean" or "normalized"
        normalization_log.csv  how many times each replacement fired, per translator

Versions
  clean       orthography only: BOM/zero-width chars removed, curly quotes
              straightened, diacritics and ligatures stripped (Antinoüs -> Antinous,
              Ægisthus -> Aegisthus), Cowper's stray "ARGUMENT" headings and Butler's
              [square brackets] removed, whitespace tidied.
  normalized  clean + Roman -> Greek names + archaic pronouns/verb forms modernized.

Usage: python prep_texts.py <texts_dir> <out_dir>
"""

import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

TRANSLATORS = ["butler", "murray", "pope", "cowper", "bryant"]

# --------------------------------------------------------------------------
# 1. Orthographic cleaning (applied to both versions)
# --------------------------------------------------------------------------

LIGATURES = {"æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe"}


def strip_diacritics(text):
    for k, v in LIGATURES.items():
        text = text.replace(k, v)
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def clean(text):
    text = text.replace("﻿", "").replace("​", "")
    text = text.replace("‘", "'").replace("’", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = strip_diacritics(text)
    text = re.sub(r"^\s*ARGUMENT\s+", "", text)  # Cowper books 20-24
    text = re.sub(r"\[([^\]]*)\]", r"\1", text)   # Butler's [inserted words]
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_books(text):
    """Return {book_number: text}. Expects headings like 'BOOK 1.' on their own line."""
    parts = re.split(r"^BOOK (\d+)\.\s*$", text, flags=re.MULTILINE)
    books = {}
    for i in range(1, len(parts), 2):
        books[int(parts[i])] = parts[i + 1].strip()
    return books


# --------------------------------------------------------------------------
# 2. Name normalization (Roman/Latinized -> Greek forms as Murray uses them)
#    Epithets and patronymics that are a translator's choice (Pallas, Phoebus,
#    Atrides, Laertiades, Cyllenian) are deliberately left alone.
# --------------------------------------------------------------------------

NAME_MAP = {
    # Roman god names -> Greek
    "Ulysses": "Odysseus",
    "Ulyssean": "Odyssean",
    "Minerva": "Athena",
    "Athene": "Athena",  # also catches Bryant's Athenè after diacritic stripping
    "Jove": "Zeus",
    "Jupiter": "Zeus",
    "Neptune": "Poseidon",
    "Mercury": "Hermes",
    "Juno": "Hera",
    "Venus": "Aphrodite",
    "Vulcan": "Hephaestus",
    "Mars": "Ares",
    "Diana": "Artemis",
    "Saturn": "Cronos",
    "Ceres": "Demeter",
    "Proserpine": "Persephone",
    "Pluto": "Hades",
    "Aurora": "Dawn",
    "Latona": "Leto",
    "Bacchus": "Dionysus",
    "Hercules": "Heracles",
    "Ajax": "Aias",
    "Argicide": "Argeiphontes",
    # spelling variants of the same name
    "Polypheme": "Polyphemus",
    "Euryclea": "Eurycleia",
    "Achaians": "Achaeans",
    "Ilium": "Ilios",
    "Ilion": "Ilios",
}
NAME_RE = re.compile(r"\b(" + "|".join(sorted(NAME_MAP, key=len, reverse=True)) + r")\b")


def normalize_names(text, log):
    def sub(m):
        log[m.group(1) + " -> " + NAME_MAP[m.group(1)]] += 1
        return NAME_MAP[m.group(1)]
    return NAME_RE.sub(sub, text)


# --------------------------------------------------------------------------
# 3. Archaic forms -> modern
# --------------------------------------------------------------------------

PHRASES = {  # applied before word-level rules
    "'tis": "it is",
    "'twas": "it was",
    "would'st": "would",
}

ALWAYS = {  # unambiguous archaic words, replaced anywhere
    "thou": "you", "thee": "you", "ye": "you", "thy": "your",
    "thyself": "yourself",
    "hast": "have", "hadst": "had", "dost": "do", "didst": "did",
    "wilt": "will", "shalt": "shall", "canst": "can",
    "couldst": "could", "couldest": "could",
    "wouldst": "would", "wouldest": "would",
    "shouldst": "should", "shouldest": "should",
    "mayst": "may", "mayest": "may", "mightst": "might", "mightest": "might",
    "wast": "were", "wert": "were",
    "hath": "has", "doth": "does",
    "doeth": "does", "goeth": "goes", "cometh": "comes",
    "keepeth": "keeps", "fitteth": "fits",
    "sayst": "say",
    "spake": "spoke", "bespake": "bespoke",
}

# 'art' and second-person '-est' verbs are only changed near 'thou'
# (so the noun "art" and superlatives like "richest" are untouched).
EST_WINDOW = 3   # words before 'thou' may sit ("thou too knowest")
ART_WINDOW = 4   # "art thou", "thou, stranger, art come"
# 'art' after these words is the noun ("with art", "Apollo's art")
ART_NOUN_PREV = {"with", "of", "by", "in", "no", "an", "the", "his", "her", "their",
                 "my", "thy", "your", "our", "its", "s", "rival", "curious", "neatest",
                 "mosaic", "poetic", "delusive", "insinuating", "direful"}

WORD_RE = re.compile(r"[A-Za-z]+")


def est_words_to_skip(texts):
    """-est words used mostly away from 'thou' are superlatives/nouns
    (fleetest, vilest, earnest, longest): never de-stem them."""
    near, away = Counter(), Counter()
    for txt in texts:
        lows = [w.lower() for w in WORD_RE.findall(txt)]
        for i, w in enumerate(lows):
            if w.endswith("est") and len(w) > 4:
                ctx = lows[max(0, i - EST_WINDOW): i] + lows[i + 1: i + 2]
                (near if "thou" in ctx else away)[w] += 1
    return {w for w in set(near) | set(away) if away[w] >= near[w]}


def match_case(src, repl):
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[0].isupper():
        return repl[0].upper() + repl[1:]
    return repl


def destem_est(word, lexicon):
    """knowest -> know, comest -> come, madest -> made, biddest -> bid, seest -> see."""
    w = word.lower()
    # '+e' first so madest -> made, carest -> care (not mad, car)
    candidates = [w[:-3] + "e", w[:-3], w[:-2]]
    if len(w) > 5 and w[-4] == w[-5]:  # doubled consonant: biddest -> bid
        candidates.append(w[:-4])
    for c in candidates:
        if len(c) >= 2 and lexicon.get(c, 0) >= 1:
            return c
    return w[:-3]  # unseen stem (quailest -> quail)


def normalize_archaic(text, lexicon, skip_est, log):
    for old, new in PHRASES.items():
        pattern = re.compile(re.escape(old) + r"\b", re.IGNORECASE)
        text, n = pattern.subn(lambda m: match_case(m.group(0).lstrip("'") or m.group(0), new), text)
        if n:
            log[f"{old} -> {new}"] += n

    tokens = list(WORD_RE.finditer(text))
    lows = [t.group(0).lower() for t in tokens]
    out, last = [], 0

    for i, tok in enumerate(tokens):
        word, low, repl = tok.group(0), lows[i], None
        prev = lows[i - 1] if i > 0 else ""
        nxt = lows[i + 1: i + 2]

        if low in ALWAYS:
            repl = ALWAYS[low]
        elif low == "thine":
            after = text[tok.end(): tok.end() + 2]
            standalone = prev in {"of", "is", "be", "are", "was", "were"} or not after[:1].isspace() \
                or not after[1:2].isalpha()
            repl = "yours" if standalone else "your"
        elif low == "art" and prev not in ART_NOUN_PREV and (
                "thou" in lows[max(0, i - ART_WINDOW): i] + nxt or prev in {"who", "that"}):
            repl = "are"
        elif (low.endswith("est") and len(low) > 4 and low not in skip_est
              and "thou" in lows[max(0, i - EST_WINDOW): i] + nxt):
            repl = destem_est(low, lexicon)

        if repl:
            log[f"{low} -> {repl}"] += 1
            out.append(text[last: tok.start()])
            out.append(match_case(word, repl))
            last = tok.end()

    out.append(text[last:])
    return "".join(out)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(texts_dir, out_dir):
    texts_dir, out_dir = Path(texts_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cleaned = {t: clean((texts_dir / f"{t}.txt").read_text(encoding="utf-8")) for t in TRANSLATORS}

    # Lexicon for de-stemming '-est' verbs: every word form in the corpus.
    lexicon = Counter(w.lower() for txt in cleaned.values() for w in WORD_RE.findall(txt))
    skip_est = est_words_to_skip(cleaned.values())

    rows, logs = [], defaultdict(Counter)
    for t in TRANSLATORS:
        books = split_books(cleaned[t])
        assert sorted(books) == list(range(1, 25)), f"{t}: found books {sorted(books)}"
        for b, txt in books.items():
            norm = normalize_archaic(normalize_names(txt, logs[t]), lexicon, skip_est, logs[t])
            for version, body in (("clean", txt), ("normalized", norm)):
                rows.append({"translator": t, "book": b, "version": version,
                             "n_words": len(WORD_RE.findall(body)), "text": body})

    with open(out_dir / "books.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["translator", "book", "version", "n_words", "text"])
        w.writeheader()
        w.writerows(rows)

    with open(out_dir / "normalization_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["translator", "replacement", "count"])
        for t in TRANSLATORS:
            for rep, n in logs[t].most_common():
                w.writerow([t, rep, n])

    print(f"wrote {len(rows)} rows to {out_dir / 'books.csv'}")
    for t in TRANSLATORS:
        print(f"  {t:7s} {sum(logs[t].values()):6d} replacements")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
