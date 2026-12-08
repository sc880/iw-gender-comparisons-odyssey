"""
Run BookNLP on each text from prepare_texts.py.

Writes booknlp_out/<translator>/<translator>.book, .tokens, .entities, ...
"""

import sys
import time
from pathlib import Path

import torch
from booknlp.booknlp import BookNLP

TEXTS, OUT = Path("texts"), Path("booknlp_out")

_load_state_dict = torch.nn.Module.load_state_dict


def _load_without_position_ids(self, state_dict, *args, **kwargs):
    state_dict = {k: v for k, v in state_dict.items() if not k.endswith("embeddings.position_ids")}
    return _load_state_dict(self, state_dict, *args, **kwargs)


torch.nn.Module.load_state_dict = _load_without_position_ids


def main():
    names = sys.argv[1:] or sorted(p.stem for p in TEXTS.glob("*.txt"))
    nlp = BookNLP("en", {"pipeline": "entity,quote,supersense,event,coref", "model": "small"})
    for name in names:
        t = time.time()
        out = OUT / name
        out.mkdir(parents=True, exist_ok=True)
        print(f"running BookNLP on {name}...", flush=True)
        nlp.process(str(TEXTS / f"{name}.txt"), str(out), name)
        print(f"  done in {(time.time() - t) / 60:.1f} min -> {out}")


if __name__ == "__main__":
    main()
