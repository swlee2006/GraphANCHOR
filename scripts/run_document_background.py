"""Fresh PDF-to-D run with shared textbook retrieval and explicit coverage review."""
import argparse
import json
import os
from pathlib import Path
import shutil
import time
import uuid

from kg_bundle import FILES,SCHEMA_VERSION,digest,write_rows,write_json,validate_bundle

ROOT=Path(__file__).resolve().parents[1]


def prepare(run,paper,book):
    if run.exists():raise ValueError('Use a new run ID; existing runs are preserved')
    (run/'inputs').mkdir(parents=True);analysis=run/'analysis';analysis.mkdir()
    for label,path in [('paper',paper),('textbook',book)]:
        if path is not None:shutil.copy2(path,run/'inputs'/(label+'.pdf'))
    write_json(run/'job.json',dict(run_id=run.name,status='complete',paper_name='[논문 단위 배경 분석] Roediger & Karpicke 2006',textbook_name='OpenStax Psychology 2e'))
    initialize(analysis,run/'inputs/paper.pdf',run/'inputs/textbook.pdf' if book is not None else None)
    write_json(run/'lineage.json',dict(fresh_paper_D=True,fresh_textbook_D=True,fresh_E=True,prior_model_responses_reused=False,
        source_files_only=True,initial_context_policy='within_paragraph_D_no_separate_cross_paragraph_resolution'))


def initialize(analysis,paper,book=None):
    """Shared empty storage for native CLI and upload; never reuse a PURE inventory."""
    analysis,paper=Path(analysis),Path(paper)
    analysis.mkdir(parents=True,exist_ok=True)
    bundle=analysis/'bundle';bundle.mkdir();files={};inputs={}
    for name,fields in FILES.items():
        write_rows(bundle/name,[],fields);files[name]=dict(rows=0,sha256=digest(bundle/name))
    for source in ('paper','base'):
        prepared=analysis/'work'/(source+'_prepared');prepared.mkdir(parents=True)
        (prepared/'textunits.jsonl').write_text('',encoding='utf-8')
        inputs[source]=dict(status='not_provided' if source=='base' and book is None else 'deferred_to_native_D',prepared=str(prepared.resolve()),hashes={'textunits.jsonl':digest(prepared/'textunits.jsonl')})
    write_json(bundle/'run_manifest.json',dict(schema_version=SCHEMA_VERSION,status='complete',execution_mode='fresh_PDF_native_D_not_PURE',inputs=inputs,files=files,
        counts=dict(base_nodes=0,paper_nodes=0,base_edges=0,paper_edges=0,alignments=0,evidence=0),
        metadata=dict(paper_pdf=str(paper.resolve()),textbook_pdf=str(Path(book).resolve()) if book is not None else None,
            paper_sha256=digest(paper),textbook_sha256=digest(book) if book is not None else None,textbook_status='provided' if book is not None else 'not_provided',scope_method='verified_catalog_index_BM25',
            source_inventory='empty_bootstrap_native_D_outputs_are_authoritative'),
        limitations=['No PURE concept inventory reused. Empty CSV bootstrap is not an extracted KG.']))
    validate_bundle(bundle)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run-id',required=True);parser.add_argument('--paper',type=Path,required=True);parser.add_argument('--textbook',type=Path,required=True)
    args=parser.parse_args();os.environ['GRAPHANCHOR_QWEN_THINKING']='disabled'
    run=ROOT/'outputs/qwen_native_web_validation/web_fixture'/str(uuid.UUID(args.run_id))
    start=time.perf_counter();stages=[]
    def stage(name,action):
        write_json(run/'analysis/pipeline_status.json',dict(status='running',stage=name,external_worker_pid=os.getpid(),elapsed_seconds=round(time.perf_counter()-start,2),stages=stages))
        tick=time.perf_counter();value=action();stages.append(dict(stage=name,seconds=round(time.perf_counter()-tick,3)))
        write_json(run/'analysis/document_timings.json',dict(stages=stages,elapsed_seconds=round(time.perf_counter()-start,3),old_D_E_cache_used=False))
        return value
    prepare(run,args.paper,args.textbook)
    try:
        from native_document_pipeline import analyze
        analyze(run,stage)
        write_json(run/'analysis/pipeline_status.json',dict(status='complete',stage='complete',elapsed_seconds=round(time.perf_counter()-start,3),stages=stages))
        print(json.dumps(dict(run=run.name,status='complete',seconds=round(time.perf_counter()-start,3),stages=stages)),flush=True)
    except Exception as exc:
        write_json(run/'analysis/pipeline_status.json',dict(status='failed',stage=stages[-1]['stage'] if stages else 'preparing',error_type=type(exc).__name__,elapsed_seconds=round(time.perf_counter()-start,3),stages=stages))
        raise


if __name__=='__main__':main()
