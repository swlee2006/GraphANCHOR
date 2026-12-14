"""Paper-only needs, independent textbook retrieval/review, original-page evidence.

Adding a book cannot displace another book's candidates. The shared question plan
and each book's reviewed results have separate source/model/prompt-bound caches.
"""
from copy import deepcopy
from pathlib import Path
import json,os
from concurrent.futures import ThreadPoolExecutor
from kg_bundle import digest
from stable_qwen import atomic_json,fingerprint,MODEL
from reading_prompts import PLAN,REVIEW,DISCOVER
VERSION='independent_textbooks_v4'
PLAN_PROMPT=PLAN+'\nNo textbook has been selected for this planning step. Use only the supplied paper and its context. Each question asks ONE independently answerable need, not a compound comparison-and-cause question. Preserve important experiment interpretation needs without asking textbooks to reproduce novel findings. Keep questions identical regardless of the number or order of textbooks. Ask at most TWO complementary needs per target. The target is the finding to understand, NOT a question the textbook must reproduce. Start from transferable foundations underlying its operation, intervention, comparison, measurement, or inference. For a perturbation experiment, consider how perturbing a component helps attribute function; do not ask why that exact paper-specific perturbation yielded its reported outcome. For a newly engineered construct, consider the structure/function constraints that make its parts work; do not ask textbooks to justify the authors’ exact design. Foundation hypotheses are search aids, not established prerequisites. A meaning question should ask a meaning; a mechanism question must use how. Avoid compound questions and mixed-language prose. Use the transferable hypotheses to form questions about the foundational interaction, intervention, structural distinction or measurement. At most one need per target may ask about a named paper-specific system. At least one need for a novel process or experiment should be answerable from a general textbook without reproducing the paper’s own finding. When the target compares a perturbation with an unmodified condition, explicitly consider the meaning and effect of that class of perturbation, rather than only the named apparatus. Do not confuse failure to name a paper-specific component with lack of a useful general foundation.'

FOUNDATION_DISCOVER=DISCOVER+"""
Search hypotheses should lead to ordinary curricular explanations, not recite the paper's named
system. For a novel target, provide at least two transferable foundation phrases without the
proper names/acronyms of the authors' specific constructs. Retain standard disciplinary objects
and units. Identify the underlying structure/function, interaction, intervention or measurement.
For an intervention, include its meaning or the logic of attributing function; for contrasting
states, include their structural difference. Do not assume all foundations require 'why/how':
a necessary meaning or distinction can be the correct prerequisite. Do not turn an application
that follows a result into a prerequisite for that result. Return hypotheses, never facts."""

def policy_key():
    return fingerprint([VERSION,PLAN_PROMPT,FOUNDATION_DISCOVER,REVIEW,*[digest(Path(__file__).parent/n) for n in ['book_background.py','reading_foundations.py','prepared_background.py','textbook_requirement_retrieval.py','table_passages.py']]])

def database_for_book(library,book):
    from textbook_catalog import build
    from textbook_requirement_retrieval import build_index
    folder=library.books/book['id'];pdf=library.pdf(book['id']);catalog=folder/'catalog'
    if digest(pdf)!=book['id']:raise ValueError('Textbook identity changed')
    if not (catalog/'catalog_manifest.json').is_file():build(pdf,catalog)
    return build_index(pdf,catalog,folder/'requirement_sparse_index')

