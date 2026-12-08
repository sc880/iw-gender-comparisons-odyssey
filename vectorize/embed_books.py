"""
Whole-text embedding comparison of Odyssey translations.

Reads books.csv from prep_texts.py (translator, book, version, n_words, text) and,
for each method x version (clean / normalized):
  1. builds one vector per book (5 translators x 24 books = 120 vectors)
  2. computes the 120 x 120 cosine-distance matrix
  3. summarizes it (see "Outputs")

Methods
  tfidf  scikit-learn TF-IDF (English stop words removed, sublinear tf)
  glove  mean of pretrained GloVe word vectors (stop words removed) via gensim
  sbert  sentence-transformers: book split into ~200-word passages,
         each passage embedded, passage vectors averaged (weighted by length)

Usage
  python embed_books.py books.csv results/                     # all three methods
  python embed_books.py books.csv results/ --methods tfidf     # quick run
  pip install scikit-learn scipy pandas matplotlib gensim sentence-transformers

Outputs (in out_dir)
  embeddings/<method>_<version>.npy  vectors (rows in the order of index.csv) - cached;
                                     delete to recompute
  index.csv                          translator, book for each row
  distances/<method>_<version>.csv   120 x 120 cosine distances
  pair_summary.csv     per translator pair: mean/sd same-book distance, and two
                       sanity checks (see below)
  nearest_neighbor.csv per method/version: share of books whose nearest neighbour is
                       the same translator (style) vs the same book (content)
  distinctiveness.csv  per translator and book: mean distance to the other four
                       translators' version of the same book
  wilcoxon.csv         paired (by book) Wilcoxon tests on distinctiveness between
                       every pair of translators, Holm-corrected within method/version
  glove_oov.csv        share of non-stop-word tokens GloVe didn't know, per book
  figures/mds_<method>.png      MDS maps, clean vs normalized side by side
  figures/heatmap_<method>.png  mean same-book distance between translators

Sanity checks in pair_summary.csv
  top1_match           for each book of A, is B's *same* book its nearest B book?
                       (averaged over both directions; 1.0 = content always wins)
  content_beats_style  share of books where d(A_b, B_b) is smaller than A_b's mean
                       distance to A's own other books
"""

import argparse
import itertools
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_distances

TRANSLATORS = ["butler", "murray", "pope", "cowper", "bryant"]
FORM = {"butler": "prose", "murray": "prose", "pope": "verse", "cowper": "verse", "bryant": "verse"}
VERSIONS = ["clean", "normalized"]
WORD_RE = re.compile(r"[a-z]+")


# --------------------------------------------------------------------------
# Embedding methods: each takes a list of 120 texts and returns a (120, d) array
# --------------------------------------------------------------------------

def embed_tfidf(texts, args):
    vec = TfidfVectorizer(lowercase=True, stop_words="english", sublinear_tf=True,
                          min_df=2, token_pattern=r"(?u)\b[a-zA-Z]{2,}\b")
    return vec.fit_transform(texts).toarray()


def load_glove(name):
    import gensim.downloader as api
    print(f"  loading GloVe '{name}' (first run downloads it)...", flush=True)
    return api.load(name)


def embed_glove(texts, args, oov_rows=None, meta=None, version=None):
    kv = args.glove_model
    out = []
    for i, txt in enumerate(texts):
        toks = [w for w in WORD_RE.findall(txt.lower()) if w not in ENGLISH_STOP_WORDS]
        known = [w for w in toks if w in kv.key_to_index]
        out.append(np.mean([kv[w] for w in known], axis=0))
        if oov_rows is not None:
            oov_rows.append({"version": version, "translator": meta[i][0], "book": meta[i][1],
                             "tokens": len(toks), "oov_share": 1 - len(known) / max(len(toks), 1)})
    return np.vstack(out)


def load_sbert(name, device):
    from sentence_transformers import SentenceTransformer
    print(f"  loading sentence model '{name}' on {device}...", flush=True)
    return SentenceTransformer(name, device=device)


def chunk_words(text, size):
    words = text.split()
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]


