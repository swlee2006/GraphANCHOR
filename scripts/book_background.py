"""Paper-only needs, independent textbook retrieval/review, original-page evidence.

Adding a book cannot displace another book's candidates. The shared question plan
and each book's reviewed results have separate source/model/prompt-bound caches.
"""

from prompt_store import structured_prompt
from pathlib import Path
import json,os,re
from functools import lru_cache
import httpx
from openai import APIError
from concurrent.futures import ThreadPoolExecutor
from kg_bundle import digest
from stable_qwen import atomic_json,fingerprint,MODEL
VERSION = "independent_textbooks_v4"
from reading_prompts import ADAPT

FOUNDATION_SEARCH = structured_prompt("foundation_search")

PLAN_PROMPT = structured_prompt("paper_needs")
REVIEW = structured_prompt("book_evidence")

def policy_key():
    return fingerprint([VERSION,PLAN_PROMPT,REVIEW,FOUNDATION_SEARCH,ADAPT,*[digest(Path(__file__).parent/n) for n in ['book_background.py','reading_foundations.py','prepared_background.py','textbook_requirement_retrieval.py','table_passages.py','learning_library.py','prompt_texts.json']]])

def database_for_book(library,book):
    from textbook_catalog import build
    from textbook_requirement_retrieval import build_index
    folder=library.books/book['id'];pdf=library.pdf(book['id']);catalog=folder/'catalog'
    if digest(pdf)!=book['id']:raise ValueError('Textbook identity changed')
    if not (catalog/'catalog_manifest.json').is_file():build(pdf,catalog)
    return build_index(pdf,catalog,folder/'requirement_sparse_index')

def plan_questions(run,targets,library):
    from document_flow import evidence_span
    from reading_foundations import safe_call
    from prepared_background import validate_plan
    from execution_protocol import cache_allowed
    model=os.environ.get('OPENAI_MODEL',MODEL)
    key=fingerprint([PLAN_PROMPT,targets,model,"independent_target_validation_v1"])
    path=library.root/'paper_plans'/(key+'.json')
    if path.is_file() and cache_allowed(run):
        saved=json.loads(path.read_text());return saved['requirements'],[],key
    folder=Path(run)/'analysis/independent_background/plan'
    requirements=[];costs=[];unresolved=[]
    for start in range(0,len(targets),2):
        batch=targets[start:start+2]
        pending={str(i+1):target for i,target in enumerate(batch)}
        accepted={}
        for stage in ('paper_needs','paper_needs_repair'):
            payload={"targets":[dict(target,id=alias) for alias,target in pending.items()]}
            if stage=='paper_needs_repair':
                payload["validation_error"]="Generate questions for these target IDs only. Copy each anchor from its own quote, not from the surrounding context."
            try:
                value,cost=safe_call(folder,stage,PLAN_PROMPT,payload,4096,thinking_mode="disabled",json_parser=parse_book_review)
                costs.append(cost)
                rows=value.get("requirements") if isinstance(value,dict) else None
                if not isinstance(rows,list):
                    raise ValueError("Expected requirement objects")
            except (ValueError,TypeError,KeyError):
                continue
            for alias,target in pending.items():
                valid={}
                for row in rows:
                    if not isinstance(row,dict) or str(row.get("target"))!=alias:
                        continue
                    proposed=row.get("anchor")
                    anchor=evidence_span(target['quote'],proposed.strip()) if isinstance(proposed,str) and proposed.strip() else None
                    if not anchor or len(anchor)<3:
                        continue
                    try:
                        question,=validate_plan({"requirements":[dict(row,target=target['id'],anchor=anchor)]},[target])
                    except (ValueError,TypeError,KeyError,AttributeError):
                        continue
                    valid.setdefault(question["id"],question)
                    if len(valid)==2:
                        break
                if valid:
                    accepted[alias]=list(valid.values())
            pending={alias:target for alias,target in pending.items() if alias not in accepted}
            if not pending:
                break
        unresolved.extend(target['id'] for target in pending.values())
        for i in range(len(batch)):
            requirements.extend(accepted.get(str(i+1),[]))
    if unresolved:
        atomic_json(folder/'incomplete.json',dict(target_ids=unresolved,policy="unresolved_questions_are_not_absent_knowledge"))
    else:
        (folder/'incomplete.json').unlink(missing_ok=True)
        atomic_json(path,dict(key=key,model=model,requirements=requirements))
    return requirements,costs,key

