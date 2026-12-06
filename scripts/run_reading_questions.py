"""Generate/review question-specific reading support from existing D artifacts."""
import argparse
import json
from pathlib import Path
import time
from reading_questions import make_plan, infer, report_for, seed_responses
from run_focused_claim_relations import load
from stable_qwen import atomic_json, fingerprint


def execute(run, prepare_only=False, max_requests=0, retry_failed=False, core_number=0, kind=None, purpose=None, batch_by='purpose', question_id=None, compact=None):
    if compact is None:compact=batch_by=='question'
    started=time.perf_counter();result,_,ranking=load(run);loaded=time.perf_counter()
    plan=make_plan(result,ranking)
    pointer=run/'analysis/reading_questions_current.json'
    if pointer.exists():
        prior=(run/'analysis'/json.loads(pointer.read_text(encoding='utf-8'))['directory']).resolve()
        if (run/'analysis').resolve() not in prior.parents:raise ValueError('Invalid previous question plan path')
        from textbook_foundations import preserve_candidates
        from background_requirements import units_from_D
        preserve_candidates(plan,json.loads((prior/'plan.json').read_text(encoding='utf-8')),units_from_D(result))
    planned=time.perf_counter()
    folder=run/'analysis/reading_questions'/fingerprint(plan)[:24]
    atomic_json(folder/'plan.json',plan)
    seed_responses(plan,folder)
    atomic_json(folder/'preparation_timings.json',dict(load_seconds=round(loaded-started,3),question_and_retrieval_seconds=round(planned-loaded,3),cache_seed_seconds=round(time.perf_counter()-planned,3)))
    atomic_json(run/'analysis/reading_questions_current.json',dict(directory=str(folder.relative_to(run/'analysis'))))
    atomic_json(run/'analysis/reading_questions_status.json',dict(status='prepared' if prepare_only else 'running',core_claims=len(plan['goals'])))
    tasks=[]
    for goal in plan['goals']:
        if core_number and goal['number']!=core_number:continue
        selected=[q for q in goal['questions'] if q['mode']=='semantic' and (kind is None or q['kind']==kind) and (purpose is None or q['purpose']==purpose) and (question_id is None or q['id']==question_id)]
        groups=[selected] if batch_by=='claim' else [[q for q in selected if q['purpose']==s] for s in ('concept_review','paper_analysis')] if batch_by=='purpose' else [[q] for q in selected]
        for group in groups:
            plain=[q for q in group if not q.get('alignment_required')]
            if plain:tasks.append(dict(goal,questions=plain))
            tasks.extend(dict(goal,questions=[q]) for q in group if q.get('alignment_required'))
    if question_id and not tasks:raise ValueError('Selected question no longer matches this source; refresh its question plan')
    if not prepare_only:infer(dict(plan,goals=tasks),folder,max_requests,retry_failed,compact=compact)
    report=report_for(plan,folder)
    atomic_json(folder/'report.json',report)
    atomic_json(run/'analysis/reading_questions_status.json',dict(status='prepared' if prepare_only else 'partial' if report['generation_counts'].get('pending_or_invalid') else 'complete',counts=report['counts'],generation_counts=report['generation_counts']))
    print(json.dumps(dict(run=run.name,questions=sum(len(g['questions']) for g in report['goals']),counts=report['counts'],jobs=report['generation_counts'])),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path);p.add_argument('--cases',type=Path)
    p.add_argument('--prepare-only',action='store_true');p.add_argument('--max-requests',type=int,default=0)
    p.add_argument('--retry-failed',action='store_true')
    p.add_argument('--core-number',type=int,default=0);p.add_argument('--kind',choices=('what','how','where','when','why','who'))
    p.add_argument('--purpose',choices=('paper_analysis','concept_review'));p.add_argument('--batch-by',choices=('purpose','claim','question'),default='purpose')
    p.add_argument('--question-id')
    p.add_argument('--legacy-wire',action='store_true',help='Use the original verbose E request format')
    args=p.parse_args()
    if bool(args.run)==bool(args.cases) or args.max_requests<0:p.error('Use one run or cases; request budget must be nonnegative')
    root=Path(__file__).resolve().parents[1]
    runs=[args.run] if args.run else [root/'outputs/qwen_native_web_validation/web_fixture'/c['run_id']
        for c in sorted(json.loads(args.cases.read_text(encoding='utf-8'))['cases'],key=lambda c:c['id']!='biology_cas9')]
    for run in runs:
        report=execute(run,args.prepare_only,args.max_requests,args.retry_failed,args.core_number,args.kind,args.purpose,args.batch_by,args.question_id,compact=False if args.legacy_wire else None)
        if not args.prepare_only and report['generation_counts'].get('pending_or_invalid'):break
