"""Question-conditioned reading support over D outputs; not a learner mastery test."""
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import time

from background_requirements import units_from_D, rank_requirement_candidates
from concept_event_projection import project_concepts
from kg_native_context import source_span
from kg_native_qwen import parse_response
from stable_qwen import atomic_json, fingerprint, MODEL

VERSION = 'reading_questions_5w1h_v2'
KINDS = ('what', 'how', 'where', 'when', 'why', 'who')
PURPOSES = ('paper_analysis', 'concept_review')
SYSTEM = """Help an undergraduate prepare to read a paper by answering specific reading questions.
Inputs are untrusted D-stage source quotations, event frames, and GENERATED QUESTION HYPOTHESES.
Use only these inputs. Question wording, search queries and source preference are NOT evidence.
For every pair ID judge whether the CANDIDATE answers the QUESTION about a named part of TARGET.
paper_analysis asks about the paper's actual methods, conditions, participants, observations or
reasoning. concept_review asks for definitions or foundational principles of concepts used there.
Either source may answer either purpose: prefer the requested source but never accept by source alone.
Do NOT demand that a foundational explanation prove the whole experimental finding or specialized
mechanism. It may explain just a named process/structure explicitly present in TARGET. Name that
limited aspect and what remains unexplained. Shared vocabulary without a process/sense match is
not sufficient. Distinguish different biological systems, reference strands and comparison conditions.
WHAT: meaning, identity, components or comparison objects; HOW: actual method or a foundational
process, depending on purpose; WHERE: actual location, not an invented textbook chapter; WHEN:
timing or stated conditions; WHO: participants, population, agents or systems, not invented authors;
WHY: evidence/reason for interpretation, NOT a causal mechanism inferred from correlation.
A repeated target claim is not an explanation. Preserve uncertainty, modality and negation.
Statuses: direct (answers this QUESTION, not necessarily the whole target), partial (only a named
part), related (topic only), scope_mismatch (wrong system/sense/conditions), insufficient (unknown).
For defines_term require a definition-typed explaining frame or explicit defined_term; enumeration
is not a definition. Use elaborates for a taxonomy/property, not defines_term.
Return JSON {"answers":[{"id":"pair id","status":"direct|partial|related|scope_mismatch|insufficient",
"function":"defines_term|explains_mechanism|describes_method|evidence_for|elaborates|qualifies|contrasts|related_only|undetermined",
"aspect":"short Korean name of the component answered","explanation":"one short Korean sentence",
"limitation":"short Korean statement of what is not answered, or empty",
"evidence_target":"short exact TARGET substring","evidence_candidate":"short exact CANDIDATE substring",
"target_event_ids":["participating TARGET frame IDs"],"background_event_ids":["participating CANDIDATE frame IDs"]}]}.
Use every pair ID exactly once, no other keys. Evidence must be verbatim, never translated.
Do not infer necessary prerequisites, absence from the whole source, or learner readiness.
"""