def parse_book_review(raw):
    """Recover only surplus closing delimiters after one complete JSON object."""
    from prepared_background import parse_json
    try:
        return parse_json(raw)
    except json.JSONDecodeError as error:
        if error.msg != "Extra data":
            raise
        text = raw.strip()
        wrapped = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.I)
        if wrapped:
            text = wrapped.group(1).strip()
        value, end = json.JSONDecoder().raw_decode(text)
        tail = re.sub(r"\s+", "", text[end:])
        if not isinstance(value, dict) or not re.fullmatch(r"[}\]]{1,2}", tail):
            raise
        return value


def project_book_pages(value, book):
    """Project from book coordinates to combined PDF coordinates without mutating aliases."""
    if isinstance(value, list):
        return [project_book_pages(item, book) for item in value]
    if not isinstance(value, dict):
        return value
    projected = {key: project_book_pages(item, book) for key, item in value.items()}
    page = value.get("pdf_page")
    if value.get("source") == "base" and type(page) is int:
        projected["pdf_page"] = page + book["offset"]
        projected["textbook"] = dict(
            id=book["id"], title=book["title"], course=book.get("course", ""),
            page=page, offset=book["offset"], color=book.get("color", "#3578ad"),
        )
    return projected


def review_book(run,library,book,targets,requirements,*,seeds=None):
    from reading_foundations import candidate_passages,payload_for,validate_answers,safe_call,counts
    from evidence_sentences import split_sentences
    from learning_library import is_answer_appendix
    from execution_protocol import cache_allowed
    model=os.environ.get('OPENAI_MODEL',MODEL)
    key=fingerprint([policy_key(),model,book['id'],targets,requirements,seeds])
    folder=Path(run)/'analysis/independent_background/books'/book['id']
    if seeds is not None:
        folder=folder/'foundations'
    folder.mkdir(parents=True,exist_ok=True)
    cache=library.books/book['id']/'background_reviews'/(key+'.json')
    if cache.is_file() and cache_allowed(run):
        value=json.loads(cache.read_text());atomic_json(folder/'report.json',dict(value,reused=True));return value
    if seeds is not None:
        from background_gap_repair import SPAN_REVIEW, resolve_parts, target_parts
    review_prompt_key=fingerprint(SPAN_REVIEW if seeds is not None else REVIEW)
    database=database_for_book(library,book);lookup={t['id']:t for t in targets};jobs=[]
    previous_path=folder/'report.json'
    previous=json.loads(previous_path.read_text()) if previous_path.is_file() and cache_allowed(run) else {}
    retained={}
    # Candidate retrieval can be repeated without erasing an already reviewed
    # source for the same question, book and model. The final PDF/scope check
    # still runs on retained evidence.
    if previous.get('model')==model and previous.get('book_id')==book['id'] and previous.get('review_prompt_key',review_prompt_key)==review_prompt_key:
        retained={r['question_id']:r for r in previous.get('requirements',[])
                  if r.get('status') in {'confirmed','partial'} and r.get('source') and r.get('question_id')}
    pdf=library.books/book['id']/'source.pdf'
    exclude_page=lru_cache(maxsize=None)(lambda page:is_answer_appendix(pdf,page))
    for requirement in requirements:
        old=retained.get(requirement['id'])
        if old and all(old.get(k)==requirement.get(k) for k in ('target','anchor','label','intent','question','terms','type')):
            jobs.append(dict(id=str(len(jobs)+1),requirement=requirement,target=lookup[requirement['target']],candidates={},retained=old))
            continue
        rows=candidate_passages(database,requirement,lookup[requirement['target']],limit=8,exclude_page=exclude_page)
        seed=(seeds or {}).get(requirement['id'])
        if seed and not exclude_page(seed['page']):
            rows=[seed,*[row for row in rows if row['id']!=seed['id']]][:8]
        candidates={f'C{i+1}':dict(row,id=book['id'][:16]+':'+row['id'],sentences=split_sentences(row['text'][:4300])) for i,row in enumerate(rows)}
        jobs.append(dict(id=str(len(jobs)+1),requirement=requirement,target=lookup[requirement['target']],candidates=candidates))
    atomic_json(folder/'candidates.json',dict(key=key,book_id=book['id'],jobs=jobs))
    costs=[];errors=[];results={}
    def batch_review(batch):
        reviewed, failed, spent = {}, [], []
        missing = batch
        for stage in ("book_review", "book_review_repair"):
            questions=[payload_for(job) for job in missing]
            prompt=REVIEW
            if seeds is not None:
                prompt=SPAN_REVIEW
                for question,job in zip(questions,missing):
                    question["target_parts"]=[dict(index=i,text=part) for i,part in enumerate(target_parts(job))]
            payload = {"questions": questions}
            if failed:
                payload["validation_errors"] = failed
            try:
                value, cost = safe_call(folder, stage, prompt, payload, 7168,
                                       thinking_mode="disabled", json_parser=parse_book_review)
            except (ValueError, TypeError, TimeoutError, httpx.TransportError, APIError) as exc:
                failed = [dict(id=job["id"], error_type=type(exc).__name__) for job in missing]
                if stage == "book_review":
                    # safe_call already retried this undecodable batch. Continue with the next batch.
                    break
            else:
                spent.append(cost)
                if seeds is not None and isinstance(value,dict) and isinstance(value.get("reviews"),list):
                    value=resolve_parts(value,missing)
                accepted, failed = validate_answers(value, missing, book["id"])
                reviewed.update(accepted)
            missing = [job for job in missing if job["id"] not in reviewed]
            if not missing:
                break
        return reviewed, failed, spent
    pending=[job for job in jobs if 'retained' not in job]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for reviewed,failed,spent in pool.map(batch_review,[pending[i:i+2] for i in range(0,len(pending),2)]):results.update(reviewed);errors.extend(failed);costs.extend(spent)
    results.update({job['id']:job['retained'] for job in jobs if 'retained' in job})
    entries=[]
    incomplete = sum(job['id'] not in results for job in jobs)
    for job in jobs:
        entry=results.get(job['id'],dict(job['requirement'],status='needs_review',source=None,scope='unknown',relation='none',knowledge_type=job['requirement']['type'],limitation='후보 설명 검토를 완료하지 못했습니다.', review_incomplete=True))
        if 'retained' not in job:
            entry=dict(entry,question_id=entry['id'],id=book['id'][:16]+':'+entry['id'],book_id=book['id'])
        entries.append(entry)
    value=dict(version=VERSION,key=key,book_id=book['id'],model=model,review_prompt_key=review_prompt_key,requirements=entries,counts=counts(entries),costs=costs,validation_errors=errors,incomplete_questions=incomplete)
    atomic_json(folder/'report.json',value)
    # Incomplete validation remains inspectable and is retried on the next run.
    if not errors and not incomplete:atomic_json(cache,value)
    return value

