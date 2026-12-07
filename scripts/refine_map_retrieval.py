"""Bounded textbook search repair in a separate run, preserving existing evidence."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import time
from stable_qwen import atomic_json,fingerprint
from background_requirements import make_plan,units_from_D,rank_requirement_candidates
from concept_event_projection import project_concepts
from reading_scope import default_limit
from run_focused_claim_relations import load
from shared_textbook_background import read_report,components,report_for,batches_for,assess_batch,prepare_initial_map


def clone_run(source,destination):
    shutil.copytree(source,destination,copy_function=shutil.copy2)


def evidence_signature(unit):
    """D evidence identity excluding display-only concept membership enrichment."""
    if unit is None:return None
    frames=[{k:v for k,v in f.items() if k!='roles'}|dict(roles=[{k:v for k,v in r.items() if k!='concept_ids'} for r in f.get('roles',[])]) for f in unit['frames']]
    return fingerprint({k:v for k,v in unit.items() if k not in {'concept_ids','frames'}}|dict(frames=frames))


def refine(run):
    from run_textbook_requirement_retrieval import execute,query_plan,find_catalog
    from textbook_requirement_retrieval import build_index
    run=Path(run);analysis=run/'analysis';audit=analysis/'retrieval_refinement_v3';audit.mkdir(exist_ok=True)
    if (audit/'complete.json').exists():return json.loads((audit/'complete.json').read_text())
    start=time.perf_counter();result,_,ranking=load(run);old_units=units_from_D(result)
    old_report=read_report(analysis,result)
    if old_report is None:raise ValueError('A source-valid document background report is required')
    graph=project_concepts(result,limit=default_limit(result),ranking=ranking)
    ids={c['proposition_id'] for c in graph['claims']}
    original=json.loads((analysis/'document_background/requirements.json').read_text())['original']
    original['goals']=[g for g in original['goals'] if g['target']['id'] in ids]
    # One source-grounded search intent per initial target, rather than one per
    # keyword/type pair. It is a retrieval hypothesis, never positive support.
    preferred=['measurement','mechanism','comparison_basis','interpretation','structure_function','term_meaning']
    goals=[]
    for goal in original['goals']:
        if not goal['requirements']:continue
        need=min(goal['requirements'],key=lambda n:preferred.index(n['category']) if n['category'] in preferred else 99)
        goals.append(dict(goal,requirements=[need]))
    plan=dict(original,goals=goals)
    catalog=analysis/'document_background/catalog'
    if not (catalog/'catalog_manifest.json').exists():catalog=find_catalog(run)
    if catalog is None:raise ValueError('Source-verified textbook catalog is required')
    database=build_index(run/'inputs/textbook.pdf',catalog,Path(catalog).parent/'requirement_sparse_index')
    from paper_abstract import extract_abstract
    orientation=extract_abstract(run/'inputs/paper.pdf').get('text','')
    queries=query_plan(plan,audit,database,orientation)
    atomic_json(audit/'search_plan.json',dict(plan=plan,queries=queries,policy='textbook-grounded hypotheses; no presumed explanations'))
    old_pointer=json.loads((analysis/'textbook_retrieval_current.json').read_text())
    atomic_json(audit/'previous_textbook_pointer.json',old_pointer)
    retrieved=execute(run,budget=6,document_plan=plan,document_queries=queries,defer_review=True,catalog_override=catalog,
                      paragraph_token_budget=3500,D_prompt_budget=14000,requirement_priorities={q['id']:1 for q in queries},priority_context=orientation)
    result,_,_=load(run);new_units=units_from_D(result)
    tasks=json.loads((analysis/'document_background/tasks.json').read_text());tasks=deepcopy(tasks)
    old_goals={g['target']['id']:g for g in old_report['goals']};reviews={};invalidated=[]
    for task in tasks:
        target=task['goal']['target']['id'];previous=old_goals.get(target)
        if target not in new_units:invalidated.append(target);continue
        task['goal']['target']=new_units[target];task['components']=components(new_units[target])
        stable=previous and evidence_signature(previous['target'])==evidence_signature(new_units[target])
        if stable:
            for row in previous['coverage']['covered']:
                bid=row['unit_id']
                if bid not in old_units or bid not in new_units or evidence_signature(old_units[bid])!=evidence_signature(new_units[bid]):stable=False;break
        if stable and (previous['coverage']['status']!='not_reviewed' or previous['coverage'].get('review_completed')):reviews[target]=previous['coverage']
        elif previous:invalidated.append(target)
    added={k:u for k,u in new_units.items() if k not in old_units and u['source']=='base'}
    linkage=result.get('textbook_retrieval',{}).get('unit_requirements',{})
    lookup={q['id']:q for q in queries};needs={g['target']['id']:g['requirements'] for g in plan['goals']}
    for task in tasks:
        target=task['goal']['target']['id']
        if target not in ids:continue
        candidates={u['id']:u for u in task['candidates'] if u['id'] in new_units and evidence_signature(u)==evidence_signature(new_units[u['id']])}
        for need in needs.get(target,[]):
            q=lookup[need['id']]
            pool=[u for k,u in added.items() if need['id'] in linkage.get(k,[])]
            if not pool:pool=list(added.values())
            for row in rank_requirement_candidates(pool,q['query'],need['category'],search_intent=q,limit=5):candidates[row['unit']['id']]=row['unit']
        task['candidates']=list(candidates.values())
        # Reassess only targets whose evidence set actually changed.
        before=next(t for t in json.loads((analysis/'document_background/tasks.json').read_text()) if t['goal']['target']['id']==target)
        if set(candidates)!={u['id'] for u in before['candidates']}:reviews.pop(target,None)
    previous_reviews=deepcopy(reviews)
    for target,previous in old_goals.items():
        if target in new_units and evidence_signature(previous['target'])==evidence_signature(new_units[target]) and (previous['coverage']['status']!='not_reviewed' or previous['coverage'].get('review_completed')):
            if all(row['unit_id'] in old_units and row['unit_id'] in new_units and evidence_signature(old_units[row['unit_id']])==evidence_signature(new_units[row['unit_id']]) for row in previous['coverage']['covered']):previous_reviews.setdefault(target,previous['coverage'])
    selected=[t for t in tasks if t['goal']['target']['id'] in ids and t['goal']['target']['id'] not in reviews]
    new_e=0;errors=[]
    for i,batch in enumerate(batches_for(selected)):
        saved=assess_batch(audit,'refined_'+str(i),batch,os.environ['OPENAI_MODEL']);reviews.update(saved.get('answers',{}));new_e+=not saved.get('reused',False)
        errors.extend(saved.get('errors',[]))
    incomplete_supplement=[t['goal']['target']['id'] for t in selected if t['goal']['target']['id'] not in reviews]
    for target in incomplete_supplement:
        if target in previous_reviews:reviews[target]=previous_reviews[target]
    # All writes occur in the separate run. Preserve previous report/tasks there too.
    folder=analysis/'document_background';history=folder/'report_history'/('search_refinement_'+str(time.time_ns()));history.mkdir(parents=True)
    for name in ['report.json','tasks.json','source_review_exclusions.json']:
        if (folder/name).exists():shutil.copy2(folder/name,history/name)
    atomic_json(folder/'tasks.json',tasks)
    atomic_json(folder/'report.json',report_for(tasks,reviews,fingerprint(new_units)))
    summary=dict(status='complete' if all(id in reviews for id in ids) else 'partial',seconds=round(time.perf_counter()-start,3),
        initial_targets=len(ids),new_search_queries=len(queries),query_generation_requests=1,new_textbook_units=len(added),
        new_E_requests=int(new_e),reassessed_targets=len(selected),invalidated_old_reviews=len(invalidated),E_validation_errors=errors,incomplete_supplement_targets=incomplete_supplement,
        retrieval=retrieved,source_runs_preserved=True,policy='bounded recall repair; no forced increase in positive explanations')
    atomic_json(audit/'complete.json',summary);prepare_initial_map(run)
    return summary


def repair_pending(run,source):
    """Keep source-identical prior reviews and retry missing initial E singly once."""
    run,source=Path(run),Path(source);folder=run/'analysis/document_background';audit=run/'analysis/retrieval_refinement_v3'
    result,_,ranking=load(run);units=units_from_D(result);report=read_report(run/'analysis',result)
    prior_result,_,_=load(source);prior=read_report(source/'analysis',prior_result);prior_units=units_from_D(prior_result)
    tasks=json.loads((folder/'tasks.json').read_text());by_id={t['goal']['target']['id']:t for t in tasks}
    reviews={g['target']['id']:g['coverage'] for g in report['goals'] if g['coverage']['status']!='not_reviewed' or g['coverage'].get('review_completed')}
    restored=[]
    for goal in prior['goals']:
        target=goal['target']['id'];coverage=goal['coverage']
        if target in reviews or target not in by_id or target not in units:continue
        if evidence_signature(goal['target'])!=evidence_signature(units[target]):continue
        if not (coverage['status']!='not_reviewed' or coverage.get('review_completed')):continue
        if any(row['unit_id'] not in units or row['unit_id'] not in prior_units or evidence_signature(units[row['unit_id']])!=evidence_signature(prior_units[row['unit_id']]) for row in coverage['covered']):continue
        # Restore evidence, never a verdict for changed source content.
        candidates={u['id']:u for u in by_id[target]['candidates']}
        for row in coverage['covered']:candidates[row['unit_id']]=units[row['unit_id']]
        by_id[target]['candidates']=list(candidates.values());reviews[target]=coverage;restored.append(target)
    graph=project_concepts(result,limit=default_limit(result),ranking=ranking);ids={c['proposition_id']for c in graph['claims']}
    # A failed supplemental E must not erase a completed original review.
    missing=[by_id[id] for id in ids if id not in reviews and id in by_id]
    requests=0;errors=[]
    for task in missing:
        saved=assess_batch(audit,'single_retry_'+fingerprint(task)[:15],[task],os.environ['OPENAI_MODEL']);reviews.update(saved.get('answers',{}));requests+=not saved.get('reused',False);errors.extend(saved.get('errors',[]))
    history=folder/'report_history'/('preserved_sources_'+str(time.time_ns()));history.mkdir(parents=True)
    shutil.copy2(folder/'report.json',history/'report.json');shutil.copy2(folder/'tasks.json',history/'tasks.json')
    atomic_json(folder/'tasks.json',tasks);atomic_json(folder/'report.json',report_for(tasks,reviews,fingerprint(units)))
    summary=dict(restored_source_identical_reviews=len(restored),single_retry_requests=int(requests),validation_errors=errors)
    atomic_json(audit/'preservation_repair.json',summary);summary['initial_map']=prepare_initial_map(run)
    return summary


def review_components(run,source,scenario_only=False):
    """Use existing textbook D, with candidate diversity for individual roles."""
    run=Path(run);folder=run/'analysis/document_background';audit=run/'analysis/retrieval_refinement_v3'
    result,_,ranking=load(run);units=units_from_D(result);pool=[u for u in units.values() if u['source']=='base']
    report=read_report(run/'analysis',result);reviews={g['target']['id']:g['coverage'] for g in report['goals']}
    goals={g['target']['id']:g for g in report['goals']};tasks=json.loads((folder/'tasks.json').read_text())
    ids={c['proposition_id']for c in project_concepts(result,limit=default_limit(result),ranking=ranking)['claims']}
    selected=[]
    for task in tasks:
        target=task['goal']['target'];coverage=reviews.get(target['id'],{})
        if target['id'] not in ids:continue
        if scenario_only and not ('HNH' in target['quote'] or 'delayed tests' in target['quote']):continue
        if not scenario_only and any(r['function']!='defines_term' for r in coverage.get('covered',[])):continue
        category='mechanism' if 'mechanism' in target['types'] else 'comparison_basis' if 'comparison' in target['types'] else 'interpretation'
        parts=[p for p in components(target) if p['role']!='assertion_relation']
        queues=[rank_requirement_candidates(pool,p['text'],category,limit=2,answer_types=['definition','property','mechanism','procedure','model_principle']) for p in parts]
        candidates={r['unit_id']:units[r['unit_id']] for r in coverage.get('covered',[]) if r['unit_id'] in units}
        for rank in range(2):
            for queue in queues:
                if len(queue)>rank and len(candidates)<14:candidates.setdefault(queue[rank]['unit']['id'],queue[rank]['unit'])
        task['candidates']=list(candidates.values())
        parent=next((e.get('parent_quote','') for e in result['events'] if e['event_id'] in target['event_ids']),'')
        task['source_context']=parent[:4000] if parent!=target['quote'] else ''
        selected.append(task)
    history=folder/'report_history'/('component_candidates_'+str(time.time_ns()));history.mkdir(parents=True)
    for name in ['tasks.json','report.json']:shutil.copy2(folder/name,history/name)
    errors=[];requests=0
    for task in selected:
        saved=assess_batch(audit,'components_'+fingerprint(task)[:18],[task],os.environ['OPENAI_MODEL']);requests+=not saved.get('reused',False);errors.extend(saved.get('errors',[]))
        # Invalid supplemental attempts never erase a previous validated result.
        reviews.update(saved.get('answers',{}))
    atomic_json(folder/'tasks.json',tasks);atomic_json(folder/'report.json',report_for(tasks,reviews,fingerprint(units)))
    summary=dict(targets=len(selected),requests=int(requests),new_textbook_D_requests=0,validation_errors=errors,candidate_policy='role_diverse_top14_existing_D')
    atomic_json(audit/'component_review.json',summary);return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source-root',type=Path,required=True);parser.add_argument('--output-root',type=Path,required=True);parser.add_argument('--case-suffix');parser.add_argument('--repair-pending',action='store_true');parser.add_argument('--components',action='store_true');parser.add_argument('--scenario-only',action='store_true')
    args=parser.parse_args();args.output_root.mkdir(parents=True,exist_ok=True)
    for source in sorted(args.source_root.iterdir()):
        if not (source/'analysis/document_background/tasks.json').exists() or args.case_suffix and not source.name.endswith(args.case_suffix):continue
        target=args.output_root/source.name
        if not target.exists():clone_run(source,target)
        summary=review_components(target,source,args.scenario_only) if args.components else repair_pending(target,source) if args.repair_pending else refine(target);print(json.dumps(dict(run=source.name,**summary)),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps(dict(status='failed',error_type=type(exc).__name__,source_runs_preserved=True)),flush=True)
        raise SystemExit(1)