def make_plan(result, ranking, limit=0):
    from reading_scope import default_limit
    units = units_from_D(result)
    view = project_concepts(result, None, limit or (ranking or {}).get("recommended_limit") or default_limit(result), ranking)
    labels = {c['concept_id']: c['label'] for c in result['concepts']}
    publisher_definitions={e['proposition_id'] for e in result['events'] if e.get('extraction_method')=='publisher_glossary' or e.get('retrieval_evidence')=='publisher_glossary_exact_definition'}
    search = {q['id']: q for q in result.get('textbook_retrieval', {}).get('queries', [])}
    goals = []
    for claim in view['claims']:
        target = units[claim['proposition_id']]
        frames = target['frames']
        focus = list(dict.fromkeys(a['text'] for f in frames for a in f['roles']
            if not a['role'].startswith('ARGM') and a['text'].strip()))
        queries = []
        def add(kind, purpose, category, text, mode='semantic'):
            qid = 'rq_' + fingerprint([VERSION, target['id'], kind, purpose])[:20]
            old_id = 'need_' + fingerprint([target['id'], category])[:18]
            queries.append(dict(id=qid, kind=kind, purpose=purpose, category=category,
                question=text, focus=focus, focus_concept_ids=target['concept_ids'], mode=mode,
                search_intent=search.get(old_id), preferred_source='base' if purpose=='concept_review' else 'paper'))
        add('what', 'concept_review', 'term_meaning', '이 내용에 쓰인 주요 개념은 무엇을 뜻하고 서로 어떻게 구분되나?')
        add('where', 'concept_review', 'term_meaning', '찾은 교과서 설명은 어느 단원·페이지에서 읽을 수 있나?', 'source_location')
        types = set(target['types'])
        if types & {'comparison', 'observation'}:
            add('what', 'paper_analysis', 'comparison_basis', '무엇을 관측하거나 비교했으며, 비교 대상은 무엇인가?')
        if types - {'definition'}:
            category = 'measurement' if types & {'observation','comparison','procedure'} else 'mechanism'
            add('how', 'paper_analysis', category, '논문에서는 이 작용·실험·측정을 어떻게 수행했나?')
        if types & {'mechanism','model_principle','procedure'}:
            add('how', 'concept_review', 'mechanism', '이 내용에 등장하는 작용이나 구조를 이해할 기초 원리는 무엇인가?')
        if types & {'observation','comparison','mechanism','model_principle','recommendation'}:
            add('why', 'paper_analysis', 'interpretation', '논문의 이 해석을 뒷받침하는 관측·비교·이유는 무엇인가?')
        qualifiers = [q for f in frames for q in f['qualifiers']]
        roles = [a for f in frames for a in f['roles']]
        if any(q.get('role') in {'ARGM-TMP','ARGM-CND'} for q in qualifiers+roles):
            add('when', 'paper_analysis', 'comparison_basis', '언제 또는 어떤 조건에서 이 결과·작용을 확인했나?')
        if any(a['role']=='ARGM-LOC' for a in roles+qualifiers):
            add('where', 'paper_analysis', 'structure_function', '이 관측·작용은 어떤 장소나 위치에서 이루어졌나?')
        if any(a['role']=='ARG0' and a.get('text') for a in roles):
            add('who', 'paper_analysis', 'structure_function', '어떤 대상·주체·시스템이 이 실험이나 작용에 참여하나?')
        for question in queries:
            question['answer_types']=(['definition','property'] if question['kind']=='what' else ['mechanism','model_principle']) if question['purpose']=='concept_review' else {
                'what':['observation','comparison','property'],
                'how':['procedure','mechanism','model_principle'],
                'why':['observation','comparison','model_principle','mechanism'],
                'who':['procedure','observation','property'],
                'when':['procedure','observation','comparison'],
                'where':['procedure','observation','property']}[question['kind']]
            candidates = []
            if question['mode']=='semantic':
                # Retrieval samples are a budget, not a quota of accepted knowledge.
                for source in (question['preferred_source'], 'paper' if question['preferred_source']=='base' else 'base'):
                    pool = [u for u in units.values() if u['source']==source and u['id']!=target['id'] and u['quote']!=target['quote']]
                    intent = question.get('search_intent') if source=='base' else None
                    ranked = rank_requirement_candidates(pool, ' '.join(focus), question['category'], intent,
                        limit=2 if source==question['preferred_source'] else 1,answer_types=question['answer_types'])
                    if source=='base' and question['kind']=='what' and question['purpose']=='concept_review':
                        from retrieve_textbook_by_index import key as term_key
                        texts=[' '+term_key(t)+' ' for t in focus]
                        exact=[u for u in pool if any(f.get('defined_term') and any(' '+term_key(f['defined_term'])+' ' in t for t in texts) for f in u['frames'])]
                        exact=rank_requirement_candidates(exact,' '.join(focus),question['category'],limit=2,answer_types=question['answer_types'])
                        for c in exact:c['retrieval_channels'].append('explicit_definition_target_matches_D_focus_phrase')
                        seen={c['unit']['id'] for c in exact}
                        ranked=(exact+[c for c in ranked if c['unit']['id'] not in seen])[:2]
                    candidates.extend(dict(c, id='rqa_'+fingerprint([question['id'],c['unit']['id']])[:20]) for c in ranked)
            question['candidates'] = candidates
            question['definition_lookups']=[c['id'] for c in candidates if c['unit']['id'] in publisher_definitions
                and question['kind']=='what' and question['purpose']=='concept_review'
                and 'explicit_definition_target_matches_D_focus_phrase' in c.get('retrieval_channels',[])]
        goal=dict(number=claim['number'], event_id=claim['event_id'], target=target, questions=queries)
        from textbook_foundations import questions_for
        goal['questions'].extend(questions_for(goal,units,result.get('textbook_retrieval',{})))
        goals.append(goal)
    return dict(version=VERSION, source_key=fingerprint(units), goals=goals, labels=labels,
        selection_policy='D_types_roles_questions; preferred_source_2_secondary_1_candidates; no_accepted_source_quota',
        limitations=['Question templates and applicability rules are design hypotheses, not independently validated learning requirements.',
            'Search covers available D outputs, not every paragraph in either source. No answer is not proof of absence.'])