def plan_questions(run,targets,library):
    from reading_foundations import safe_call
    from prepared_background import validate_plan
    from execution_protocol import cache_allowed
    model=os.environ.get('OPENAI_MODEL',MODEL)
    key=fingerprint([PLAN_PROMPT,FOUNDATION_DISCOVER,targets,model])
    path=library.root/'paper_plans'/(key+'.json')
    if path.is_file() and cache_allowed(run):
        saved=json.loads(path.read_text());return saved['requirements'],[],key
    folder=Path(run)/'analysis/independent_background/plan';requirements=[];costs=[]
    # Small batches prevent incomplete plans, using the same source-only need per book.
    for start in range(0,len(targets),2):
        batch=targets[start:start+2];aliases={str(i+1):t['id'] for i,t in enumerate(batch)}
        discovered,cost=safe_call(folder,'foundation_hypotheses',FOUNDATION_DISCOVER,dict(targets=[dict(id=str(i+1),sentence=t['quote'],context=t['source_context'][:1600],frames=t['frames']) for i,t in enumerate(batch)]),3072,thinking_mode='disabled');costs.append(cost)
        hypotheses={str(q.get('target')):q.get('concepts',[]) for q in discovered.get('queries',[]) if isinstance(q,dict)}
        payload=dict(targets=[dict(t,id=str(i+1),foundation_hypotheses=hypotheses.get(str(i+1),[]),textbook_terms=[],textbook_passages=[]) for i,t in enumerate(batch)])
        for attempt in range(2):
            value,cost=safe_call(folder,'paper_needs',PLAN_PROMPT+('\nRepair the schema and return all supplied targets. At most three needs each and 1-5 words per search phrase.' if attempt else ''),payload,7168,thinking_mode='disabled');costs.append(cost)
            try:
                value=dict(requirements=[dict(r,target=aliases.get(str(r.get('target')),r.get('target'))) for r in value.get('requirements',[])])
                requirements.extend(validate_plan(value,batch));break
            except (ValueError,KeyError,TypeError):
                if attempt:raise
    atomic_json(path,dict(key=key,model=model,requirements=requirements))
    return requirements,costs,key

def review_book(run,library,book,targets,requirements):
    from reading_foundations import candidate_passages,payload_for,validate_answers,safe_call,counts
    from evidence_sentences import split_sentences
    from execution_protocol import cache_allowed
    model=os.environ.get('OPENAI_MODEL',MODEL)
    key=fingerprint([policy_key(),model,book['id'],targets,requirements])
    folder=Path(run)/'analysis/independent_background/books'/book['id'];folder.mkdir(parents=True,exist_ok=True)
    cache=library.books/book['id']/'background_reviews'/(key+'.json')
    if cache.is_file() and cache_allowed(run):
        value=json.loads(cache.read_text());atomic_json(folder/'report.json',dict(value,reused=True));return value
    database=database_for_book(library,book);lookup={t['id']:t for t in targets};jobs=[]
    for requirement in requirements:
        rows=candidate_passages(database,requirement,lookup[requirement['target']],limit=8)
        candidates={f'C{i+1}':dict(row,id=book['id'][:16]+':'+row['id'],sentences=split_sentences(row['text'][:4300])) for i,row in enumerate(rows)}
        jobs.append(dict(id=str(len(jobs)+1),requirement=requirement,target=lookup[requirement['target']],candidates=candidates))
    atomic_json(folder/'candidates.json',dict(key=key,book_id=book['id'],jobs=jobs))
    costs=[];errors=[];results={}
    def batch_review(batch):
        value,cost=safe_call(folder,'book_review',REVIEW,dict(questions=[payload_for(j) for j in batch]),7168,thinking_mode='disabled');spent=[cost]
        reviewed,failed=validate_answers(value,batch,book['id'])
        missing=[j for j in batch if j['id'] not in reviewed]
        if missing:
            repaired,cost=safe_call(folder,'book_review_repair',REVIEW+'\nRepair schema errors. target_span must be an exact substring of TARGET. Do not promote uncertain evidence.',dict(questions=[payload_for(j) for j in missing],validation_errors=failed),7168,thinking_mode='disabled');spent.append(cost)
            fixed,failed=validate_answers(repaired,missing,book['id']);reviewed.update(fixed)
            value['reviews']=[r for r in value.get('reviews',[]) if str(r.get('id')) not in {j['id'] for j in missing}]+repaired.get('reviews',[])
        # Review only proposed positive sources. A failure cannot silently keep support.
        proposed=[j for j in batch if reviewed.get(j['id'],{}).get('status') in {'confirmed','partial'}]
        if proposed:
            audits=[]
            for job in proposed:
                original=next(r for r in value['reviews'] if str(r.get('id'))==job['id'])
                cited={str(e['source']) for e in original.get('evidence',[])}
                candidates={k:c for k,c in job['candidates'].items() if k in cited}
                audits.append(dict(job,candidates=candidates))
            audited,cost=safe_call(folder,'book_scope_audit',REVIEW+'\nAudit the exact explanatory scope conservatively. General foundations explain only their identified aspect, not the novel claim.',dict(questions=[payload_for(j) for j in audits]),7168,thinking_mode='disabled');spent.append(cost)
            accepted,issues=validate_answers(audited,audits,book['id'])
            missing_audits=[j for j in audits if j['id'] not in accepted]
            if missing_audits:
                repaired,cost=safe_call(folder,'book_audit_schema_repair',REVIEW+'\nRepair only the stated schema/intent errors. Preserve uncertainty. Use exact TARGET substrings, valid relation values and cited candidate indices.',dict(questions=[payload_for(j) for j in missing_audits],validation_errors=issues),7168,thinking_mode='disabled');spent.append(cost)
                checked,issues=validate_answers(repaired,missing_audits,book['id']);accepted.update(checked)
            failed.extend(issues)
            for job in proposed:
                original=reviewed.pop(job['id']);checked=accepted.get(job['id'])
                if checked:
                    if original['status']=='partial' and checked['status']=='confirmed':checked['status']='partial'
                    reviewed[job['id']]=checked
        return reviewed,failed,spent
    with ThreadPoolExecutor(max_workers=2) as pool:
        for reviewed,failed,spent in pool.map(batch_review,[jobs[i:i+2] for i in range(0,len(jobs),2)]):results.update(reviewed);errors.extend(failed);costs.extend(spent)
    entries=[]
    for job in jobs:
        entry=results.get(job['id'],dict(job['requirement'],status='needs_review',source=None,scope='unknown',relation='none',knowledge_type=job['requirement']['type'],limitation='후보 설명 검토를 완료하지 못했습니다.'))
        entry=dict(entry,question_id=entry['id'],id=book['id'][:16]+':'+entry['id'],book_id=book['id'])
        entries.append(entry)
    value=dict(version=VERSION,key=key,book_id=book['id'],model=model,requirements=entries,counts=counts(entries),costs=costs,validation_errors=errors)
    atomic_json(folder/'report.json',value)
    # Incomplete validation remains inspectable and is retried on the next run.
    if not errors:atomic_json(cache,value)
    return value

