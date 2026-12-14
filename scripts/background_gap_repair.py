"""Targeted second-chance retrieval for important reading needs; no full D rerun."""
import argparse,json,re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from stable_qwen import atomic_json,fingerprint
from kg_bundle import digest
from reading_foundations import safe_call,validate_answers,counts,REVIEW,ADJUDICATE

from reading_prompts import GAP_PLAN as PLAN,ADAPT
GUARD=""
SPAN_REVIEW=REVIEW+"\nInstead of target_span return target_part: one zero-based index of a supplied target_parts item; it must locate only the supported aspect. All other review fields remain unchanged."
PROMPT_KEY=fingerprint([PLAN,ADAPT,SPAN_REVIEW,ADJUDICATE,'diverse_conjunctive_rerank_v3','intent_from_question_v1'])


def binding(run):
    from prepared_background import initial_targets
    targets,_=initial_targets(run)
    return sorted(targets,key=lambda t:t['id']),digest(Path(run)/'inputs/textbook.pdf')


def read_report(run):
    path=Path(run)/'analysis/background_gap_repair/report.json'
    if not path.is_file():return {}
    report=json.loads(path.read_text());targets,book=binding(run)
    if report.get('prompt_key')!=PROMPT_KEY or report.get('source_key')!=fingerprint(targets) or report.get('textbook_sha256')!=book:return {}
    return report


def candidates(database,requirement,target,limit=12):
    from reading_foundations import candidate_passages
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    from textbook_requirement_retrieval import connect,search,assemble_passages
    pool=candidate_passages(database,requirement,target,limit=30)
    # Exact multiword channels are retained before generic OR-query matches.
    with connect(database) as con:
        for phrase in [requirement['label'],*requirement['terms']]:
            pool.extend(assemble_passages(database,search(con,phrase,'body',8,require_all=True)))
    unique={p['id']:p for p in pool}
    token=lambda s:set(re.findall(r'[a-z][a-z0-9-]{2,}',s.lower()))-ENGLISH_STOP_WORDS-{'theory','principle','method','process','effect','specific','general'}
    phrases=[token(s) for s in [requirement['label'],*requirement['terms']]];query=set().union(*phrases)
    frequency=Counter(w for p in unique.values() for w in token(p['text']))
    def score(p):
        text=token(p['text']);head=token(p.get('heading',''))
        exact=sum(1 for q in phrases if len(q)>=2 and q<=text)
        coverage=sum(1/(1+frequency[w]) for w in query&text)
        return 5*exact+coverage+len(head&query)*.12
    ranked=sorted(unique.values(),key=lambda p:(-score(p),p['page'],p['id']));out=[];pages=Counter()
    for p in ranked:
        if pages[p['page']]>=2:continue
        if re.search(r'(?:^| > )(?:References|Bibliography|Review Questions|Key Terms|Summary|Chapter Summary)(?:$| > )',p.get('heading',''),re.I):continue
        out.append(p);pages[p['page']]+=1
        if len(out)>=limit:break
    return out