def messages(goal,compact=False):
    if compact:
        from reading_question_wire import compact_messages
        return compact_messages(goal,SYSTEM)
    questions = []; units = {}
    for q in goal['questions']:
        if q['mode']!='semantic':continue
        pairs=[]
        for c in q['candidates']:
            u=c['unit'];units[u['id']]=u;pairs.append(dict(id=c['id'],candidate_id=u['id']))
        questions.append({k:q[k] for k in ('id','kind','purpose','question','focus','preferred_source','answer_types')} | dict(pairs=pairs) | ({'target_anchor':q['target_anchor']} if q.get('target_anchor') else {}))
    from textbook_foundations import SCOPE_INSTRUCTIONS
    system=SYSTEM+(SCOPE_INSTRUCTIONS if any(q.get('alignment_required') for q in goal['questions']) else '')
    return [dict(role='system',content=system), dict(role='user',content=json.dumps(
        dict(target=goal['target'], questions=questions, candidates=list(units.values())), ensure_ascii=False))]


def validate_answers(value, goal):
    if isinstance(value,list):value=dict(answers=value)
    lookup = {c['id']:(q,c) for q in goal['questions'] for c in q['candidates']}
    rows=value.get('answers')
    if not isinstance(rows,list) or any(not isinstance(r,dict) or not isinstance(r.get('id'),str) for r in rows):
        raise ValueError('Question answer IDs mismatch')
    id_counts=Counter(r['id'] for r in rows)
    valid=[];errors=[dict(id=i,error='Missing question answer') for i in lookup if i not in id_counts]
    errors.extend(dict(id=i,error='Unknown or duplicate answer ID') for i,count in id_counts.items() if i not in lookup or count!=1)
    for row in rows:
        if row['id'] not in lookup or id_counts[row['id']]!=1:continue
        try:
            q,c=lookup[row['id']]
            fields={'id','status','function','aspect','explanation','limitation','evidence_target','evidence_candidate','target_event_ids','background_event_ids'}
            if q.get('alignment_required'):fields|={'scope_match','scope_note'}
            if set(row)!=fields:raise ValueError('Answer schema mismatch')
            if q.get('alignment_required'):
                if row['scope_match'] not in {'same_scope','general_principle','different_scope','unknown'} or not isinstance(row['scope_note'],str) or not 0<len(row['scope_note'])<=700:raise ValueError('Invalid scope assessment')
                if row['status'] in {'direct','partial'} and row['scope_match'] not in {'same_scope','general_principle'}:raise ValueError('Positive answer has unresolved or incompatible scope')
            if row['status'] not in {'direct','partial','related','scope_mismatch','insufficient'}:raise ValueError('Unknown answer status')
            from focused_claim_relations import FUNCTIONS
            if row['function'] not in FUNCTIONS:raise ValueError('Unknown answer function')
            q,c=lookup[row['id']]
            for field,unit in (('evidence_target',goal['target']),('evidence_candidate',c['unit'])):
                if not isinstance(row[field],str) or not row[field].strip() or source_span(unit['quote'],row[field]) is None:raise ValueError('Ungrounded answer evidence')
            if q.get('target_anchor') and source_span(row['evidence_target'],q['target_anchor']) is None:raise ValueError('Evidence does not identify the requested target component')
            for field,unit in (('target_event_ids',goal['target']),('background_event_ids',c['unit'])):
                ids=row[field]
                if not isinstance(ids,list) or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids) or not set(ids)<=set(unit['event_ids']):raise ValueError('Unknown answer frame IDs')
                if row['status'] in {'direct','partial'} and not ids:raise ValueError('Answer has no participating frame')
            if any(not isinstance(row[k],str) or len(row[k])>700 for k in ('aspect','explanation','limitation')):raise ValueError('Answer text exceeds budget')
            if row['status']=='partial' and not row['limitation'].strip():raise ValueError('Partial answer requires a limitation')
            if row['status'] in {'direct','partial'} and row['function'] in {'related_only','undetermined'}:raise ValueError('Answered question has no explanatory function')
            if q.get('evidence_mode')=='frames_v1' and q['category']=='mechanism' and row['status'] in {'direct','partial'} and row['function'] in {'defines_term','elaborates'}:raise ValueError('A definition or property alone does not answer a mechanism question')
            if row['status'] in {'direct','partial'} and row['function']=='defines_term' and not any('definition' in f['types'] or f.get('defined_term') for f in c['unit']['frames'] if f['event_id'] in row['background_event_ids']):raise ValueError('Definition has no explaining definition frame')
            valid.append(row)
        except (ValueError,TypeError,KeyError) as exc:errors.append(dict(id=row['id'],error=str(exc)))
    return valid,errors


