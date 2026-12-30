"""Question-first textbook foundations with diverse retrieval and joint source review.

Saved source-bound supplements extend existing results; GET requests never call a model.
"""

from prompt_store import prompt_text
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path

from stable_qwen import atomic_json, fingerprint, MODEL

VERSION = 'reading_foundations_v2'
from reading_prompts import DISCOVER,PLAN,REVIEW,ADJUDICATE
AUDIT=REVIEW
PROMPT_KEY = fingerprint([VERSION, DISCOVER, PLAN, REVIEW, AUDIT, ADJUDICATE,'scientific_abbreviations_v1','foundation_reasoning_low','independent_batches4','plan_batches2','question_intent_tokens_v2','bullet_procedures_retained'])


def safe_call(folder,stage,system,payload,max_tokens=7168,thinking_mode='server_default', *, json_parser=None):
    """One bounded JSON repair, retaining raw failures in the existing request log."""
    import time
    from prepared_background import call
    failed=[]
    options = {} if json_parser is None else {"json_parser": json_parser}
    for attempt in range(2):
        started=time.perf_counter()
        try:
            value,cost=call(folder,stage+('_json_repair' if attempt else ''),system+(
                prompt_text("reading_foundations", "shared_json_repair") if attempt else ''),payload,min(14336,max_tokens*2) if attempt else max_tokens,thinking_mode=thinking_mode,**options)
            return value,dict(cost,requests=cost['requests']+len(failed),seconds=cost['seconds']+sum(failed),json_retries=len(failed))
        except (ValueError,TypeError):
            failed.append(round(time.perf_counter()-started,3))
            if attempt:raise


def database_for(run):
    from run_textbook_requirement_retrieval import find_catalog
    from textbook_requirement_retrieval import build_index
    catalog = Path(run) / 'analysis/document_background/catalog'
    if not (catalog / 'catalog_manifest.json').is_file():
        catalog = find_catalog(Path(run))
    if catalog is None:
        from textbook_catalog import build
        catalog = Path(run) / 'analysis/reading_foundations/catalog'
        build(Path(run) / 'inputs/textbook.pdf', catalog)
    return build_index(Path(run) / 'inputs/textbook.pdf', catalog, Path(catalog).parent / 'requirement_sparse_index')


def base_key(report):
    return fingerprint([report['source_key'], report['textbook_sha256'], report['prompt_key'],
                        report['targets'], report['requirements']])


def exercise(text):
    import re
    return bool(re.match(r"^\s*(?:\d+[.)]\s*)?(?:(?:figure questions|what if|visual skills|make connections|interpret the data|scientific inquiry)\b|(?:describe|explain|define|compare|list|discuss|identify)\b|(?:how|why|what|which)\b[^?]{0,250}\?)",text,re.I))


def page_evidence(database, rows, requirement, limit):
    """Revisit candidate pages. Keep distinct source blocks, with the same review budget."""
    import re
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    from textbook_requirement_retrieval import connect, publisher_rows
    def tokens(s):
        return [re.sub(r'(?:ation|ing|s)$','',w) for w in re.findall('[a-z]{3,}',s.lower()) if w not in ENGLISH_STOP_WORDS]
    topics=[requirement['label'],*requirement['terms'],requirement.get('anchor','')]
    words=set(tokens(' '.join(topics)))
    pairs={pair for t in topics for pair in zip(tokens(t),tokens(t)[1:])}
    def score(text):
        ts=tokens(text)
        matches=set(ts)&words
        if not matches:return 0
        phrase=len(set(zip(ts,ts[1:]))&pairs)
        definition=any(re.search(r'\b'+re.escape(t.lower())+r'(?:, the | is | refers to | means |: )',text.lower()) for t in topics if t)
        causal=bool(re.search(r'\b(because|causes?|suggesting that|initiated by|leads? to|as a result|due to|for example|therefore|higher|lower)\b',text,re.I))
        return len(matches)+3*phrase+6*definition+2*causal
    pages=list(dict.fromkeys(r['page'] for r in rows if r.get('kind')=='body' and r.get('page')))
    if not pages or not words:return rows[:limit]
    used={i for r in rows for i in r.get('extra',{}).get('source_unit_ids',[r['id']])}
    additions=[]
    with connect(database) as con:
        sql="SELECT * FROM docs WHERE kind='body' AND page IN ("+','.join('?' for _ in pages)+") ORDER BY rowid"
        blocks=publisher_rows(con,[dict(b,extra=json.loads(b['extra'])) for b in con.execute(sql,pages)])
    for b in blocks:
        t=b['text'].strip()
        if re.search(r'(?:^| > )(?:Preface|About OpenStax|References|Bibliography|Answer Key|Review Questions|Critical Thinking Questions|Visual Connection Questions|Key Terms)(?:$| > )',b['heading'],re.I):continue
        if b['id'] in used or len(t)<65 or exercise(t) or re.match(r'^[.a-z]?\s*Figure\s+\d',t):continue
        points=score(t)
        if points>=4:
            additions.append((points,dict(b,paragraph_assembly='single_pdf_block',
                extra=dict(b['extra'],source_unit_ids=[b['id']]))))
    kept=[r for r in rows if r['kind']!='body' or not exercise(r['text'])]
    for points,b in sorted(additions,key=lambda x:-x[0]):
        same=[i for i,r in enumerate(kept) if r['page']==b['page']]
        options=[i for i,r in enumerate(kept) if r['kind']=='body' and not r.get('extra',{}).get('source')=='publisher_table_cell' and (len(same)<2 or i in same)]
        if len(kept)<limit and len(same)<2:
            kept.append(b)
            if len(kept)==limit:break
        elif options:
            i=min(options,key=lambda i:(i<limit-2,score(kept[i]['text']),-i))
            if points>score(kept[i]['text']) and (i>=limit-2 or len(same)>=2):
                kept[i]=b
                break
    return kept[:limit]