def execute(run):
    from prepared_background import read_prepared
    from reading_foundations import database_for
    from paper_claim_relations import read_report as peer_report
    from evidence_sentences import split_sentences
    run=Path(run);saved=read_report(run)
    from execution_protocol import cache_allowed
    if saved and cache_allowed(run):return dict(requests=0,cached=True,counts=saved['counts'])
    base=read_prepared(run);targets,book=binding(run);lookup={t['id']:t for t in targets};folder=run/'analysis/background_gap_repair';costs=[]
    payload=dict(targets=[dict(t,existing_questions=[dict(question=r['question'],status=r['status'],not_for_preparation=r.get('not_for_preparation',False)) for r in base.get('requirements',[]) if r['target']==t['id']]) for t in targets],paper_relationships=[dict(left=r['left'],right=r['right'],type=r['type'],explanation=r['explanation']) for r in peer_report(run).get('relations',[]) if r['type']!='none'])
    value,cost=safe_call(folder,'missing_needs',PLAN,payload,4096,thinking_mode='disabled');costs.append(cost)
    try:requirements=validate_plan(value,lookup)
    except (ValueError,KeyError,TypeError) as exc:
        value,cost=safe_call(folder,'missing_needs_schema_repair',PLAN+'\nRepair the schema error. Use only supplied target IDs; at most six needs total and two per target; each search phrase has at most FIVE words. Do not add claims to repair formatting.',dict(payload,previous=value,validation_error=str(exc)),4096,thinking_mode='disabled');costs.append(cost)
        requirements=validate_plan(value,lookup)
    database=database_for(run);jobs=[];previews={};adapt_rows=[]
    for r in requirements:
        passages=candidates(database,r,lookup[r['target']]);rows={f'C{i+1}':dict(p,sentences=split_sentences(p['text'][:4300])) for i,p in enumerate(passages)}
        id=str(len(adapt_rows)+1);previews[id]=dict(requirement=r,candidates=rows)
        adapt_rows.append(dict(id=id,target=lookup[r['target']],proposed=r,existing_questions=[dict(question=q['question'],status=q['status']) for q in base.get('requirements',[]) if q['target']==r['target'] and q['status'] in {'confirmed','partial'}],textbook_previews=[dict(id=alias,heading=p['heading'],text=p['text'][:2800]) for alias,p in rows.items()]))
    if adapt_rows:
        value,cost=safe_call(folder,'source_grounded_questions',ADAPT,dict(needs=adapt_rows),6144,thinking_mode='disabled');costs.append(cost)
        def validate_adapted(value):
            rows=validate_plan(value,lookup);seen=set()
            for r in rows:
                original=previews.get(r.get('need'))
                if not original or r['target']!=original['requirement']['target'] or r.get('seed') not in original['candidates'] or r['need'] in seen:raise ValueError('Foreign or duplicate question seed')
                seen.add(r['need'])
            return rows
        try:adapted=validate_adapted(value)
        except (ValueError,KeyError,TypeError) as exc:
            value,cost=safe_call(folder,'source_grounded_questions_schema_repair',ADAPT+'\nRepair only the stated schema error. Keep exact original target IDs, need IDs and source seed IDs. At most one question per need and two per target; omit unsupported needs rather than adding knowledge.',dict(needs=adapt_rows,previous=value,validation_error=str(exc)),6144,thinking_mode='disabled');costs.append(cost)
            adapted=validate_adapted(value)
        for r in adapted:
            original=previews.get(r.get('need'))
            if not original or r['target']!=original['requirement']['target'] or r.get('seed') not in original['candidates']:raise ValueError('Foreign question seed')
            seed=original['candidates'][r['seed']];passages=candidates(database,r,lookup[r['target']]);rows=[seed,*[p for p in passages if p['id']!=seed['id']]][:12]
            jobs.append(dict(id=str(len(jobs)+1),requirement=r,target=lookup[r['target']],candidates={f'C{i+1}':dict(p,sentences=split_sentences(p['text'][:4300])) for i,p in enumerate(rows)}))
    atomic_json(folder/'candidates.json',dict(source_key=fingerprint(targets),jobs=jobs))
    from reading_foundations import payload_for as original_payload
    def payload_for(job):return dict(original_payload(job),target_parts=[dict(index=i,text=s) for i,s in enumerate(target_parts(job))])
    accepted={};errors=[]
    for start in range(0,len(jobs),2):
        batch=jobs[start:start+2]
        try:
            value,cost=safe_call(folder,'gap_review_'+str(start),SPAN_REVIEW,dict(questions=[payload_for(j) for j in batch]),8192,thinking_mode='disabled');costs.append(cost)
        except (ValueError,TypeError) as exc:
            # A malformed optional batch must not discard already verified work.
            # Retry smaller independent questions, never repair scientific content locally.
            rows=[]
            for job in batch:
                try:
                    single,cost=safe_call(folder,'gap_single_'+job['id'],SPAN_REVIEW,dict(questions=[payload_for(job)]),6144,thinking_mode='disabled');costs.append(cost)
                    rows.extend(single.get('reviews',[]))
                except (ValueError,TypeError) as single_exc:
                    errors.append(dict(id=job['id'],stage='gap_review',error=str(single_exc),status='unreviewed'))
            value=dict(reviews=rows)
            errors.append(dict(stage='gap_batch_recovered',error=str(exc)))
        reviewed,failed=validate_answers(resolve_parts(value,batch),batch,book)
        missing=[j for j in batch if j['id'] not in reviewed]
        if missing:
            try:
                fixed,cost=safe_call(folder,'gap_schema_repair_'+str(start),SPAN_REVIEW+'\nRepair the stated validation error. target_span must be a short exact ENGLISH substring of TARGET. Do not promote uncertainty to satisfy formatting.',dict(questions=[payload_for(j) for j in missing],validation_errors=failed),8192,thinking_mode='disabled');costs.append(cost)
                repaired,failed=validate_answers(resolve_parts(fixed,missing),missing,book);reviewed.update(repaired)
            except (ValueError,TypeError) as exc:
                failed.append(dict(stage='gap_schema_repair',error=str(exc),status='unreviewed'))
        accepted.update(reviewed);errors.extend(failed)
    entries=[accepted.get(j['id'],dict(j['requirement'],status='needs_review',scope='unknown',source=None,sources=[],knowledge_type=j['requirement']['type'],limitation='이번 검색 후보의 설명 관계를 확인하지 못했습니다.')) for j in jobs]
    positives=[r for r in entries if r['status'] in {'confirmed','partial'}]
    for start in range(0,len(positives),3):
        batch=positives[start:start+3];payload=dict(foundations=[dict(id=r['id'],question=r['question'],intent=r['intent'],target=lookup[r['target']]['quote'],source_quotes=[s['quote'] for s in r['sources']],proposed=dict(explanation=r['explanation'],bridge=r['bridge'],limitation=r['limitation'])) for r in batch])
        value,cost=safe_call(folder,'gap_scope_check_'+str(start),ADJUDICATE+GUARD,payload,6144,thinking_mode='disabled');costs.append(cost);decisions={d.get('id'):d for d in value.get('decisions',[])}
        for r in batch:
            d=decisions.get(r['id'],{})
            if d.get('keep') is not True or d.get('status') not in {'confirmed','partial'} or any(not isinstance(d.get(k),str) or len(d[k])<8 for k in ['explanation','bridge','limitation']):r.update(status='needs_review',source=None,sources=[],limitation=d.get('reason','독립 범위 검토가 완료되지 않았습니다.'))
            else:r.update(status='partial' if r['status']=='partial' else d['status'],explanation=d['explanation'],bridge=d['bridge'],limitation=d['limitation'])
    report=dict(prompt_key=PROMPT_KEY,source_key=fingerprint(targets),textbook_sha256=book,requirements=entries,counts=counts(entries),costs=costs,validation_errors=errors,policy='bounded_additional_search_not_evidence_of_textbook_absence_or_mastery')
    path=folder/'report.json'
    if path.exists():atomic_json(folder/'prior_reports'/(fingerprint(json.loads(path.read_text()))+'.json'),json.loads(path.read_text()))
    atomic_json(path,report)
    return dict(requests=sum(c['requests'] for c in costs),cached=False,counts=report['counts'],validation_errors=len(errors))


