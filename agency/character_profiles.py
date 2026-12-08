"""
Reads booknlp_out, name_map.csv, agency_power.csv, and cluster_overrides.csv   

Steps:
  1. Map BookNLP groups mentions into clusters. A cluster becomes a
     character if its names are in name_map.csv.
    
  2. Turns the verbs BookNLP found with the character as subject, 
     as dictionary forms with their book. 
     
  3. Looks up each verb in the lexicon: high (agency_pos),
     neutral (agency_equal) or low (agency_neg). COVERAGE = share of verbs
     the lexicon has.
     
  4. Per character and translator, finds share of
     scored verbs that are high agency, and share low. 95% intervals by
     resampling whole sentences 1,000 times.

Writes: verbs.csv, char_adjectives.csv, agency_summary.csv, verbs_check.csv
"""

import argparse
import ast
import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

OUT = Path("booknlp_out")
MAIN = ["Odysseus", "Penelope", "Telemachus", "Athena"]
SHOW_UNMAPPED = 12   
BOOTSTRAP = 1000
CHECK_SAMPLE = 30
rng = np.random.default_rng(1)


def books(spec):
    """"1-3,16" -> {1, 2, 3, 16}"""
    out = set()
    for part in str(spec).split(","):
        if "-" in part:
            lo, hi = part.split("-")
            out.update(range(int(lo), int(hi) + 1))
        elif part.strip():
            out.add(int(part))
    return out


# Titles used instead of names, and the books where each one means that
# character. Outside these books the title is someone else (or several people)
# and its verbs are left out. Edit freely; say what you used in the write-up.
ODYSSEUS_BOOKS = "5-8,13-14,16-23"   # not 1-4 (Nestor, Menelaus), 9-12 (he narrates),
                                     # 15 (Telemachus, Theoclymenus), 24 (the dead, Laertes)
TITLES = {
    "queen": ("Penelope", books("1-2,16-23")),        # 4 Helen, 6-8 Arete, 15 Helen
    "fair lady": ("Penelope", books("1,16-23")),      # Murray's "the fair lady"
    "prince": ("Telemachus", books("1-4,15-23")),     # 7-8 Alcinous' sons, 11 the dead
    "chief": ("Odysseus", books(ODYSSEUS_BOOKS)),
    "hero": ("Odysseus", books(ODYSSEUS_BOOKS)),
    "stranger": ("Odysseus", books("6-8,13-14,16-21")),  # 1 Athena, 15 Theoclymenus
    "king": ("Odysseus", books("16-23")),             # elsewhere Alcinous, Menelaus, Nestor
    "goddess": ("Athena", books("1-3,6-8,13,15-16,20,22-24")),  # 4 Eidothea, 5 Calypso, 10/12 Circe
    # "My mother", "thy mother": who it means depends on who is speaking, so it
    # is used only in the Ithaca books, where it is nearly always Telemachus
    # speaking of Penelope (3-4 and 11 give Anticleia, 15 Eumaeus' mother).
    # "Son" and "wife" were tried and dropped: a hand check found "his son"
    # clusters full of Odysseus's verbs, and "wife" added only 12 verbs.
    "mother": ("Penelope", books("1-2,16-23")),
}
KIN = {"mother"}
FIRST_SECOND = {"i", "me", "my", "we", "us", "thou", "thee", "ye", "you", "myself", "thyself"}
# Verbs that introduce a speech ("Telemachus replied", "thus began Ulysses").
# The lexicon scores them unevenly (reply = low, answer = neutral, speak = high),
# so a translator's habit of writing "replied" rather than "spoke" would move the
# score without changing what the character does. They are left out of the
# agency tables and counted separately.
SPEECH_TAGS = {"say", "speak", "spake", "reply", "answer", "rejoin", "respond", "address",
               "exclaim", "ask", "bespeak", "bespake", "utter", "cry", "shout", "call"}
SPEECH_IF_THUS = {"return", "begin", "resume", "rejoin", "make"}   # "thus returned", "answer made"


def is_speech_tag(tok, i, lemma):
    if lemma in SPEECH_TAGS:
        return True
    near = {tok.lemma.get(j) for j in tok.dependents.get(i, [])}
    return lemma in SPEECH_IF_THUS and bool(near & {"thus", "answer", "reply", "so"})


PRONOUNS = {"he", "she", "him", "her", "it", "they", "them", "himself", "herself", "who", "that", "which"}


