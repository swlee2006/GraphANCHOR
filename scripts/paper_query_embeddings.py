"""Export only paper-seed embeddings on the server for offline textbook retrieval."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def save_queries(path, seeds, vectors, model):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ValueError(f"Refusing to overwrite query embeddings: {path}")
    array = np.asarray(vectors, dtype=np.float32)
    if array.ndim != 2 or len(array) != len(seeds) or not np.isfinite(array).all():
        raise ValueError("Invalid query embeddings")
    if np.any(np.linalg.norm(array, axis=1) == 0):
        raise ValueError("Zero query embeddings")
    np.savez_compressed(path, seed_ids=np.asarray([s["seed_id"] for s in seeds]),
                        text_sha256=np.asarray([text_hash(s["text"]) for s in seeds]),
                        models=np.asarray([model] * len(seeds)), embeddings=array)


def load_queries(path, seeds, model):
    with np.load(path, allow_pickle=False) as archive:
        if archive["seed_ids"].tolist() != [s["seed_id"] for s in seeds]:
            raise ValueError("Query cache seed IDs do not match")
        if archive["text_sha256"].tolist() != [text_hash(s["text"]) for s in seeds]:
            raise ValueError("Query cache seed text hashes do not match")
        if archive["models"].tolist() != [model] * len(seeds):
            raise ValueError("Query cache embedding model does not match")
        vectors = archive["embeddings"].copy()
    if vectors.ndim != 2 or len(vectors) != len(seeds) or not np.isfinite(vectors).all():
        raise ValueError("Invalid query cache matrix")
    return vectors


def main():
    from openai import OpenAI
    from retrieve_textbook_scope import embed_batches
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seeds", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--model", default="BAAI/bge-m3")
    a = p.parse_args()
    seeds = json.loads(a.seeds.read_text(encoding="utf-8"))["seeds"]
    if a.output.exists():
        load_queries(a.output, seeds, a.model)
        print(f"Validated existing query cache: {a.output}")
        return
    if not seeds or a.output.suffix != ".npz":
        raise ValueError("Non-empty seeds and .npz output required")
    vectors = embed_batches(OpenAI(), a.model, [s["text"] for s in seeds], 16, 3)
    save_queries(a.output, seeds, vectors, a.model)
    print(f"Saved {len(seeds)} seed embeddings: {a.output}")


if __name__ == "__main__":
    main()
