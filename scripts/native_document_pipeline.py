"""The native whole-document path shared by web uploads and the experiment CLI."""
from collections import Counter
import json
import os
from pathlib import Path
import time
import uuid

from kg_bundle import write_json
from stable_qwen import atomic_json


def analyze(run, stage, resume=False):
    from proposition_pipeline import build
    from kg_native_demo_build import build as build_D
    run = Path(run)
    analysis = run / "analysis"
    if resume and (analysis / "propositions/manifest.json").is_file():
        from proposition_pipeline import read_result
        stage("fresh_pdf_structure",lambda:read_result(analysis/"bundle",analysis/"propositions"))
    else:
        stage("fresh_pdf_structure", lambda: build(analysis / "bundle", analysis / "propositions", "topdown", full_paper=True))
    rows = json.loads((analysis / "propositions/propositions.json").read_text(encoding="utf-8"))
    counts = Counter(p["source"] for p in rows)
    write_json(analysis / "full_scope.json", dict(paragraphs=dict(counts),
        policy="all recognized paper abstract/body paragraphs; textbook D deferred to shared retrieval"))
    event_pointer=analysis/"events_current.json"
    if not (resume and event_pointer.is_file()):
        relative="events" if not (analysis/"events").exists() else "event_revisions/"+uuid.uuid4().hex
        output=analysis/relative
        from learning_library import paper_response_seed
        from execution_protocol import cache_allowed
        seed=paper_response_seed(run) if cache_allowed(run) else None
        if resume and cache_allowed(run):
            candidates=[analysis/"events/qwen_requests/none",*sorted((analysis/"event_revisions").glob('*/qwen_requests/none'),key=lambda p:p.stat().st_mtime)]
            seeds=[p for p in candidates if p.is_dir()]
            if seeds:seed=max(seeds,key=lambda p:(sum(json.loads(f.read_text(encoding='utf-8')).get('status')=='valid' for f in p.glob('*.response.json')),p.stat().st_mtime))
        stage("fresh_paper_D", lambda: build_D(analysis / "bundle", analysis / "propositions", output,
            analysis / "event_progress.json", counts["paper"], 0, "none", context_mode="off", full_document=True,seed_cache=seed,timeout=600))
        write_json(event_pointer, dict(directory=relative))
    write_json(analysis / "event_status.json", dict(status="complete", provider="qwen", preview_ready=True))
    from learning_library import inherit_paper_reviews
    from execution_protocol import cache_allowed
    if cache_allowed(run):inherit_paper_reviews(run)
    try:
        from paper_content_roles import execute as prepare_roles
        stage("paper_content_roles",lambda:prepare_roles(run))
        (analysis/"paper_content_roles/unavailable.json").unlink(missing_ok=True)
    except Exception as exc:
        atomic_json(analysis/"paper_content_roles/unavailable.json",dict(status="failed",error_type=type(exc).__name__,policy="fallback_abstract_ranking_no_invented_roles"))
    try:
        from paper_claim_relations import execute as prepare_paper_relations
        stage("paper_claim_relations",lambda:prepare_paper_relations(run))
        (analysis/"paper_claim_relations/unavailable.json").unlink(missing_ok=True)
    except Exception as exc:
        atomic_json(analysis/"paper_claim_relations/unavailable.json",dict(status="failed",error_type=type(exc).__name__,policy="unreviewed_relationships_not_assumed_disconnected"))
    prepare_textbook(run,stage,resume)
    try:
        from paper_support import execute as prepare_paper_support
        stage("paper_support",lambda:prepare_paper_support(run))
        (analysis/"paper_support/unavailable.json").unlink(missing_ok=True)
    except Exception as exc:
        atomic_json(analysis/"paper_support/unavailable.json",dict(status="failed",error_type=type(exc).__name__,policy="paper_support_unassessed_not_absent"))
    # The integrated map consumes saved D/E directly. Whole-document prose
    # synthesis remains available through the explicit flow-analysis endpoint.
    from run_reading_questions import execute as prepare_questions
    try:
        stage("local_question_preparation", lambda: prepare_questions(run, prepare_only=True))
    except Exception as exc:
        write_json(analysis / "reading_questions_status.json", dict(status="failed", error_type=type(exc).__name__))