def discover_foundations(run,targets):
    """Generate broad paper-only search phrases once, shared by all books."""
    from reading_foundations import safe_call
    folder=Path(run)/'analysis/independent_background/foundation_search'
    indexed={str(i+1):target for i,target in enumerate(targets)}
    payload=dict(targets=[dict(id=alias,sentence=target['quote'],context=target['source_context'][:1200],
                               frames=target['frames']) for alias,target in indexed.items()])
    value,cost=safe_call(folder,'paper_foundation_search',FOUNDATION_SEARCH,payload,4096,thinking_mode='disabled',
                         json_parser=parse_book_review)
    queries={}
    for row in value.get('queries',[]):
        if not isinstance(row,dict) or str(row.get('target')) not in indexed or not isinstance(row.get('concepts'),list):
            continue
        target=indexed[str(row['target'])]
        concepts=list(dict.fromkeys(term.strip() for term in row['concepts']
                                    if isinstance(term,str) and 2<=len(term.split())<=6))[:6]
        if concepts:
            queries[target['id']]=concepts
    atomic_json(folder/'queries.json',dict(queries=queries,cost=cost))
    return queries


def book_foundation_plan(run,library,book,targets,base,queries):
    """Use only one book's actual passages to narrow the unmet reading needs."""
    from background_gap_repair import validate_plan
    from learning_library import is_answer_appendix
    from reading_foundations import candidate_passages,safe_call
    from prepared_background import words
    database=database_for_book(library,book)
    pdf=library.books/book['id']/'source.pdf'
    exclude_page=lru_cache(maxsize=None)(lambda page:is_answer_appendix(pdf,page))
    folder=Path(run)/'analysis/independent_background/books'/book['id']/'foundations'
    supported={}
    for row in base['requirements']:
        if row['status'] in {'confirmed','partial'}:
            supported.setdefault(row['target'],[]).append(row)
    needs=[]
    for target in targets:
        current=supported.get(target['id'],[])
        unmet=[row for row in base['requirements'] if row['target']==target['id'] and row['status']=='needs_review']
        if not unmet and len({row['target_span'].casefold() for row in current})>=2:
            continue
        concepts=list(queries.get(target['id'],[]))
        # Start with atomic textbook terms from the unmet needs. Compound
        # method questions often return unrelated pages when all words compete.
        short=[]
        for row in unmet:
            for text in [row['label'],*row['terms']]:
                phrase=re.sub(r'\b(?:definition|measurement|estimation|comparison|mechanism)\b','',text,flags=re.I).strip()
                if 2<=len(phrase.split())<=3:
                    short.append(phrase)
        # Keep the independently generated textbook vocabulary and the
        # unresolved original terms represented in the preview.
        from itertools import zip_longest
        concepts=list(dict.fromkeys(phrase for pair in zip_longest(concepts,short) for phrase in pair if phrase))[:8]
        if not concepts:
            continue
        preview={};channels=[]
        for phrase in concepts:
            query=dict(label=phrase,terms=[phrase],intent='what' if len(phrase.split())<=3 else 'how')
            terms=words(phrase)
            channel=[]
            for row in candidate_passages(database,query,target,limit=5,exclude_page=exclude_page):
                if len(terms & words(row['text']+' '+row['heading']))>=2:
                    channel.append(row)
            channels.append(channel)
        for index in range(5):
            for channel in channels:
                if index<len(channel):
                    row=channel[index];preview.setdefault(row['id'],row)
        rows={f'S{i+1}':row for i,row in enumerate(list(preview.values())[:12])}
        if not rows:
            continue
        for pair in (concepts[::2],concepts[1::2]):
            if pair:
                needs.append((target,pair,rows,current))
    lookup={target['id']:target for target in targets}
    def adapt(batch):
        indexed={str(i+1):(target,phrases,rows,current) for i,(target,phrases,rows,current) in enumerate(batch)}
        payload=dict(needs=[dict(id=alias,target=target['id'],target_quote=target['quote'],
                                 context=target['source_context'][:1600],search_hypotheses=phrases,
                                 existing_explanations=[dict(question=row['question'],status=row['status']) for row in current],
                                 textbook_previews=[dict(id=key,heading=row['heading'],text=row['text'][:1600])
                                                   for key,row in rows.items()])
                            for alias,(target,phrases,rows,current) in indexed.items()])
        try:
            result,cost=safe_call(folder,'grounded_foundation_plan',ADAPT,payload,6144,thinking_mode='disabled',
                                  json_parser=parse_book_review)
        except (ValueError,TypeError,TimeoutError,httpx.TransportError,APIError):
            return [],[],True
        chosen=[];seen=set()
        for row in result.get('requirements',[]):
            if not isinstance(row,dict):
                continue
            need=str(row.get('need'))
            if need not in indexed or need in seen:
                continue
            target,_,previews,_=indexed[need]
            if row.get('target')!=target['id'] or row.get('seed') not in previews:
                continue
            try:
                planned,=validate_plan(dict(requirements=[row]),lookup)
            except (ValueError,KeyError,TypeError,AttributeError):
                continue
            chosen.append((planned,previews[row['seed']]))
            seen.add(need)
        return chosen,[cost],False
    requirements=[];seeds={};costs=[];incomplete=False
    with ThreadPoolExecutor(max_workers=2) as pool:
        for chosen,spent,failed in pool.map(adapt,[needs[i:i+2] for i in range(0,len(needs),2)]):
            incomplete|=failed
            costs.extend(spent)
            for question,seed in chosen:
                if question['id'] not in seeds:
                    requirements.append(question)
                    seeds[question['id']]=seed
    atomic_json(folder/'plan.json',dict(requirements=requirements,seeds=seeds,costs=costs,incomplete=incomplete))
    return requirements,seeds,costs,incomplete