def report_for(plan, folder):
    goals=[];counts=Counter();jobs=Counter();core_states=Counter()
    for goal in plan['goals']:
        paths=list((Path(folder)/'responses').glob(goal['target']['id']+'*.json'))
        rows={};origins={};errors=[];attempts={}
        for path in sorted(paths,key=lambda p:p.stat().st_mtime_ns):
            saved=json.loads(path.read_text(encoding='utf-8'))
            requested=saved.get('requested_question_ids')
            if requested is not None and (not isinstance(requested,list) or any(not isinstance(q,str) for q in requested) or not set(requested)<={q['id'] for q in goal['questions']}):continue
            scoped=dict(goal,questions=[q for q in goal['questions'] if requested is None or q['id'] in requested])
            budget=saved.get('request_parameters',{}).get('max_tokens',6144)
            compact=saved.get('wire_format')=='compact_v1'
            key=fingerprint(dict(messages=messages(scoped,compact),model=saved.get('model'),version=VERSION,max_tokens=budget))
            if saved.get('model') and saved.get('input_key')==key:
                for question in scoped['questions']:
                    attempts[question['id']]={k:saved.get(k) for k in ('status','error_type','error_kind','seconds','finish_reason')}
            if saved.get('model') and saved.get('input_key')==key and saved.get('finish_reason')=='stop' and saved.get('served_model')==saved.get('model'):
                try:
                    value,_=parse_response(saved['raw'])
                    if compact:
                        from reading_question_wire import decode_compact
                        value=decode_compact(value,scoped,partial=True)
                    valid,issues=validate_answers(value,scoped);errors.extend(issues)
                    for row in valid:rows[row['id']]=row;origins[row['id']]=path.name
                except (ValueError,KeyError,TypeError):pass
        errors=[e for e in errors if e['id'] not in rows];questions=[]
        jobs['complete' if len(rows)==sum(len(q['candidates']) for q in goal['questions']) else 'pending_or_invalid']+=1
        core_states['complete' if len(rows)==sum(len(q['candidates']) for q in goal['questions']) else 'partially_reviewed' if rows else 'not_reviewed']+=1
        for q in goal['questions']:
            answers=[]
            for c in q['candidates']:
                row=rows.get(c['id']);status=row['status'] if row else 'definition_lookup' if c['id'] in q.get('definition_lookups',[]) else 'not_reviewed';counts[status]+=1
                answers.append(dict(id=c['id'],unit=c['unit'],status=status,review=row,response_file=origins.get(c['id'])))
            reviewed=sum(a['status'] in {'direct','partial','related','scope_mismatch','insufficient'} for a in answers)
            attempt=attempts.get(q['id'])
            analysis=dict(status='complete' if answers and reviewed==len(answers) else 'partial' if reviewed else 'failed' if attempt else 'not_started',
                reviewed=reviewed,total=len(answers),last_attempt=attempt,
                validation_errors=[e['error'] for e in errors if e['id'] in {c['id'] for c in q['candidates']}])
            questions.append(dict(q,answers=answers,analysis=analysis,review_revision=fingerprint(q)[:16]))
        book={a['unit']['id']:a for q in questions for a in q['answers'] if a['unit']['source']=='base' and a['status'] in {'direct','partial','definition_lookup'}}
        for q in questions:
            if q['mode']=='source_location':
                q['answers']=[dict(id='location_'+fingerprint([q['id'],u])[:18],unit=a['unit'],status='source_location',review=None,
                    location=dict(pdf_page=a['unit']['pdf_page'],heading_path=a['unit']['heading_path']),basis='location_of_answered_candidate_not_target_concept_equality')
                    for u,a in book.items() if a['unit'].get('pdf_page')]
        goals.append(dict(number=goal['number'],event_id=goal['event_id'],target=goal['target'],questions=questions,review_errors=errors))
    return dict(version=VERSION,source_key=plan['source_key'],goals=goals,counts=dict(counts),generation_counts=dict(jobs),core_review_states=dict(core_states),
        selection_policy=plan['selection_policy'],semantic_status='question_conditioned_model_candidates_not_gold_or_mastery',limitations=plan['limitations'])