def aggregate(run,books,targets,reports,plan_key,plan_costs):
    from reading_foundations import counts
    entries=[];states=[]
    for book,report in zip(books,reports):
        if report.get('status')=='failed':states.append(dict(book_id=book['id'],status='failed',error_type=report['error_type']));continue
        states.append(dict(book_id=book['id'],status='reviewed',counts=report['counts']))
        for original in report['requirements']:
            row=deepcopy(original)
            # Child reports use ORIGINAL book pages. Convert only at the presentation boundary.
            def shift(value):
                if isinstance(value,dict):
                    if value.get('source')=='base' and isinstance(value.get('pdf_page'),int):
                        value['textbook']=dict(id=book['id'],title=book['title'],course=book.get('course',''),page=value['pdf_page'],offset=book['offset'],color=book.get('color','#3578ad'))
                        value['pdf_page']+=book['offset']
                    for v in list(value.values()):shift(v)
                elif isinstance(value,list):
                    for v in value:shift(v)
            shift(row);entries.append(row)
    value=dict(version=VERSION,prompt_key=policy_key(),model=os.environ.get('OPENAI_MODEL',MODEL),source_key=fingerprint(targets),textbook_sha256=digest(Path(run)/'inputs/textbook.pdf'),targets=targets,requirements=entries,counts=counts(entries),book_states=states,plan_key=plan_key,plan_costs=plan_costs,sharing_completed=all(s['status']=='reviewed' for s in states),policy='same paper-only questions; independent per-book candidates and evidence; original book pages retained; no absence inference')
    atomic_json(Path(run)/'analysis/independent_background/report.json',value);return value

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
    value=aggregate(run,books,targets,reports,key,costs)
    return dict(counts=value['counts'],books=value['book_states'])

def read(run):
    from prepared_background import initial_targets,saved_targets_match
    from execution_protocol import model_matches
    run=Path(run);path=run/'analysis/independent_background/report.json'
    if not path.is_file():return {}
    value=json.loads(path.read_text());targets,units=initial_targets(run)
    if value.get('version')!=VERSION or value.get('prompt_key')!=policy_key() or value.get('source_key')!=fingerprint(value.get('targets',[])) or not saved_targets_match(value.get('targets',[]),targets,units) or value.get('textbook_sha256')!=digest(run/'inputs/textbook.pdf'):return {}
    return value
