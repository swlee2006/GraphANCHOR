"""Expand only requirement-retrieved textbook passages, preserving the original D revision."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time
import shutil

from background_requirements import make_plan,infer as review,VERSION as REVIEW_VERSION
from run_focused_claim_relations import load
from stable_qwen import atomic_json,fingerprint,MODEL
from kg_bundle import digest,uid
from qwen_generation import generation_options
from kg_native_qwen import parse_response,adapt
from textbook_requirement_retrieval import VERSION,QUERY_SYSTEM,build_index,retrieve,select_passages,source_signature

ROOT=Path(__file__).resolve().parents[1]
RUN_VERSION="requirement_textbook_sparse_v3"
from textbook_requirement_retrieval import RETRIEVAL_POLICY


def find_catalog(run):
    run=Path(run);provenance=run/"source_provenance.json"
    if provenance.exists():
        case=json.loads(provenance.read_text(encoding="utf-8"))["case"]["id"]
        candidate=ROOT/"data/cross_domain_textbook_cases"/case/"catalog"
        if (candidate/"catalog_manifest.json").exists():return candidate
    manifest=json.loads((run/"analysis/bundle/run_manifest.json").read_text(encoding="utf-8"))
    prepared=Path(manifest["inputs"]["base"].get("prepared") or run/"analysis/work/base_prepared")
    candidates=[run/"analysis/prepared_background/catalog",run/"analysis/document_background/catalog",prepared.parent/"textbook_catalog",ROOT/"outputs/biology_case/campbell_structure_v3/catalog"]
    expected=manifest.get("metadata",{}).get("textbook_sha256")
    for catalog in candidates:
        path=catalog/"catalog_manifest.json"
        if path.exists() and json.loads(path.read_text(encoding="utf-8")).get("pdf_sha256")==expected:return catalog
    return None


def query_plan(plan,folder,database=None,orientation=''):
    if not any(g["requirements"] for g in plan["goals"]):return []
    from openai import OpenAI
    payload=[dict(target=g["target"]["quote"],types=g["target"]["types"],frames=g["target"]["frames"],
        requirements=[{k:n[k] for k in ("id","category","question")} for n in g["requirements"]]) for g in plan["goals"]]
    system=QUERY_SYSTEM
    if database:
        from textbook_requirement_retrieval import connect,search
        for item,goal in zip(payload,plan['goals']):
            terms={};scores=Counter()
            texts=[goal['target']['quote'],orientation]+[a['text'] for f in goal['target']['frames'] for a in f['roles'] if not a['role'].startswith('ARGM')][:12]
            with connect(database) as con:
                for text in texts:
                    for rank,row in enumerate(search(con,text,'concept',12),1):terms[row['id']]=row;scores[row['id']]+=1/(60+rank)
            item['textbook_terms']=[dict(label=terms[id]['heading'],description=terms[id]['text']) for id in sorted(terms,key=lambda id:-scores[id])[:20]]
        system=system.replace('"context":"short disciplinary context"','"context":"short disciplinary context","target_anchor":"short exact TARGET substring"')
        system+='''\nChoose foundational concepts from the supplied textbook_terms whenever relevant.
These are source-grounded dictionary CANDIDATES, not verified explanations. Do not insist on
paper-specific labels, the study's exact protocol, or advanced names absent from the book.
Ask about underlying definitions, processes, measurement principles or comparison baselines.
For each requirement target_anchor must be a short verbatim phrase from its target claim,
identifying what the background should help explain. Context/orientation is for search only.
Do not invent a target anchor, a textbook answer, or a claim that a candidate is necessary.
'''
    messages=[dict(role="system",content=system),dict(role="user",content=json.dumps(payload,ensure_ascii=False))]
    model=os.environ.get("OPENAI_MODEL",MODEL);key=fingerprint(dict(messages=messages,model=model,version=VERSION,generation=generation_options(mode="disabled")))
    path=folder/"query_generation.json"
    if path.exists():
        saved=json.loads(path.read_text(encoding="utf-8"))
        if saved["key"]!=key:raise ValueError("Search query input changed; preserve prior run")
    else:
        start=time.perf_counter()
        with OpenAI(timeout=150,max_retries=0) as client:
            response=client.chat.completions.create(model=model,messages=messages,max_tokens=2500,temperature=0,**generation_options(mode="disabled"))
        saved=dict(key=key,messages=messages,raw=response.choices[0].message.content or "",finish_reason=response.choices[0].finish_reason,
                   model=response.model,seconds=round(time.perf_counter()-start,2))
        atomic_json(path,saved)
    if saved["finish_reason"]!="stop" or saved["model"]!=model:raise ValueError("Incomplete query generation")
    value,_=parse_response(saved["raw"]);queries=value.get("queries",[])
    expected={n["id"] for g in plan["goals"] for n in g["requirements"]}
    if len(queries)!=len(expected) or {q.get("id") for q in queries}!=expected:raise ValueError("Query IDs differ")
    for query in queries:
        if set(query)!=({'id','query','concepts','context','target_anchor'} if database else {'id','query','concepts','context'}) or not isinstance(query["query"],str) or not 8<len(query["query"])<600:raise ValueError("Invalid search query")
        if not isinstance(query["concepts"],list) or not 1<=len(query["concepts"])<=6 or any(not isinstance(c,str) or not 0<len(c)<150 for c in query["concepts"]):raise ValueError("Invalid search concepts")
        if database:
            from kg_native_context import source_span
            target=next(g['target']['quote'] for g in plan['goals'] if any(n['id']==query['id'] for n in g['requirements']))
            if not isinstance(query['target_anchor'],str) or len(query['target_anchor'])<4 or source_span(target,query['target_anchor']) is None:raise ValueError('Search component is not grounded in the target')
    return queries


def glossary_graph(definitions,nlp):
    from kg_native_demo_build import add_glossary
    props=[];evidence=[];nodes=[]
    for row in definitions:
        eid="retrieved_"+row["id"];nid="retrieved_catalog_"+row["id"]
        props.append(dict(proposition_id=eid,unit_id=eid,source_origin="bundle_glossary_evidence",quote=row["text"],pdf_page=row["page"]))
        evidence.append(dict(evidence_id=eid,kind="glossary_definition",subject_id=nid))
        nodes.append(dict(node_id=nid,label=row["extra"]["label"]))
    events=[];concepts={}
    add_glossary(props,{"evidence.csv":evidence,"base_nodes.csv":nodes,"paper_nodes.csv":[]},nlp,events,concepts)
    for c in concepts.values():c["core_node_ids"]=[]
    for e in events:e["retrieval_evidence"]="publisher_glossary_exact_definition"
    return events,concepts


def execute(run,budget=None,limit=0,target=None,wide=True,verification_requests=2,
            document_plan=None,document_queries=None,defer_review=False,catalog_override=None,paragraph_token_budget=0,
            D_prompt_budget=0,requirement_priorities=None,priority_context=''):
    run=Path(run);analysis=run/"analysis"
    result,props,ranking=load(run,include_supplement=False)
    base_signature=source_signature(result)
    plan=document_plan if document_plan is not None else make_plan(result,ranking,limit,target)
    if target:
        pid=next((e['proposition_id'] for e in result['events'] if e['event_id']==target),None)
        plan['goals']=[g for g in plan['goals'] if g['target']['id']==pid]
        if not plan['goals']:raise ValueError('Target is not an eligible paper claim')
    if wide and document_plan is None:
        from textbook_foundations import broaden_plan,POLICY
        plan=broaden_plan(plan)
    elif wide:
        from textbook_foundations import POLICY
    resolved=[dict(id=g['target']['id'],categories=[n['category'] for n in g['requirements']]) for g in plan['goals']]
    request_scope=dict(retrieval_policy=RETRIEVAL_POLICY,version="adaptive_requirements_v5",candidate_selection_policy="need_query_type_RRF_all_available_textbook_D_v2",source=base_signature,paragraph_budget=budget or 0,core_limit=limit,target=target or "",resolved_goals=resolved)
    if wide:request_scope.update(version=POLICY,verification_requests=verification_requests)
    if document_plan is not None:request_scope.update(document_shared_queries=fingerprint(document_queries),paragraph_token_budget=paragraph_token_budget,defer_review=defer_review,D_prompt_budget=D_prompt_budget,requirement_priorities=requirement_priorities,document_budget_policy='unique_abstract_terms_before_token_cut_v1',priority_context=priority_context)
    folder=analysis/"textbook_requirement_retrieval"/("adaptive_v5_"+fingerprint(request_scope)[:18])
    current_pointer=analysis/"textbook_retrieval_current.json"
    prior_folder=None;prior_overlay=None;prior_report=None;prior_review_folder=None
    if current_pointer.exists():
        saved=json.loads(current_pointer.read_text(encoding="utf-8"))
        if saved["base_signature"]==base_signature:
            prior_folder=(analysis/saved["directory"]).resolve()
            if analysis.resolve() not in prior_folder.parents:raise ValueError("Invalid prior overlay path")
            if digest(prior_folder/"overlay.json")!=saved["overlay_sha256"]:raise ValueError("Corrupt prior overlay")
            if prior_folder==folder.resolve():
                atomic_json(analysis/"textbook_retrieval_status.json",dict(status="complete",cached=True))
                return dict(status="cached_complete")
            prior_overlay=json.loads((prior_folder/"overlay.json").read_text(encoding="utf-8"))
            from background_requirements import read_report
            augmented,_,_=load(run)
            prior_report=read_report(analysis,augmented)
            if prior_report:
                prior_review_folder=(analysis/json.loads((analysis/"background_requirements_current.json").read_text(encoding="utf-8"))["directory"]).resolve()
    known_docs=set()
    if wide and prior_overlay:
        parents={e.get('parent_proposition_id') for e in prior_overlay['events']}
        for path in (analysis/'textbook_requirement_retrieval').glob('*/D_inputs.json'):
            for record in json.loads(path.read_text(encoding='utf-8')):
                if record['id'] in parents:known_docs.update([record['unit_id']]+record.get('source_unit_ids',[]))
        request_scope['already_analyzed_documents']=sorted(known_docs)
        folder=analysis/'textbook_requirement_retrieval'/('indexed_v6_'+fingerprint(request_scope)[:18])
    folder.mkdir(parents=True,exist_ok=True);started=time.perf_counter()
    def status(stage,**extra):
        atomic_json(analysis/"textbook_retrieval_status.json",dict(stage=stage,status="running",seconds=round(time.perf_counter()-started,1),**extra))
        print(json.dumps(dict(run=run.name,stage=stage,**extra)),flush=True)
    status("loading_existing_D")
    atomic_json(folder/"request_scope.json",request_scope)
    atomic_json(folder/"initial_plan.json",plan)
    catalog=Path(catalog_override) if catalog_override else find_catalog(run)
    if catalog is None:raise ValueError("No source-verified textbook catalog; use the catalog pipeline first")
    status("sparse_textbook_index")
    database=build_index(run/"inputs/textbook.pdf",catalog,catalog.parent/"requirement_sparse_index")
    status("requirement_query_generation")
    from paper_abstract import extract_abstract
    orientation=extract_abstract(run/'inputs/paper.pdf').get('text','') if wide else ''
    queries=document_queries if document_queries is not None else query_plan(plan,folder,database if wide else None,orientation)
    if not queries:
        atomic_json(analysis/"textbook_retrieval_status.json",dict(status="complete",new_queries=0,policy="No typed requirements; existing evidence preserved"))
        return
    hits=None
    if document_plan is not None:
        for path in (analysis/'textbook_requirement_retrieval').glob('*/retrieval.json'):
            scope=path.parent/'request_scope.json'
            if not scope.exists():continue
            previous=json.loads(scope.read_text(encoding='utf-8'))
            if previous.get('retrieval_policy')==RETRIEVAL_POLICY and previous.get('source')==base_signature and previous.get('document_shared_queries')==fingerprint(queries):
                hits=json.loads(path.read_text(encoding='utf-8'))['requirements']
                atomic_json(folder/'search_cache.json',dict(source=str(path),sha256=digest(path),model_results_reused=False));break
    if hits is None:hits=retrieve(database,queries,wide=wide)
    if wide:
        old_result,_,_=load(run)
        known_texts={' '.join(e.get('parent_quote',e['quote']).split()) for e in old_result['events'] if e['source']=='base'}
        known_page_texts={}
        for e in old_result['events']:
            if e['source']=='base':known_page_texts.setdefault(e.get('pdf_page'),set()).add(' '.join(e.get('parent_quote',e['quote']).split()))
        known_docs.update(r['id'] for hit in hits for r in hit['candidates'] if ' '.join(r['text'].split()) in known_texts or
            (len(r['text'])>=80 and any(' '.join(r['text'].split()) in text for text in known_page_texts.get(r['page'],[]))))
    body,definitions=select_passages(plan,hits,budget,wide=wide,exclude_body_ids=known_docs)
    if wide:
        from textbook_requirement_retrieval import assemble_passages
        body=assemble_passages(database,body)
    deferred=[]
    if paragraph_token_budget:
        if priority_context and body:
            from retrieve_textbook_scope import build_bm25_index,bm25_scores,lexical_tokens
            context_query=' '.join(dict.fromkeys(lexical_tokens(priority_context)))
            context_scores=bm25_scores(context_query,build_bm25_index([dict(text=r['heading']+' '+r['text']) for r in body],include_context=False))
            body=[row for _,row in sorted(zip(context_scores,body),key=lambda pair:-float(pair[0]))]
        selected=[];used=0
        for row in body:
            estimate=max(1,int(len(row['text'].split())*1.4))
            if used+estimate>paragraph_token_budget:deferred.append(row['id']);continue
            selected.append(row);used+=estimate
        body=selected
        atomic_json(folder/'resource_budget.json',dict(estimated_input_token_budget=paragraph_token_budget,used_estimate=used,deferred_document_ids=deferred,policy='whole paragraphs only; deferred is not absent'))
    atomic_json(folder/"retrieval.json",dict(queries=queries,requirements=hits,selected_body=body,selected_definitions=definitions))
    status("selected_textbook_D",paragraphs=len(body),publisher_definitions=len(definitions))
    import spacy
    from run_kg_native_pilot import run as extract
    from atomic_claims import materialize
    from kg_native_identity import bind_concepts
    nlp=spacy.load("en_core_web_sm",disable=["ner"])
    query_lookup={q["id"]:q for q in queries}
    records=[];requirements={}
    for row in body:
        rid="retrieved_"+fingerprint(dict(pdf=digest(database.parent/"manifest.json"),unit=row["id"]))[:22]
        record=dict(id=rid,proposition_id=rid,source="base",unit_id=row["id"],text=row["text"],pdf_page=row["page"],
            section_role="body",heading_path=row['heading'].split(' > '),tokens=[t.text for t in nlp(row["text"])],source_unit_ids=row['extra'].get('source_unit_ids',[row['id']]),
            orientation=dict(focus_concepts=list(dict.fromkeys(c for nid in row["requirement_ids"] for c in query_lookup[nid]["concepts"])),heading=row["heading"]))
        records.append(record);requirements[rid]=sorted(set(row["requirement_ids"]))
    from kg_native_qwen import request,VERSION as D_VERSION
    if D_prompt_budget:
        from retrieve_textbook_scope import build_bm25_index,bm25_scores,lexical_tokens
        context_query=' '.join(dict.fromkeys(lexical_tokens(priority_context)))
        scores=bm25_scores(context_query,build_bm25_index([dict(text=' '.join(r['heading_path'])+' '+r['text']) for r in records],include_context=False)) if records else []
        priorities=requirement_priorities or {}
        ordered=sorted(zip(records,body,scores),key=lambda x:(-max((priorities.get(n,0) for n in requirements[x[0]['id']]),default=0),-float(x[2])))
        retained=[];kept=[];used=0;deferred_records=[]
        for record,row,_ in ordered:
            estimate=max(1,int(len(json.dumps(request(record),ensure_ascii=False))/4))
            eligible=not priorities or any(priorities.get(n,0)>0 for n in requirements[record['id']])
            if not eligible or used+estimate>D_prompt_budget:deferred_records.append(dict(id=record['id'],estimated_prompt_tokens=estimate,reason='initial_scope_or_prompt_budget'));continue
            retained.append(record);kept.append(row);used+=estimate
        records=retained;body=kept
        atomic_json(folder/'prompt_budget.json',dict(estimated_total_prompt_token_budget=D_prompt_budget,used_estimate=used,
            includes='system schema, orientation, text and token indices; estimate not provider usage',deferred=deferred_records))
        retrieval_path=folder/'retrieval.json';saved_retrieval=json.loads(retrieval_path.read_text(encoding='utf-8'));saved_retrieval['selected_body']=body;atomic_json(retrieval_path,saved_retrieval)
    atomic_json(folder/"D_inputs.json",records)
    if D_prompt_budget:status('selected_textbook_D',paragraphs=len(records),publisher_definitions=len(definitions),estimated_prompt_token_budget=D_prompt_budget)
    token_budget=8192 if wide else 6144
    seed=folder/"seed_cache";seed.mkdir(exist_ok=True)
    for record in records:
        key=fingerprint(dict(model=os.environ["OPENAI_MODEL"],endpoint=fingerprint_endpoint(),messages=request(record),effort="none",max_tokens=token_budget,temperature=0,version=D_VERSION))
        key=fingerprint(dict(legacy_key=key,thinking_mode="disabled"))
        for previous in (analysis/"textbook_requirement_retrieval").glob("*/D/none"):
            path=previous/(record["id"]+".response.json")
            if path.exists():
                cached=json.loads(path.read_text(encoding="utf-8"))
                if cached.get("key")==key and cached.get("status")=="valid":shutil.copy2(path,seed/path.name);break
    try:
        if records:extract("none",len(records),folder/"D_inputs.json",folder/"D",folder/"D_progress.json",max_tokens=token_budget,timeout=240 if wide else 180,thinking_mode="disabled",seed_cache=seed,stop_on_schema_failure=False)
    except RuntimeError as exc:atomic_json(folder/"D_circuit.json",dict(error=str(exc),policy="preserve valid responses; do not interpret missing outputs as absent knowledge"))
    events=[];concepts={};valid=[];audits=[]
    for record in records:
        path=folder/"D/none"/(record["id"]+".response.json")
        saved=json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(status="not_requested")
        audits.append(dict(id=record["id"],status=saved["status"],pdf_page=record["pdf_page"],requirement_ids=requirements[record["id"]],event_count=len(saved.get('prediction',{}).get('events',[])),claim_count=len(saved.get('prediction',{}).get('claims',[]))))
        if saved["status"]!="valid":continue
        graph=adapt(record,saved["prediction"],nlp);events.extend(graph["events"]);concepts.update({c["concept_id"]:c for c in graph["concepts"]});valid.append(record)
    claim_rows,groups=materialize(events,valid,folder/"D/none",nlp)
    unit_requirements={g["claim_id"]:requirements[g["paragraph_id"]] for g in groups}
    glossary_events,glossary_concepts=glossary_graph(definitions,nlp)
    events.extend(glossary_events);concepts.update(glossary_concepts)
    for row in definitions:unit_requirements["retrieved_"+row["id"]]=row["requirement_ids"]
    concepts,identity=bind_concepts(events,concepts,nlp)
    atomic_json(folder/"D_audit.json",audits)
    atomic_json(folder/"claim_groups.json",groups)
    retrieval=dict(queries=queries,unit_requirements=unit_requirements,index=json.loads((database.parent/"manifest.json").read_text()),
        coverage=dict(selected_paragraphs=len(body),publisher_definitions=len(definitions),D_statuses=dict(Counter(a["status"] for a in audits)),nonempty_paragraphs=sum(a['event_count']>0 for a in audits)),
        limitation="Full sparse text search, not exhaustive semantic reading; no match is not proven absence")
    if wide:
        hit_lookup={h['id']:h for h in hits}
        retrieval.update(policy=POLICY,foundation_specs=[dict(id=n['id'],target_id=g['target']['id'],category=n['category'],query=dict(query_lookup[n['id']],mapped_concepts=[c['label'] for c in hit_lookup[n['id']]['concept_hits']]),
            evidence_mode='frames_v1',revision=fingerprint([query_lookup[n['id']],sorted(unit_requirements),'frames_v1'])[:12],unit_ids=[u for u,ids in unit_requirements.items() if n['id'] in ids]) for g in plan['goals'] for n in g['requirements']],
            search_audit=dict(direct_index_pages=True,already_analyzed_body=len(known_docs),new_body_documents=len(body)))
    overlay=dict(events=events,concepts=list(concepts.values()),retrieval=retrieval,
        source_pdf_sha256=digest(run/"inputs/textbook.pdf"),source_identity_audit=identity)
    if prior_overlay:overlay=merge_overlays(prior_overlay,overlay)
    atomic_json(folder/"overlay.json",overlay)
    if defer_review:
        atomic_json(analysis/'textbook_retrieval_current.json',dict(directory=str(folder.relative_to(analysis)),base_signature=base_signature,overlay_sha256=digest(folder/'overlay.json')))
        atomic_json(analysis/'textbook_retrieval_status.json',dict(status='complete',review_status='deferred_to_document_E',seconds=round(time.perf_counter()-started,2),coverage=retrieval['coverage']))
        return dict(folder=str(folder),coverage=retrieval['coverage'],deferred_paragraphs=len(deferred))
    if wide:
        return publish_foundations(run,folder,overlay,base_signature,plan,verification_requests,started,status)
    # Stage the overlay against an in-memory result; publish only after its review is saved.
    temporary=deep_result(result,overlay)
    expanded_plan=make_plan(temporary,ranking,limit,target)
    if prior_report:
        selected_goals={g["target"]["id"] for g in expanded_plan["goals"]}
        expanded_plan["goals"].extend(g for g in prior_report["goals"] if g["target"]["id"] not in selected_goals)
        destination=folder/"requirements_review/reviews";destination.mkdir(parents=True,exist_ok=True)
        for path in (prior_review_folder/"reviews").glob("*.json"):
            if not (destination/path.name).exists():shutil.copy2(path,destination/path.name)
    status("review_new_background",new_events=len(events))
    report=review(expanded_plan,folder/"requirements_review")
    atomic_json(folder/"requirements_review/report.json",report)
    atomic_json(analysis/"textbook_retrieval_current.json",dict(directory=str(folder.relative_to(analysis)),base_signature=base_signature,overlay_sha256=digest(folder/"overlay.json")))
    atomic_json(analysis/"background_requirements_current.json",dict(directory=str((folder/"requirements_review").relative_to(analysis)),input_fingerprint=expanded_plan["input_fingerprint"]))
    evaluations=[]
    for goal in report["goals"]:
        for need in goal["requirements"]:
            h=next((r for r in hits if r["id"]==need["id"]),None)
            if h is None:continue
            base=[c for c in need["candidates"] if c["unit"]["source"]=="base"]
            accepted=[c for c in base if c.get("acceptance_status")=="explanation_candidate"]
            diagnosis="explanation_candidate_found" if accepted else "review_or_typing_unresolved" if any(not c.get("review") for c in base) else "candidate_scope_or_explanation_mismatch" if base else "extraction_failed_or_budget_limited" if h["candidates"] else "not_found_in_sparse_search_absence_unproven"
            evaluations.append(dict(goal=goal["number"],need=need["id"],category=need["category"],query=need.get("search_intent"),diagnosis=diagnosis,
                candidate_passages=len(h["candidates"]),accepted=[dict(quote=c["unit"]["quote"],page=c["unit"]["pdf_page"],review=c["review"]) for c in accepted],
                absence_status="not_proven; full semantic coverage is unavailable"))
    atomic_json(folder/"evaluation.json",dict(requirements=evaluations,counts=dict(Counter(e["diagnosis"] for e in evaluations)),
        baseline_report=str(analysis/"background_requirements"/REVIEW_VERSION/"report.json"),seconds=round(time.perf_counter()-started,1),gold_standard=False))
    atomic_json(analysis/"textbook_retrieval_status.json",dict(status="complete",seconds=round(time.perf_counter()-started,1),review_counts=report["review_counts"]))
    atomic_json(analysis/"background_requirements_status.json",dict(status="complete",review_counts=report["review_counts"]))
    print(json.dumps(dict(run=run.name,status="complete",evaluation=dict(Counter(e["diagnosis"] for e in evaluations)))),flush=True)


def merge_overlays(previous,current):
    """Union stable evidence IDs; preserve older selections when expanding scope."""
    from copy import deepcopy
    merged=deepcopy(current)
    merged["events"]=list({e["event_id"]:e for overlay in (previous,current) for e in overlay["events"]}.values())
    concepts={}
    for overlay in (previous,current):
        for concept in overlay["concepts"]:
            cid=concept["concept_id"]
            if cid in concepts:concepts[cid]["sources"]=sorted(set(concepts[cid]["sources"])|set(concept["sources"]))
            else:concepts[cid]=deepcopy(concept)
    merged["concepts"]=list(concepts.values())
    info=merged["retrieval"];old=previous["retrieval"]
    info["queries"]=list({q["id"]:q for rows in (old["queries"],info["queries"]) for q in rows}.values())
    mappings={}
    for mapping in (old["unit_requirements"],info["unit_requirements"]):
        for key,ids in mapping.items():mappings[key]=sorted(set(mappings.get(key,[]))|set(ids))
    info["unit_requirements"]=mappings
    if info.get('foundation_specs') or old.get('foundation_specs'):
        info['foundation_specs']=list({(s['id'],s.get('revision')):s for rows in (old.get('foundation_specs',[]),info.get('foundation_specs',[])) for s in rows}.values())
    info["coverage"]["prior_evidence_retained"]=len(previous["events"])
    return merged


def publish_foundations(run,folder,overlay,signature,search_plan,requests,started,status):
    analysis=run/'analysis'
    atomic_json(analysis/'textbook_retrieval_current.json',dict(directory=str(folder.relative_to(analysis)),base_signature=signature,overlay_sha256=digest(folder/'overlay.json')))
    from run_reading_questions import execute as prepare
    from reading_questions import infer,report_for
    status('preparing_expanded_questions')
    prepare(run,prepare_only=True)
    pointer=json.loads((analysis/'reading_questions_current.json').read_text(encoding='utf-8'))
    qfolder=analysis/pointer['directory'];qplan=json.loads((qfolder/'plan.json').read_text(encoding='utf-8'))
    target_ids={g['target']['id'] for g in search_plan['goals']};jobs=[]
    latest={(s['target_id'],s['category']):s.get('revision') for s in overlay['retrieval']['foundation_specs']}
    for goal in qplan['goals']:
        if goal['target']['id'] not in target_ids:continue
        questions=[q for q in goal['questions'] if q.get('foundation_policy') and q['candidates'] and q.get('foundation_revision')==latest.get((goal['target']['id'],q['category']))]
        questions.sort(key=lambda q:({'term_meaning':0,'mechanism':1}.get(q['category'],2),q['id']))
        jobs.extend(dict(goal,questions=[q]) for q in questions[:requests or None])
    status('verifying_explanation_scope',questions=len(jobs))
    for job in jobs:infer(dict(qplan,goals=[job]),qfolder,max_requests=1,compact=True)
    report=report_for(qplan,qfolder);atomic_json(qfolder/'report.json',report)
    current=[q for g in report['goals'] if g['target']['id'] in target_ids for q in g['questions'] if q.get('foundation_policy') and q.get('foundation_revision')==latest.get((g['target']['id'],q['category']))]
    resolved=[q['id'] for q in current if any(a['status'] in {'direct','partial'} for a in q['answers'])]
    counts=Counter(a['status'] for q in current for a in q['answers'])
    evaluation=dict(seconds=round(time.perf_counter()-started,2),counts=dict(counts),resolved_question_ids=resolved,
        selected_claim_ids=sorted(target_ids),coverage=overlay['retrieval']['coverage'],semantic_accuracy='not_independently_measured',absence_proven=False)
    atomic_json(folder/'evaluation.json',evaluation)
    for filename in ('textbook_retrieval_status.json','reading_questions_status.json'):
        atomic_json(analysis/filename,dict(status='partial' if counts.get('not_reviewed') else 'complete',**evaluation))
    print(json.dumps(evaluation),flush=True);return evaluation


def deep_result(result,overlay):
    from copy import deepcopy
    value=deepcopy(result);value["events"].extend(overlay["events"])
    concepts={c["concept_id"]:c for c in value["concepts"]}
    for c in overlay["concepts"]:
        if c["concept_id"] in concepts:concepts[c["concept_id"]]["sources"]=sorted(set(concepts[c["concept_id"]]["sources"])|set(c["sources"]))
        else:concepts[c["concept_id"]]=c
    value["concepts"]=list(concepts.values());value["textbook_retrieval"]=overlay["retrieval"]
    return value


def fingerprint_endpoint():
    import hashlib
    return hashlib.sha256(os.environ["OPENAI_BASE_URL"].encode()).hexdigest()


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--cases",type=Path);parser.add_argument("--run",type=Path)
    parser.add_argument("--paragraph-budget",type=int,default=0);parser.add_argument("--core-limit",type=int,default=0);parser.add_argument("--target")
    parser.add_argument('--verification-requests',type=int,default=2);parser.add_argument('--legacy',action='store_true')
    args=parser.parse_args()
    if bool(args.run)==bool(args.cases):parser.error("Use exactly one of --run or --cases")
    if args.paragraph_budget<0 or args.core_limit<0:parser.error("Budgets must be nonnegative; zero selects automatic scope")
    runs=[args.run] if args.run else [ROOT/"outputs/qwen_native_web_validation/web_fixture"/case["run_id"] for case in json.loads(args.cases.read_text(encoding="utf-8"))["cases"]]
    for run in runs:
        try:execute(run,args.paragraph_budget,args.core_limit,args.target,wide=not args.legacy,verification_requests=args.verification_requests)
        except Exception as exc:
            atomic_json(run/"analysis/textbook_retrieval_status.json",dict(status="failed",error_type=type(exc).__name__,error=str(exc) if isinstance(exc,(ValueError,RuntimeError)) else None))
            print(json.dumps(dict(run=run.name,status="failed",error_type=type(exc).__name__)),flush=True)
