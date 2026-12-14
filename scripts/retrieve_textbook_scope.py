#!/usr/bin/env python3
"""Build a full-textbook retrieval index and select an auditable Base KG scope.

The script deliberately separates three stages that were previously mixed by
manual textbook excerpts:

1. Extract every usable textbook text block, preserving page and PDF-outline
   context.
2. Use a hosted embedding endpoint only to retrieve candidate blocks for a
   paper-derived query; similarity is not treated as a semantic edge.
3. Export a fixed-size text-unit scope for downstream concept
   extractor. The default selector explicitly balances paper-seed coverage and
   Maximal Marginal Relevance (MMR), rather than relying on case-specific
   textbook rules. The current demo indexes the whole body and reviews selected passages.

The OpenAI-compatible API call is intended for the course JupyterHub service.
It reads the endpoint credentials injected by that environment and does not
hard-code a server address or secret.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import time
from collections import Counter
from types import SimpleNamespace
from pathlib import Path
from typing import Any

import numpy as np


TEXT_REPAIRS = {
    "?쐅uide": "guide", "?밽uide": "-guide", "?쐔arget": "target",
    "?쐒epaired": "repaired", "?쐊nock": "knock", "?쐓pacer": "spacer",
    "?셳": "'t", "?셲": "'s", "??": "", "혻": " ",
}
UNIT_FIELDS = [
    "unit_id", "page_1_based", "block_ids", "toc_path", "text", "word_count",
]
RESULT_FIELDS = [
    "seed_id", "seed_label", "rank_within_seed", "similarity", "unit_id",
    "page_1_based", "block_ids", "toc_path", "word_count", "text",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean_text(text: str) -> str:
    text = text.replace("\u00ad", "")
    for source, replacement in TEXT_REPAIRS.items():
        text = text.replace(source, replacement)
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip()


def useful_block(text: str) -> bool:
    if len(text) < 90 or len(text.split()) < 14:
        return False
    if re.fullmatch(r"[\d\s.\-–]+", text):
        return False
    return sum(char.isalpha() for char in text) >= 24


def column_first_key(block: tuple[float, float, float, float, str, int, int], width: float) -> tuple[int, float, float]:
    x0, y0, x1, _y1, _text, _block_no, _kind = block
    if x1 - x0 > 0.72 * width:
        return (0, y0, x0)
    return (min(3, int(4 * x0 / width) + 1), y0, x0)


def outline_paths(document: Any) -> dict[int, str]:
    """Map each page to the visible PDF-outline hierarchy active on that page."""
    entries = [(int(level), clean_text(title), int(page)) for level, title, page in document.get_toc(simple=True) if page > 0]
    entries.sort(key=lambda row: (row[2], row[0]))
    paths: dict[int, str] = {}
    cursor = 0
    active: dict[int, str] = {}
    for page in range(1, document.page_count + 1):
        while cursor < len(entries) and entries[cursor][2] <= page:
            level, title, _start = entries[cursor]
            active[level] = title
            for deeper in [key for key in active if key > level]:
                del active[deeper]
            cursor += 1
        paths[page] = " > ".join(active[key] for key in sorted(active)) or "Unlabelled textbook page"
    return paths


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def extract(args: argparse.Namespace) -> None:
    import fitz

    source = args.input.resolve()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    unit_path = output / "textbook_units.jsonl"
    toc_path = output / "textbook_outline.json"
    manifest_path = output / "index_manifest.json"
    if any(path.exists() for path in (unit_path, toc_path, manifest_path)):
        raise ValueError("Output directory already contains a retrieval index; choose a new directory.")

    document = fitz.open(source)
    paths = outline_paths(document)
    units: list[dict[str, Any]] = []
    start, end = args.start_page, args.end_page or document.page_count
    if not 1 <= start <= end <= document.page_count:
        raise ValueError(f"Invalid page range {start}..{end}; PDF contains {document.page_count} pages.")
    for page_number in range(start, end + 1):
        page = document[page_number - 1]
        blocks = [(index, block) for index, block in enumerate(page.get_text("blocks")) if block[6] == 0]
        blocks.sort(key=lambda pair: column_first_key(pair[1], page.rect.width))
        for block_id, block in blocks:
            text = clean_text(block[4])
            if not useful_block(text):
                continue
            units.append({
                "unit_id": f"tb_p{page_number:04d}_b{block_id:02d}",
                "page_1_based": page_number,
                "block_ids": [block_id],
                "toc_path": paths[page_number],
                "text": text,
                "word_count": len(text.split()),
            })
    document.close()
    if not units:
        raise ValueError("No usable text blocks were extracted.")
    write_jsonl(unit_path, units)
    toc_path.write_text(json.dumps({str(page): path for page, path in paths.items()}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest_path.write_text(json.dumps({
        "input_pdf": str(source).replace("\\", "/"), "input_sha256": sha256(source),
        "pdf_pages": end - start + 1, "page_range_1_based": [start, end],
        "units": len(units), "unit_definition": "usable PyMuPDF text block, ordered column-first within a page",
        "outline_source": "embedded PDF outline", "text_repairs": TEXT_REPAIRS,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Indexed {len(units)} textbook text units from pages {start}-{end}.")
    print(f"Saved {unit_path}")


def cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


def lexical_tokens(text: str) -> list[str]:
    """A transparent BM25 tokenizer used only for the lexical baseline."""
    return re.findall(r"[a-z0-9]+", text.lower())


def build_bm25_index(units: list[dict[str, Any]], include_context: bool = True) -> dict[str, Any]:
    """Build a transparent Okapi BM25 index for the lexical baseline."""
    documents = [lexical_tokens(embedding_input(unit) if include_context else unit["text"]) for unit in units]
    document_count = len(documents)
    lengths = [len(document) for document in documents]
    average_length = sum(lengths) / document_count if document_count else 0.0
    document_frequency: Counter[str] = Counter()
    term_frequencies: list[Counter[str]] = []
    for document in documents:
        frequencies = Counter(document)
        term_frequencies.append(frequencies)
        document_frequency.update(frequencies.keys())
    return {
        "document_count": document_count,
        "lengths": lengths,
        "average_length": average_length,
        "document_frequency": document_frequency,
        "term_frequencies": term_frequencies,
    }


def bm25_scores(query: str, index: dict[str, Any]) -> list[float]:
    """Score all units with a prebuilt Okapi BM25 index."""
    document_count = index["document_count"]
    lengths = index["lengths"]
    average_length = index["average_length"]
    document_frequency = index["document_frequency"]
    term_frequencies = index["term_frequencies"]
    k1, b = 1.2, 0.75
    scores: list[float] = []
    for frequencies, length in zip(term_frequencies, lengths):
        score = 0.0
        for term in lexical_tokens(query):
            frequency = frequencies.get(term, 0)
            if not frequency:
                continue
            idf = math.log(1 + (document_count - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5))
            denominator = frequency + k1 * (1 - b + b * length / average_length)
            score += idf * frequency * (k1 + 1) / denominator
        scores.append(score)
    return scores


def embed_batches(client: Any, model: str, texts: list[str], batch_size: int, max_retries: int) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        for attempt in range(max_retries + 1):
            try:
                response = client.embeddings.create(model=model, input=batch)
                break
            except Exception as exc:  # API exceptions differ by installed SDK version.
                if attempt == max_retries:
                    raise RuntimeError(
                        f"Embedding request failed after {max_retries + 1} attempt(s) at item {start}: {exc}"
                    ) from exc
                delay = min(30, 2 ** attempt)
                print(f"Embedding request failed ({exc}); retrying in {delay}s.", flush=True)
                time.sleep(delay)
        ordered = sorted(response.data, key=lambda row: row.index)
        vectors.extend([row.embedding for row in ordered])
        print(f"Embedded {min(start + len(batch), len(texts))}/{len(texts)} texts", flush=True)
    return vectors


def embedding_input(unit: dict[str, Any]) -> str:
    return f"Textbook section: {unit['toc_path']}\n\n{unit['text']}"


class LocalEmbeddingClient:
    """Adapt SentenceTransformer to the existing embedding/cache contract."""

    def __init__(self, model: str, device: str, revision: str | None, batch_size: int):
        from sentence_transformers import SentenceTransformer

        self.encoder = SentenceTransformer(model, device=device, revision=revision)
        self.batch_size = batch_size
        self.embeddings = self

    def create(self, model: str, input: list[str]) -> Any:
        vectors = self.encoder.encode(input, batch_size=self.batch_size, show_progress_bar=False)
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=vector.tolist())
                                     for i, vector in enumerate(vectors)])


def normalized_vectors(vectors: Any) -> np.ndarray:
    array = np.asarray(vectors, dtype=np.float32)
    if array.ndim != 2 or not np.isfinite(array).all():
        raise ValueError("Invalid embedding matrix")
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("Zero embedding vector")
    return array / norms


def load_or_create_cache(client: Any, model: str, units: list[dict[str, Any]], cache_path: Path, batch_size: int, max_retries: int,
                         provider: str = "api", revision: str | None = None) -> list[list[float]]:
    if cache_path.exists():
        with np.load(cache_path, allow_pickle=False) as archive:
            unit_ids = archive["unit_ids"].tolist()
            models = archive["models"].tolist()
            text_hashes = archive["text_sha256"].tolist()
            vectors = archive["embeddings"]
            saved_provider = archive["provider"].item() if "provider" in archive else "api"
            saved_revision = archive["revision"].item() if "revision" in archive else ""
        if saved_provider != provider or saved_revision != (revision or ""):
            raise ValueError("Embedding cache provider/revision mismatch; use a separate cache file.")
        normalized_vectors(vectors)
        if unit_ids != [unit["unit_id"] for unit in units]:
            raise ValueError("Embedding cache unit IDs differ from the supplied index; use a separate cache file.")
        if any(value != model for value in models):
            raise ValueError("Embedding cache model differs from --embedding-model; use a separate cache file.")
        expected_text_hashes = [hashlib.sha256(embedding_input(unit).encode("utf-8")).hexdigest() for unit in units]
        if text_hashes != expected_text_hashes:
            raise ValueError("Embedding cache text differs from the supplied index; use a separate cache file.")
        print(f"Reusing embedding cache: {cache_path}")
        return vectors.tolist()
    texts = [embedding_input(unit) for unit in units]
    vectors = embed_batches(client, model, texts, batch_size, max_retries)
    normalized_vectors(vectors)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        cache_path,
        unit_ids=np.asarray([unit["unit_id"] for unit in units]),
        models=np.asarray([model] * len(units)),
        text_sha256=np.asarray([hashlib.sha256(text.encode("utf-8")).hexdigest() for text in texts]),
        embeddings=np.asarray(vectors, dtype=np.float32),
        provider=np.asarray(provider), revision=np.asarray(revision or ""),
    )
    return vectors


def candidate_records(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Merge repeated unit hits while preserving every seed-specific score."""
    candidates: dict[str, dict[str, Any]] = {}
    for row in results:
        candidate = candidates.setdefault(row["unit_id"], {"rows": [], "seed_scores": {}})
        candidate["rows"].append(row)
        candidate["seed_scores"][row["seed_id"]] = float(row["similarity"])
    for candidate in candidates.values():
        candidate["primary"] = sorted(
            candidate["rows"], key=lambda row: (-float(row["similarity"]), row["seed_id"])
        )[0]
        candidate["relevance"] = max(candidate["seed_scores"].values())
    return candidates