def prepare_textbook(run,stage,resume=False):
    run=Path(run);analysis=run/"analysis"
    if (run / "inputs/textbook.pdf").is_file():
        if (run/"inputs/textbook_sources.json").is_file():
            from book_background import execute as independent_books
            from learning_library import ensure_catalog
            # Combined coordinates serve chapter navigation and explicit follow-up;
            # initial background candidates still come from separate book indexes.
            stage("library_catalog",lambda:ensure_catalog(run))
            stage("independent_textbooks",lambda:independent_books(run,stage))
            # Preserve the final PDF-grounding and narrow-locator check used by
            # standalone uploads; independent retrieval is not semantic proof.
            from background_explanation_precision import execute as check_precision
            try:
                stage("background_explanation_precision",lambda:check_precision(run))
                (analysis/'background_explanation_precision/unavailable.json').unlink(missing_ok=True)
            except Exception as exc:
                atomic_json(analysis/'background_explanation_precision/unavailable.json',dict(status='failed',error_type=type(exc).__name__,policy='explanation_scope_check_incomplete'))
            return
        from learning_library import ensure_catalog
        if (run/"inputs/textbook_sources.json").is_file():stage("library_catalog",lambda:ensure_catalog(run))
        from prepared_background import execute as prepare_background
        try:
            stage("prepared_background", lambda: prepare_background(run))
            (analysis / "prepared_background/unavailable.json").unlink(missing_ok=True)
        except Exception as exc:
            atomic_json(analysis / "prepared_background/unavailable.json", dict(status="failed",
                error_type=type(exc).__name__, policy="background_unassessed_not_absent"))
        # Optional enrichment failure must not discard the completed original review.
        try:
            from prepared_background import read_prepared
            from reading_foundations import enrich
            base=read_prepared(run,include_enrichment=False)
            if base:
                stage("textbook_foundations",lambda:enrich(run,base))
                (analysis/"reading_foundations/unavailable.json").unlink(missing_ok=True)
        except Exception as exc:
            atomic_json(analysis/"reading_foundations/unavailable.json",dict(status="failed",error_type=type(exc).__name__,policy="prior_verified_background_preserved"))
        if (analysis/'prepared_background/report.json').is_file():
            try:
                from background_gap_repair import execute as repair_gaps
                stage("targeted_background_repair",lambda:repair_gaps(run))
                (analysis/"background_gap_repair/unavailable.json").unlink(missing_ok=True)
            except Exception as exc:
                atomic_json(analysis/"background_gap_repair/unavailable.json",dict(status="failed",error_type=type(exc).__name__,policy="prior_verified_background_preserved"))
            try:
                from background_explanation_precision import execute as check_precision
                stage("background_explanation_precision",lambda:check_precision(run))
                (analysis/"background_explanation_precision/unavailable.json").unlink(missing_ok=True)
            except Exception as exc:
                atomic_json(analysis/"background_explanation_precision/unavailable.json",dict(status="failed",error_type=type(exc).__name__,policy="scope_check_incomplete_not_textbook_absence"))

def pipeline(args):
    """Only uploads select this branch; it has no PURE environment requirement."""
    from document_inputs import initialize
    analysis = Path(args.output_dir).resolve()
    run = analysis.parent
    resume=getattr(args,"resume",False)
    if analysis.exists() and any(analysis.iterdir()) and not resume:
        raise ValueError("Use an empty run directory")
    if Path(args.paper).resolve() != (run / "inputs/paper.pdf").resolve():
        raise ValueError("Native uploads require the run's source PDF")
    if resume:
        from kg_bundle import digest,validate_bundle
        validate_bundle(analysis/"bundle")
        metadata=json.loads((analysis/"bundle/run_manifest.json").read_text(encoding="utf-8"))["metadata"]
        if metadata.get("paper_sha256")!=digest(args.paper) or (args.textbook and metadata.get("textbook_sha256")!=digest(args.textbook)):
            raise ValueError("Resume inputs differ from the original run")
        status=analysis/"pipeline_status.json"
        if status.is_file():atomic_json(analysis/"prior_attempts"/(str(time.time_ns())+".json"),json.loads(status.read_text(encoding="utf-8")))
    else:initialize(analysis, args.paper, args.textbook)
    from execution_protocol import write_protocol
    previous_protocol=json.loads((analysis/'execution_protocol.json').read_text()) if (analysis/'execution_protocol.json').is_file() else {}
    protocol=write_protocol(run,getattr(args,"cache_policy","exact"),os.environ.get("GRAPHANCHOR_QWEN_THINKING","server_default"))
    if resume and (analysis/'events_current.json').is_file():
        from kg_bundle import digest
        pointer=json.loads((analysis/'events_current.json').read_text())
        protocol['resumed_paper_dependency']=dict(prior_protocol=previous_protocol,event_pointer=pointer,event_manifest_sha256=digest(analysis/pointer['directory']/'manifest.json'),policy='explicit resume retains existing paper extraction; cache off applies to new inference requests')
        atomic_json(analysis/'execution_protocol.json',protocol)
    start = time.perf_counter()
    stages = []
    current = "preparing"
    def stage(name, action):
        nonlocal current
        current = name
        write_json(analysis / "pipeline_status.json", dict(status="running", stage=name, stages=stages,
            elapsed_seconds=round(time.perf_counter() - start, 3), execution_mode="native_whole_document",external_worker_pid=os.getpid()))
        tick = time.perf_counter()
        value = action()
        stages.append(dict(stage=name, seconds=round(time.perf_counter() - tick, 3)))
        return value
    try:
        if resume:analyze(run,stage,resume=True)
        else:analyze(run, stage)
        write_json(analysis / "pipeline_status.json", dict(status="complete", stage="complete", stages=stages,
            elapsed_seconds=round(time.perf_counter() - start, 3), execution_mode="native_whole_document"))
    except Exception as exc:
        write_json(analysis / "pipeline_status.json", dict(status="failed", stage=current, stages=stages,
            error_type=type(exc).__name__,failure_category="pdf_structure" if current=="fresh_pdf_structure" else "model_or_source_validation", elapsed_seconds=round(time.perf_counter() - start, 3), execution_mode="native_whole_document"))
        raise
