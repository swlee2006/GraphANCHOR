"""Lossless aliases for E transport; semantic labels and exact evidence stay intact."""
import json


def pairs_for(goal):
    return [(q,c) for q in goal['questions'] for c in q['candidates']]


def compact_messages(goal,system):
    def unit(u):
        return dict(source=u['source'],quote=u['quote'],heading_path=u.get('heading_path',[]),frames=[dict(
            i=i,predicate=f['predicate'],types=f['types'],defined_term=f.get('defined_term'),
            roles=[dict(role=a['role'],text=a['text']) for a in f['roles']],
            scopes=[{k:s[k] for k in ('type','status','about','reference','outcome') if k in s} for s in f.get('type_scopes',[])],
            qualifiers=[dict(role=q['role'],text=q['text']) for q in f.get('qualifiers',[])]) for i,f in enumerate(u['frames'])])
    candidates=[];candidate_ids={};tasks=[]
    questions=[q for q in goal['questions'] if q['mode']=='semantic']
    for i,(q,c) in enumerate(pairs_for(goal)):
        uid=c['unit']['id']
        if uid not in candidate_ids:candidate_ids[uid]=len(candidates);candidates.append(unit(c['unit']))
        tasks.append(dict(i=i,q=next(j for j,x in enumerate(questions) if x['id']==q['id']),c=candidate_ids[uid]))
    instruction=system.split('Return JSON')[0]+"""
Return JSON {"a":[[i,status,function,aspect,note,limit,target_evidence,candidate_evidence,target_frames,candidate_frames],...]}.
i is the EXACT integer task i from tasks. Each row has exactly TEN entries.
Use the full status and function labels listed above; never invent labels.
Status has ONLY five values: direct, partial, related, scope_mismatch, insufficient.
related_only is a FUNCTION label, NEVER a status. Keep these two columns distinct.
aspect: short Korean component name; note and limit: at most one brief sentence each.
Keep technical terms in their original language when a translation is uncertain.
Evidence entries are short EXACT source substrings, not translations or paraphrases.
Frame entries are integer i indices from the corresponding source's frames, not role indices.
Use every task once. Empty frame lists preserve uncertainty; partial answers require a limit.
Do not output source IDs, repeat source quotations in notes, or add any other fields.
"""
    # The original schema enumerates functions after the Return JSON marker.
    instruction+='\nFunctions: defines_term, explains_mechanism, describes_method, evidence_for, elaborates, qualifies, contrasts, related_only, undetermined.\n'
    if any(q.get('alignment_required') for q in questions):
        from textbook_foundations import SCOPE_INSTRUCTIONS
        instruction=instruction.replace('candidate_frames],','candidate_frames,scope_match,scope_note],').replace('exactly TEN entries','exactly TWELVE entries')
        instruction+=SCOPE_INSTRUCTIONS+'\nUse TWELVE array entries, never object answers.\n'
    if all(q.get('evidence_mode')=='frames_v1' for q in questions):
        instruction=system.split('Return JSON')[0]+SCOPE_INSTRUCTIONS+'''
FRAME REFERENCE OUTPUT CONTRACT: do NOT copy source quotations into the answer.
Return JSON {"a":[[i,status,function,aspect,note,limit,target_frames,candidate_frames,scope_match,scope_note],...]}.
Every row has EXACTLY TEN entries. Frame lists contain integer i values from that source.
The program will use target_anchor as the target evidence and recover candidate evidence
from the selected original D frames. Do not output quotation fields or invent frame indices.
Status ONLY direct, partial, related, scope_mismatch, insufficient.
Functions: defines_term, explains_mechanism, describes_method, evidence_for, elaborates,
qualifies, contrasts, related_only, undetermined. Use each task once.
When a question asks for a mechanism, a bare definition/property is related, not an
explanation of the process. Different processes or reference strands cannot be equated
unless the supplied text actually states a shared principle. Do not invent that principle.
Use concise Korean notes. Preserve uncertainty and the limits of component explanations.
'''
    payload=dict(target=unit(goal['target']),questions=[{k:q[k] for k in ('kind','purpose','question','focus','preferred_source','answer_types')} | ({'target_anchor':q['target_anchor']} if q.get('target_anchor') else {}) for q in questions],
        candidates=candidates,tasks=tasks)
    return [dict(role='system',content=instruction),dict(role='user',content=json.dumps(payload,ensure_ascii=False))]


def decode_compact(value,goal,partial=False):
    if not isinstance(value,dict) or set(value)!={'a'} or not isinstance(value['a'],list):raise ValueError('Invalid compact answer envelope')
    if partial:
        decoded=[];pairs=pairs_for(goal)
        for index,row in enumerate(value['a']):
            try:decoded.extend(decode_compact(dict(a=[row]),goal)['answers'])
            except (ValueError,TypeError,KeyError,IndexError) as exc:
                known=isinstance(row,list) and row and type(row[0]) is int and 0<=row[0]<len(pairs)
                decoded.append(dict(id=pairs[row[0]][1]['id'] if known else 'invalid_transport_'+str(index),transport_error=str(exc)))
        return dict(answers=decoded)
    pairs=pairs_for(goal);rows=[]
    def frame_ids(indices,unit):
        if not isinstance(indices,list) or any(type(i) is not int or not 0<=i<len(unit['frames']) for i in indices):raise ValueError('Invalid compact frame index')
        return [unit['frames'][i]['event_id'] for i in indices]
    def frame_quote(indices,unit):
        from kg_native_context import source_span
        spans=[]
        for i in indices:
            frame=unit['frames'][i]
            pieces=[frame['predicate']]+[r['text'] for r in frame['roles']]+[r['text'] for r in frame.get('qualifiers',[])]
            for piece in pieces:
                text=source_span(unit['quote'],piece)
                if not text:continue
                # Ambiguous repeated strings are cited at claim level rather than
                # choosing an unverified occurrence inside the source window.
                if unit['quote'].count(text)>1:return unit['quote']
                start=unit['quote'].find(text);spans.append((start,start+len(text)))
        return unit['quote'][min(s[0] for s in spans):max(s[1] for s in spans)] if spans else unit['quote']
    for row in value['a']:
        if not isinstance(row,list) or not row or type(row[0]) is not int or not 0<=row[0]<len(pairs):raise ValueError('Invalid compact task index')
        q,c=pairs[row[0]]
        if q.get('evidence_mode')=='frames_v1':
            if len(row)!=10:raise ValueError('Invalid frame-reference answer length')
            target_ids=frame_ids(row[6],goal['target']);candidate_ids=frame_ids(row[7],c['unit'])
            from kg_native_context import source_span
            target=source_span(goal['target']['quote'],q['target_anchor'])
            if target is None:raise ValueError('Unknown target anchor')
            rows.append(dict(id=c['id'],status=row[1],function=row[2],aspect=row[3],explanation=row[4],limitation=row[5],
                evidence_target=target,evidence_candidate=frame_quote(row[7],c['unit']),target_event_ids=target_ids,background_event_ids=candidate_ids,
                scope_match=row[8],scope_note=row[9]))
            continue
        if len(row)!=(12 if q.get('alignment_required') else 10):raise ValueError('Invalid compact answer length')
        rows.append(dict(id=c['id'],status=row[1],function=row[2],aspect=row[3],explanation=row[4],limitation=row[5],
            evidence_target=row[6],evidence_candidate=row[7],target_event_ids=frame_ids(row[8],goal['target']),background_event_ids=frame_ids(row[9],c['unit'])))
        if q.get('alignment_required'):rows[-1].update(scope_match=row[10],scope_note=row[11])
    return dict(answers=rows)