def mmr_score(candidate: dict[str, Any], selected: list[dict[str, Any]], vectors: dict[str, list[float]], relevance_weight: float) -> float:
    """Standard MMR: relevance minus redundancy with the selected set."""
    if not selected:
        novelty = 1.0
    else:
        novelty = 1.0 - max(
            cosine(vectors[candidate["primary"]["unit_id"]], vectors[prior["primary"]["unit_id"]])
            for prior in selected
        )
    return relevance_weight * candidate["relevance"] + (1.0 - relevance_weight) * novelty


def choose_best(candidates: list[dict[str, Any]], selected: list[dict[str, Any]], vectors: dict[str, list[float]], relevance_weight: float) -> dict[str, Any]:
    return max(
        candidates,
        key=lambda candidate: (
            mmr_score(candidate, selected, vectors, relevance_weight),
            candidate["relevance"],
            candidate["primary"]["unit_id"],
        ),
    )


def select_scope(
    results: list[dict[str, Any]],
    vectors: dict[str, list[float]],
    seed_ids: list[str],
    limit: int,
    policy: str,
    min_units_per_seed: int,
    mmr_lambda: float,
) -> list[dict[str, Any]]:
    """Select scope units with a baseline or a generic coverage+MMR policy.

    ``global_similarity`` is retained as an ablation baseline. ``coverage_mmr``
    first reserves evidence for every paper seed, then fills the remaining
    scope with standard MMR. No chapter name, page range, or domain concept is
    hard-coded in either policy.
    """
    candidates = candidate_records(results)
    if limit > len(candidates):
        limit = len(candidates)
    if policy == "global_similarity":
        selected = sorted(
            candidates.values(), key=lambda candidate: (-candidate["relevance"], candidate["primary"]["unit_id"])
        )[:limit]
        for candidate in selected:
            candidate["selection_phase"] = "global_similarity_baseline"
        return selected

    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    # Coverage reservation: every seed gets independent evidence before global
    # ranking can be dominated by a broad seed such as "genome editing".
    for _round in range(min_units_per_seed):
        for seed_id in seed_ids:
            if len(selected) >= limit:
                break
            choices = [
                candidate for candidate in candidates.values()
                if candidate["primary"]["unit_id"] not in selected_ids and seed_id in candidate["seed_scores"]
            ]
            if not choices:
                continue
            chosen = choose_best(choices, selected, vectors, mmr_lambda)
            chosen["selection_phase"] = f"seed_coverage:{seed_id}"
            selected.append(chosen)
            selected_ids.add(chosen["primary"]["unit_id"])
    while len(selected) < limit:
        choices = [candidate for candidate in candidates.values() if candidate["primary"]["unit_id"] not in selected_ids]
        if not choices:
            break
        chosen = choose_best(choices, selected, vectors, mmr_lambda)
        chosen["selection_phase"] = "global_mmr_fill"
        selected.append(chosen)
        selected_ids.add(chosen["primary"]["unit_id"])
    return selected