def candidate_passages(database, requirement, target, limit=8, *, exclude_page=None):
    """Reserve slots for distinct search channels instead of one term's top fragments."""
    from prepared_background import rank_sources
    from textbook_requirement_retrieval import connect, search, assemble_passages, vocabulary_anchors, referenced_passages
    ranked = rank_sources(database, requirement, target, limit=18)
    channels = [ranked]
    exact_definitions = []
    with connect(database) as con:
        # Search short, conjunctive textbook topics before asking the OR
        # fallback to match a long paper-specific question. Generic measurement
        # wording otherwise promotes unrelated passages containing "measure".
        import re
        generic = re.compile(r'\b(?:measurement|measurements|definition|definitions|comparison|mechanism|mechanisms)\b', re.I)
        phrases = [generic.sub('', requirement['label']).strip(), *requirement['terms']]
        anchor = requirement.get('anchor', '')
        if 2 <= len(anchor.split()) <= 5:
            phrases.append(anchor)
        for phrase in dict.fromkeys(phrases):
            topics = generic.sub('', phrase).strip().split()
            if 2 <= len(topics) <= 5:
                query=' '.join(topics).casefold()
                for row in search(con, query, 'glossary', 5, require_all=True):
                    term=row.get('extra',{}).get('label',row.get('heading','')).casefold()
                    if term and (' '+query+' ').find(' '+term+' ')>=0 and row['id'] not in {r['id'] for r in exact_definitions}:
                        exact_definitions.append(row)
                rows = search(con, ' '.join(topics), 'body', 6, require_all=True)
                if rows:
                    channels.append(assemble_passages(database, rows))
                if len(topics) > 2:
                    for i in range(len(topics)-1):
                        pair = ' '.join(topics[i:i+2])
                        rows = search(con, pair, 'body', 3, require_all=True)
                        if rows:
                            channels.append(assemble_passages(database, rows))
        # Retain capacity for the original diversified search as well.
        channels = channels[:5]
        for phrase in requirement['terms']:
            rows = search(con, phrase, 'body', 5, require_all=True) or search(con, phrase, 'body', 5)
            channels.append(assemble_passages(database, rows))
        anchors = vocabulary_anchors(con, requirement['label'] + ' ' + ' '.join(requirement['terms']), limit=5)
        for anchor in anchors:
            pages = [r['pdf_page'] for r in anchor.get('extra', {}).get('references', []) if r.get('pdf_page')]
            channels.append(assemble_passages(database, referenced_passages(con, pages, ' '.join(requirement['terms']), limit=3)))
    # Table cells carry row identity that is otherwise lost when another
    # fragment on the same page consumes the page-diversity quota.
    table_rows=[r for r in ranked if r.get('extra',{}).get('source')=='publisher_table_cell'
                and (exclude_page is None or not exclude_page(r['page']))][:min(2,limit)]
    out=[r for r in exact_definitions[:2] if exclude_page is None or not exclude_page(r['page'])]
    out.extend(r for r in table_rows if r['id'] not in {item['id'] for item in out})
    out=out[:limit];seen={r['id'] for r in out};pages=Counter(r['page'] for r in out)
    if len(out)>=limit:return out
    for index in range(max([len(c) for c in channels] or [0])):
        for channel in channels:
            if index >= len(channel):
                continue
            row = channel[index]
            if exclude_page is not None and exclude_page(row['page']):
                continue
            import re
            heading=row.get('heading','');text=row['text'].strip()
            if re.search(r'(?:^| > )(?:Preface|About OpenStax|References|Bibliography|Answer Key|Review Questions|Critical Thinking Questions|Visual Connection Questions|Key Terms)(?:$| > )',heading,re.I):continue
            # Bullet points also carry real procedures (e.g. study strategies).
            # Exclude learning-objective verbs, not every bulleted explanation.
            if re.match(r'^(?:[•●]\s*(?:Describe|Explain|Discuss|List|Define|Identify)\b|Visit (?:this|the)|Access for free|[a-d]\.\s)',text,re.I):continue
            if row['id'] in seen or pages[row['page']] >= 2:
                continue
            seen.add(row['id']); pages[row['page']] += 1; out.append(row)
            if len(out) >= limit:
                return page_evidence(database,out,requirement,limit)
    return page_evidence(database,out,requirement,limit)


