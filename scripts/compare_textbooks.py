"""Controlled book combinations with one explicitly frozen, source-bound paper analysis.

The JSON manifest supplies books and scenarios; there are no paper/book-specific defaults.
Paper extraction is an experimental dependency, not an undisclosed inference cache.
All textbook judgments are fresh when --cache-policy off is selected.
"""
import argparse,json,shutil,time,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from stable_qwen import atomic_json
from kg_bundle import digest

def prepare(case,manifest,paper_run,root,cache_policy):
    from learning_library import LearningLibrary
    from document_inputs import initialize
    from proposition_pipeline import build
    from kg_native_demo_build import build as build_D
    from execution_protocol import write_protocol,current_model
    library=LearningLibrary(root);books={}
    for name in case['books']:
        book=manifest['books'][name]
        books[name]=library.register(Path(book['path']),Path(book['path']).name,book['title'],book.get('course',''))
    run=root/case['run_id'];(run/'inputs').mkdir(parents=True,exist_ok=True)
    if (run/'analysis').exists():raise ValueError('Use fresh case run IDs; existing results are preserved')
    shutil.copy2(paper_run/'inputs/paper.pdf',run/'inputs/paper.pdf')
    library.compose(run,[books[k]['id'] for k in case['books']])
    initialize(run/'analysis',run/'inputs/paper.pdf',run/'inputs/textbook.pdf')
    protocol=write_protocol(run,cache_policy)
    parent=json.loads((paper_run/'analysis/execution_protocol.json').read_text())
    if parent['model']!=current_model() or parent['prompt_hashes']['D']!=protocol['prompt_hashes']['D']:
        raise ValueError('Frozen paper uses different model or extraction prompt')
    build(run/'analysis/bundle',run/'analysis/propositions','topdown',full_paper=True)
    directory=json.loads((paper_run/'analysis/events_current.json').read_text())['directory']
    source_events=paper_run/'analysis'/directory
    build_D(run/'analysis/bundle',run/'analysis/propositions',run/'analysis/events',
        paper_limit=10000,base_limit=0,effort='none',context_mode='off',full_document=True,reuse_responses=source_events)
    atomic_json(run/'analysis/events_current.json',dict(directory='events'))
    for name in ['paper_content_roles','paper_claim_relations','paper_support']:
        source=paper_run/'analysis'/name
        if source.exists():shutil.copytree(source,run/'analysis'/name)
    protocol['frozen_paper_dependency']=dict(run=str(paper_run),protocol_sha256=digest(paper_run/'analysis/execution_protocol.json'),
        events_manifest_sha256=digest(source_events/'manifest.json'),policy='same paper analysis held fixed; textbook inference remains fresh')
    atomic_json(run/'analysis/execution_protocol.json',protocol)
    atomic_json(run/'job.json',dict(run_id=run.name,status='queued',paper_name=manifest['paper_title'],textbook_name=' · '.join(books[k]['title'] for k in case['books']),scenario=case.get('scenario','')))
    return run

def execute(case,manifest,paper_run,root,cache_policy):
    run=prepare(case,manifest,paper_run,root,cache_policy);stages=[];started=time.perf_counter()
    def stage(name,action):
        atomic_json(run/'analysis/pipeline_status.json',dict(status='running',stage=name,stages=stages,execution_mode='controlled_textbook_comparison'))
        print(json.dumps(dict(case=case['name'],stage=name,status='started')),flush=True)
        tick=time.perf_counter()
        try:value=action()
        except Exception as exc:
            stages.append(dict(stage=name,status='failed',error_type=type(exc).__name__))
            atomic_json(run/'comparison_result.json',dict(status='failed',case=case['name'],stages=stages));raise
        stages.append(dict(stage=name,status='complete',seconds=round(time.perf_counter()-tick,3),result=value))
        print(json.dumps(dict(case=case['name'],stage=name,status='complete',seconds=stages[-1]['seconds'])),flush=True)
    from native_document_pipeline import prepare_textbook
    prepare_textbook(run,stage)
    from prepared_background import read_prepared,initial_targets
    from learning_library import describe_sources
    report=describe_sources(run,read_prepared(run));fixed,_=initial_targets(paper_run);actual,_=initial_targets(run)
    if [(t['id'],t['quote']) for t in fixed]!=[(t['id'],t['quote']) for t in actual]:raise ValueError('Fixed paper targets changed across book conditions')
    atomic_json(run/'evaluated_background.json',report)
    errors=[str(p.relative_to(run)) for p in (run/'analysis').glob('*/unavailable.json')]
    result=dict(case=case['name'],run_id=run.name,status='complete_with_gaps' if errors else 'complete',
        counts=report.get('counts',{}),seconds=round(time.perf_counter()-started,3),stages=stages,unavailable=errors)
    atomic_json(run/'comparison_result.json',result)
    atomic_json(run/'analysis/pipeline_status.json',dict(status='complete',stage='complete',stages=stages,unavailable=errors,elapsed_seconds=result['seconds']))
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--paper-run',type=Path,required=True)
    p.add_argument('--output-root',type=Path,required=True);p.add_argument('--cache-policy',choices=['off','exact'],default='off');p.add_argument('--case',nargs='+')
    args=p.parse_args();manifest=json.loads(args.manifest.read_text());root=args.output_root;root.mkdir(parents=True,exist_ok=True)
    for case in manifest['cases']:case.setdefault('run_id',str(uuid.uuid4()))
    batch=root.parent/'comparison_batches'/str(time.time_ns());batch.mkdir(parents=True)
    for name in ['comparison_manifest.json','comparison_results.json']:
        old=root.parent/name
        if old.is_file():shutil.copy2(old,batch/('previous_'+name))
    atomic_json(batch/'comparison_manifest.json',manifest)
    atomic_json(root.parent/'comparison_manifest.json',manifest)
    cases=[c for c in manifest['cases'] if not args.case or c['name'] in args.case]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda c:execute(c,manifest,args.paper_run,root,args.cache_policy),cases))
    atomic_json(batch/'comparison_results.json',results)
    atomic_json(root.parent/'comparison_results.json',results)
if __name__=='__main__':main()
