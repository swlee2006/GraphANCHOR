"""Evidence audit and task feasibility for real demos; never a learner-study score."""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import time

from paper_readiness import snapshot
from stable_qwen import atomic_json

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_RUNS=ROOT/'outputs/readiness_demo_20261206/web_fixture'


def model_measurements(analysis):
    seen=set();rows=[]
    for path in analysis.rglob('*.response.json'):
        body=path.read_bytes();signature=hashlib.sha256(body).hexdigest()
        if signature in seen:continue
        seen.add(signature);v=json.loads(body)
        if v.get('deterministic_recovery'):continue
        # Identical successful seed copies are counted once; a failed request and
        # its later retry remain distinct attempts. Cancelled requests without a
        # response file cannot be measured and are explicitly disclosed below.
        usage=v.get('usage') or {}
        rows.append(dict(status=v.get('status'),seconds=v.get('seconds',0),
                         prompt_tokens=usage.get('prompt_tokens',0),completion_tokens=usage.get('completion_tokens',0)))
    recovery_audits=[json.loads(p.read_text(encoding='utf-8')) for p in analysis.rglob('deterministic_recovery_audit.json')]
    return dict(saved_distinct_D_attempts=len(rows),statuses=dict(Counter(r['status'] for r in rows)),deterministic_recovery_audits=recovery_audits,
                recorded_prompt_tokens=sum(r['prompt_tokens'] for r in rows),
                recorded_completion_tokens=sum(r['completion_tokens'] for r in rows),
                median_saved_D_request_seconds=round(statistics.median(r['seconds'] for r in rows),3) if rows else None,
                limitations=['Interrupted requests without response records are not included; these are not complete billing totals.',
                             'D response copies are deduplicated by content; flow/E request stores use different schemas.'])


