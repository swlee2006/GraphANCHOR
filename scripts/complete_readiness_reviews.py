"""One explicit pooled-candidate retry for rejected full-document E targets."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from copy import deepcopy
import json
from pathlib import Path
import time

from stable_qwen import atomic_json


def shared_batch_candidates(batch):
    """Use the same explicit registry in every task, so local/global IDs agree."""
    batch=deepcopy(batch);pool={u['id']:u for task in batch for u in task['candidates']}
    for task in batch:task['candidates']=list(pool.values())
    return batch


def execute(run):
    from run_focused_claim_relations import load
    from shared_textbook_background import read_report,batches_for,assess_batch,report_for,MODEL
    from collections import Counter
    import os
    run=Path(run);folder=run/'analysis/document_background';summary_path=folder/'summary.json'
    audit_path=folder/'pool_retry_audit.json'
    if not summary_path.is_file() or audit_path.is_file():return dict(new_requests=0)
    summary=json.loads(summary_path.read_text(encoding='utf-8'))
    if summary.get('review_policy')!='all_eligible_targets':return dict(new_requests=0)
    result,_,_=load(run);report=read_report(run/'analysis',result)
    if report is None:return dict(new_requests=0)
    tasks=json.loads((folder/'tasks.json').read_text(encoding='utf-8'))
    reviews={g['target']['id']:g['coverage'] for g in report['goals'] if g['coverage']['status']!='not_reviewed'}
    pending=[t for t in tasks if t['goal']['target']['id'] not in reviews]
    if not pending:return dict(new_requests=0)
    stamp=str(time.time_ns());backup=folder/'prior_reports';backup.mkdir(exist_ok=True)
    atomic_json(backup/('tasks_before_pool_'+stamp+'.json'),tasks)
    atomic_json(backup/('report_before_pool_'+stamp+'.json'),report)
    batches=[shared_batch_candidates(b) for b in batches_for(pending)]
    replacement={t['goal']['target']['id']:t for b in batches for t in b}
    tasks=[replacement.get(t['goal']['target']['id'],t) for t in tasks]
    atomic_json(folder/'tasks.json',tasks)
    started=time.perf_counter();stats=[]
    atomic_json(audit_path,dict(status='running',targets=len(pending),new_D_requests=0,prior_results_preserved=True))
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(assess_batch,folder,'pool_retry_'+stamp+'_'+str(i),batch,os.environ.get('OPENAI_MODEL',MODEL)) for i,batch in enumerate(batches)]
        for future in as_completed(jobs):
            saved=future.result();reviews.update(saved.get('answers',{}))
            stats.append({k:saved.get(k) for k in ('status','seconds','errors','error_type')})
            atomic_json(folder/'report.json',report_for(tasks,reviews,report['source_key']))
            atomic_json(run/'analysis/document_flow/progress.json',dict(status='running',stage='background_pool_retry',reviewed=len(reviews),total=len(tasks)))
    summary.update(reviewed=len(reviews),remaining=len(tasks)-len(reviews),coverage_statuses=dict(Counter(v['status'] for v in reviews.values())),
        status='complete_document_scope' if len(reviews)==len(tasks) else 'partial_document_scope',
        unique_explanations=len({r['unit_id'] for v in reviews.values() for r in v['covered']}))
    summary.setdefault('scope_retries',[]).append(dict(targets=len(pending),requests=len(batches),seconds=round(time.perf_counter()-started,3),new_D_requests=0))
    atomic_json(summary_path,summary)
    audit=dict(status='complete',retried_targets=len(pending),new_requests=len(batches),new_D_requests=0,reviewed=len(reviews),remaining=len(tasks)-len(reviews),
        seconds=round(time.perf_counter()-started,3),results=stats,original_responses_unchanged=True,
        policy='Pooled candidates are explicit in each retry request. Foreign IDs, frames, source spans and scopes still undergo the same validator.')
    atomic_json(audit_path,audit)
    return audit


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True)
    print(json.dumps(execute(p.parse_args().run)))
