"""Fixed index retrieval + PURE core; publisher definitions are explanation evidence."""
import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

from build_index_dictionary_kg import canonicalize_publisher_pairs
from retrieve_textbook_by_index import key, load, sha256, dump, csv_rows
from retrieve_textbook_scope import write_jsonl

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "cas9": "outputs/biology_case/paper_auto_seed_v1/seeds_v2/seeds.json",
    "rnai_fire_1998": "outputs/biology_case/multi_paper_v2/rnai_fire_1998/seeds/seeds.json",
    "ips_takahashi_2006": "outputs/biology_case/multi_paper_v2/ips_takahashi_2006/seeds/seeds.json",
}


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def name_forms(item):
    forms = set()
    for label in item.get("publisher_labels", [item["label"]]):
        forms.add(key(label))
        forms.add(key(re.sub(r"\([^()]+\)", "", label)))
        forms.update(key(s) for s in re.findall(r"\(([^()]+)\)", label))
    return forms - {""}


def unique_publisher_match(label, by_form):
    candidates = by_form.get(key(label), {})
    return next(iter(candidates.values())) if len(candidates) == 1 else None


def attach_explanations(case_dir, catalog_dir):
    core_dir = case_dir / "pure_control/kg_cooccurrence"
    prepared = case_dir / "pure_control/prepared"
    catalog, _ = canonicalize_publisher_pairs(load(catalog_dir / "concept_dictionary.jsonl"))
    by_form = {}
    for item in catalog:
        for form in name_forms(item):
            by_form.setdefault(form, {})[item["concept_id"]] = item
    raw_to_core = {r["raw_concept_id"]: r["canonical_id"] for r in rows(core_dir / "normalization_audit.csv")}
    sentences = {r["textunit_id"]: r for r in load(prepared / "textunits.jsonl")}
    evidence = {}
    for mention in rows(prepared / "build/mentions.csv"):
        cid = raw_to_core[mention["concept_id"]]
        evidence.setdefault(cid, {})[mention["textunit_id"]] = sentences[mention["textunit_id"]]
    concepts, audit, replacement = [], [], {}
    for node in rows(core_dir / "core_nodes.csv"):
        cid = node["concept_id"]
        item = unique_publisher_match(node["label"], by_form)
        body = list(evidence[cid].values())
        definitions = item["definitions"] if item else []
        defined_pages = [r["pdf_page"] for r in item["references"] if r["defined_here"] and r["pdf_page"]] if item else []
        concept = dict(node, definitions=definitions, definition_text=" ".join(definitions),
                       explanation_text=" ".join(definitions) if definitions else " ".join(r["text"] for r in body),
                       explanation_source="glossary" if definitions else "shared_body_context_fallback",
                       first_explanation_pdf_page=min(defined_pages) if defined_pages else min(r["page_1_based"] for r in body),
                       body_evidence=body, glossary_ids=item["glossary_ids"] if item else [])
        concepts.append(concept)
        audit.append(dict(concept_id=cid, pure_label=node["label"],
                          publisher_concept_id=item["concept_id"] if item else "",
                          publisher_label=item["label"] if item else "",
                          explanation_source=concept["explanation_source"],
                          mapping_policy="unique_exact_publisher_name_or_explicit_parenthetical_form",
                          definitions=len(definitions), evidence_sentences=len(body)))
        if item:
            replacement[item["concept_id"]] = cid
    expanded = [dict(item, concept_id=replacement.get(item["concept_id"], item["concept_id"])) for item in catalog]
    known = {c["concept_id"] for c in expanded}
    expanded.extend(dict(c, definitions=[c["explanation_text"]]) for c in concepts if c["concept_id"] not in known)
    out = case_dir / "pure_explanation_kg"
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "concept_explanations.jsonl", concepts)
    write_jsonl(out / "canonical_dictionary.jsonl", expanded)
    csv_rows(out / "explanation_alignment.csv", audit, list(audit[0]))
    dump(out / "manifest.json", dict(core_sha256=sha256(core_dir / "core_nodes.csv"),
         scope_sha256=sha256(case_dir / "selected_scope.jsonl"), catalog_sha256=sha256(catalog_dir / "concept_dictionary.jsonl"),
         core_nodes=len(concepts), glossary_nodes=sum(c["explanation_source"] == "glossary" for c in concepts),
         mapping_policy="unique exact lexical publisher forms; no fuzzy matching, inferred synonyms or node replacement",
         note="PURE chooses nodes; glossary supplies explanations, not alternative dictionary nodes",
         code_sha256=sha256(Path(__file__))))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["prepare", "infer", "analyze", "all"], default="all")
    parser.add_argument("--cases", nargs="+", choices=list(CASES), default=list(CASES))
    parser.add_argument("--output-root", type=Path, default=ROOT / "outputs/biology_case/index_pure_multi_v1")
    parser.add_argument("--catalog", type=Path, default=ROOT / "outputs/biology_case/campbell_structure_v3/catalog")
    parser.add_argument("--prepare-python", default=str(ROOT / ".venv-research/Scripts/python.exe"))
    parser.add_argument("--pure-python", default=str(ROOT / "external_models/pure-env/Scripts/python.exe"))
    args = parser.parse_args()
    def run(script, *values, python=sys.executable):
        subprocess.run([python, "-X", "utf8", str(ROOT / "scripts" / script), *map(str, values)], cwd=ROOT, check=True)
    for case in args.cases:
        seeds = ROOT / CASES[case]
        folder = args.output_root / case
        prepared = folder / "pure_control/prepared"
        print(f"CASE {case} / {args.stage}", flush=True)
        existing = folder / "retrieval_manifest.json"
        if existing.exists():
            stored = json.loads(existing.read_text(encoding="utf-8"))
            if stored["seeds_sha256"] != sha256(seeds) or stored["catalog_sha256"] != sha256(args.catalog / "catalog_manifest.json"):
                raise ValueError("Stale seed/catalog inputs; use a new output root")
        if args.stage in ("prepare", "all"):
            manifest = folder / "retrieval_manifest.json"
            if manifest.exists():
                saved = json.loads(manifest.read_text(encoding="utf-8"))
                if saved["seeds_sha256"] != sha256(seeds) or saved["catalog_sha256"] != sha256(args.catalog / "catalog_manifest.json"):
                    raise ValueError("Stale retrieval inputs; use a new output root")
            else:
                run("retrieve_textbook_by_index.py", "retrieve", "--catalog-dir", args.catalog, "--seeds", seeds,
                    "--output-dir", folder, "--scope-units", 20, "--top-k-concepts", 3, "--section-window", 2)
            if not (prepared / "manifest.json").exists():
                run("prepare_scope_pure.py", "--scope", folder / "selected_scope.jsonl", "--output-dir", prepared, python=args.prepare_python)
        if args.stage in ("infer", "all"):
            saved = json.loads((prepared / "manifest.json").read_text(encoding="utf-8"))
            if saved["scope_sha256"] != sha256(folder / "selected_scope.jsonl"):
                raise ValueError("Stale prepared scope")
            predictions = folder / "pure_control/model_output/predictions.jsonl"
            if not (prepared / "model_run.json").exists():
                run("run_pure_benchmark.py", "--entity-model", ROOT / "external_models/benchmarks/ent-scib-ctx0/ent-scib-ctx0",
                    "--relation-model", ROOT / "external_models/benchmarks/rel_approx-scib-ctx0/rel_approx-scib-ctx0",
                    "--gold", prepared / "model_input.jsonl", "--output", predictions.parent, "--unlabeled-input",
                    "--provenance-target", prepared / "model_run.json", python=args.pure_python)
            if not predictions.exists():
                raise ValueError("Completed provenance without predictions")
            provenance = json.loads((prepared / "model_run.json").read_text(encoding="utf-8"))
            if provenance["gold_sha256"] != sha256(prepared / "model_input.jsonl") or provenance["status"] != "prediction_process_completed":
                raise ValueError("Stale or incomplete model provenance")
            if not (prepared / "build/summary.json").exists():
                run("run_research_pipeline.py", "import", "--run-dir", prepared, "--predictions", predictions,
                    "--model-id", "PURE-SciERC", python=args.prepare_python)
        if args.stage in ("analyze", "all"):
            provenance = json.loads((prepared / "model_run.json").read_text(encoding="utf-8"))
            if provenance["gold_sha256"] != sha256(prepared / "model_input.jsonl") or provenance["status"] != "prediction_process_completed":
                raise ValueError("Stale or incomplete model provenance")
            run("normalize_pure_kg.py", "--build-dir", prepared / "build", "--aliases", ROOT / "configs/mechanical_normalization_only.json",
                "--output-dir", folder / "pure_control/kg_cooccurrence", "--core-policy", "frequency", "--core-limit", 20,
                "--min-concept-mentions", 1, "--edge-mode", "cooccurrence", "--title-prefix", case + " / index + PURE")
            explanations = attach_explanations(folder, args.catalog)
            run("analyze_prerequisite_candidates.py", "--kg-dir", explanations, "--catalog", args.catalog,
                "--pure-build", prepared / "build", "--paper-seeds", seeds, "--output-dir", folder / "prerequisite_integrated")
            run("render_prerequisite_learning_order.py", "--input-dir", folder / "prerequisite_integrated")


if __name__ == "__main__":
    main()
