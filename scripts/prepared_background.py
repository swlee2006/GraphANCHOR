"""Source-bound preparation requirements, compact review and reproducible stage traces.

These reviews answer background QUESTIONS. They never prove a paper's new claim.
"""
import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import re
import time

from stable_qwen import atomic_json,fingerprint,MODEL
from prepared_background_bundles import BUNDLE_POLICY,BUNDLE_PROMPT_KEY
from reading_prompts import PLAN,TRIAGE
DETAIL=TRIAGE
VERIFY=TRIAGE
from kg_bundle import digest
from kg_native_context import source_span
from textbook_requirement_retrieval import connect,search,build_index,vocabulary_anchors,assemble_passages,referenced_passages

VERSION='prepared_background_v7'
TYPES={'definition','property','mechanism','procedure','observation','comparison','model_principle','recommendation'}
INTENTS={'what','why','how','when','compare'}
SUPPORTED={'clear','partial'}




def words(text):
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    out=[]
    for t in re.findall(r'[a-z0-9]+',text.lower()):
        if t in ENGLISH_STOP_WORDS:continue
        if len(t)>5 and t.endswith('ies'):t=t[:-3]+'y'
        elif len(t)>4 and t.endswith('s') and not t.endswith('ss'):t=t[:-1]
        out.append(t)
    return set(out)


def sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9("“])',text) if s.strip()]


def parse_json(raw):
    wrapped=re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```",raw.strip(),re.I)
    return json.loads(wrapped.group(1) if wrapped else raw)


def call(folder,stage,system,payload,max_tokens=4096,thinking_mode='disabled'):
    from background_claim_relations import request_stream
    messages=[dict(role='system',content=system+'\nReturn one valid JSON object only, without Markdown, commentary or a second object.'),dict(role='user',content=json.dumps(payload,ensure_ascii=False))]
    model=os.environ.get('OPENAI_MODEL',MODEL);key=fingerprint([VERSION,model,messages,max_tokens]+([thinking_mode] if thinking_mode!='disabled' else []))
    path=folder/'requests'/(stage+'_'+key[:18]+'.json')
    from execution_protocol import cache_allowed,request_metadata
    caching=cache_allowed(folder)
    if path.is_file() and caching:
        saved=json.loads(path.read_text())
        if saved.get('key')==key and saved.get('finish_reason')=='stop' and saved.get('served_model')==model:
            try:
                value=parse_json(saved['raw']);return value,dict(requests=0,cached=1,seconds=0)
            except (ValueError,TypeError):
                atomic_json(folder/'invalid_responses'/path.name,saved)
    import httpx
    from openai import APIConnectionError
    if path.is_file() and not caching:atomic_json(folder/"prior_requests"/(str(time.time_ns())+"_"+path.name),json.loads(path.read_text()))
    start=time.perf_counter()
    for attempt in range(2):
        try:
            saved=asyncio.run(request_stream(messages,model,start,max_tokens=max_tokens,timeout_seconds=240,**(dict(thinking_mode=thinking_mode) if thinking_mode!='disabled' else {})))
            break
        except (TimeoutError,httpx.TransportError,APIConnectionError) as exc:
            atomic_json(folder/'transport_failures'/(stage+'_'+key[:18]+'_'+str(time.time_ns())+'.json'),dict(stage=stage,key=key,error_type=type(exc).__name__,attempt=attempt+1))
            if attempt:raise
            time.sleep(1)
    atomic_json(path,dict(saved,key=key,stage=stage,thinking_mode=thinking_mode,execution=request_metadata(folder,model,messages,max_tokens,thinking_mode)))
    if saved.get('served_model')!=model:raise ValueError('Unexpected served model')
    if saved.get('finish_reason')!='stop':raise ValueError('Incomplete background preparation response')
    value=parse_json(saved['raw']);return value,dict(requests=1,cached=0,seconds=round(time.perf_counter()-start,3))


def target_record(unit,event_id):
    return dict(id=unit['id'],event_id=event_id,quote=unit['quote'],source_context=unit.get('_preparation_context',''),types=unit['types'],frames=[dict(predicate=f['predicate'],roles=[dict(role=a['role'],text=a['text']) for a in f['roles']],qualifiers=f.get('qualifiers',[])) for f in unit['frames']])


def saved_targets_match(saved,current,units):
    lookup={t['id']:t for t in current}
    for target in saved:
        unit=units.get(target['id'])
        if unit and '_preparation_context' in unit:
            if target.get('event_id') not in unit['event_ids'] or target_record(unit,target['event_id'])!=target:return False
        elif lookup.get(target['id'])!=target:return False
    return True


def initial_targets(run):
    from run_focused_claim_relations import load
    from concept_event_projection import project_concepts
    from reading_scope import default_limit
    from background_requirements import units_from_D
    result,_,ranking=load(run);units=units_from_D(result)
    parents={}
    for event in result['events']:parents.setdefault(event['proposition_id'],event.get('parent_quote','')[:3500])
    for unit in units.values():unit['_preparation_context']=parents.get(unit['id'],'')
    graph=project_concepts(result,limit=ranking.get("recommended_limit") or default_limit(result),ranking=ranking)
    targets=[]
    for c in graph['claims']:
        u=units[c['proposition_id']]
        targets.append(target_record(u,c['event_id']))
    return targets,units


def question_intent(question,fallback):
    q=question.lower()
    if re.search(r'\bwhy\b|(?:^|\s)왜(?:\s|[?!]|$)|이유',q):return 'why'
    if re.search(r'\b(compare|difference|distinguish)\b|차이|구별|구분|다른가|어떻게 다르',q):return 'compare'
    if re.search(r'\bwhen\b|어떤 조건|언제|조건에서',q):return 'when'
    if re.search(r'정의|무엇을 뜻|무슨 뜻|어떤 의미',q):return 'what'
    if re.search(r'^how\b|어떻게|어떤 역할|작동 과정|절차',q):return 'how'
    return fallback


def validate_plan(value,targets):
    lookup={t['id']:t for t in targets};requirements=[];seen=set();per_target=Counter()
    for r in value.get('requirements',[]):
        if not isinstance(r,dict) or r.get('target') not in lookup:raise ValueError('Foreign background target')
        if per_target[r['target']]>=3:continue
        r=dict(r)
        aliases={'definition':'what','property':'what','mechanism':'how','procedure':'how','conditions':'when','comparison':'compare','rationale':'why','model_principle':'why'}
        r['intent']=question_intent(r.get('question',''),aliases.get(r.get('intent'),r.get('intent')))
        if not r.get('label') and isinstance(r.get('terms'),list) and r['terms']:r['label']=r['terms'][0]
        target=lookup[r['target']];anchor=source_span(target['quote'],r.get('anchor',''))
        if r.get('type') not in TYPES:
            if r.get('type') in INTENTS or r.get('type') is None:
                r['type']={'what':'definition','why':'model_principle','how':'mechanism','when':'property','compare':'comparison'}.get(r['intent'])
            if r.get('type') not in TYPES:raise ValueError('Invalid background type')
        # This anchor locates a SEARCH QUESTION, never an explained text span.
        anchor_basis='exact_search_anchor' if anchor and len(anchor)>=3 else 'whole_target_context'
        if anchor_basis=='whole_target_context':anchor=target['quote']
        if not isinstance(r.get('terms'),list) or not 1<=len(r['terms'])<=4:raise ValueError('Invalid search terms')
        if any(not isinstance(t,str) or not 1<=len(t.split())<=12 for t in r['terms']):raise ValueError('Invalid or excessive search phrase')
        # A six-word scientific phrase is a search hint, not an invalid fact.
        # Prefer short phrases in the prompt; retain bounded longer phrases
        # verbatim and disclose them instead of aborting every target.
        if any(len(t.split())>5 for t in r['terms']):r['search_format_warnings']=['Longer search phrase retained verbatim; no semantic or factual repair applied.']
        if not all(isinstance(r.get(k),str) and 3<=len(r[k])<=350 for k in ['label','question']):raise ValueError('Invalid background question')
        if r.get('intent') not in INTENTS:raise ValueError('Invalid background question intent')
        key=fingerprint([target['id'],anchor,r['question']]);
        if key in seen:continue
        seen.add(key);per_target[r['target']]+=1;requirements.append(dict(r,id='prep_'+key[:20],anchor=anchor,anchor_basis=anchor_basis,target_event_id=target['event_id']))
    counts=Counter(r['target']for r in requirements)
    if set(counts)!=set(lookup) or any(v>3 for v in counts.values()) or len(requirements)>18:raise ValueError('Incomplete or excessive preparation plan')
    return requirements


def rank_sources(database,requirement,target,limit=3):
    """Keep conjunctive component matches and disciplinary context ahead of homonyms."""
    pool={};terms=requirement['terms'];primary=words(requirement['label'])-{'structure','function','definition','meaning','basic','concept'};matches={};context=words(target['quote']+' '+target['source_context'])
    queries=list(dict.fromkeys([requirement['label'],*terms]))
    with connect(database) as con:
        for w in primary:
            matches[w]={row[0] for row in con.execute('SELECT id FROM search WHERE search MATCH ?', ('\"'+w+'\"',))}
        for q in queries:
            for kind in ['body','glossary']:
                for row in search(con,q,kind,32 if kind=='body' else 5):pool.setdefault(row['id'],row)
                if len(words(q))>1:
                    for row in search(con,q,kind,12,require_all=True):pool.setdefault(row['id'],row)
        for anchor in vocabulary_anchors(con,' '.join(queries),limit=5):
            for row in search(con,anchor['heading'],'body',12):pool.setdefault(row['id'],row)
    from math import log
    weights={w:1+log((1+len(pool))/(1+sum(d['id'] in matches[w] for d in pool.values()))) for w in primary}
    ranked=[]
    for row in pool.values():
        content=words(row['text']+(' '+row['heading'] if row['kind']=='glossary' else ''));heading=words(row['heading']);coverage=max((len(words(q)&content)/max(1,len(words(q))) for q in queries),default=0)
        exact=max((len(words(q)) for q in queries if len(words(q))>1 and words(q)<=content),default=0)
        contextual=len((content|heading)&context)/max(1,len(content|heading))
        primary_score=sum(weights[w] for w in primary if row['id'] in matches[w])/max(1,sum(weights.values()))
        expanded=sum(len(words(q)&content)/max(1,len(words(q))) for q in terms)/max(1,len(terms))
        intent=requirement.get('intent','what')
        cues={'why':r'\b(because|therefore|due to|results? in|leads? to|enables?|stabiliz|so that|prevents?)',
              'how':r'\b(process|steps?|binds?|cleaves?|forms?|recogniz|hydrogen|bonds?|measur|procedure)',
              'when':r'\b(if|when|under|depends?|presence|absence|conditions?|delay|temperature|concentration)',
              'compare':r'\b(whereas|unlike|contrast|differ|both|compared|however)'}
        form_bonus=(min(2,len(re.findall(cues[intent],row['text'],re.I)))*.7 if intent in cues else 0)
        kind_bias=(-2.5 if row['kind']=='glossary' and intent!='what' else .3 if row['kind']=='glossary' else 0)
        score=8*primary_score+2*expanded+.2*min(exact,3)+contextual+form_bonus+kind_bias
        ranked.append(dict(row,retrieval_score=round(score,5),query_coverage=coverage))
    ranked.sort(key=lambda r:(-r['retrieval_score'],r['page'],r['id']))
    # Avoid using three adjacent fragments from one page as apparent evidence diversity.
    out=[];pages=Counter()
    for row in ranked:
        if pages[row['page']]>=2:continue
        out.append(row);pages[row['page']]+=1
        if len(out)>=limit:break
    body=[assemble_passages(database,[row])[0] if row['kind']=='body' else row for row in out]
    from table_passages import candidates as table_candidates
    tables=table_candidates(database,requirement,ranked,limit=min(2,limit))
    # Keep a source-labeled table cell before redundant paragraph fragments.
    return ([body[0]] if body else [])+tables+[p for p in body[1:] if p['id'] not in {t['id'] for t in tables}][:max(0,limit-1-len(tables))] if tables else body


def review_rows(value):
    if isinstance(value,dict):
        if 'reviews' in value:return review_rows(value['reviews'])
        return [value]
    if isinstance(value,list):return [row for item in value for row in review_rows(item)]
    return []


def validate_reviews(value,pairs):
    lookup={p['id']:p for p in pairs};out={};errors=[]
    for row in review_rows(value):
        if not isinstance(row,dict):errors.append(dict(error='Invalid review row'));continue
        try:
            if row.get('id') not in lookup or row['id'] in out:raise ValueError('Foreign/duplicate pair')
            p=lookup[row['id']]
            if row.get('state') not in {'clear','partial','review','irrelevant'} or row.get('type') not in TYPES:raise ValueError('Invalid review state/type')
            state=row['state'];ids=row.get('sentences',[])
            if not isinstance(ids,list) or any(type(i)is not int or not 0<=i<len(p['sentences'])for i in ids):raise ValueError('Foreign source sentence')
            if state in SUPPORTED and ids and sorted(set(ids))!=list(range(min(ids),max(ids)+1)):raise ValueError('Noncontiguous evidence')
            if state in SUPPORTED and (row.get('relevance')!='background' or row.get('answer') not in ({'explicit'} if state=='clear' else {'partial','explicit'})):state='review';row=dict(row,state=state)
            if state in SUPPORTED and (not ids or row.get('scope') not in {'same_scope','general_principle'} or not isinstance(row.get('what'),str) or len(row['what'])<8 or not isinstance(row.get('limit'),str) or len(row['limit'])<5):raise ValueError('Unscoped clear review')
            if state in SUPPORTED:
                if row.get('relation') not in {'defines','provides_principle','explains_process','justifies','explains_measure','bounds_conditions','contrasts'}:raise ValueError('Missing explanatory relation')
                if not all(isinstance(row.get(k),str) and len(row[k])>=8 for k in ['bridge','answered_question']):raise ValueError('Missing source-target bridge')
                target_quote=p.get('target',{}).get('quote','')
                span=source_span(target_quote,row.get('target_span',''))
                if not span or len(span)<3:raise ValueError('Foreign supported target span')
                row=dict(row,target_span=span)
                intent=p.get('requirement',{}).get('intent','what')
                allowed={'why':{'justifies','provides_principle'},'how':{'explains_process','explains_measure','provides_principle'},'when':{'bounds_conditions'},'compare':{'contrasts'}}
                if intent in allowed and row.get('relation') not in allowed[intent]:
                    state='review';row=dict(row,state=state)
                if intent!='what' and row.get('relation')=='defines':
                    state='review';row=dict(row,state=state,limit='요청한 설명 유형에 필요한 관계를 확인하지 못했습니다. '+row.get('limit',''))
            quote=' '.join(p['sentences'][i] for i in sorted(set(ids)))
            out[row['id']]=dict(row,source_quote=quote)
        except (ValueError,KeyError,TypeError) as exc:errors.append(dict(id=row.get('id'),error=str(exc)))
    errors.extend(dict(id=p['id'],error='Missing pair review') for p in pairs if p['id'] not in out)
    return out,errors


def infer_reviews(folder,stage,system,batch,payloads):
    model=os.environ.get('OPENAI_MODEL',MODEL);rows={};costs=[]
    keys={p['id']:fingerprint([VERSION,model,system,payload]) for p,payload in zip(batch,payloads)}
    for p in batch:
        path=folder/'pair_reviews'/(keys[p['id']]+'.json')
        from execution_protocol import cache_allowed
        if path.exists() and cache_allowed(folder):
            saved=json.loads(path.read_text());valid,_=validate_reviews(dict(reviews=[saved]),[p])
            rows.update(valid)
    for attempt in range(2):
        missing=[(p,payload) for p,payload in zip(batch,payloads) if p['id'] not in rows]
        if not missing:break
        groups=[missing] if attempt==0 else [[item] for item in missing]
        for group in groups:
            aliases={str(i+1):p['id'] for i,(p,_) in enumerate(group)}
            payload=[dict(item,id=str(i+1)) for i,(_,item) in enumerate(group)]
            try:
                value,cost=call(folder,stage+('_repair_single' if attempt else ''),system,dict(pairs=payload),4096)
                costs.append(dict(stage=stage,**cost))
            except (ValueError,TypeError):continue
            value=dict(reviews=[dict(r,id=aliases.get(str(r.get('id')),r.get('id'))) for r in review_rows(value)])
            valid,_=validate_reviews(value,[p for p,_ in group]);rows.update(valid)
            for p,_ in group:
                if p['id'] in valid:atomic_json(folder/'pair_reviews'/(keys[p['id']]+'.json'),valid[p['id']])
    errors=[dict(id=p['id'],error='Pending invalid or incomplete review') for p in batch if p['id'] not in rows]
    if not costs:costs=[dict(stage=stage,requests=0,cached=len(rows),seconds=0)]
    return rows,errors,costs


def review_pairs(folder,stage,system,pairs,payload_for,size=4):
    from concurrent.futures import ThreadPoolExecutor
    batches=[pairs[i:i+size] for i in range(0,len(pairs),size)]
    def run(batch):return infer_reviews(folder,stage,system,batch,[payload_for(p) for p in batch])
    rows={};errors=[];costs=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for valid,failed,spent in pool.map(run,batches):rows.update(valid);errors.extend(failed);costs.extend(spent)
    return rows,errors,costs


def review_payload(p,full=False):
    return dict(id=p['id'],question=p['requirement']['question'],intent=p['requirement']['intent'],label=p['requirement']['label'],anchor=p['requirement']['anchor'],target=p['target']['quote'],context=p['target']['source_context'] if full else p['target']['source_context'][:1000],source_heading=p['source']['heading'],source_sentences=p['sentences'])


def execute(run):
    run=Path(run)
    prior=read_prepared(run,include_enrichment=False)
    from execution_protocol import cache_allowed,model_matches
    if not cache_allowed(run) or not model_matches(run,prior):prior={}
    if prior and prior.get('sharing_completed') and prior.get('model')==os.environ.get('OPENAI_MODEL',MODEL):
        current,_=initial_targets(run) if 'targets' in prior else ([],{})
        if {t['id'] for t in current}<={t['id'] for t in prior.get('targets',[])}:
            return dict(counts=prior['counts'],requests=0,cached=sum(c['requests'] for c in prior['costs']),validation_errors=len(prior.get('validation_errors',[])))
    folder=run/'analysis/prepared_background';folder.mkdir(parents=True,exist_ok=True)
    targets,units=initial_targets(run);source_key=fingerprint(targets);book_hash=digest(run/'inputs/textbook.pdf')
    if prior:
        prepared={t['id'] for t in prior['targets']};targets=[t for t in targets if t['id'] not in prepared];source_key=fingerprint(targets)
    from run_textbook_requirement_retrieval import find_catalog
    catalog=run/'analysis/document_background/catalog'
    if not (catalog/'catalog_manifest.json').exists():catalog=find_catalog(run)
    if catalog is None:
        from textbook_catalog import build as build_catalog
        catalog=folder/'catalog';build_catalog(run/'inputs/textbook.pdf',catalog)
    database=build_index(run/'inputs/textbook.pdf',catalog,Path(catalog).parent/'requirement_sparse_index')
    costs=[]
    plan_payload=[];seed_maps={}
    with connect(database) as con:
        for target in targets:
            vocabulary=vocabulary_anchors(con,target['quote']+' '+target['source_context'],limit=8)
            previews={}
            for anchor in vocabulary:
                pages=[ref['pdf_page'] for ref in anchor.get('extra',{}).get('references',[]) if ref.get('pdf_page')]
                rows=referenced_passages(con,pages,anchor['heading']+' '+target['quote'],limit=2)
                if not rows:rows=search(con,anchor['heading'],'body',2,require_all=True)
                for row in rows:previews.setdefault(row['id'],row)
            if not previews:
                for row in search(con,target['quote'],'body',4):previews[row['id']]=row
            chosen=list(previews.values())[:6]
            seed_maps[target['id']]={f'S{i+1}':row for i,row in enumerate(chosen)}
            plan_payload.append(dict(dict(target,id=str(len(plan_payload)+1),source_context=target['source_context'][:1400]),
                textbook_terms=[dict(label=r['heading'],description=r['text'][:180])for r in vocabulary],
                textbook_passages=[dict(id=alias,heading=row['heading'],text=row['text'][:1000]) for alias,row in seed_maps[target['id']].items()]))
    value,cost=call(folder,'plan',PLAN,dict(targets=plan_payload),6144);costs.append(dict(stage='plan',**cost))
    aliases={str(i+1):t['id'] for i,t in enumerate(targets)}
    for attempt in range(3):
        mapped=dict(requirements=[dict(r,target=aliases.get(str(r.get('target')),r.get('target'))) for r in value.get('requirements',[])])
        try:
            requirements=validate_plan(mapped,targets);break
        except (ValueError,TypeError,KeyError) as exc:
            if attempt==2:raise
            value,cost=call(folder,'plan_validation_repair_'+str(attempt),PLAN+'\nThe previous plan failed validation: '+str(exc)+'. Return a complete corrected plan; preserve genuine reading needs. Each search phrase has 1-5 words; at most four phrases per question and eighteen questions total.',dict(targets=plan_payload),7168);costs.append(dict(stage='plan_validation_repair',**cost))
    lookup={t['id']:t for t in targets};pairs=[];trace=[]
    for r in requirements:
        rows=rank_sources(database,r,lookup[r['target']])
        seed=seed_maps[r['target']].get(r.get('seed_id'))
        if seed:
            seeded=assemble_passages(database,[seed])[0]
            rows=[dict(seeded,query_coverage=None),*[d for d in rows if d['id']!=seeded['id']]][:3]
            r['seed_source_id']=seeded['id']
        trace.append(dict(requirement=r['id'],target=r['target'],candidate_ids=[d['id']for d in rows],candidate_pages=[d['page']for d in rows],query_coverage=[d['query_coverage']for d in rows]))
        for order,d in enumerate(rows):
            text=d['text'][:3000];ss=sentences(text)
            pairs.append(dict(id='pair_'+fingerprint([r['id'],d['id'],text])[:20],requirement=r,target=lookup[r['target']],order=order,source=dict(id=d['id'],page=d['page'],heading=d['heading'],text=text),sentences=ss))
    atomic_json(folder/'requirements.json',dict(version=VERSION,source_key=source_key,textbook_sha256=book_hash,requirements=requirements,trace=trace))
    atomic_json(folder/'candidate_pairs.json',dict(version=VERSION,pairs=pairs))
    reviews={};errors=[];evaluated=[]
    # Try the best source first. A clear answer never triggers redundant candidates.
    for order in range(3):
        cleared={p['requirement']['id'] for p in evaluated if reviews.get(p['id'],{}).get('state')=='clear'}
        pending=[p for p in pairs if p['order']==order and p['requirement']['id'] not in cleared]
        evaluated.extend(pending)
        rows,failed,spent=review_pairs(folder,'triage',TRIAGE,pending,review_payload);costs.extend(spent);reviews.update(rows);errors.extend(failed)
    pairs=evaluated
    resolved={p['requirement']['id'] for p in pairs if reviews.get(p['id'],{}).get('state') in SUPPORTED}
    ambiguous=[p for p in pairs if reviews.get(p['id'],{}).get('state')=='review' and p['requirement']['id'] not in resolved]
    rows,failed,spent=review_pairs(folder,'detail',DETAIL,ambiguous,lambda p:dict(review_payload(p,True),previous_issue=reviews[p['id']].get('limit','설명 범위가 불확실합니다.')));costs.extend(spent);reviews.update(rows);errors.extend(failed)
    proposed=[p for p in pairs if reviews.get(p['id'],{}).get('state') in SUPPORTED]
    audited,failed,spent=review_pairs(folder,'scope_audit',VERIFY,proposed,lambda p:dict(review_payload(p,True),proposed=reviews[p['id']]))
    costs.extend(spent);errors.extend(failed)
    for p in proposed:
        if p['id'] in audited:reviews[p['id']]=audited[p['id']]
        else:reviews[p['id']]=dict(reviews[p['id']],state='review',limit='설명 관계의 최종 검증이 완료되지 않았습니다.')
    entries=[]
    for r in requirements:
        candidates=[p for p in pairs if p['requirement']['id']==r['id']]
        supported=sorted([p for p in candidates if reviews.get(p['id'],{}).get('state') in SUPPORTED],key=lambda p:reviews[p['id']]['state']!='clear')
        p=supported[0] if supported else candidates[0] if candidates else None
        row=reviews.get(p['id'],{}) if p else {};state=('confirmed' if row.get('state')=='clear' else 'partial') if supported else 'needs_review'
        source=None
        if supported:
            source=dict(id='passage_'+fingerprint([book_hash,p['source']['id'],row['source_quote']])[:20],source='base',quote=row['source_quote'],pdf_page=p['source']['page'],heading_path=p['source']['heading'].split(' > '),types=[row['type']],frames=[],source_kind='reviewed_publisher_passage',source_document_id=p['source']['id'])
        entries.append(dict(r,status=state,scope=row.get('scope','unknown'),bridge=row.get('bridge',''),relation=row.get('relation','none'),target_span=row.get('target_span',''),answered_question=row.get('answered_question',''),knowledge_type=row.get('type',r['type']),explanation=row.get('what',''),limitation=row.get('limit','현재 검색 후보에서 설명을 확정하지 못했습니다.'),source=source,triage_state=row.get('state','review'),reviewed_pairs=len(candidates),route=row.get('route','compact_review')))
    # Reuse a verified definition as a candidate elsewhere in the same paper. A
    # fresh context alignment is still required; literal words alone never confirm.
    existing=list(entries);shared_pairs=[]
    for target in targets:
        own=[e for e in entries if e['target']==target['id']]
        if any(e['status'] in {'confirmed','partial'} for e in own) or len(own)>=3 or not any(e.get('intent')=='what' for e in own):continue
        options=[]
        for e in existing:
            if e['status']!='confirmed' or e['knowledge_type']!='definition' or e.get('intent')!='what':continue
            match=re.search(r'(?<![A-Za-z])'+re.escape(e['label'])+r'(?![A-Za-z])',target['quote'],re.I)
            requested=next((x for x in own if x.get('intent')=='what' and x['question']==e['question'] and words(x['label'])==words(e['label'])),None)
            if not match or not requested:continue
            options.append((len(e['label']),e,match.group(),requested))
        if not options:continue
        _,e,anchor,requested=max(options,key=lambda item:item[0])
        r=dict(requested,anchor=anchor,anchor_basis='exact_search_anchor')
        source=e['source'];ss=sentences(source['quote']);pair=dict(id='pair_'+fingerprint([r['id'],source['id'],source['quote']])[:20],requirement=r,target=target,source=dict(id=source['source_document_id'],page=source['pdf_page'],heading=' > '.join(source['heading_path']),text=source['quote']),sentences=ss)
        shared_pairs.append(pair)
    if shared_pairs:
        payload=[dict(id=p['id'],question=p['requirement']['question'],intent=p['requirement']['intent'],label=p['requirement']['label'],anchor=p['requirement']['anchor'],target=p['target']['quote'],context=p['target']['source_context'],source_heading=p['source']['heading'],source_sentences=p['sentences']) for p in shared_pairs]
        shared_reviews,failed,spent=infer_reviews(folder,'shared_definition_alignment',TRIAGE,shared_pairs,payload);errors.extend(failed);costs.extend(spent)
        for p in shared_pairs:
            r=p['requirement'];row=shared_reviews.get(p['id'],{});confirmed=row.get('state') in SUPPORTED;source=None
            if confirmed:source=dict(id='passage_'+fingerprint([book_hash,p['source']['id'],row['source_quote']])[:20],source='base',quote=row['source_quote'],pdf_page=p['source']['page'],heading_path=p['source']['heading'].split(' > '),types=[row['type']],frames=[],source_kind='reviewed_publisher_passage',source_document_id=p['source']['id'])
            entries=[e for e in entries if e['id']!=r['id']]
            entries.append(dict(r,status=('confirmed' if row.get('state')=='clear' else 'partial') if confirmed else 'needs_review',scope=row.get('scope','unknown'),bridge=row.get('bridge',''),relation=row.get('relation','none'),target_span=row.get('target_span',''),answered_question=row.get('answered_question',''),knowledge_type=row.get('type','definition'),explanation=row.get('what',''),limitation=row.get('limit','이 문장에 대한 설명을 확정하지 못했습니다.'),source=source,triage_state=row.get('state','review'),reviewed_pairs=1,route='shared_definition_context_review'))
        atomic_json(folder/'shared_definition_pairs.json',dict(pairs=shared_pairs,reviews=shared_reviews))
    from prepared_background_bundles import complete as complete_comparisons
    entries,spent,failed=complete_comparisons(folder,targets,entries,book_hash,call,validate_reviews,words,sentences)
    costs.extend(spent);errors.extend(failed)
    new_requests=sum(c['requests'] for c in costs);new_cached=sum(c['cached'] for c in costs)
    compatibility=[]
    if prior:
        from reading_foundations import base_key
        compatibility=list(dict.fromkeys([*prior.get('compatible_preparation_keys',[]),base_key(prior)]))
        targets=[*prior['targets'],*targets];entries=[*prior['requirements'],*entries]
        costs=[*prior['costs'],*costs];errors=[*prior.get('validation_errors',[]),*errors];source_key=fingerprint(targets)
    report=dict(version=VERSION,prompt_key=fingerprint([PLAN,TRIAGE,DETAIL,VERIFY,BUNDLE_PROMPT_KEY]),sharing_completed=True,model=os.environ.get('OPENAI_MODEL',MODEL),source_key=source_key,textbook_sha256=book_hash,targets=targets,requirements=entries,costs=costs,validation_errors=errors,compatible_preparation_keys=compatibility,
        counts=dict(total=len(entries),confirmed=sum(e['status']=='confirmed'for e in entries),partial=sum(e['status']=='partial'for e in entries),needs_review=sum(e['status'] not in {'confirmed','partial'}for e in entries),by_intent=dict(Counter(e['intent'] for e in entries)),supported_types=dict(Counter(e['knowledge_type'] for e in entries if e['status'] in {'confirmed','partial'})),detail_pairs=len(ambiguous),direct_definitions=0,triage_pairs=len(pairs)),policy='background questions only; never proves novel target claim')
    if (folder/'report.json').exists():
        old=json.loads((folder/'report.json').read_text());atomic_json(folder/'prior_reports'/(str(time.time_ns())+'.json'),old)
    atomic_json(folder/'report.json',report)
    return dict(counts=report['counts'],requests=new_requests,cached=new_cached,validation_errors=len(errors))


def interpretation_key(report,entry):
    target=next(t for t in report['targets'] if t['id']==entry['target'])
    return fingerprint([report['source_key'],report['textbook_sha256'],report['prompt_key'],target['quote'],entry['id'],entry.get('intent'),entry['question'],entry.get('source'),entry.get('sources')])


def reviewed_interpretations(run,report):
    """Optional source-bound editorial narrowing; never promotes a model rejection."""
    from copy import deepcopy
    value=deepcopy(report);path=Path(run)/'analysis/prepared_background/interpretation_reviews.json'
    applied=[]
    if path.exists():
        edits=json.loads(path.read_text()).get('reviews',[])
        for edit in edits:
            entry=next((r for r in value['requirements'] if r['id']==edit.get('id')),None)
            if not entry or entry['status'] not in {'confirmed','partial'} or edit.get('evidence_key')!=interpretation_key(report,entry):continue
            status=edit.get('status',entry['status'])
            if status not in {'needs_review','partial',entry['status']} or (entry['status']=='partial' and status=='confirmed'):continue
            if not isinstance(edit.get('reason'),str) or len(edit['reason'])<8:continue
            wording=edit.get('wording',{})
            if set(wording)-{'bridge','limitation','explanation'} or any(not isinstance(t,str) or not 5<=len(t)<=1200 for t in wording.values()):continue
            entry.update(wording);entry['status']=status;entry['interpretation_review']=dict(reason=edit['reason'],evidence_key=edit['evidence_key'])
            applied.append(entry['id'])
    # Correct generated display terminology only. Publisher quotations stay untouched.
    fixes={'Source 2은':'출처 2는','Source 1은':'출처 1은','TARGET':'논문','SOURCE':'교과서','소스':'교과서','타깃':'논문','타겟':'논문','응고화':'공고화','중심的执行':'중앙 집행기','중심실행기능':'중앙 집행기','병原体':'병원체','반습':'반복','과정으로 정의되는过程':'과정으로 정의되는 과정'}
    fixes.update({'세제한말효소': '제한효소', '논문는': '논문은', '논문의前一天이 아닌 하루 전': '논문의 하루 전', '시 stein': '시스테인', '촉성 잔기': '촉매 잔기'})
    for entry in value['requirements']:
        for field in ['question','explanation','bridge','limitation','answered_question']:
            if not isinstance(entry.get(field),str):continue
            for wrong,right in fixes.items():entry[field]=entry[field].replace(wrong,right)
    value['interpretation_reviews_applied']=applied
    value['counts'].update(confirmed=sum(r['status']=='confirmed'for r in value['requirements']),partial=sum(r['status']=='partial'for r in value['requirements']),needs_review=sum(r['status'] not in {'confirmed','partial'}for r in value['requirements']),supported_types=dict(Counter(r['knowledge_type'] for r in value['requirements'] if r['status'] in {'confirmed','partial'})))
    return value


def read_prepared(run,include_enrichment=True,include_precision=True,include_reuse=True):
    run=Path(run)
    if (run/'analysis/independent_background/report.json').is_file():
        from book_background import read
        value=read(run)
        if value and include_precision:
            from background_explanation_precision import apply as precision
            from reading_foundations import counts
            value['requirements']=precision(run,value['requirements'])
            if not (run/'analysis/background_explanation_precision/report.json').is_file():
                value['requirements']=[dict(r,status='needs_review',source=None,sources=[],scope_validation_pending=True,limitation='최종 원문·설명 범위 검토가 완료되지 않아 표시를 보류합니다.') if r['status'] in {'confirmed','partial'} else r for r in value['requirements']]
            value['counts']=counts(value['requirements'])
            for book in value.get('book_states',[]):
                if book['status']=='reviewed':book['counts']=counts([r for r in value['requirements'] if r.get('book_id')==book['book_id']])
        return value
    path=run/'analysis/prepared_background/report.json'
    if not path.is_file():return {}
    value=json.loads(path.read_text());targets,units=initial_targets(run)
    if value.get('version')!=VERSION or value.get('prompt_key')!=fingerprint([PLAN,TRIAGE,DETAIL,VERIFY,BUNDLE_PROMPT_KEY]) or value.get('source_key')!=fingerprint(value.get('targets',[])) or not saved_targets_match(value.get('targets',[]),targets,units) or value.get('textbook_sha256')!=digest(run/'inputs/textbook.pdf'):return {}
    value=reviewed_interpretations(run,value)
    if include_enrichment:
        from reading_foundations import merge
        value=merge(run,value)
        from background_gap_repair import merge as merge_gaps
        value=merge_gaps(run,value)
        # Apply source-bound evaluation corrections after supplements are loaded.
        # Narrowing a displayed bridge must not invalidate its unchanged raw evidence.
        from reading_editorial import apply
        from reading_foundations import counts
        value['requirements']=apply(run,'reading_preparation_review',value['requirements'])
        if include_precision:
            from background_explanation_precision import apply as precision
            value['requirements']=precision(run,value['requirements'])
        value['counts'].update(counts(value['requirements']))
        if include_precision and include_reuse:
            from library_background_reuse import merge as reuse
            value=reuse(run,value)
    return value


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',type=Path,required=True)
    args=parser.parse_args();start=time.perf_counter();result=execute(args.run)
    print(json.dumps(dict(seconds=round(time.perf_counter()-start,3),**result)),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as exc:
        import traceback
        print(json.dumps(dict(status='failed',error_type=type(exc).__name__,locations=[dict(file=Path(f.filename).name,line=f.lineno,function=f.name) for f in traceback.extract_tb(exc.__traceback__)])),flush=True);raise SystemExit(1)