def target_parts(job):
    from document_flow import evidence_span
    target=job['target'];phrases=[job['requirement']['anchor']]
    for frame in target.get('frames',[]):
        phrases.extend(r['text'] for r in frame.get('roles',[]))
    phrases.extend(re.split(r'[,;]|\b(?:whereas|then|because)\b',target['quote']))
    out=[]
    for phrase in phrases:
        actual=evidence_span(target['quote'],phrase.strip())
        if actual and len(actual)>=3 and actual not in out:out.append(actual)
    return out or [target['quote']]


def resolve_parts(value,jobs):
    out=deepcopy(value);lookup={j['id']:j for j in jobs}
    for r in out.get('reviews',[]):
        if str(r.get('id')) not in lookup:continue
        parts=target_parts(lookup[str(r['id'])]);index=r.get('target_part')
        if type(index) is int and 0<=index<len(parts):r['target_span']=parts[index]
        elif 'target_part' in r:r['target_span']=''
    return out


def validate_plan(value,lookup):
    out=[];by_target=Counter()
    from prepared_background import question_intent
    for original in value.get('requirements',[]):
        r=dict(original,intent=question_intent(original.get('question',''),original.get('intent')))
        if r.get('target') not in lookup or by_target[r['target']]>=2 or len(out)>=6:raise ValueError('Invalid gap target/budget')
        if r.get('intent') not in {'what','why','how','when','compare'} or r.get('type') not in {'definition','property','mechanism','procedure','model_principle','comparison'}:raise ValueError('Invalid gap type')
        if not isinstance(r.get('question'),str) or not 8<=len(r['question'])<=150 or not isinstance(r.get('label'),str):raise ValueError('Invalid gap question')
        if not isinstance(r.get('terms'),list) or not 2<=len(r['terms'])<=4:raise ValueError('Invalid gap terms: each need requires 2-4 phrases')
        for term in r['terms']:
            if not isinstance(term,str) or not 1<=len(term.split())<=12:
                raise ValueError(f'Invalid gap terms for {r["target"]}: {term!r}; phrase exceeds the bounded twelve-word search limit')
        from document_flow import evidence_span
        anchor=evidence_span(lookup[r['target']]['quote'],r.get('anchor',''))
        basis='exact_search_anchor' if anchor and len(anchor)>=3 else 'whole_target_context'
        if basis=='whole_target_context':anchor=lookup[r['target']]['quote']
        out.append(dict(r,id='gap_'+fingerprint([r['target'],r['question']])[:20],anchor=anchor,target_event_id=lookup[r['target']]['event_id'],anchor_basis=basis,knowledge_type=r['type'],priority='gap_repair',route='targeted_gap_review'))
        by_target[r['target']]+=1
    return out


def merge(run,base):
    report=read_report(run)
    if not report:return base
    from reading_editorial import apply
    value=deepcopy(base);additions=apply(run,'background_gap_repair',report['requirements']);ids={r['id'] for r in value['requirements']}
    value['requirements']=[r for r in additions if r['id'] not in ids and r['status'] in {'confirmed','partial'} and not r.get('not_for_preparation')]+value['requirements'];value['counts'].update(counts(value['requirements']))
    value['gap_repair']=dict(counts=counts(additions),policy=report['policy']);return value

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);a=p.parse_args();print(json.dumps(execute(a.run),ensure_ascii=False))