def subject_kind(subject, names, who):
    """'name' (Ulysses, the queen: a name or title OF THIS CHARACTER),
    'pronoun' (he, she), 'implied' (no subject word of its own: "he rose AND
    WENT"), 'other name' (someone else's name: BookNLP linked the wrong
    person) or 'other' (any other word: "loud rang the beaker")."""
    words = subject.split()
    if not words:
        return "implied"
    if any(names.get(plain(w)) == who or TITLES.get(w, ("",))[0] == who for w in words):
        return "name"
    if any(plain(w) in names for w in words):
        return "other name"
    return "pronoun" if all(w in PRONOUNS for w in words) else "other"


# ---------- inputs ----------

def read_tsv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def plain(name):
    """Alcinoüs -> alcinous, Eumæus -> eumaeus, Circè -> circe: the same key
    whatever accents an edition uses."""
    name = name.lower().replace("æ", "ae").replace("œ", "oe")
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))


def load_name_map(path="name_map.csv"):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return ({plain(r["name"]): r["character"] for r in rows},
            {r["character"]: r["gender"] for r in rows})


def load_overrides(path="cluster_overrides.csv"):
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8-sig") as f:
        return {(r["translator"].lower(), str(r["cluster_id"])):
                (r["character"], books(r["books"]) if r.get("books") else None)
                for r in csv.DictReader(f)}


def load_lexicon(path):
    """verb -> pos / equal / neg. Entries are stored in more than one form
    (abandons, abandon) so BookNLP's dictionary forms match."""
    lex = {}
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            v, a = r["verb"].strip().lower(), r["agency"].strip().lower()
            if not a:  # a few verbs have a power label but no agency label
                continue
            label = "pos" if "pos" in a else "neg" if "neg" in a else "equal"
            forms = {v}
            if v.endswith("ies"):
                forms.add(v[:-3] + "y")                  # carries -> carry
            elif v.endswith("es"):
                forms.update({v[:-1], v[:-2]})           # seizes -> seize, goes -> go
            elif v.endswith("s") and not v.endswith("ss"):
                forms.add(v[:-1])                        # strikes -> strike
            for form in forms:
                lex.setdefault(form, label)
    return lex


class Tokens:
    """Every word with its grammar. Books come from the 'BOOK 5.' lines that
    prepare_texts.py puts at the start of each book."""

    def __init__(self, path):
        rows = read_tsv(path)
        self.lemma, self.sent, self.book, self.word = {}, {}, {}, {}
        self.pos, self.fine, self.dep, self.head = {}, {}, {}, {}
        self.subjects = defaultdict(list)   # verb id -> its subject words
        self.subject_ids = defaultdict(list)  # verb id -> its subject token ids
        self.dependents = defaultdict(list)  # head id -> ids that depend on it
        self.sent_words = defaultdict(list)
        book = 0
        for k, r in enumerate(rows):
            i = int(r["token_ID_within_document"])
            if r["word"] == "BOOK" and k + 1 < len(rows) and rows[k + 1]["word"].isdigit():
                book = int(rows[k + 1]["word"])
            self.lemma[i], self.word[i] = r["lemma"].lower(), r["word"]
            self.sent[i], self.book[i] = int(r["sentence_ID"]), book
            self.pos[i], self.fine[i] = r["POS_tag"], r["fine_POS_tag"]
            self.dep[i], self.head[i] = r["dependency_relation"], int(r["syntactic_head_ID"])
            if r["dependency_relation"].startswith("nsubj"):
                self.subjects[self.head[i]].append(r["word"].lower())
                self.subject_ids[self.head[i]].append(i)
            self.dependents[self.head[i]].append(i)
            self.sent_words[self.sent[i]].append(r["word"])

    def person(self, i):
        """'3' if the verb's subject is a name, title or he/she; '1/2' if I, we,
        thou, you; 'none' if no subject is found. Verbs joined by 'and' share
        the first verb's subject."""
        for _ in range(4):
            subj = self.subjects.get(i)
            if subj:
                return "1/2" if any(w in FIRST_SECOND for w in subj) else "3"
            if self.dep.get(i) != "conj" or self.head.get(i) == i:
                return "none"
            i = self.head[i]
        return "none"

    def subject_tokens(self, i):
        """Token ids of the verb's subject (following 'and' back to the first verb)."""
        for _ in range(4):
            if self.subject_ids.get(i):
                return self.subject_ids[i]
            if self.dep.get(i) != "conj" or self.head.get(i) == i:
                return []
            i = self.head[i]
        return []

    def sentence(self, i):
        return " ".join(self.sent_words[self.sent[i]])