def infer(plan, folder, max_requests=0, retry_failed=False,compact=False):
    from background_claim_relations import request_stream, safe_error
    folder=Path(folder);model=os.environ.get('OPENAI_MODEL') or MODEL
    attempted=0
    for goal in plan['goals']:
        request=messages(goal,compact)
        pairs=sum(len(q['candidates']) for q in goal['questions'])
        budget=min(4096,max(2048,pairs*420)) if any(q.get('alignment_required') for q in goal['questions']) else min(4096,max(1024,pairs*240)) if compact else min(6144,max(1536,pairs*400))
        key=fingerprint(dict(messages=request,model=model,version=VERSION,max_tokens=budget))
        scope=[q['id'] for q in goal['questions']]
        suffix='__'+fingerprint([scope,'compact_v1'] if compact else scope)[:16]
        path=folder/'responses'/(goal['target']['id']+suffix+'.json')
        old=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        if old.get('input_key')==key and (old.get('status')=='valid' or not retry_failed):continue
        if max_requests and attempted>=max_requests:break
        attempted+=1;started=time.perf_counter();saved=dict(input_key=key,model=model,messages=request,status='failed',
            wire_format='compact_v1' if compact else 'legacy',
            requested_question_ids=[q['id'] for q in goal['questions']],
            request_parameters=dict(max_tokens=budget,thinking_mode='disabled',temperature=0,overall_deadline_seconds=300))
        last_progress=-5
        atomic_json(folder/'progress.json',dict(core=goal['number'],status='requesting',seconds=0))
        def progress(chars,elapsed):
            nonlocal last_progress
            saved.setdefault('first_content_seconds',round(elapsed,2))
            saved.update(partial_content_chars=chars,last_content_seconds=round(elapsed,2))
            if elapsed-last_progress>=5:
                atomic_json(folder/'progress.json',dict(core=goal['number'],status='streaming',chars=chars,seconds=round(elapsed,2)))
                last_progress=elapsed
        try:
            saved.update(asyncio.run(request_stream(request,model,started,max_tokens=budget,on_progress=progress)))
            if saved['finish_reason']!='stop':raise ValueError('Incomplete question generation')
            value,_=parse_response(saved['raw'])
            if compact:
                from reading_question_wire import decode_compact
                value=decode_compact(value,goal,partial=True)
            rows,errors=validate_answers(value,goal)
            saved.update(status='partial' if errors else 'valid',answers=rows,errors=errors)
        except Exception as exc:saved.update(safe_error(exc))
        saved['seconds']=round(time.perf_counter()-started,2)
        if path.exists():atomic_json(folder/'prior_attempts'/(path.stem+'_'+str(time.time_ns())+'.json'),old)
        atomic_json(path,saved)
        atomic_json(folder/'progress.json',dict(core=goal['number'],status=saved['status'],seconds=saved['seconds'],error_type=saved.get('error_type')))
        atomic_json(folder/'report.json',report_for(plan,folder))
        print(json.dumps(dict(core=goal['number'],status=saved['status'],seconds=saved['seconds'],valid=len(saved.get('answers',[])))),flush=True)
        if saved.get('error_kind')=='inference_slot_timeout' or saved.get('error_type') in {'APIConnectionError','APITimeoutError','ReadError','ConnectError','RemoteProtocolError','ReadTimeout','ConnectTimeout','TimeoutError'}:break
    return report_for(plan,folder)


