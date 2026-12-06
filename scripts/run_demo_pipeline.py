"""Two PDFs -> actual PURE inference -> independent typed CSV KGs -> demo views."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

from kg_bundle import automatic_seeds, build_bundle, digest, jsonl, select_view, validate_bundle, write_json

ROOT = Path(__file__).resolve().parents[1]


def extract_blocks(pdf):
    import fitz
    from retrieve_textbook_scope import clean_text, column_first_key, outline_paths
    result, blank = [], []
    with fitz.open(pdf) as doc:
        paths = outline_paths(doc)
        for index,page in enumerate(doc):
            blocks = [(i,b) for i,b in enumerate(page.get_text("blocks")) if b[6] == 0]
            if not page.get_text().strip(): blank.append(index+1)
            for bid,block in sorted(blocks,key=lambda pair:column_first_key(pair[1],page.rect.width)):
                text = clean_text(block[4])
                if sum(ch.isalpha() for ch in text) < 8: continue
                result.append(dict(unit_id=f"pdf_p{index+1:05d}_b{bid:04d}",page_1_based=index+1,
                                   block_ids=[bid],toc_path=paths[index+1],text=text))
    if not result:
        raise ValueError("No extractable text in PDF. OCR/scanned PDFs are not supported: "+str(pdf))
    return result, blank


def pipeline(args):
    if getattr(args,"native_document",False):
        from native_document_pipeline import pipeline as native_pipeline
        return native_pipeline(args)
    start = time.perf_counter()
    root = Path(args.output_dir).resolve()
    root.mkdir(parents=True,exist_ok=True)
    if any(root.iterdir()): raise ValueError("Use an empty run directory")
    work = root/"work"
    work.mkdir()
    stages = []
    def state(status,stage,error=None):
        write_json(root/"pipeline_status.json",dict(status=status,stage=stage,elapsed_seconds=round(time.perf_counter()-start,3),
                    stages=stages,error=error,bundle="bundle" if status=="complete" else None))
    def run(stage,script,*values,python=None):
        state("running",stage)
        started = time.perf_counter()
        command = [str(python or sys.executable),"-X","utf8",str(ROOT/"scripts"/script),*map(str,values)]
        with (work/(stage+".log")).open("w",encoding="utf-8") as log:
            subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
        stages.append(dict(stage=stage,seconds=round(time.perf_counter()-started,3),command=command))
    try:
        for name in ("paper","textbook"):
            if name == "textbook" and not args.textbook: continue
            path = Path(getattr(args,name)).resolve()
            if not path.is_file() or path.suffix.lower() != ".pdf": raise ValueError("Expected PDF: "+str(path))
        for name in ("prepare_python","pure_python"):
            if not Path(getattr(args,name)).is_file(): raise ValueError("Missing Python environment: "+name)
        for name in ("entity_model","relation_model"):
            if not (Path(getattr(args,name))/"pytorch_model.bin").is_file(): raise ValueError("Missing PURE checkpoint: "+name)
        state("running","paper_pdf")
        blocks,paper_blank = extract_blocks(args.paper)
        from paper_structure import structure_paper
        structure=structure_paper(args.paper,blocks)
        write_json(work/"paper_structure.json",structure)
        blocks=structure["paragraphs"]
        structural_orientation=None
        if getattr(args,"proposition_provider","syntax")=="topdown":
            from topdown_paragraphs import orientation,choose
            from paper_abstract import extract_abstract
            structural_orientation=orientation(blocks,structure["abstract"],structure["title"])
            blocks,selection_audit=choose(blocks,structural_orientation,args.qwen_paper_limit)
            write_json(work/"topdown_selection.json",dict(orientation=structural_orientation,selection=selection_audit))
            if not blocks: raise ValueError("No relevant paragraphs selected; inspect topdown_selection.json")
        def save_scope(path,blocks):
            path.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in blocks),encoding="utf-8")
        save_scope(work/"paper_scope.jsonl",blocks)
        def infer(source,scope):
            prepared = work/(source+"_prepared")
            run(source+"_prepare","prepare_scope_pure.py","--scope",scope,"--output-dir",prepared,
                "--source","paper" if source=="paper" else "textbook",python=args.prepare_python)
            run(source+"_inference","run_pure_benchmark.py","--entity-model",args.entity_model,
                "--relation-model",args.relation_model,"--gold",prepared/"model_input.jsonl",
                "--output",work/(source+"_predictions"),"--unlabeled-input","--provenance-target",prepared/"model_run.json",
                "--threads",args.threads,python=args.pure_python)
            run(source+"_import","run_research_pipeline.py","import","--run-dir",prepared,
                "--predictions",work/(source+"_predictions/predictions.jsonl"),"--model-id","PURE-SciERC",python=args.prepare_python)
            return prepared
        paper = infer("paper",work/"paper_scope.jsonl")
        seeds = automatic_seeds(paper,args.seed_limit)
        if structural_orientation:
            seeds=dict(seed_origin="title_abstract_heading_focus_candidates_not_PURE_topK",seeds=[dict(seed_id=f"focus_{i:03d}",label=label,text=label) for i,label in enumerate(structural_orientation["focus_concepts"],1)])
        write_json(work/"automatic_seeds.json",seeds)
        state("running","textbook_scope")
        book_blank = []
        catalog = Path(args.catalog) if args.catalog else None
        autodetected = False
        known_catalog = ROOT/"outputs/biology_case/campbell_structure_v3/catalog"
        if args.textbook and catalog is None and (known_catalog/"catalog_manifest.json").is_file():
            known = json.loads((known_catalog/"catalog_manifest.json").read_text(encoding="utf-8"))
            if known["pdf_sha256"] == digest(args.textbook):
                catalog,autodetected = known_catalog,True
        structure_status="verified_catalog" if catalog else "not_checked"
        if args.textbook and structural_orientation and catalog is None:
            import fitz
            from retrieve_textbook_by_index import regions
            try:
                with fitz.open(args.textbook) as book:regions(book)
            except ValueError:
                structure_status="index_region_unavailable_body_retrieval_fallback_not_index_matching"
            else:
                catalog=work/"textbook_catalog"
                run("textbook_catalog","retrieve_textbook_by_index.py","build","--pdf",args.textbook,"--output-dir",catalog)
                structure_status="index_and_available_glossary_catalog"
        if not args.textbook:
            selected = []
            catalog = None
            scope_method = "not_applicable_textbook_not_provided"
        elif catalog:
            manifest = json.loads((catalog/"catalog_manifest.json").read_text(encoding="utf-8"))
            if manifest["pdf_sha256"] != digest(args.textbook): raise ValueError("Catalog belongs to a different textbook PDF")
            if not seeds["seeds"]: raise ValueError("No eligible PURE paper seeds for index retrieval")
            run("index_scope","retrieve_textbook_by_index.py","retrieve","--catalog-dir",catalog,
                "--pdf",args.textbook,"--seeds",work/"automatic_seeds.json","--output-dir",work/"scope",
                "--scope-units",args.scope_units,"--top-k-concepts",3,"--section-window",2)
            selected = jsonl(work/"scope/selected_scope.jsonl")
            scope_method = "verified_catalog_index_BM25"
        else:
            from retrieve_textbook_scope import build_bm25_index,bm25_scores
            blocks,book_blank = extract_blocks(args.textbook)
            index = build_bm25_index(blocks,include_context=False)
            query = "\n".join(s["text"] for s in seeds["seeds"])
            scores = bm25_scores(query,index) if query else [0]*len(blocks)
            order = sorted(range(len(blocks)),key=lambda i:(-scores[i],i))
            selected = [dict(blocks[i],retrieval_score=scores[i]) for i in order[:args.scope_units]]
            scope_method = "generic_body_BM25" if max(scores,default=0)>0 else "no_lexical_overlap_sequential_sample_not_relevance"
        save_scope(work/"base_scope.jsonl",selected)
        base = infer("base",work/"base_scope.jsonl") if args.textbook else None
        state("running","typed_graph_bundle")
        metadata = dict(textbook_pdf=str(Path(args.textbook).resolve()) if args.textbook else None,textbook_sha256=digest(args.textbook) if args.textbook else None,
            structural_orientation=structural_orientation,
            textbook_structure_status=structure_status,
            textbook_status="provided" if args.textbook else "not_provided",background_analysis="available" if args.textbook else "not_analyzed_no_textbook",
            paper_pdf=str(Path(args.paper).resolve()),paper_sha256=digest(args.paper),scope_method=scope_method,
            selected_base_blocks=len(selected),scope_units_requested=args.scope_units,
            catalog_autodetected=autodetected,
            paper_blank_pages=paper_blank,textbook_blank_pages=book_blank,
            retrieval_seed_sha256=digest(work/"automatic_seeds.json"),fresh_pdf_inference=True)
        manifest = build_bundle(base,paper,root/"bundle",catalog,args.seed_limit,metadata)
        manifest["execution_mode"] = "fresh_two_pdf_PURE_inference"
        manifest["stages"] = stages
        write_json(root/"bundle/run_manifest.json",manifest)
        validate_bundle(root/"bundle")
        state("running","learning_layers")
        from learning_layers import build_layers
        build_layers(root/"bundle",root/"analysis_layers",getattr(args,"knowledge_provider","extractive"),getattr(args,"knowledge_model",None))
        from knowledge_composition import persist_composition
        persist_composition(root/"bundle",root/"knowledge_composition",root/"analysis_layers")
        write_json(root/"default_view.json",select_view(root/"bundle",learning_folder=root/"analysis_layers"))
        if getattr(args,"proposition_provider","syntax")!="off":
            command=["--bundle",root/"bundle","--output",root/"propositions","--provider",getattr(args,"proposition_provider","syntax")]
            if getattr(args,"knowledge_model",None): command += ["--model",args.knowledge_model]
            run("propositions","proposition_pipeline.py",*command,python=args.prepare_python)
            if getattr(args,"defer_events",False):
                # The web API publishes a small D preview, then expands it in its priority queue.
                write_json(root/"event_status.json",dict(status="not_generated",reason="queued_by_web_progressive_scheduler"))
            elif getattr(args,"event_provider","qwen")=="qwen":
                try:
                    run("event_graph","kg_native_demo_build.py","--bundle",root/"bundle","--raw",root/"propositions","--output",root/"events",
                        "--progress-file",root/"event_progress.json","--paper-limit",args.qwen_paper_limit,
                        "--base-limit",args.qwen_base_limit,"--effort",args.qwen_effort,python=args.prepare_python)
                    write_json(root/"event_status.json",dict(status="complete",provider="qwen"))
                except subprocess.CalledProcessError as exc:
                    write_json(root/"event_status.json",dict(status="failed",provider="qwen",error=str(exc)))
            elif (ROOT/"external_models/role_model/manifest.json").is_file():
                try:
                    run("event_graph","event_graph.py","--bundle",root/"bundle","--raw",root/"propositions","--output",root/"events",
                        "--role-python",args.pure_python,"--progress-file",root/"event_progress.json",python=args.prepare_python)
                    write_json(root/"event_status.json",dict(status="complete"))
                except subprocess.CalledProcessError as exc:
                    write_json(root/"event_status.json",dict(status="failed",error=str(exc)))
            else:write_json(root/"event_status.json",dict(status="not_generated",reason="public_role_model_not_installed"))
            if getattr(args,"semantic_provider","nli")!="off":
                if (ROOT/"external_models/semantic_models/models.json").is_file():
                    try:
                        run("semantic_propositions","semantic_propositions.py","--bundle",root/"bundle","--raw",root/"propositions",
                            "--output",root/"semantic_v1","--progress-file",root/"semantic_progress.json",python=args.pure_python)
                        write_json(root/"semantic_status.json",dict(status="complete"))
                    except subprocess.CalledProcessError as exc:
                        # Original KGs remain usable even if this optional model stage fails.
                        write_json(root/"semantic_status.json",dict(status="failed",error=str(exc)))
                else:write_json(root/"semantic_status.json",dict(status="not_generated",reason="public_semantic_models_not_installed"))
        state("complete","complete")
        print(json.dumps(dict(bundle=str(root/"bundle"),counts={k:v["rows"] for k,v in manifest["files"].items()}),indent=2))
    except Exception as exc:
        state("failed","failed",str(exc))
        (work/"error.log").write_text(traceback.format_exc(),encoding="utf-8")
        raise


def add_run_arguments(p):
    p.add_argument("--textbook",type=Path,help="Optional textbook PDF; omit for paper-only analysis")
    p.add_argument("--paper",type=Path,required=True)
    p.add_argument("--output-dir",type=Path,required=True)
    p.add_argument("--catalog",type=Path,help="Optional prebuilt structure catalog; PDF SHA must match")
    p.add_argument("--scope-units",type=int,default=20)
    p.add_argument("--seed-limit",type=int,default=5,help="Retrieval/ranking budget only; 0 selects all eligible concepts. Never limits stored Paper KG.")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--knowledge-provider",choices=["extractive","llm"],default="extractive")
    p.add_argument("--knowledge-model")
    p.add_argument("--proposition-provider",choices=["syntax","llm","topdown","off"],default="syntax")
    p.add_argument("--semantic-provider",choices=["nli","off"],default="off",help="Legacy optional NLI; current Qwen demo uses focused E instead")
    p.add_argument("--event-provider",choices=["qwen","srl"],default="qwen")
    p.add_argument("--qwen-paper-limit",type=int,default=12)
    p.add_argument("--qwen-base-limit",type=int,default=18)
    p.add_argument("--qwen-effort",choices=["low","none"],default="low")
    prepare_candidates=[ROOT/".venv-research/Scripts/python.exe",ROOT/".venv-research/bin/python"]
    pure_candidates=[ROOT/"external_models/pure-env/Scripts/python.exe",ROOT/"external_models/pure-env/bin/python"]
    p.add_argument("--prepare-python",type=Path,default=next((v for v in prepare_candidates if v.is_file()),Path(sys.executable)))
    p.add_argument("--pure-python",type=Path,default=next((v for v in pure_candidates if v.is_file()),pure_candidates[-1]))
    p.add_argument("--entity-model",type=Path,default=ROOT/"external_models/benchmarks/ent-scib-ctx0/ent-scib-ctx0")
    p.add_argument("--relation-model",type=Path,default=ROOT/"external_models/benchmarks/rel_approx-scib-ctx0/rel_approx-scib-ctx0")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command",required=True)
    run = sub.add_parser("run"); add_run_arguments(run)
    export = sub.add_parser("export",help="Explicitly import existing completed PURE outputs; no fresh inference claim")
    export.add_argument("--base-prepared",type=Path,required=True)
    export.add_argument("--paper-prepared",type=Path,required=True)
    export.add_argument("--output-dir",type=Path,required=True)
    export.add_argument("--catalog",type=Path)
    export.add_argument("--seed-limit",type=int,default=5)
    for command in ("validate","view"):
        command_parser = sub.add_parser(command)
        command_parser.add_argument("--bundle",type=Path,required=True)
        if command == "view":
            command_parser.add_argument("--mode",choices=["base","paper","integrated"],default="integrated")
            command_parser.add_argument("--purpose",choices=["overview","background","experiment","paper_specific"],default="overview")
            command_parser.add_argument("--limit",type=int,default=20)
            command_parser.add_argument("--min-score",type=float,default=0)
            command_parser.add_argument("--target")
            command_parser.add_argument("--depth",type=int,default=2)
            command_parser.add_argument("--ontology",nargs="*")
            command_parser.add_argument("--relations",nargs="*")
            command_parser.add_argument("--output",type=Path)
    args = p.parse_args()
    if args.command in {"run","export"} and args.seed_limit < 0: p.error("seed-limit must be nonnegative")
    if args.command == "run":
        if args.scope_units < 1 or args.threads < 1: p.error("scope-units and threads must be positive")
        pipeline(args)
    elif args.command == "export":
        print(json.dumps(build_bundle(args.base_prepared,args.paper_prepared,args.output_dir,args.catalog,args.seed_limit)["files"],indent=2))
    elif args.command == "validate":
        print(json.dumps({name:len(values) for name,values in validate_bundle(args.bundle).items()},indent=2))
    else:
        result = select_view(args.bundle,args.mode,args.purpose,args.limit,args.min_score,args.target,args.depth,args.ontology,args.relations)
        if args.output: write_json(args.output,result)
        else: print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
