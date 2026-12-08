"""
Build one row per Greek adjective token, joining the treebank
with the Ugarit/Butler alignment sections.

Output: adj_instances.csv

Assumes diag_out/lemmatized/ with book/start/end, greek_tokens, english_tokens, 
links ([greek_idx, english_idx] pairs), and greek_tb ("sentenceid:wordid", parallel
to greek_tokens).
"""

import csv
import glob
import json
import os
import xml.etree.ElementTree as ET
from collections import defaultdict

TREEBANK = "../og_greek_treebank.xml"
SECTIONS_DIR = "diag_out/lemmatized" 
OUT = "adj_instances.csv"

GENDER = {"m": "masc", "f": "fem", "n": "neut", "c": "common"}
NUMBER = {"s": "sg", "p": "pl", "d": "dual"}
CASE = {"n": "nom", "g": "gen", "d": "dat", "a": "acc", "v": "voc"}

PASS_THROUGH_REL = {"COORD", "APOS", "AuxX", "AuxY", "AuxG"}
EPITHET_PARTICIPLES = {"πέπνυμαι"}


def is_adjective(w):
    p = (w.get("postag") or "").ljust(9, "-")
    return p[0] == "a" or (p[0] == "v" and p[4] == "p"
                           and w.get("lemma") in EPITHET_PARTICIPLES)


ATTRIBUTIVE = {"ATR", "APOS"}
PREDICATIVE = {"PNOM", "ATV", "AtvV", "OCOMP"}


def morph(postag):
    p = (postag or "").ljust(9, "-")
    return {
        "pos": p[0],
        "number": NUMBER.get(p[2], ""),
        "gender": GENDER.get(p[6], ""),
        "case": CASE.get(p[7], ""),
    }


def base_rel(rel):
    return (rel or "").split("_")[0]


def load_treebank(path):
    """Returns {"sentid:wordid": word_attrs} and {sentid: {wordid: word_attrs}}."""
    by_key, by_sent = {}, defaultdict(dict)
    for sent in ET.parse(path).getroot().iter("sentence"):
        sid = sent.get("id")
        for w in sent.iter("word"):
            d = dict(w.attrib)
            d["sent"] = sid
            by_sent[sid][d["id"]] = d
            by_key[f"{sid}:{d['id']}"] = d
    return by_key, by_sent


def is_pass_through(w):
    return (
        w.get("artificial")
        or w.get("relation") in PASS_THROUGH_REL
        or (w.get("postag") or "").startswith(("c", "u"))
    )


def climb(word, sent_words, max_steps=10):
    """Follow head pointers past coordinators/punctuation/elliptic nodes."""
    cur = sent_words.get(word.get("head"))
    for _ in range(max_steps):
        if cur is None or not is_pass_through(cur):
            return cur
        cur = sent_words.get(cur.get("head"))
    return cur


def find_subject_or_object(verb, sent_words, rel):
    """For predicative adjectives: PNOM/ATV usually describe the SBJ; AtvV/OCOMP the OBJ."""
    want = ["OBJ", "SBJ"] if rel in {"AtvV", "OCOMP"} else ["SBJ", "OBJ"]
    kids = [w for w in sent_words.values() if w.get("head") == verb["id"]]
    for target_rel in want:
        for k in kids:
            if base_rel(k.get("relation")) == target_rel and not k.get("artificial"):
                return k
    return None


def resolve_target(adj, sent_words):
    """
    Decide what the adjective describes. Returns (target_word_or_None, method).
      attributive : modifies a noun/pronoun via ATR
      predicative : PNOM/ATV etc., target = subject/object of the verb
      substantive : adjective used as a noun (SBJ/OBJ/etc.), target = itself
      unresolved  : couldn't find one (implied subject, odd parse...)
    """
    rel = base_rel(adj.get("relation"))
    head = climb(adj, sent_words)

    if rel in ATTRIBUTIVE and head is not None:
        # Stacked adjectives (adj -> adj -> noun): keep climbing to the noun.
        steps = 0
        while head is not None and (head.get("postag") or "").startswith("a") \
                and base_rel(head.get("relation")) in ATTRIBUTIVE and steps < 5:
            head = climb(head, sent_words)
            steps += 1
        if head is not None and (head.get("postag") or "")[:1] in {"n", "p", "a"}:
            return head, "attributive"

    if rel in PREDICATIVE and head is not None:
        head_pos = (head.get("postag") or "")[:1]
        # AGDT often attaches ATV straight to the noun/pronoun it describes.
        if head_pos in {"n", "p", "a"}:
            return head, "predicative"
        if head_pos == "v":
            tgt = find_subject_or_object(head, sent_words, rel)
            return (tgt, "predicative") if tgt is not None else (None, "predicative_implied")

    if rel in {"SBJ", "OBJ", "ExD", "ADV"}:
        return adj, "substantive"

    return None, "unresolved"


def load_sections(root):
    files = glob.glob(os.path.join(root, "**", "*.json"), recursive=True) + \
            glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True)
    for f in sorted(files):
        with open(f, encoding="utf-8") as fh:
            if f.endswith(".jsonl"):
                for line in fh:
                    if line.strip():
                        yield json.loads(line)
            else:
                data = json.load(fh)
                yield from (data if isinstance(data, list) else [data])


def main():
    tb, tb_sents = load_treebank(TREEBANK)
    rows, seen = [], set()

    for sec in load_sections(SECTIONS_DIR):
        g_to_e = defaultdict(list)
        for g, e in sec["links"]:
            g_to_e[g].append(e)
        eng = sec["english_tokens"]

        for gi, key in enumerate(sec["greek_tb"]):
            w = tb.get(key)
            if w is None or not is_adjective(w):
                continue
            seen.add(key)
            sent_words = tb_sents[w["sent"]]
            tgt, method = resolve_target(w, sent_words)
            m, tm = morph(w.get("postag")), morph(tgt.get("postag") if tgt else "")
            e_idx = sorted(g_to_e.get(gi, []))

            rows.append({
                "book": sec["book"], "start": sec["start"], "end": sec["end"],
                "cite": (w.get("cite") or "").rsplit(":", 1)[-1],
                "greek_idx": gi, "tb_key": key,
                "form": w.get("form"), "lemma": w.get("lemma"), "postag": w.get("postag"),
                "relation": w.get("relation"),
                "adj_gender": m["gender"], "adj_case": m["case"], "adj_number": m["number"],
                "target_method": method,
                "target_key": f"{tgt['sent']}:{tgt['id']}" if tgt else "",
                "target_form": tgt.get("form", "") if tgt else "",
                "target_lemma": tgt.get("lemma", "") if tgt else "",
                "target_pos": tm["pos"], "target_gender": tm["gender"],
                "aligned": bool(e_idx),
                "english_idx": " ".join(map(str, e_idx)),
                "english_span": " ".join(eng[i] for i in e_idx),
            })

    fields = list(rows[0].keys()) if rows else []
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=fields)
        wr.writeheader()
        wr.writerows(rows)

    # Sanity checks
    tb_adjs = {k for k, w in tb.items() if is_adjective(w)}
    n = len(rows)
    print(f"{n} adjective rows written to {OUT}")
    print(f"treebank adjectives never seen in sections: {len(tb_adjs - seen)} of {len(tb_adjs)}")
    if n:
        by_method = defaultdict(int)
        for r in rows:
            by_method[r["target_method"]] += 1
        print("target_method:", dict(by_method))
        print(f"aligned rate: {sum(r['aligned'] for r in rows) / n:.3f}")


if __name__ == "__main__":
    main()