def validate_answers(value, jobs, book_hash):
    from prepared_background import validate_reviews, review_rows
    by_id = {j['id']: j for j in jobs}; out = {}; errors = []
    for row in review_rows(value):
        try:
            job = by_id[str(row['id'])]
            if job['id'] in out:
                raise ValueError('Duplicate question answer')
            evidence = row.get('evidence', [])
            if row.get('state') not in {'clear', 'partial'}:
                out[job['id']] = dict(job['requirement'], status='needs_review', source=None,
                    scope='unknown', relation='none', knowledge_type=job['requirement']['type'],
                    limitation=row.get('limit', '현재 후보에서 설명을 확인하지 못했습니다.'), route='joint_foundation_review')
                continue
            if not 1 <= len(evidence) <= 3:
                raise ValueError('Need 1-3 exact sources')
            if job['requirement']['intent']=='why' and row.get('relation')=='explains_process':
                # A process can give a limited causal premise for a why question.
                # Preserve the limitation and let the final PDF/scope review decide.
                row=dict(row,state='partial',answer='partial',scope='general_principle',relation='provides_principle')
            sources = []
            for selected in evidence:
                alias = str(selected['source'])
                if alias not in job['candidates']:
                    raise ValueError('Foreign source')
                candidate = job['candidates'][alias]
                indices = selected['sentences']
                if not isinstance(indices, list) or not indices or any(type(i) is not int for i in indices):
                    raise ValueError('Invalid evidence indices')
                groups = []
                for index in sorted(set(indices)):
                    if not groups or index != groups[-1][-1]+1:
                        groups.append([index])
                    else:
                        groups[-1].append(index)
                for group in groups:
                    pair = dict(id=job['id'], target=job['target'], requirement=job['requirement'], sentences=candidate['sentences'])
                    valid, failed = validate_reviews(dict(reviews=[dict(row, id=job['id'], sentences=group)]), [pair])
                    if failed or valid[job['id']]['state'] not in {'clear', 'partial'}:
                        reason='; '.join(e['error'] for e in failed) if failed else 'Question intent does not match explanatory relation'
                        raise ValueError(reason)
                    checked = valid[job['id']]
                    if job['requirement']['intent'] in {'how', 'why', 'when'} and row['type'] == 'definition':
                        raise ValueError('Definition cannot satisfy a process question')
                    sources.append(dict(id='passage_'+fingerprint([book_hash, candidate['id'], checked['source_quote']])[:20],
                        source='base', quote=checked['source_quote'], pdf_page=candidate['page'],
                        heading_path=candidate['heading'].split(' > '), types=[row['type']], frames=[],
                        source_kind='reviewed_publisher_passage', source_document_id=candidate['id']))
            out[job['id']] = dict(job['requirement'], status='confirmed' if row['state']=='clear' else 'partial',
                scope=row['scope'], relation=row['relation'], knowledge_type=row['type'], target_span=checked['target_span'],
                explanation=row['what'], bridge=row['bridge'], answered_question=row['answered_question'], limitation=row['limit'],
                source=sources[0], sources=sources, route='joint_foundation_review', triage_state=row['state'])
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(dict(id=row.get('id') if isinstance(row, dict) else None, error=str(exc)))
    errors.extend(dict(id=j['id'],error='Missing foundation review') for j in jobs if j['id'] not in out)
    return out, errors