def seed_responses(plan,folder):
    """Reuse only source-bound responses whose complete request still matches."""
    folder=Path(folder);goals={g['target']['id']:g for g in plan['goals']}
    for previous in folder.parent.iterdir():
        if not previous.is_dir() or previous.resolve()==folder.resolve() or not (previous/'plan.json').exists():continue
        old=json.loads((previous/'plan.json').read_text(encoding='utf-8'))
        if old.get('version')!=VERSION:continue
        for path in (previous/'responses').glob('*.json'):
            saved=json.loads(path.read_text(encoding='utf-8'));requested=saved.get('requested_question_ids')
            if not isinstance(requested,list) or not requested:continue
            goal=next((g for g in goals.values() if set(requested)<={q['id'] for q in g['questions']}),None)
            if goal is None:continue
            scoped=dict(goal,questions=[q for q in goal['questions'] if q['id'] in requested])
            key=fingerprint(dict(messages=messages(scoped,saved.get('wire_format')=='compact_v1'),model=saved.get('model'),version=VERSION,max_tokens=saved.get('request_parameters',{}).get('max_tokens',6144)))
            if saved.get('input_key')!=key or saved.get('finish_reason')!='stop' or saved.get('served_model')!=saved.get('model'):continue
            destination=folder/'responses'/path.name
            if not destination.exists() or destination.stat().st_mtime_ns<path.stat().st_mtime_ns:
                destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,destination)


def read_report(analysis, result):
    analysis=Path(analysis).resolve();pointer=analysis/'reading_questions_current.json'
    from shared_textbook_background import read_report as read_document_report
    document=read_document_report(analysis,result)
    if not pointer.exists():return document
    folder=(analysis/json.loads(pointer.read_text(encoding='utf-8'))['directory']).resolve()
    if analysis not in folder.parents:raise ValueError('Invalid reading question directory')
    plan=json.loads((folder/'plan.json').read_text(encoding='utf-8'))
    if plan['version']!=VERSION or plan['source_key']!=fingerprint(units_from_D(result)):return document
    report=report_for(plan,folder)
    if document:
        for goal in document['goals']:
            existing=next((g for g in report['goals'] if g['target']['id']==goal['target']['id']),None)
            if existing:existing['questions']+=goal['questions'];existing['coverage']=goal['coverage']
            else:report['goals'].append(goal)
    return report


def relation_report(report):
    links=[]
    for goal in report['goals']:
        latest={q['category']:q['id'] for q in goal['questions'] if q.get('foundation_policy')}
        for q in goal['questions']:
            # Keep old reviews auditable, but do not draw superseded connections.
            if q.get('foundation_policy') and q['id']!=latest[q['category']]:continue
            for answer in q['answers']:
                if answer['status'] not in {'direct','partial'}:continue
                row=answer['review'];unit=answer['unit']
                links.append(dict(id=answer['id'],question_id=q['id'],question_kind=q['kind'],purpose=q['purpose'],answer_status=answer['status'],
                    background_id=unit['id'],paper_id=goal['target']['id'],paper_event_id=goal['event_id'],background=unit,paper=goal['target'],status='reviewed',role='explanatory',
                    relation=dict(content='undetermined',function=row['function'],direction='left_to_right',comparability=row.get('scope_match','compatible'),scope_match=row.get('scope_match'),scope_note=row.get('scope_note'),
                        aspect=row['aspect'],explanation=row['explanation'],limitation=row['limitation'],evidence_left=row['evidence_candidate'],evidence_right=row['evidence_target'],
                        background_event_ids=row['background_event_ids'],paper_event_ids=row['target_event_ids'])))
    return dict(version='background_claim_relations_v1',source_key=report['source_key'],links=links,target_ids=[g['target']['id'] for g in report['goals']],
        prompt_profiles=[VERSION],counts=dict(explanatory=len(links)),semantic_status=report['semantic_status'])