def embed_sbert(texts, args):
    model = args.sbert_model
    out = []
    for i, txt in enumerate(texts, 1):
        chunks = chunk_words(txt, args.chunk_words)
        vecs = model.encode(chunks, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        weights = np.array([len(c.split()) for c in chunks], float)  # short last chunk counts less
        v = np.average(vecs, axis=0, weights=weights)
        out.append(v / np.linalg.norm(v))
        if i % 20 == 0:
            print(f"    {i}/{len(texts)} books", flush=True)
    return np.vstack(out)


# --------------------------------------------------------------------------
# Analysis of one 120 x 120 distance matrix
# --------------------------------------------------------------------------

def holm(pvals):
    order = np.argsort(pvals)
    adj, running = np.empty(len(pvals)), 0.0
    for rank, idx in enumerate(order):
        running = max(running, (len(pvals) - rank) * pvals[idx])
        adj[idx] = min(running, 1.0)
    return adj


def analyze(D, meta, method, version):
    pos = {m: i for i, m in enumerate(meta)}           # (translator, book) -> row
    books = sorted({b for _, b in meta})
    tag = {"method": method, "version": version}

    def d(a, b, x, y):
        return D[pos[(a, x)], pos[(b, y)]]

    # translator pairs
    pair_rows = []
    for a, b in itertools.combinations(TRANSLATORS, 2):
        same = np.array([d(a, b, k, k) for k in books])
        top1 = []
        for x, y in ((a, b), (b, a)):
            for k in books:
                nearest = min(books, key=lambda j: d(x, y, k, j))
                top1.append(nearest == k)
        beats = []
        for k in books:
            own_a = np.mean([d(a, a, k, j) for j in books if j != k])
            beats.append(d(a, b, k, k) < own_a)
        pair_rows.append({**tag, "translator_a": a, "translator_b": b,
                          "same_form": FORM[a] == FORM[b],
                          "mean_same_book_dist": same.mean(), "sd_same_book_dist": same.std(ddof=1),
                          "top1_match": np.mean(top1), "content_beats_style": np.mean(beats)})

    # nearest neighbour of each book among all other 119
    nn = {"same_translator": 0, "same_book": 0, "neither": 0}
    for i, (t, k) in enumerate(meta):
        row = D[i].copy()
        row[i] = np.inf
        t2, k2 = meta[int(np.argmin(row))]
        nn["same_translator" if t2 == t else "same_book" if k2 == k else "neither"] += 1
    nn_row = {**tag, **{key: v / len(meta) for key, v in nn.items()}}

    # distinctiveness: each translator's distance to the other four, same book
    dist_rows, distinct = [], {}
    for t in TRANSLATORS:
        vals = np.array([np.mean([d(t, o, k, k) for o in TRANSLATORS if o != t]) for k in books])
        distinct[t] = vals
        dist_rows += [{**tag, "translator": t, "book": k, "mean_dist_to_others": v}
                      for k, v in zip(books, vals)]

    # paired Wilcoxon on distinctiveness, Holm-corrected within this method/version
    w_rows = []
    for a, b in itertools.combinations(TRANSLATORS, 2):
        stat, p = wilcoxon(distinct[a], distinct[b])
        w_rows.append({**tag, "translator_a": a, "translator_b": b,
                       "median_diff_a_minus_b": float(np.median(distinct[a] - distinct[b])),
                       "statistic": stat, "p": p})
    for r, p_adj in zip(w_rows, holm(np.array([r["p"] for r in w_rows]))):
        r["p_holm"] = p_adj

    return pair_rows, nn_row, dist_rows, w_rows


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------

INK, INK_2, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
FORM_COLOR = {"prose": "#257de0", "verse": "#f47230"}  # categorical slots 1-2
MARKER = {"butler": "o", "murray": "s", "pope": "^", "cowper": "D", "bryant": "v"}
BLUES = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]


def mds_2d(D):
    from sklearn.manifold import MDS
    try:   # scikit-learn >= 1.8
        mds = MDS(n_components=2, metric="precomputed", n_init=4, init="random", random_state=0)
    except TypeError:
        mds = MDS(n_components=2, dissimilarity="precomputed", n_init=4, random_state=0)
    return mds.fit_transform(D)


def style_axes(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=8)
    ax.grid(color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def plot_mds(Ds, meta, method, out):
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.2))
    for ax, version in zip(axes, VERSIONS):
        xy = mds_2d(Ds[version])
        style_axes(ax)
        for t in TRANSLATORS:
            idx = [i for i, (tt, _) in enumerate(meta) if tt == t]
            ax.scatter(xy[idx, 0], xy[idx, 1], s=42, marker=MARKER[t], c=FORM_COLOR[FORM[t]],
                       edgecolors="white", linewidths=0.8, zorder=3)
            cx, cy = xy[idx].mean(axis=0)
            ax.annotate(t.capitalize(), (cx, cy), color=INK, fontsize=9, fontweight="bold",
                        ha="center", va="center", zorder=4,
                        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
        ax.set_title(version, color=INK, fontsize=10, loc="left")
        ax.set_xticks([]); ax.set_yticks([])
    handles = [Line2D([], [], marker=MARKER[t], ls="", markersize=7, markerfacecolor=FORM_COLOR[FORM[t]],
                      markeredgecolor="white", label=f"{t.capitalize()} ({FORM[t]})") for t in TRANSLATORS]
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=False, fontsize=8, labelcolor=INK)
    fig.suptitle(f"{method}: MDS of 120 books (one point per translator x book; labels at each translator's centre)",
                 color=INK, fontsize=11, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0.06, 1, 0.95))
    fig.savefig(out, dpi=200)
    plt.close(fig)