def evaluate(run, case):
    run=Path(run);analysis=run/'analysis'
    times=[];value=None
    for _ in range(3):
        started=time.perf_counter();value=snapshot(run);times.append(round(time.perf_counter()-started,3))
    units=value['knowledge'];positive=[u for u in units if u['coverage']['status'] in {'covered','partial'}]
    functions=Counter(row['function'] for u in positive for row in u['coverage']['covered'])
    textbook_units={a['unit']['id']:a['unit'] for u in positive for a in u['coverage']['answers']}
    scope_errors=[];book_ids=set(textbook_units)
    for unit in units:
        for row in unit['coverage']['covered']:
            if row['unit_id'] not in book_ids or row['scope'] not in {'same_scope','general_principle'}:
                scope_errors.append(dict(unit_id=unit['id'],kind='invalid_textbook_support'))
            for part in row['target_parts']:
                if part['text'] not in unit['quote']:scope_errors.append(dict(unit_id=unit['id'],kind='foreign_target_part'))
    statuses=value['analysis']['background_states']
    nonterm=sum(n for f,n in functions.items() if f!='defines_term')
    groups=value['sections'];paragraphs=value['paragraphs'];has_summary=all(p.get('summary') for p in paragraphs)
    task_checks=[
        dict(task='첫 화면에서 논문의 전체 진행을 파악한다',status='available' if len(groups)>=3 and has_summary else 'limited',
             basis=dict(content_groups=len(groups),summarized=value['analysis']['summarized'],paragraphs=len(paragraphs))),
        dict(task='교과서로 이해할 수 있는 내용과 추가 확인할 내용을 구분한다',status='available_for_partial_scope' if positive else 'not_demonstrated',
             basis=dict(background_states=statuses,not_a_readiness_percentage=True)),
        dict(task='용어 복습을 넘어 방법·원리를 이해할 배경을 찾는다',status='candidate_available_needs_semantic_review' if nonterm else 'not_demonstrated',
             basis=dict(explanation_functions=dict(functions))),
        dict(task='교과서 근거와 원문 위치를 확인한다',status='available' if textbook_units and value['analysis'].get('textbook_source_verified') else 'not_demonstrated',
             basis=dict(unique_textbook_units=len(textbook_units),paper_pdf=(run/'inputs/paper.pdf').is_file(),textbook_pdf=(run/'inputs/textbook.pdf').is_file())),
        dict(task='미검토·실패를 배경지식 부족과 구별한다',status='structurally_supported',basis=dict(extraction=value['analysis']['extraction'],scope_errors=scope_errors)),
        dict(task='논문의 새 결과와 읽기 전에 필요한 배경을 구별한다',status='requires_cognitive_walkthrough_and_source_review',basis=case['review_focus'])]
    sampled=[]
    for status in ('covered','partial','unconfirmed','pending'):
        pool=[u for u in units if u['coverage']['status']==status]
        # Evenly spaced original-order examples, including failures/unknowns;
        # never cherry-pick only successful explanations.
        indices=sorted({round(i*(len(pool)-1)/max(1,min(4,len(pool))-1)) for i in range(min(4,len(pool)))}) if pool else []
        for i in indices:
            u=pool[i]
            sampled.append(dict(id=u['id'],quote=u['quote'],pdf_page=u.get('pdf_page'),types=u['types'],coverage=u['coverage']))
    pipeline_path=analysis/'pipeline_status.json'
    pipeline=json.loads(pipeline_path.read_text(encoding='utf-8')) if pipeline_path.is_file() else {}
    flow_progress=analysis/'document_flow/progress.json'
    flow_timing=json.loads(flow_progress.read_text(encoding='utf-8')) if flow_progress.is_file() else {}
    prior=[json.loads(p.read_text(encoding='utf-8')) for p in (analysis/'prior_attempts').glob('*.json')]
    model_stages={}
    for stage,paths in (
        ('D_saved_attempts',analysis.rglob('*.response.json')),
        ('flow_saved_valid_requests',(analysis/'document_flow/requests').glob('*.json')),
        ('E_saved_attempts',(analysis/'document_background/responses').glob('*.json'))):
        models=Counter()
        for path in paths:
            item=json.loads(path.read_text(encoding='utf-8'))
            model=item.get('served_model') or item.get('model')
            if model:models[model]+=1
        model_stages[stage]=dict(models)
    intake=ROOT/'data/cross_domain_textbook_cases'/case['id']/'structure_intake_audit.json'
    curation={}
    for name,relative in [('background','document_background/source_review_exclusions.json'),('flow','document_flow/source_review_corrections.json')]:
        path=analysis/relative
        if path.is_file():
            audit=json.loads(path.read_text(encoding='utf-8'))
            curation[name]=dict(reviewer=audit.get('reviewer'),reviewed_positive_rows=len(audit.get('reviewed_positive_supports',[])),
                excluded_support_rows=len(audit.get('rejections',[])),narrowed_support_rows=len(audit.get('narrowed_supports',[])),
                generated_text_corrections=sum(len(audit.get(k,{})) for k in ('paragraphs','groups')),
                interpretation='Source-bound assistant review; original model responses preserved. This is not independent human validation.')
    return dict(case=case['id'],paper_title=case['paper_title'],run_id=run.name,view_status=value['status'],
                input_preparation=json.loads(intake.read_text(encoding='utf-8')) if intake.is_file() else None,
                analysis=value['analysis'],model_provenance=model_stages,source_review_curation=curation,
                model_comparison_limit='The server model changed during this exercise. Stage/model counts include preserved attempts and copies, not billing totals or a controlled model-speed comparison.',
                task_feasibility=task_checks,source_reference_errors=scope_errors,
                textbook_functions=dict(functions),unique_textbook_units=len(textbook_units),
                graph=dict(groups=len(groups),relations=len(value['relations']),relation_background_states=dict(Counter(r['coverage']['status'] for r in value['relations']))),
                speed=dict(local_reopen_seconds=times,model_requests_for_reopen=0,pipeline=pipeline,prior_attempts=prior,
                           last_flow_run={k:flow_timing.get(k) for k in ('status','model','seconds','paragraphs','summarized','relations')},
                           wall_to_pipeline_completion_seconds=round(pipeline_path.stat().st_mtime-(run/'job.json').stat().st_mtime,3),
                           interpretation='Local reopen excludes model inference. Wall clock includes interruptions, not an uninterrupted benchmark. Standalone flow repair can occur after pipeline completion and is recorded as last_flow_run.'),
                D_measurements=model_measurements(analysis),review_sample=sampled,
                epistemic_status='artifact audit and task feasibility; independent source review and browser walkthrough recorded separately; no student participation or learning-effect measurement',
                cautions=['A candidate explanation is not human-validated correctness.',
                          'Unconfirmed is relative to searched candidates, never proven textbook absence.',
                          'Novel findings are learned from the paper, not automatically readiness deficits.',
                          'No preparation/mastery percentage is inferred from counts or graph distances.'])


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-root',type=Path,default=DEFAULT_RUNS)
    p.add_argument('--case');args=p.parse_args()
    cases=json.loads((ROOT/'configs/readiness_demo_cases_v2.json').read_text(encoding='utf-8'))['cases']
    rows=[]
    for case in cases:
        if args.case and case['id']!=args.case:continue
        run=args.run_root/case['run_id'];status=run/'analysis/pipeline_status.json'
        if not status.is_file() or json.loads(status.read_text()).get('status')!='complete':
            print(json.dumps(dict(case=case['id'],status='not_complete_no_final_evaluation')));continue
        report=evaluate(run,case);atomic_json(run/'analysis/readiness_evaluation.json',report);rows.append(report)
        print(json.dumps({k:report[k] for k in ('case','analysis','textbook_functions','unique_textbook_units','graph')},ensure_ascii=False))
    atomic_json(args.run_root.parent/'evaluation_comparison.json',rows)


if __name__=='__main__':main()