def payload_for(job):
    return dict(id=job['id'], question=job['requirement']['question'], intent=job['requirement']['intent'],
                label=job['requirement']['label'], target=job['target']['quote'], context=job['target']['source_context'][:1800],
                candidates=[dict(id=alias, heading=c['heading'], sentences=[dict(index=i,text=s) for i,s in enumerate(c['sentences'])]) for alias,c in job['candidates'].items()])


def enrich(run, base):
    from prepared_background import validate_plan
    from evidence_sentences import split_sentences as sentences
    call=safe_call
    run=Path(run); folder=run/'analysis/reading_foundations'; key=base_key(base)
    from execution_protocol import cache_allowed,model_matches
    saved=load_supplement(run,base)
    if not cache_allowed(run) or not model_matches(run,saved):saved={}
    completed={r['target'] for r in saved.get('requirements',[])}
    if saved and {t['id'] for t in base['targets']}<=completed:
        return dict(requests=0,cached=True,counts=saved['counts'])
    targets=[t for t in base['targets'] if t['id'] not in completed]; database=database_for(run); costs=[]; plan_targets=[];planning_rows={}
    discovery,cost=call(folder,'foundation_search_queries',DISCOVER,dict(targets=[dict(id=str(i+1),sentence=t['quote'],context=t['source_context'][:1200],frames=t['frames']) for i,t in enumerate(targets)]),3072);costs.append(cost)
    queries={str(q['target']):q.get('concepts',[]) for q in discovery.get('queries',[])}
    def valid_queries(queries):return set(queries)=={str(i+1) for i in range(len(targets))} and all(isinstance(q,list) and 2<=len(q)<=6 and all(isinstance(term,str) and 2<=len(term.split())<=6 for term in q) for q in queries.values())
    if not valid_queries(queries):
        discovery,cost=call(folder,'foundation_search_queries_repair',DISCOVER+prompt_text("reading_foundations", "search_query_repair"),dict(previous=discovery,targets=[dict(id=str(i+1),sentence=t['quote'],context=t['source_context'][:1000]) for i,t in enumerate(targets)]),3072);costs.append(cost)
        queries={str(q['target']):q.get('concepts',[]) for q in discovery.get('queries',[])}
        if not valid_queries(queries):raise ValueError('Invalid foundational search hypotheses')
    atomic_json(folder/'search_queries.json',dict(base_key=key,queries=queries))
    for i,target in enumerate(targets):
        search_terms=queries[str(i+1)]
        broad=dict(label=search_terms[0],terms=search_terms,intent='how')
        # Broad previews use the full target; precise questions get their own retrieval below.
        from prepared_background import rank_sources
        previews=candidate_passages(database,broad,target,limit=14)
        planning_rows[target['id']]={f'S{n+1}':p for n,p in enumerate(previews)}
        from textbook_requirement_retrieval import connect,vocabulary_anchors
        with connect(database) as con:
            vocabulary=vocabulary_anchors(con,target['quote']+' '+target['source_context'],limit=12)
        plan_targets.append(dict(id=str(i+1),target=target['quote'],context=target['source_context'][:2000],
            frames=target['frames'],existing_questions=[dict(question=r['question'],intent=r['intent'],status=r['status']) for r in base['requirements'] if r['target']==target['id']],
            textbook_vocabulary=[dict(label=v['heading'],text=v['text'][:250]) for v in vocabulary],
            textbook_previews=[dict(id='S'+str(n+1),heading=p['heading'],text=p['text'][:1600]) for n,p in enumerate(previews)]))
    atomic_json(folder/'planning_inputs.json',dict(base_key=key,targets=plan_targets))
    aliases={str(i+1):t['id'] for i,t in enumerate(targets)}
    def plan_batch(batch):
        local_aliases={str(i+1):aliases[p['id']] for i,p in enumerate(batch)}
        local_batch=[dict(p,id=str(i+1)) for i,p in enumerate(batch)]
        spent=[];value,cost=call(folder,'foundation_plan',PLAN,dict(targets=local_batch),7168);spent.append(cost)
        value=dict(requirements=[dict(r,target=local_aliases.get(str(r.get('target')),r.get('target'))) for r in value.get('requirements',[])])
        batch_targets=[t for t in targets if t['id'] in local_aliases.values()]
        try:requirements=validate_plan(value,batch_targets)
        except ValueError as exc:
            repaired,cost=call(folder,'foundation_plan_repair',PLAN+prompt_text("reading_foundations", "question_plan_repair"),dict(targets=local_batch,previous=value,validation_error=str(exc)),7168);spent.append(cost)
            repaired=dict(requirements=[dict(r,target=local_aliases.get(str(r.get('target')),r.get('target'))) for r in repaired.get('requirements',[])])
            requirements=validate_plan(repaired,batch_targets)
        return requirements,spent
    requirements=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for rows,spent in pool.map(plan_batch,[plan_targets[i:i+2] for i in range(0,len(plan_targets),2)]):requirements.extend(rows);costs.extend(spent)
    lookup={t['id']:t for t in targets};jobs=[]
    for r in requirements:
        rows=candidate_passages(database,r,lookup[r['target']])
        seed=planning_rows[r['target']].get(r.get('seed_id'))
        if seed:
            rows=[seed,*[d for d in rows if d['id']!=seed['id']]][:8]
        candidates={f'C{i+1}':dict(row,sentences=sentences(row['text'][:4300])) for i,row in enumerate(rows)}
        jobs.append(dict(id=str(len(jobs)+1),requirement=r,target=lookup[r['target']],candidates=candidates))
    atomic_json(folder/'candidates.json',dict(version=VERSION,base_key=key,jobs=jobs))
    def review_batch(batch):
        value,cost=call(folder,'joint_foundation_review',REVIEW,dict(questions=[payload_for(j) for j in batch]),7168)
        reviewed,errors=validate_answers(value,batch,base['textbook_sha256'])
        missing=[j for j in batch if j['id'] not in reviewed]
        if missing:
            repair_payload=dict(questions=[dict(payload_for(j),previous=next((r for r in value.get('reviews',[]) if str(r.get('id'))==j['id']),{})) for j in missing],validation_errors=errors)
            fixed,repair_cost=call(folder,'foundation_schema_repair',AUDIT+prompt_text("reading_foundations", "foundation_answer_repair"),repair_payload,7168)
            repaired,remaining=validate_answers(fixed,missing,base['textbook_sha256']);reviewed.update(repaired)
            value['reviews']=[r for r in value.get('reviews',[]) if str(r.get('id')) not in {j['id'] for j in missing}]+fixed.get('reviews',[])
            errors=remaining
        else:repair_cost=None
        proposed=[j for j in batch if reviewed.get(j['id'],{}).get('status') in {'confirmed','partial'}]
        spent=[cost]+([repair_cost] if repair_cost else [])
        if proposed:
            payload=[]
            for j in proposed:
                original=next(r for r in value['reviews'] if str(r['id'])==j['id'])
                cited={str(e['source']) for e in original['evidence']}
                item=payload_for(j);item['candidates']=[c for c in item['candidates'] if c['id'] in cited];item['proposed']=original;payload.append(item)
            audited,cost=call(folder,'foundation_scope_audit',AUDIT,dict(questions=payload),7168);spent.append(cost)
            audit_jobs=[dict(j,candidates={alias:c for alias,c in j['candidates'].items() if alias in {str(e['source']) for e in next(r for r in value['reviews'] if str(r['id'])==j['id'])['evidence']}}) for j in proposed]
            accepted,failed=validate_answers(audited,audit_jobs,base['textbook_sha256']);errors.extend(failed)
            for j in proposed:
                if j['id'] in accepted:
                    reviewed[j['id']]=accepted[j['id']]
                else:
                    reviewed.pop(j['id'],None)
        return reviewed,errors,spent
    batches=[jobs[i:i+2] for i in range(0,len(jobs),2)];results={};errors=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for reviewed,failed,spent in pool.map(review_batch,batches):results.update(reviewed);errors.extend(failed);costs.extend(spent)
    entries=[results.get(j['id'],dict(j['requirement'],status='needs_review',source=None,scope='unknown',relation='none',knowledge_type=j['requirement']['type'],limitation='추가 교과서 근거의 검증이 완료되지 않았습니다.',route='joint_foundation_review')) for j in jobs]
    proposed=[r for r in entries if r['status'] in {'confirmed','partial'}]
    if proposed:
        def independent(batch):
            return call(folder,'foundation_independent_check',ADJUDICATE,dict(foundations=[dict(id=r['id'],question=r['question'],intent=r['intent'],target=lookup[r['target']]['quote'],source_quotes=[s['quote'] for s in r['sources']],proposed=dict(explanation=r['explanation'],bridge=r['bridge'],limitation=r['limitation'])) for r in batch]),6144)
        decisions={};checked=dict(decisions=[])
        with ThreadPoolExecutor(max_workers=2) as pool:
            for result,cost in pool.map(independent,[proposed[i:i+4] for i in range(0,len(proposed),4)]):
                costs.append(cost);checked['decisions'].extend(result.get('decisions',[]))
        decisions={r.get('id'):r for r in checked['decisions']}
        atomic_json(folder/'independent_check.json',dict(base_key=key,proposed=proposed,decisions=checked))
        for r in proposed:
            d=decisions.get(r['id'],{})
            if d.get('keep') is not True or d.get('status') not in {'confirmed','partial'} or any(not isinstance(d.get(k),str) or len(d[k])<8 for k in ['explanation','bridge','limitation']):
                r.update(status='needs_review',source=None,sources=[],limitation=d.get('reason','추가 설명 관계의 독립 검증이 완료되지 않았습니다.'))
            else:
                # The independent check may narrow, never promote a partial answer.
                r.update(status='partial' if r['status']=='partial' else d['status'],explanation=d['explanation'],bridge=d['bridge'],limitation=d['limitation'])
    new_requests=sum(c['requests'] for c in costs)
    if saved:
        entries=[*saved['requirements'],*entries];costs=[*saved['costs'],*costs];errors=[*saved.get('validation_errors',[]),*errors]
    report=dict(version=VERSION,prompt_key=PROMPT_KEY,model=os.environ.get('OPENAI_MODEL',MODEL),base_key=key,
                requirements=entries,counts=counts(entries),costs=costs,validation_errors=errors)
    path=folder/'report.json'
    if path.is_file():atomic_json(folder/'prior_reports'/ (fingerprint(json.loads(path.read_text()))+'.json'),json.loads(path.read_text()))
    atomic_json(path,report)
    return dict(requests=new_requests,cached=False,counts=report['counts'],validation_errors=len(errors))