def add_book_foundations(run,library,book,targets,base,queries):
    from reading_foundations import counts
    from execution_protocol import cache_allowed
    prior_path=Path(run)/'analysis/independent_background/books'/book['id']/'foundations/report.json'
    previous=json.loads(prior_path.read_text()) if prior_path.is_file() and cache_allowed(run) else {}
    lookup={t['id']:t['quote'] for t in targets}
    old=[r for r in previous.get('requirements',[]) if r.get('anchor') and r['anchor'] in lookup.get(r.get('target'),'')]
    from background_gap_repair import SPAN_REVIEW
    review_prompt_key=fingerprint(SPAN_REVIEW)
    if previous.get('model')!=os.environ.get('OPENAI_MODEL',MODEL) or previous.get('book_id')!=book['id'] or previous.get('review_prompt_key',review_prompt_key)!=review_prompt_key:
        old=[]
    old=[r for r in old if r['status'] in {'confirmed','partial'} and r.get('source')]
    planning_base=dict(base,requirements=[*base['requirements'],*old])
    questions,seeds,costs,incomplete=book_foundation_plan(run,library,book,targets,planning_base,queries)
    reviewed=review_book(run,library,book,targets,questions,seeds=seeds) if questions else {'requirements':[],'costs':[],'incomplete_questions':0}
    retained=list(base['requirements'])
    known={(row['target'],row['question'].strip().casefold()) for row in retained}
    def scope_key(row):
        source=row.get('source') or {}
        return (row['target'],row.get('target_span',row.get('anchor','')).casefold(),
                row.get('knowledge_type'),source.get('pdf_page'),source.get('quote'))
    scopes={scope_key(row) for row in retained if row.get('source')}
    for row in [*old,*reviewed['requirements']]:
        key=(row['target'],row['question'].strip().casefold())
        scope=scope_key(row)
        if key not in known and scope not in scopes and row['status'] in {'confirmed','partial'}:
            retained.append(dict(row,priority='foundation'))
            known.add(key)
            scopes.add(scope)
    return dict(base,requirements=retained,counts=counts(retained),foundation_incomplete=incomplete or bool(reviewed['incomplete_questions']),
                foundation_costs=[*costs,*reviewed['costs']])


