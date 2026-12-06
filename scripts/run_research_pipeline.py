#!/usr/bin/env python
"""Prepare source-grounded inputs, run upstream DyGIE++, and import predictions.

This adapter does not reimplement SciERC or generate prerequisite relations.
See docs/research_pipeline.md for model setup and the supported contracts.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time

from build_ontology_dataset import build_text_units
from run_paper_pipeline import ensure_text_input

NER_LABELS = {"Task", "Method", "Metric", "Material", "OtherScientificTerm", "Generic"}
REL_LABELS = {"USED-FOR", "FEATURE-OF", "PART-OF", "COMPARE", "EVALUATE-FOR", "CONJUNCTION", "HYPONYM-OF"}
SYMMETRIC = {"COMPARE", "CONJUNCTION"}
NODE_FIELDS = ["concept_id", "label", "source_type", "appears_in_textbook", "appears_in_paper", "model_types", "mention_count"]
EDGE_FIELDS = ["source_concept", "target_concept", "document_source", "relation_types", "sentence_co_occurrence_count", "paragraph_co_occurrence_count", "hierarchical_relation_count", "definition_relation_count", "method_relation_count", "edge_weight"]
MENTION_FIELDS = ["mention_id", "concept_id", "label", "surface", "model_type", "document_source", "textunit_id", "start_char", "end_char", "confidence", "model_id"]
RELATION_FIELDS = ["relation_id", "source_concept_id", "target_concept_id", "source_concept", "target_concept", "relation_type", "directed", "document_source", "textunit_id", "source_mention_id", "target_mention_id", "confidence", "model_id"]


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def dump_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_jsonl(path):
    with Path(path).open(encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def dump_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def dump_csv(path, rows, fields):
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def probability(value):
    number = float(value)
    if not math.isfinite(number) or not 0 <= number <= 1:
        raise ValueError("confidence must be finite and between 0 and 1")
    return number


def prepare(args):
    import spacy

    started = time.perf_counter()
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use an empty output directory; previous runs are never overwritten.")
    (out / "source").mkdir()
    nlp = spacy.blank("en") if args.spacy_model == "blank:en" else spacy.load(args.spacy_model)
    if not any(name in nlp.pipe_names for name in ("parser", "senter", "sentencizer")):
        nlp.add_pipe("sentencizer")
    documents, chunks, units, metadata = [], [], [], []
    split_count = 0
    paper_only = getattr(args, "paper_only", False)
    if not paper_only and not args.textbook:
        raise ValueError("--textbook is required unless --paper-only is set")
    sources = [("paper", args.paper)] if paper_only else [("textbook", args.textbook), ("paper", args.paper)]
    for source, input_path in sources:
        src = Path(input_path).resolve()
        if not src.is_file() or src.suffix.lower() not in {".pdf", ".md", ".txt"}:
            raise ValueError(f"Expected an existing PDF, MD or TXT: {src}")
        print(f"Preparing {source}: {src.name}", flush=True)
        text_path = ensure_text_input(src, out / "source" / f"{source}.md")
        if args.cleanup:
            from pdf_text_cleanup import cleanup_pdf_text
            text_path.write_text(cleanup_pdf_text(text_path.read_text(encoding="utf-8"), False), encoding="utf-8")
        paragraphs = [row for row in build_text_units(source, source, text_path) if row["textunit_type"] == "paragraph"]
        if args.max_paragraphs:
            paragraphs = paragraphs[:args.max_paragraphs]
        source_units = []
        for para in paragraphs:
            nlp.max_length = max(nlp.max_length, len(para["text"]) + 1)
            doc = nlp(para["text"])
            for sentence in doc.sents:
                tokens = [tok for tok in sentence if not tok.is_space]
                split_count += max(0, (len(tokens) - 1) // args.max_tokens)
                for begin in range(0, len(tokens), args.max_tokens):
                    piece = tokens[begin:begin + args.max_tokens]
                    if not piece:
                        continue
                    start, end = piece[0].idx, piece[-1].idx + len(piece[-1])
                    row = {
                        "textunit_id": f"{source}_sentence_{len(source_units) + 1:06d}",
                        "document_source": source,
                        "parent_textunit_id": para["textunit_id"],
                        "text": para["text"][start:end],
                        "paragraph_start_char": start,
                        "tokens": [tok.text for tok in piece],
                        "token_offsets": [[tok.idx - start, tok.idx - start + len(tok)] for tok in piece],
                    }
                    source_units.append(row)
        if not source_units:
            raise ValueError(f"No text units extracted from {source}; check the PDF or input text.")
        for begin in range(0, len(source_units), args.sentences_per_chunk):
            group = source_units[begin:begin + args.sentences_per_chunk]
            key = f"{source}_{begin // args.sentences_per_chunk + 1:06d}"
            chunks.append({"doc_key": key, "dataset": "scierc", "sentences": [row["tokens"] for row in group]})
            metadata.append({"doc_key": key, "textunit_ids": [row["textunit_id"] for row in group]})
        units.extend(source_units)
        documents.append({"source": source, "input_path": str(src), "input_sha256": digest(src), "prepared_sha256": digest(text_path), "paragraphs_used": len(paragraphs), "textunits": len(source_units)})
    dump_jsonl(out / "model_input.jsonl", chunks)
    dump_jsonl(out / "chunk_metadata.jsonl", metadata)
    dump_jsonl(out / "textunits.jsonl", units)
    dump_csv(out / "textunits.csv", [{k: row[k] for k in ("textunit_id", "document_source", "parent_textunit_id", "text")} for row in units], ["textunit_id", "document_source", "parent_textunit_id", "text"])
    manifest = {
        "status": "prepared_only", "inference_completed": False,
        "documents": documents, "chunks": len(chunks), "textunits": len(units),
        "tokenizer": args.spacy_model, "spacy_version": spacy.__version__,
        "max_tokens": args.max_tokens, "sentences_per_chunk": args.sentences_per_chunk,
        "max_paragraphs": args.max_paragraphs, "cleanup": args.cleanup,
        "split_long_sentences": split_count,
        "model_input_sha256": digest(out / "model_input.jsonl"),
        "metadata_sha256": digest(out / "chunk_metadata.jsonl"),
        "textunits_sha256": digest(out / "textunits.jsonl"),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    dump_json(out / "manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=True, indent=2))


def check_prepared(run):
    manifest = load_json(run / "manifest.json")
    for filename, key in (("model_input.jsonl", "model_input_sha256"), ("chunk_metadata.jsonl", "metadata_sha256"), ("textunits.jsonl", "textunits_sha256")):
        if digest(run / filename) != manifest[key]:
            raise ValueError(f"Prepared input changed after preparation: {filename}")
    return manifest


def predict(args):
    run = Path(args.run_dir).resolve()
    check_prepared(run)
    repo, archive = Path(args.model_repo).resolve(), Path(args.archive).resolve()
    if not (repo / "dygie").is_dir() or not archive.is_file():
        raise ValueError("Expected a DyGIE++ repository and a local pretrained SciERC .tar.gz archive.")
    prediction_path = run / "predictions.jsonl"
    if prediction_path.exists() or (run / "build").exists():
        raise ValueError("Predictions/build already exist. Use a new run directory.")
    model_python = str(Path(args.model_python).resolve())
    if not Path(model_python).is_file():
        raise ValueError("--model-python must be a path to the model environment's Python executable")
    command = [model_python, "-m", "allennlp", "predict", str(archive), str(run / "model_input.jsonl"), "--predictor", "dygie", "--include-package", "dygie", "--use-dataset-reader", "--output-file", str(prediction_path), "--cuda-device", str(args.cuda_device), "--silent"]
    revision = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
    record = {"backend": "dygiepp", "model_id": args.model_id, "archive_sha256": digest(archive), "repository_commit": revision, "command": command, "status": "running"}
    dump_json(run / "model_run.json", record)
    started = time.perf_counter()
    try:
        with (run / "model.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=repo, stdout=log, stderr=subprocess.STDOUT, check=True)
        record["status"] = "prediction_process_completed"
    except (OSError, subprocess.CalledProcessError) as exc:
        record.update(status="failed", error=str(exc))
        raise RuntimeError(f"Model execution failed; inspect {run / 'model.log'}") from exc
    finally:
        record["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        dump_json(run / "model_run.json", record)
    args.predictions = str(prediction_path)
    import_predictions(args)


def prediction_probability(row, bare_length):
    if len(row) == bare_length:
        return ""
    if len(row) == bare_length + 2:
        return probability(row[-1])
    raise ValueError(f"Invalid prediction tuple length: {row}")


def span_offsets(start, end, sentence_start, unit):
    if type(start) is not int or type(end) is not int:
        raise ValueError("Token indices must be integers")
    left, right = start - sentence_start, end - sentence_start
    if not 0 <= left <= right < len(unit["tokens"]):
        raise ValueError(f"Span crosses sentence boundaries: {start}, {end} ({unit['textunit_id']})")
    offsets = unit["token_offsets"]
    return offsets[left][0], offsets[right][1]


def import_predictions(args):
    run = Path(args.run_dir).resolve()
    check_prepared(run)
    build = run / "build"
    if build.exists():
        raise ValueError("build/ already exists; use a fresh run for another threshold/model.")
    expected = {r["doc_key"]: r for r in load_jsonl(run / "model_input.jsonl")}
    metadata = {r["doc_key"]: r["textunit_ids"] for r in load_jsonl(run / "chunk_metadata.jsonl")}
    units = {r["textunit_id"]: r for r in load_jsonl(run / "textunits.jsonl")}
    predictions = load_jsonl(args.predictions)
    keys = [r["doc_key"] for r in predictions]
    if len(keys) != len(set(keys)) or set(keys) != set(expected):
        raise ValueError("Prediction document IDs are duplicated, missing or unexpected.")
    mentions, relations, filtered = [], [], Counter()
    for prediction in predictions:
        key = prediction["doc_key"]
        if prediction.get("_FAILED_PREDICTION") or prediction["sentences"] != expected[key]["sentences"]:
            raise ValueError(f"Failed prediction or changed tokenization: {key}")
        if len(prediction.get("predicted_ner", [])) != len(metadata[key]) or len(prediction.get("predicted_relations", [])) != len(metadata[key]):
            raise ValueError(f"Missing predicted_ner/predicted_relations sentences: {key}")
        sentence_start = 0
        for i, uid in enumerate(metadata[key]):
            unit = units[uid]
            endpoints, all_spans = {}, set()
            for item in prediction["predicted_ner"][i]:
                confidence = prediction_probability(item, 3)
                start, end, entity_type = item[:3]
                if entity_type not in NER_LABELS:
                    raise ValueError(f"Unsupported SciERC entity type: {entity_type}")
                left, right = span_offsets(start, end, sentence_start, unit)
                all_spans.add((start, end))
                if args.min_confidence and confidence == "":
                    raise ValueError("Confidence threshold requested, but predictions contain no probabilities.")
                if confidence != "" and confidence < args.min_confidence:
                    filtered["mentions"] += 1
                    continue
                surface = unit["text"][left:right]
                label = " ".join(surface.split()).casefold()
                cid = "concept_" + hashlib.sha256(label.encode("utf-8")).hexdigest()[:16]
                if (start, end) in endpoints:
                    raise ValueError(f"Duplicate entity span: {key}, {start}, {end}")
                mention = dict(mention_id=f"mention_{len(mentions)+1:07d}", concept_id=cid, label=label, surface=surface, model_type=entity_type, document_source=unit["document_source"], textunit_id=uid, start_char=left, end_char=right, confidence=confidence, model_id=args.model_id)
                endpoints[start, end] = mention
                mentions.append(mention)
            seen_relations = set()
            for item in prediction["predicted_relations"][i]:
                confidence = prediction_probability(item, 5)
                s1, e1, s2, e2, relation_type = item[:5]
                if relation_type not in REL_LABELS:
                    raise ValueError(f"Unsupported SciERC relation type: {relation_type}")
                span_offsets(s1, e1, sentence_start, unit)
                span_offsets(s2, e2, sentence_start, unit)
                if (s1, e1) not in all_spans or (s2, e2) not in all_spans:
                    raise ValueError(f"Relation endpoint missing from predicted entities: {key}, {item}")
                if args.min_confidence and confidence == "":
                    raise ValueError("Confidence threshold requested, but relations contain no probabilities.")
                if (s1, e1) not in endpoints or (s2, e2) not in endpoints or (confidence != "" and confidence < args.min_confidence):
                    filtered["relations"] += 1
                    continue
                a, b = endpoints[s1, e1], endpoints[s2, e2]
                if relation_type in SYMMETRIC and a["mention_id"] > b["mention_id"]:
                    a, b = b, a
                signature = (a["mention_id"], b["mention_id"], relation_type)
                if signature in seen_relations:
                    continue
                seen_relations.add(signature)
                relations.append(dict(relation_id=f"relation_{len(relations)+1:07d}", source_concept_id=a["concept_id"], target_concept_id=b["concept_id"], source_concept=a["label"], target_concept=b["label"], relation_type=relation_type, directed=relation_type not in SYMMETRIC, document_source=unit["document_source"], textunit_id=uid, source_mention_id=a["mention_id"], target_mention_id=b["mention_id"], confidence=confidence, model_id=args.model_id))
            sentence_start += len(unit["tokens"])
    concepts = defaultdict(list)
    for row in mentions:
        concepts[row["concept_id"]].append(row)
    nodes = []
    for cid, group in sorted(concepts.items()):
        sources = {r["document_source"] for r in group}
        nodes.append(dict(concept_id=cid, label=group[0]["label"], source_type="both" if len(sources) == 2 else next(iter(sources)), appears_in_textbook="textbook" in sources, appears_in_paper="paper" in sources, model_types=";".join(sorted({r["model_type"] for r in group})), mention_count=len(group)))
    # The legacy table is an undirected display projection, not semantic truth.
    grouped_edges = defaultdict(list)
    for row in relations:
        a, b = sorted((row["source_concept"], row["target_concept"]))
        if a != b:
            grouped_edges[a, b, row["document_source"]].append(row)
    edges = []
    for (a, b, source), group in sorted(grouped_edges.items()):
        edges.append(dict(source_concept=a, target_concept=b, document_source=source, relation_types=json.dumps(sorted({r["relation_type"] for r in group})), sentence_co_occurrence_count=0, paragraph_co_occurrence_count=0, hierarchical_relation_count=0, definition_relation_count=0, method_relation_count=0, edge_weight=len({r["textunit_id"] for r in group})))
    build.mkdir()
    dump_csv(build / "nodes.csv", nodes, NODE_FIELDS)
    dump_csv(build / "edges.csv", edges, EDGE_FIELDS)
    dump_csv(build / "mentions.csv", mentions, MENTION_FIELDS)
    dump_csv(build / "semantic_relations.csv", relations, RELATION_FIELDS)
    dump_csv(build / "concept_textunit_links.csv", [{"concept_id": cid, "textunit_id": uid} for cid, uid in sorted({(r["concept_id"], r["textunit_id"]) for r in mentions})], ["concept_id", "textunit_id"])
    summary = {"status": "predictions_imported", "model_id": args.model_id, "prediction_sha256": digest(args.predictions), "min_confidence": args.min_confidence, "concepts": len(nodes), "mentions": len(mentions), "semantic_relations": len(relations), "display_edges": len(edges), "filtered_predictions": dict(filtered), "concept_merging": "casefold and whitespace only; no automatic synonym linking", "prerequisite_prediction": "not_run", "edge_projection": "undirected, for existing metrics/drawing only"}
    dump_json(build / "summary.json", summary)
    manifest = load_json(run / "manifest.json")
    manifest.update(status="predictions_imported", prediction_import_completed=True)
    # An imported file alone cannot prove how the external model was executed.
    manifest["inference_completed"] = (run / "model_run.json").is_file() and load_json(run / "model_run.json").get("status") == "prediction_process_completed"
    dump_json(run / "manifest.json", manifest)
    print(json.dumps(summary, ensure_ascii=True, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="PDF/MD/TXT -> spaCy tokens -> SciERC model input")
    prep.add_argument("--textbook")
    prep.add_argument("--paper-only", action="store_true", help="Prepare paper independently before textbook retrieval")
    prep.add_argument("--paper", required=True)
    prep.add_argument("--output-dir", required=True)
    prep.add_argument("--spacy-model", default="blank:en")
    prep.add_argument("--max-tokens", type=positive, default=100)
    prep.add_argument("--sentences-per-chunk", type=positive, default=5)
    prep.add_argument("--max-paragraphs", type=positive, help="Optional per-source pilot limit; omit for all paragraphs")
    prep.add_argument("--cleanup", action="store_true", help="Apply existing PDF cleanup; omit for already cleaned text")
    prep.set_defaults(func=prepare)
    imp = sub.add_parser("import", help="Validate/import DyGIE++ or PURE SciERC JSONL")
    imp.add_argument("--predictions", required=True)
    pred = sub.add_parser("predict", help="Run upstream DyGIE++ in its own Python environment and import")
    pred.add_argument("--model-repo", required=True)
    pred.add_argument("--model-python", required=True)
    pred.add_argument("--archive", required=True)
    pred.add_argument("--cuda-device", type=int, default=-1)
    for p in (imp, pred):
        p.add_argument("--run-dir", required=True)
        p.add_argument("--model-id", required=True, help="Model/checkpoint identity for provenance")
        p.add_argument("--min-confidence", type=probability, default=0.0)
    imp.set_defaults(func=import_predictions)
    pred.set_defaults(func=predict)
    args = parser.parse_args()
    try:
        args.func(args)
    except (ValueError, RuntimeError, ImportError, OSError, KeyError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