def load_quotes(path):
    """Set of token ids that are inside a quotation."""
    inside = set()
    if Path(path).exists():
        for r in read_tsv(path):
            inside.update(range(int(r["quote_start"]), int(r["quote_end"]) + 1))
    return inside


# ---------- mapping clusters to characters ----------

def title_of(text):
    """'The queen' -> 'queen'; 'the fair lady' -> 'fair lady'."""
    words = re.findall(r"[a-z]+", plain(text))
    while words and words[0] in ("the", "a", "an", "o", "his", "her", "thy", "my", "our", "your"):
        words = words[1:]
    return " ".join(words)


def map_clusters(book, translator, names, overrides):
    """cluster id -> (character, set of books or None for all books).
    Also returns MIXED clusters: ones where BookNLP merged two named people
    (Bryant has one cluster with "Eumaeus" 38 times and "Penelope" 35 times).
    In those, a verb or epithet is kept only when its own mention names the
    person ("Penelope wept"), and goes to that person; "he"/"she" are dropped."""
    mapped, unmapped, mixed = {}, [], set()
    for ch in book["characters"]:
        cid = str(ch["id"])
        ms = ch.get("mentions", {})
        votes = Counter()
        for m in ms.get("proper", []):                 # any name in a proper mention
            for w in re.findall(r"[a-z]+", plain(m["n"])):
                if w in names:
                    votes[names[w]] += m["c"]
                    break
        for m in ms.get("common", []):                 # "the great Ulysses": name as head
            words = re.findall(r"[a-z]+", plain(m["n"]))
            if words and words[-1] in names:
                votes[names[words[-1]]] += m["c"]
        if (translator, cid) in overrides:
            mapped[cid] = overrides[(translator, cid)]
        elif votes:
            mapped[cid] = (votes.most_common(1)[0][0], None)
            top = votes.most_common(2)
            if len(top) == 2 and top[1][1] >= max(5, 0.25 * top[0][1]):
                mixed.add(cid)
        else:
            common = sorted(ms.get("common", []), key=lambda m: -m["c"])
            title = title_of(common[0]["n"]) if common else ""
            if title in TITLES:
                mapped[cid] = TITLES[title]
            else:
                unmapped.append(ch)
    return mapped, unmapped, mixed


def name_in(text, names):
    """The character named in a mention's text, if any ("the sage Penelope")."""
    for w in re.findall(r"[a-z]+", plain(text)):
        if w in names:
            return names[w]
    return None


def mention_at(path):
    """token id -> (cluster id, mention text), the smallest mention covering it."""
    out = {}
    for r in sorted(read_tsv(path), key=lambda r: int(r["start_token"]) - int(r["end_token"])):
        for i in range(int(r["start_token"]), int(r["end_token"]) + 1):
            out[i] = (r["COREF"], r["text"])
    return out


def describe(ch):
    ms = ch.get("mentions", {})
    parts = []
    for kind in ("proper", "common", "pronoun"):
        top = sorted(ms.get(kind, []), key=lambda m: -m["c"])[:3]
        if top:
            parts.append(", ".join(f"{m['n']} {m['c']}" for m in top))
    return " | ".join(parts)


# ---------- epithets ----------

NOT_EPITHETS = {"spake", "meantime", "more", "such", "yea", "own", "other", "same", "last",
                "many", "much", "few", "whole", "entire", "very", "like", "due",
                "thou", "thee", "thine", "would", "know"}   # archaic words tagged as adjectives