def aggregate(run,books,targets,reports,plan_key,plan_costs):
    from reading_foundations import counts
    from execution_protocol import cache_allowed
    entries=[];states=[]
    planned={row['target'] for report in reports for row in report.get('requirements',[])}
    plan_path=Path(run)/'analysis/independent_background/questions.json'
    if plan_path.is_file():
        planned={row['target'] for row in json.loads(plan_path.read_text())['requirements']}
    unplanned=[target['id'] for target in targets if target['id'] not in planned]
    for book,report in zip(books,reports):
        if report.get('status')=='failed':states.append(dict(book_id=book['id'],status='failed',error_type=report['error_type']));continue
        incomplete = report.get("incomplete_questions", 0)
        states.append(dict(book_id=book['id'], status="partial_review" if incomplete or unplanned or report.get("foundation_incomplete") else "reviewed",
                           counts=report['counts'], incomplete_questions=incomplete, unplanned_targets=len(unplanned)))
        entries.extend(dict(project_book_pages(row, book),book_id=book['id']) for row in report['requirements'])
    path=Path(run)/'analysis/independent_background/report.json'
    model=os.environ.get('OPENAI_MODEL',MODEL);source_key=fingerprint(targets);textbook_sha=digest(Path(run)/'inputs/textbook.pdf')
    previous=json.loads(path.read_text()) if path.is_file() and cache_allowed(run) else {}
    # The per-book foundation report contains the latest request only.
    # Preserve earlier source-bound foundations from the combined report after
    # page projection, avoiding a second application of the book's page offset.
    retained_count=0
    history=[previous]
    if cache_allowed(run):
        history.extend(json.loads(p.read_text()) for p in sorted((path.parent/'prior_reports').glob('*.json')))
    allowed={book['id'] for book in books}
    def question_identity(row):
        return (row['book_id'],row['target'],(row.get('question') or row.get('question_id') or row['id']).strip().casefold())
    known={question_identity(row) for row in entries}
    ids={row['id'] for row in entries}
    for saved in history:
        if saved.get('model')!=model or saved.get('source_key')!=source_key or saved.get('textbook_sha256')!=textbook_sha or saved.get('version')!=VERSION:
            continue
        for row in saved.get('requirements',[]):
            if row.get('priority')!='foundation' or row.get('status') not in {'confirmed','partial'} or not row.get('source') or row.get('book_id') not in allowed:
                continue
            key=question_identity(row)
            if key not in known and row['id'] not in ids:
                entries.append(row);known.add(key);ids.add(row['id']);retained_count+=1
    for state in states:
        state['counts']=counts([r for r in entries if r['book_id']==state['book_id']])
    value=dict(version=VERSION,prompt_key=policy_key(),model=model,source_key=source_key,textbook_sha256=textbook_sha,targets=targets,requirements=entries,counts=counts(entries),book_states=states,plan_key=plan_key,plan_costs=plan_costs,unplanned_targets=unplanned,retained_prior_foundations=retained_count,sharing_completed=all(s['status']=='reviewed' for s in states),policy='same paper-only questions; independent per-book candidates and evidence; original book pages retained; no absence inference')
    if previous:atomic_json(path.parent/'prior_reports'/(fingerprint(previous)+'.json'),previous)
    atomic_json(path,value);return value