def counts(entries):
    return dict(total=len(entries),confirmed=sum(e['status']=='confirmed' for e in entries),
                partial=sum(e['status']=='partial' for e in entries),needs_review=sum(e['status'] not in {'confirmed','partial'} for e in entries),
                by_intent=dict(Counter(e['intent'] for e in entries)),supported_types=dict(Counter(e['knowledge_type'] for e in entries if e['status'] in {'confirmed','partial'})))


def load_supplement(run,base):
    path=Path(run)/'analysis/reading_foundations/report.json'
    if not path.is_file():return {}
    value=json.loads(path.read_text())
    if value.get('version')!=VERSION or value.get('prompt_key')!=PROMPT_KEY or value.get('base_key') not in {base_key(base),*base.get('compatible_preparation_keys',[])}:return {}
    return value


def merge(run,base):
    supplement=load_supplement(run,base)
    if not supplement:return base
    from reading_editorial import apply
    value=deepcopy(base); additions=apply(run,'reading_foundations',supplement['requirements'])
    replacements={r['id'] for r in additions if r['status'] in {'confirmed','partial'}}
    retained=[r for r in value['requirements'] if r['id'] not in replacements];known={r['id'] for r in retained}
    value['requirements']=[dict(r,priority='foundation') for r in additions if r['id'] not in known]+retained
    value['counts'].update(counts(value['requirements']));value['foundation_supplement']=dict(counts=supplement['counts'],validation_errors=len(supplement['validation_errors']))
    return value


def main():
    import argparse,time
    from prepared_background import read_prepared
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',type=Path,required=True);args=parser.parse_args()
    started=time.perf_counter();result=enrich(args.run,read_prepared(args.run,include_enrichment=False))
    print(json.dumps(dict(run=args.run.name,seconds=round(time.perf_counter()-started,3),**result),ensure_ascii=False),flush=True)

if __name__=='__main__':main()