def load_epithet_words(path="kept_both.py"):
    """The English words from the hand-checked adjective study (CATEGORY in
    kept_both.py), minus titles. The parser often mistags old-fashioned
    adjectives in verse ("the sage Penelope": "sage" comes out as a noun),
    so a word on this list counts as an epithet before a name whatever its tag."""
    if not Path(path).exists():
        return set()
    for node in ast.parse(Path(path).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "CATEGORY":
            return {w for w, cat in ast.literal_eval(node.value).items() if cat != "role/title"}
    return set()


EPITHET_WORDS = load_epithet_words()
STOP_LEFT = {"DET", "PRON", "PUNCT", "ADP", "CCONJ", "SCONJ", "AUX", "PART"}


def before_name(start, end, tok, names):
    """Words just before the name or title at the end of a mention, read
    leftward until a word like 'the', 'his', 'of' or a comma: in "the sage
    queen Penelope" -> sage, queen. Hyphenated words come back joined."""
    last = end
    while last >= start and not (plain(tok.word[last]) in names or title_of(tok.word[last]) in TITLES):
        last -= 1
    out, i = [], last - 1
    while i >= start and (tok.word[i] == "-" or tok.pos.get(i) not in STOP_LEFT):
        if tok.word[i] != "-":
            word = tok.word[i].lower()
            j = i
            while tok.word.get(j - 1) == "-" and j - 2 >= start:
                word = tok.word[j - 2].lower() + "-" + word
                j -= 2
            out.append((i, word))
            i = j
        i -= 1
    return out


def epithets(path, mapped, tok, names, mixed=()):
    """(cluster id, token id, word) for adjectives describing a mention of a
    mapped character: "the chaste queen", "sage Penelope", "Telemachus, the
    prudent". Only adjectives that modify the mention's main word (or a name
    or title joined to it) count, so "the son of great-hearted Achilles" gives
    nothing to the son. Hyphenated words are joined: "blue-eyed"."""
    out = []
    for r in read_tsv(path):
        cid = r["COREF"]
        if cid not in mapped or r["prop"] not in ("PROP", "NOM"):
            continue
        start, end = int(r["start_token"]), int(r["end_token"])
        who, allowed = mapped[cid]
        if cid in mixed:
            who = name_in(r["text"], names)
            if not who:
                continue
        if allowed is not None and tok.book.get(start) not in allowed:
            continue
        span = range(start, end + 1)
        roots = [i for i in span if not start <= tok.head.get(i, i) <= end or tok.head.get(i) == i]
        if not roots:
            continue
        heads = {roots[0]} | {i for i in span if tok.head.get(i) == roots[0]
                              and tok.dep.get(i) in ("compound", "appos", "flat")}
        if tok.head.get(roots[0]) != roots[0] and tok.dep.get(roots[0]) in ("compound", "appos"):
            heads.add(tok.head[roots[0]])       # "queen" in "the sage queen Penelope"
        found = {}
        for i in sorted({i for h in heads for i in tok.dependents.get(h, [])}):
            if (tok.pos.get(i) != "ADJ" or not tok.fine.get(i, "").startswith("JJ")
                    or tok.dep.get(i) not in ("amod", "appos", "acomp")):
                continue
            word = tok.word[i].lower()
            if tok.word.get(i - 1) == "-" and i - 2 in tok.word:
                word = tok.word[i - 2].lower() + "-" + word     # blue - eyed -> blue-eyed
            found[i] = word
        for i, word in before_name(start, end, tok, names):   # "the sage Penelope"
            if word in EPITHET_WORDS or (tok.pos.get(i) == "ADJ" and tok.fine.get(i, "").startswith("JJ")):
                found.setdefault(i, word)
        for i, word in sorted(found.items()):
            lemma = word if "-" in word else tok.lemma.get(i, word)
            if ({word, lemma} & NOT_EPITHETS or plain(word) in names or word in TITLES
                    or word in ("majesty", "lady", "lord") or not re.fullmatch(r"[a-zæœ\-]+", plain(word))):
                continue
            out.append((who, i, word))
    return out


# ---------- statistics ----------

def share_ci(rows, label):
    """Share of scored verbs with this agency label, with a 95% interval from
    resampling whole sentences."""
    scored = [r for r in rows if r["agency"]]
    if not scored:
        return None, None, None
    by_sent = defaultdict(list)
    for r in scored:
        by_sent[r["sentence"]].append(r["agency"] == label)
    sents = list(by_sent.values())
    point = sum(map(sum, sents)) / len(scored)
    sims = []
    for _ in range(BOOTSTRAP):
        pick = [sents[i] for i in rng.integers(0, len(sents), len(sents))]
        n = sum(map(len, pick))
        sims.append(sum(map(sum, pick)) / n)
    lo, hi = np.percentile(sims, [2.5, 97.5])
    return point, lo, hi


def fmt(p, lo, hi):
    return "-" if p is None else f"{p:.0%} [{lo:.0%}-{hi:.0%}]"


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("translators", nargs="*")
    ap.add_argument("--lexicon", default="agency_power.csv")
    ap.add_argument("--all-verbs", action="store_true",
                    help="main tables from every verb, not just third-person ones")
    ap.add_argument("--named-only", action="store_true",
                    help="main tables from verbs whose subject is a name or title only "
                         "(the most accurate ones; a robustness check)")
    args = ap.parse_args()

    names, gender = load_name_map()
    overrides = load_overrides()
    lex = load_lexicon(args.lexicon)
    translators = args.translators or sorted(p.name for p in OUT.iterdir() if p.is_dir())

    verbs, adjs, check = [], [], []
    for t in translators:
        folder = OUT / t
        book = json.loads((folder / f"{t}.book").read_text(encoding="utf-8"))
        tok = Tokens(folder / f"{t}.tokens")
        quotes = load_quotes(folder / f"{t}.quotes")
        mapped, unmapped, mixed = map_clusters(book, t.lower(), names, overrides)
        mentions = mention_at(folder / f"{t}.entities")
        titled = {cid for cid, (who, bks) in mapped.items() if bks is not None}

        for ch in book["characters"]:
            cid = str(ch["id"])
            if cid not in mapped:
                continue
            who, allowed = mapped[cid]
            for item in ch.get("agent", []):
                i = item["i"]
                b = tok.book.get(i, 0)
                if allowed is not None and b not in allowed:
                    continue
                if cid in mixed:                 # keep only "Penelope wept", for Penelope
                    named = [name_in(mentions[j][1], names) for j in tok.subject_tokens(i)
                             if mentions.get(j, ("",))[0] == cid]
                    named = [n for n in named if n]
                    if not named:
                        continue
                    who = named[0]
                else:
                    who = mapped[cid][0]
                lemma = re.sub(r"[^a-z\-]", "", tok.lemma.get(i, item["w"].lower())) or item["w"].lower()
                verbs.append({"translator": t, "character": who, "gender": gender.get(who, ""),
                              "cluster": cid, "by_title": int(cid in titled), "book": b,
                              "sentence": tok.sent.get(i, -1), "token": i, "word": item["w"],
                              "lemma": lemma, "person": tok.person(i),
                              "subject": " ".join(tok.subjects.get(i, [])),
                              "subject_kind": subject_kind(" ".join(tok.subjects.get(i, [])), names, who),
                              "speech": int(i in quotes), "speech_tag": int(is_speech_tag(tok, i, lemma)),
                              "agency": lex.get(lemma, "")})
        for who, i, word in epithets(folder / f"{t}.entities", mapped, tok, names, mixed):
            adjs.append({"translator": t, "character": who, "gender": gender.get(who, ""),
                         "book": tok.book.get(i, 0), "word": word,
                         "lemma": word if "-" in word else tok.lemma[i],
                         "sentence_text": tok.sentence(i)})

        tv = [v for v in verbs if v["translator"] == t]
        third = [v for v in tv if v["person"] == "3"]
        print(f"== {t}: {len(mapped)} clusters mapped to {len({w for w, _ in mapped.values()})} "
              f"characters ({len(titled)} by title, {len(mixed)} mixed); {len(tv)} agent verbs, {len(third)} with a "
              f"third-person subject; lexicon covers {sum(bool(v['agency']) for v in tv) / max(1, len(tv)):.0%}")
        for c in MAIN:
            cv = [v for v in tv if v["character"] == c]
            print(f"   {c:<11} {len(cv):>5} verbs, {sum(v['person'] == '3' for v in cv):>4} third-person, "
                  f"{sum(v['by_title'] for v in cv):>4} through a title")
        big = sorted(unmapped, key=lambda c: -c.get("count", 0))[:SHOW_UNMAPPED]
        if big:
            print("   biggest clusters still unmapped (add to cluster_overrides.csv if a main character):")
            for ch in big:
                print(f"     id {ch['id']:<6} {ch.get('count', 0):>5} mentions   {describe(ch)}")
        print()

        main_third = [v for v in third if v["character"] in MAIN]
        for k in rng.choice(len(main_third), size=min(CHECK_SAMPLE, len(main_third)), replace=False):
            v = main_third[k]
            check.append({"translator": t, "character": v["character"], "book": v["book"],
                          "verb": v["word"], "subject": v["subject"],
                          "sentence": tok.sentence(v["token"]),
                          "verb right? (y/n)": "", "character right? (y/n)": ""})

    # step 6: main tables
    use = verbs if args.all_verbs else [v for v in verbs if v["person"] == "3"]
    scope = "all agent verbs" if args.all_verbs else "third-person subjects only"
    if args.named_only:
        use = [v for v in use if v["subject_kind"] == "name"]
        scope = "subject is the character's own name or title"
    tags = sum(v["speech_tag"] for v in use)
    use = [v for v in use if not v["speech_tag"]]
    scope += f"; {tags} speech-introducing verbs (replied, spoke) left out"
    summary = []
    print(f"AGENCY BY CHARACTER ({scope}; share of lexicon-scored verbs, 95% interval)")
    print(f"  {'character':<12}{'translator':<11}{'verbs':>6}{'scored':>7}   {'high agency':<20}"
          f"{'low agency':<20}{'high - low':>10}")
    for c in MAIN:
        for t in translators:
            rs = [v for v in use if v["character"] == c and v["translator"] == t]
            if not rs:
                continue
            row = {"character": c, "translator": t, "verbs": len(rs),
                   "scored": sum(bool(v["agency"]) for v in rs)}
            for label, want in (("high", "pos"), ("low", "neg")):
                p, lo, hi = share_ci(rs, want)
                row[label], row[label + "_lo"], row[label + "_hi"] = (
                    (round(p, 3), round(lo, 3), round(hi, 3)) if p is not None else ("", "", ""))
                row[label + "_text"] = fmt(p, lo, hi)
            row["high_minus_low"] = round(row["high"] - row["low"], 3) if row["high"] != "" else ""
            summary.append(row)
            diff = f"{row['high_minus_low']:+.2f}" if row["high_minus_low"] != "" else "-"
            print(f"  {c:<12}{t:<11}{row['verbs']:>6}{row['scored']:>7}   {row['high_text']:<20}"
                  f"{row['low_text']:<20}{diff:>10}")
        print()

    print(f"AGENCY BY GENDER (all mapped characters; {scope})")
    for t in translators:
        cells = []
        for g in ("male", "female"):
            rs = [v for v in use if v["translator"] == t and v["gender"] == g]
            cells.append(f"{g} {fmt(*share_ci(rs, 'pos'))} of {sum(bool(v['agency']) for v in rs)}")
            row = {"character": "all men" if g == "male" else "all women", "translator": t,
                   "verbs": len(rs), "scored": sum(bool(v["agency"]) for v in rs)}
            for label, want in (("high", "pos"), ("low", "neg")):
                p, lo, hi = share_ci(rs, want)
                row[label], row[label + "_lo"], row[label + "_hi"] = (
                    (round(p, 3), round(lo, 3), round(hi, 3)) if p is not None else ("", "", ""))
            row["high_minus_low"] = round(row["high"] - row["low"], 3) if row["high"] != "" else ""
            summary.append(row)              # saved with the characters, for agency_report.py
        print(f"  {t:<10} high agency: " + "   ".join(cells))

    print("\nEPITHETS: ADJECTIVES ATTACHED TO EACH MAIN CHARACTER (top 10)")
    for c in MAIN:
        for t in translators:
            words = Counter(a["lemma"] for a in adjs if a["character"] == c and a["translator"] == t)
            if words:
                print(f"  {c:<12}{t:<10}{sum(words.values()):>5}   "
                      + ", ".join(f"{w} {n}" for w, n in words.most_common(10)))

    for path, rows in (("verbs.csv", verbs), ("char_adjectives.csv", adjs), ("verbs_check.csv", check)):
        if rows:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
    summary_file = ("agency_summary_named.csv" if args.named_only else
                    "agency_summary_all.csv" if args.all_verbs else "agency_summary.csv")
    if summary:
        with open(summary_file, "w", newline="", encoding="utf-8-sig") as f:
            keep = [k for k in summary[0] if not k.endswith("_text")]
            w = csv.DictWriter(f, fieldnames=keep, extrasaction="ignore")
            w.writeheader()
            w.writerows(summary)
    print(f"\nwrote verbs.csv, char_adjectives.csv, {summary_file}, and verbs_check.csv "
          f"({CHECK_SAMPLE} verbs per translator to mark right or wrong)")


if __name__ == "__main__":
    main()