def retrieve(args: argparse.Namespace) -> None:
    units = read_jsonl(args.units_jsonl.resolve())
    seed_document = json.loads(args.seeds.resolve().read_text(encoding="utf-8"))
    seeds = seed_document.get("seeds", [])
    if not units or not seeds:
        raise ValueError("Both a non-empty textbook index and at least one retrieval seed are required.")
    for seed in seeds:
        if not {"seed_id", "label", "text"}.issubset(seed):
            raise ValueError(f"Invalid seed: {seed}")

    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    cache_path: Path | None = None
    unit_vectors: list[list[float]] | None = None
    lexical_index: dict[str, Any] | None = None
    if args.retrieval_backend == "dense":
        query_cache = getattr(args, "seed_embeddings_cache", None)
        if query_cache:
            if not args.embedding_cache or not args.embedding_cache.is_file():
                raise ValueError("Offline retrieval requires an existing --embedding-cache")
            client = None
        elif args.provider == "api":
            from openai import OpenAI
            client = OpenAI()
        else:
            client = LocalEmbeddingClient(args.embedding_model, args.device, args.revision, args.batch_size)
        cache_path = args.embedding_cache.resolve() if args.embedding_cache else output / "textbook_embeddings.npz"
        if cache_path.suffix != ".npz":
            raise ValueError("Embedding cache must use the .npz extension.")
        unit_vectors = load_or_create_cache(client, args.embedding_model, units, cache_path, args.batch_size, args.max_retries,
                                           args.provider, args.revision)
        if query_cache:
            from paper_query_embeddings import load_queries
            seed_vectors = load_queries(query_cache, seeds, args.embedding_model)
        else:
            seed_vectors = embed_batches(client, args.embedding_model, [seed["text"] for seed in seeds], args.batch_size, args.max_retries)
        document_matrix = normalized_vectors(unit_vectors)
        seed_matrix = normalized_vectors(seed_vectors)
        if document_matrix.shape[1] != seed_matrix.shape[1]:
            raise ValueError("Document/query embedding dimensions differ")
        score_matrix = seed_matrix @ document_matrix.T
    elif args.selection_policy != "global_similarity":
        raise ValueError("BM25 baseline supports --selection-policy global_similarity only; MMR needs dense vectors.")
    else:
        lexical_index = build_bm25_index(units)

    all_results: list[dict[str, Any]] = []
    for seed_index, seed in enumerate(seeds):
        if args.retrieval_backend == "dense":
            assert unit_vectors is not None
            scored = zip(score_matrix[seed_index].tolist(), units)
        else:
            assert lexical_index is not None
            scored = zip(bm25_scores(seed["text"], lexical_index), units)
        ranked = sorted(scored, key=lambda pair: (-pair[0], pair[1]["unit_id"]))
        for rank, (similarity, unit) in enumerate(ranked[:args.top_k_per_seed], start=1):
            all_results.append({
                "seed_id": seed["seed_id"], "seed_label": seed["label"], "rank_within_seed": rank,
                "similarity": round(similarity, 6), **unit,
            })

    vectors_by_unit = {
        unit["unit_id"]: vector for unit, vector in zip(units, unit_vectors or [])
    }
    selected_candidates = select_scope(
        all_results, vectors_by_unit, [seed["seed_id"] for seed in seeds], args.scope_units,
        args.selection_policy, args.min_units_per_seed, args.mmr_lambda,
    )
    selected = []
    for rank, candidate in enumerate(selected_candidates, start=1):
        row = candidate["primary"]
        selected.append({
            **row,
            "scope_rank": rank,
            "matched_seed_ids": sorted(candidate["seed_scores"]),
            "seed_similarities": candidate["seed_scores"],
            "selection_policy": args.selection_policy,
            "selection_phase": candidate["selection_phase"],
            "selection_reason": "retrieval candidate only; not a verified prerequisite or semantic relation",
        })
    with (output / "retrieval_results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_FIELDS)
        writer.writeheader()
        writer.writerows([
            {**row, "block_ids": json.dumps(row["block_ids"])}
            for row in all_results
        ])
    write_jsonl(output / "selected_scope.jsonl", selected)
    with (output / "base_subgraph_input.md").open("w", encoding="utf-8") as handle:
        handle.write(f"# Retrieved textbook scope: {seed_document.get('case_id', 'paper')}\n\n")
        handle.write("This file is a retrieval-selected input for a Base Subgraph. It is not a manually curated textbook excerpt.\n\n")
        for row in selected:
            handle.write(f"## Scope {row['scope_rank']}: page {row['page_1_based']} | {row['toc_path']}\n\n")
            handle.write(
                f"Primary retrieval seed: {row['seed_label']} | {'cosine similarity' if args.retrieval_backend == 'dense' else 'BM25 score'}: {row['similarity']:.4f} | "
                f"matched seeds: {', '.join(row['matched_seed_ids'])}\n\n"
            )
            handle.write(row["text"] + "\n\n")
    manifest = {
        "case_id": seed_document.get("case_id"), "paper_title": seed_document.get("paper_title"),
        "embedding_model": args.embedding_model if args.retrieval_backend == "dense" else None, "units_indexed": len(units), "seeds": len(seeds),
        "top_k_per_seed": args.top_k_per_seed, "scope_units": len(selected),
        "selection": {
            "policy": args.selection_policy, "min_units_per_seed": args.min_units_per_seed,
            "mmr_lambda": args.mmr_lambda,
            "baseline": "global_similarity selects unique units by their maximum seed retrieval score",
        },
        "retrieval_backend": args.retrieval_backend,
        "provider": args.provider if args.retrieval_backend == "dense" else None,
        "revision": args.revision, "device": args.device if args.provider == "local" else None,
        "seed_origin": "supplied seed file; automatic paper-seed generation is not evaluated",
        "score": "cosine over dense embeddings" if args.retrieval_backend == "dense" else "Okapi BM25 lexical score",
        "interpretation": "retrieval candidate only; no prerequisite or semantic edge is asserted",
        "units_sha256": sha256(args.units_jsonl.resolve()), "seeds_sha256": sha256(args.seeds.resolve()),
        "embedding_cache": str(cache_path) if cache_path else None,
        "seed_embeddings_cache": str(getattr(args, "seed_embeddings_cache", None)) if getattr(args, "seed_embeddings_cache", None) else None,
        "seed_embeddings_sha256": sha256(args.seed_embeddings_cache) if getattr(args, "seed_embeddings_cache", None) else None,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    (output / "retrieval_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Selected {len(selected)} text units for the Base Subgraph input.")
    print(f"Saved {output / 'base_subgraph_input.md'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("extract", help="Extract full-textbook blocks with PDF-outline metadata.")
    index.add_argument("--input", type=Path, required=True)
    index.add_argument("--output-dir", type=Path, required=True)
    index.add_argument("--start-page", type=int, default=1)
    index.add_argument("--end-page", type=int)
    index.set_defaults(func=extract)

    search = commands.add_parser("retrieve", help="Embed text units and export a diversified Base Subgraph scope.")
    search.add_argument("--units-jsonl", type=Path, required=True)
    search.add_argument("--seeds", type=Path, required=True)
    search.add_argument("--output-dir", type=Path, required=True)
    search.add_argument("--embedding-model", default="BAAI/bge-m3")
    search.add_argument("--provider", choices=("api", "local"), default="api")
    search.add_argument("--device", default="cpu")
    search.add_argument("--revision", help="Optional local checkpoint commit")
    search.add_argument("--retrieval-backend", choices=("dense", "bm25"), default="dense")
    search.add_argument("--embedding-cache", type=Path)
    search.add_argument("--seed-embeddings-cache", type=Path, help="Validated server-exported query vectors; no API credentials needed locally")
    search.add_argument("--batch-size", type=int, default=16)
    search.add_argument("--max-retries", type=int, default=5)
    search.add_argument("--top-k-per-seed", type=int, default=20)
    search.add_argument("--scope-units", type=int, default=20)
    search.add_argument("--selection-policy", choices=("global_similarity", "coverage_mmr"), default="coverage_mmr")
    search.add_argument("--min-units-per-seed", type=int, default=2)
    search.add_argument(
        "--mmr-lambda", type=float, default=0.7,
        help="MMR relevance weight in [0, 1]; remaining weight penalizes redundant text units.",
    )
    search.set_defaults(func=retrieve)
    args = parser.parse_args()
    if getattr(args, "batch_size", 1) < 1 or getattr(args, "scope_units", 1) < 1 or getattr(args, "min_units_per_seed", 1) < 0:
        parser.error("batch size and scope size must be positive; minimum units per seed cannot be negative")
    if hasattr(args, "mmr_lambda") and not 0 <= args.mmr_lambda <= 1:
        parser.error("--mmr-lambda must be between 0 and 1")
    args.func(args)


if __name__ == "__main__":
    main()