def execute(run,stage=None):
    from learning_library import LearningLibrary
    from prepared_background import initial_targets
    run=Path(run);books=json.loads((run/'inputs/textbook_sources.json').read_text())['books'];library=LearningLibrary(run.parent)
    if not (run/'inputs/book_relevance.json').is_file():
        from book_relevance import inspect
        atomic_json(run/'inputs/book_relevance.json',inspect(library,run/'inputs/paper.pdf',[b['id'] for b in books]))
    targets,_=initial_targets(run)
    questions,costs,key=plan_questions(run,targets,library)
    atomic_json(run/'analysis/independent_background/questions.json',dict(key=key,targets=targets,requirements=questions))
    reports=[]
    for book in books:
        completed=[]
        def action():
            result=review_book(run,library,book,targets,questions);completed.append(result);return result
        try:
            if stage:stage('textbook_'+book['id'][:8],action)
            else:action()
            reports.append(completed[0])
        except Exception as exc:
            value=dict(status='failed',book_id=book['id'],error_type=type(exc).__name__);reports.append(value)
            atomic_json(run/'analysis/independent_background/books'/book['id']/'unavailable.json',value)
    try:
        queries=discover_foundations(run,targets) if targets and any(r.get('status')!='failed' for r in reports) else {}
    except (ValueError,TypeError,TimeoutError,httpx.TransportError,APIError):
        queries={}
        reports=[dict(report,foundation_incomplete=True) for report in reports]
    if queries:
        for i,(book,report) in enumerate(zip(books,reports)):
            if report.get('status')=='failed':
                continue
            try:
                reports[i]=add_book_foundations(run,library,book,targets,report,queries)
            except (ValueError,TypeError,TimeoutError,httpx.TransportError,APIError):
                reports[i]=dict(report,foundation_incomplete=True)
    value=aggregate(run,books,targets,reports,key,costs)
    return dict(counts=value['counts'],books=value['book_states'])

def read(run):
    from prepared_background import initial_targets,saved_targets_match
    run=Path(run);path=run/'analysis/independent_background/report.json'
    if not path.is_file():return {}
    value=json.loads(path.read_text());targets,units=initial_targets(run)
    # The policy fingerprint invalidates inference caches. A stored report can
    # still be displayed after code changes when its schema and sources match.
    if value.get('version')!=VERSION or not re.fullmatch(r'[0-9a-f]{64}',str(value.get('prompt_key',''))) or value.get('source_key')!=fingerprint(value.get('targets',[])) or not saved_targets_match(value.get('targets',[]),targets,units) or value.get('textbook_sha256')!=digest(run/'inputs/textbook.pdf'):return {}
    return value
