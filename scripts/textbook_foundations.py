"""Foundational search hypotheses, distinct from the paper's own protocol."""
from copy import deepcopy
from stable_qwen import fingerprint
from background_requirements import CATEGORIES,QUESTIONS,AFFINITY,rank_requirement_candidates

POLICY='index_pages_foundations_v7'
SCOPE_INSTRUCTIONS='''
For these foundation tasks also return scope_match and scope_note for every answer.
scope_match: same_scope | general_principle | different_scope | unknown.
scope_note: one brief Korean explanation of applicability using only source evidence.
First identify the exact TARGET component explained, using evidence_target. It is NOT
necessary to explain the whole finding. A general physical/biological principle can
explain a named component across applications, but sharing a label cannot establish this.
Check the entity/process, system/population, direction, conditions and measurement meaning.
Do not treat a definition of a differently scoped system as a partial explanation merely
because the name matches. different_scope requires scope_mismatch; unknown cannot be
direct/partial. Positive answers need same_scope or general_principle. State in limitation
what remains unexplained; do not invent necessary prerequisites or learner proficiency.
TARGET is ONLY the top-level target.quote. CANDIDATE quotes are never target evidence.
When target_anchor is supplied, evidence_target must contain that exact anchor from TARGET.
Judge each candidate's contribution to that component, not whether it defines every search
concept or reproduces the paper-specific experiment. Search concepts are hypotheses.
'''


def broaden_plan(plan):
    plan=deepcopy(plan)
    for goal in plan['goals']:
        categories=['term_meaning']
        if set(goal['target']['types'])-{'definition','property'}:categories.append('mechanism')
        categories+=list(dict.fromkeys(n['category'] for n in goal['requirements']))
        existing={n['category']:n for n in goal['requirements']};needs=[]
        for category in dict.fromkeys(categories):
            need=existing.get(category)
            if need is None:
                need=dict(id='need_'+fingerprint([goal['target']['id'],category])[:18],category=category,
                    label=CATEGORIES[category],question=QUESTIONS[category],focus=goal['target']['concept_ids'],candidates=[])
            needs.append(need)
        goal['requirements']=needs
    return plan


def questions_for(goal,units,retrieval):
    output=[];mapping=retrieval.get('unit_requirements',{})
    for spec in retrieval.get('foundation_specs',[]):
        if spec['target_id']!=goal['target']['id']:continue
        query=spec['query'];category=spec['category'];kind='what' if category in {'term_meaning','comparison_basis'} else 'how'
        identity=[goal['target']['id'],category]
        if spec.get('revision'):identity.append(spec['revision'])
        qid='rq_foundation_'+fingerprint(identity)[:18]
        pool=[u for u in units.values() if u['source']=='base']
        bound=[u for u in pool if spec['id'] in mapping.get(u['id'],[]) and (not spec.get('unit_ids') or u['id'] in spec['unit_ids'])]
        focused=rank_requirement_candidates(bound,' '.join(query['concepts']),category,query,limit=4)
        extra=rank_requirement_candidates(pool,' '.join(query['concepts']),category,query,limit=6)
        seen=set();candidates=[]
        for c in focused+extra:
            if c['unit']['id'] in seen:continue
            seen.add(c['unit']['id']);candidates.append(dict(c,id='rqa_'+fingerprint([qid,c['unit']['id']])[:20]))
            if len(candidates)>=6:break
        focus=query.get('mapped_concepts') or query['concepts']
        output.append(dict(id=qid,kind=kind,purpose='concept_review',category=category,
            question=(query.get('target_anchor')+' · ' if query.get('target_anchor') else ', '.join(focus[:4])+' · ')+QUESTIONS[category],focus=focus,
            focus_concept_ids=goal['target']['concept_ids'],mode='semantic',preferred_source='base',
            answer_types=sorted(AFFINITY[category]),search_intent=query,candidates=candidates,
            definition_lookups=[],alignment_required=True,foundation_policy=POLICY,foundation_revision=spec.get('revision'),
            **({'evidence_mode':spec['evidence_mode']} if spec.get('evidence_mode') else {}),
            **({'target_anchor':query['target_anchor']} if query.get('target_anchor') else {})))
    return output


def preserve_candidates(plan,previous,available):
    """Keep previous evidence sets only when their actual D units still match."""
    for goal in plan['goals']:
        old=next((g for g in (previous or {}).get('goals',[]) if g['target']==goal['target']),None)
        if not old:continue
        for index,q in enumerate(goal['questions']):
            prior=next((p for p in old['questions'] if p['id']==q['id']),None)
            if prior and all(c['unit']==available.get(c['unit']['id']) for c in prior['candidates']):goal['questions'][index]=deepcopy(prior)