def plot_heatmap(pair_df, method, out):
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("blues", BLUES)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4))
    sub = pair_df[pair_df.method == method]
    # scale to the observed range (shared by both panels) so differences are visible
    vmin, vmax = sub.mean_same_book_dist.min(), sub.mean_same_book_dist.max()
    for ax, version in zip(axes, VERSIONS):
        M = np.full((5, 5), np.nan)
        for r in sub[sub.version == version].itertuples():
            i, j = TRANSLATORS.index(r.translator_a), TRANSLATORS.index(r.translator_b)
            M[i, j] = M[j, i] = r.mean_same_book_dist
        im = ax.imshow(M, cmap=cmap, vmin=vmin, vmax=vmax)
        labels = [t.capitalize() for t in TRANSLATORS]
        ax.set_xticks(range(5), labels, fontsize=8, color=INK)
        ax.set_yticks(range(5), labels, fontsize=8, color=INK)
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        for i in range(5):
            for j in range(5):
                if i != j:
                    v = M[i, j]
                    ax.text(j, i, f"{v:.3f}", ha="center", va="center", fontsize=8,
                            color="white" if (v - vmin) > 0.55 * (vmax - vmin) else INK)
        ax.set_title(version, color=INK, fontsize=10, loc="left")
    cb = fig.colorbar(im, ax=axes, shrink=0.8)
    cb.ax.tick_params(labelsize=7, colors=INK_2)
    cb.outline.set_visible(False)
    cb.set_label("mean cosine distance, same book", color=INK_2, fontsize=8)
    fig.suptitle(f"{method}: how far apart each pair of translators is (mean over 24 books)",
                 color=INK, fontsize=11, x=0.01, ha="left")
    fig.savefig(out, dpi=200, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("books_csv")
    p.add_argument("out_dir")
    p.add_argument("--methods", default="tfidf,glove,sbert")
    p.add_argument("--glove", default="glove-wiki-gigaword-300")
    p.add_argument("--sbert", default="all-mpnet-base-v2")
    p.add_argument("--chunk-words", type=int, default=200)
    p.add_argument("--device", default="cpu",
                   help="device for the sentence model: cpu (default), mps (Apple GPU), cuda")
    p.add_argument("--no-figures", action="store_true")
    args = p.parse_args()

    df = pd.read_csv(args.books_csv)
    df = df[df.translator.isin(TRANSLATORS)].sort_values(["translator", "book"],
                                                         key=lambda s: s.map(TRANSLATORS.index) if s.name == "translator" else s)
    out = Path(args.out_dir)
    for sub in ("embeddings", "distances", "figures"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    meta = [(r.translator, int(r.book)) for r in df[df.version == "clean"].itertuples()]
    assert len(meta) == 120, f"expected 120 books per version, found {len(meta)}"
    pd.DataFrame(meta, columns=["translator", "book"]).to_csv(out / "index.csv", index=False)
    labels = [f"{t}_{b:02d}" for t, b in meta]

    methods = [m.strip() for m in args.methods.split(",") if m.strip()]
    embedders = {"tfidf": embed_tfidf, "glove": embed_glove, "sbert": embed_sbert}
    pair_rows, nn_rows, dist_rows, w_rows, oov_rows = [], [], [], [], []

    for method in methods:
        print(f"[{method}]", flush=True)
        Ds = {}
        for version in VERSIONS:
            sub = df[df.version == version]
            assert [(r.translator, int(r.book)) for r in sub.itertuples()] == meta
            cache = out / "embeddings" / f"{method}_{version}.npy"
            if cache.exists():
                X = np.load(cache)
            else:
                if method == "glove" and not hasattr(args, "glove_model"):
                    args.glove_model = load_glove(args.glove)
                if method == "sbert" and not hasattr(args, "sbert_model"):
                    args.sbert_model = load_sbert(args.sbert, args.device)
                print(f"  embedding {version}...", flush=True)
                if method == "glove":
                    X = embed_glove(sub.text.tolist(), args, oov_rows, meta, version)
                else:
                    X = embedders[method](sub.text.tolist(), args)
                np.save(cache, X)
            D = cosine_distances(X)
            np.fill_diagonal(D, 0.0)
            Ds[version] = D
            pd.DataFrame(D, index=labels, columns=labels).to_csv(out / "distances" / f"{method}_{version}.csv")
            pr, nn, dr, wr = analyze(D, meta, method, version)
            pair_rows += pr; nn_rows.append(nn); dist_rows += dr; w_rows += wr

        if not args.no_figures:
            plot_mds(Ds, meta, method, out / "figures" / f"mds_{method}.png")
            plot_heatmap(pd.DataFrame(pair_rows), method, out / "figures" / f"heatmap_{method}.png")

    pd.DataFrame(pair_rows).to_csv(out / "pair_summary.csv", index=False)
    pd.DataFrame(nn_rows).to_csv(out / "nearest_neighbor.csv", index=False)
    pd.DataFrame(dist_rows).to_csv(out / "distinctiveness.csv", index=False)
    pd.DataFrame(w_rows).to_csv(out / "wilcoxon.csv", index=False)
    if oov_rows:
        pd.DataFrame(oov_rows).to_csv(out / "glove_oov.csv", index=False)

    print("\nnearest neighbour (share of 120 books):")
    print(pd.DataFrame(nn_rows).round(3).to_string(index=False))
    print(f"\nwrote results to {out}")


if __name__ == "__main__":
    main()
