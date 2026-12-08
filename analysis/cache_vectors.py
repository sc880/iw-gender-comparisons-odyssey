"""
load fastText model and save vectors for the words in flat_table.csv

Reads:  flat_table.csv     
        cc.en.300.bin      (fastText English model)
Writes: word_vectors.csv   one row per word: word, in_vocab, then 300 numbers
Prints: per translator, the share of rendering words fastText had to guess
        from word pieces (in_vocab = 0) and which words those were

"""

import csv
import sys
import time
from collections import defaultdict

from gensim.models.fasttext import load_facebook_vectors

MODEL = sys.argv[1] if len(sys.argv) > 1 else "cc.en.300.bin"
TABLE = "flat_table.csv"
OUT = "word_vectors.csv"


def main():
    with open(TABLE, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    by_translator = defaultdict(list)  # translator -> every word used, with repeats
    for r in rows:
        for w in r["rendering"].replace("-", " ").split():
            by_translator[r["translator"]].append(w)
    words = sorted({w for ws in by_translator.values() for w in ws})
    print(f"{len(words)} distinct words in {TABLE}")

    t = time.time()
    print(f"loading {MODEL} (a few minutes)...", flush=True)
    kv = load_facebook_vectors(MODEL)
    print(f"loaded in {time.time() - t:.0f}s")

    known = {}
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["word", "in_vocab"] + [f"d{i}" for i in range(kv.vector_size)])
        for w in words:
            known[w] = w in kv.key_to_index  # False: vector guessed from word pieces
            out.writerow([w, int(known[w])] + [f"{x:.5f}" for x in kv[w]])

    print(f"\nwords fastText had to guess from word pieces (not in its vocabulary):")
    print(f"  {'translator':<11}{'words used':>11}{'guessed':>9}   which")
    for n, ws in by_translator.items():
        guessed = [w for w in ws if not known[w]]
        share = len(guessed) / len(ws) if ws else 0
        print(f"  {n:<11}{len(ws):>11}{len(guessed):>5} ({share:.0%})   "
              + ", ".join(sorted(set(guessed))))
    print(f"\nwrote {OUT}: {len(words)} words")


if __name__ == "__main__":
    main()
