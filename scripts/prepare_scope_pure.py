"""Prepare ONLY retrieved source text for PURE, retaining PDF-unit provenance."""
import argparse
import json
from pathlib import Path

from run_research_pipeline import digest, dump_csv, dump_json, dump_jsonl, load_jsonl


def prepare(scope_path, output, max_tokens=100, document_source="textbook"):
    import spacy

    scope = load_jsonl(scope_path)
    if not scope or len({row["unit_id"] for row in scope}) != len(scope):
        raise ValueError("Scope must contain unique, non-empty units")
    if max_tokens < 1:
        raise ValueError("max_tokens must be positive")
    if document_source not in {"textbook", "paper"}:
        raise ValueError("document_source must be textbook or paper")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Use an empty prepared directory")
    nlp = spacy.blank("en")
    nlp.add_pipe("sentencizer")
    units, chunks, metadata = [], [], []
    for block in scope:
        text = block["text"]
        nlp.max_length = max(nlp.max_length, len(text) + 1)
        group = []
        for sentence in nlp(text).sents:
            tokens = [token for token in sentence if not token.is_space]
            for begin in range(0, len(tokens), max_tokens):
                piece = tokens[begin:begin + max_tokens]
                start, end = piece[0].idx, piece[-1].idx + len(piece[-1])
                row = {
                    "textunit_id": f"{document_source}_sentence_{len(units) + 1:06d}",
                    "document_source": document_source, "parent_textunit_id": block["unit_id"],
                    "page_1_based": block["page_1_based"], "block_ids": block["block_ids"],
                    "toc_path": block["toc_path"], "text": text[start:end],
                    "paragraph_start_char": start, "tokens": [token.text for token in piece],
                    "token_offsets": [[token.idx - start, token.idx - start + len(token)] for token in piece],
                }
                units.append(row)
                group.append(row)
        # Never join unrelated retrieval blocks into a model context chunk.
        for begin in range(0, len(group), 5):
            batch = group[begin:begin + 5]
            key = f"{document_source}_{len(chunks) + 1:06d}"
            chunks.append({"doc_key": key, "dataset": "scierc", "sentences": [row["tokens"] for row in batch]})
            metadata.append({"doc_key": key, "textunit_ids": [row["textunit_id"] for row in batch]})
    if not units:
        raise ValueError("No tokens in scope")
    dump_jsonl(output / "model_input.jsonl", chunks)
    dump_jsonl(output / "chunk_metadata.jsonl", metadata)
    dump_jsonl(output / "textunits.jsonl", units)
    dump_csv(output / "textunits.csv", [{key: row[key] for key in
             ("textunit_id", "document_source", "parent_textunit_id", "text")} for row in units],
             ["textunit_id", "document_source", "parent_textunit_id", "text"])
    manifest = {
        "status": "prepared_only", "inference_completed": False,
        "scope_path": str(scope_path.resolve()), "scope_sha256": digest(scope_path),
        "scope_units": len(scope), "textunits": len(units), "chunks": len(chunks),
        "model_input_sha256": digest(output / "model_input.jsonl"),
        "metadata_sha256": digest(output / "chunk_metadata.jsonl"),
        "textunits_sha256": digest(output / "textunits.jsonl"),
        "tokenizer": "blank:en", "spacy_version": spacy.__version__, "max_tokens": max_tokens,
        "document_source": document_source,
        "input_policy": "source text only; exclude seed labels, scope headings, TOC and retrieval scores from PURE input",
    }
    dump_json(output / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-tokens", type=int, default=100)
    parser.add_argument("--source", choices=["textbook", "paper"], default="textbook")
    args = parser.parse_args()
    prepare(args.scope, args.output_dir, args.max_tokens, args.source)
