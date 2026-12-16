"""Bounded sentence/token splitting with exact remapping into the original paragraph."""

from prompt_store import prompt_text
from copy import deepcopy
from pathlib import Path
import time
from stable_qwen import atomic_json,fingerprint
from kg_native_qwen import request,parse_response,validate

POLICY='bounded-paragraph-repair-and-uncertain-type-scopes-v4'

def split_record(record,max_tokens=96):
    tokens=record['tokens'];out=[];start=0
    while start<len(tokens):
        end=min(len(tokens),start+max_tokens)
        if end<len(tokens):
            stops=[i+1 for i in range(start+max_tokens//2,end) if tokens[i] in {'.','!','?',';'}]
            if stops:end=stops[-1]
        child=dict(record,id=record['id']+'_part_'+str(len(out)+1),tokens=tokens[start:end],text=' '.join(tokens[start:end]))
        out.append(dict(start=start,end=end,record=child));start=end
    return out

def merge_predictions(parts,parent_tokens):
    events=[];claims=[]
    for part in parts:
        prediction=deepcopy(part['prediction']);offset=part['start'];event_offset=len(events)
        for event in prediction['events']:
            event['predicate']=[i+offset for i in event['predicate']]
            for p in event['participants']:
                p['span']=[i+offset for i in p['span']]
                if p['event'] is not None:p['event']+=event_offset
            for q in event['qualifiers']:q['span']=[i+offset for i in q['span']]
            events.append(event)
        for claim in prediction.get('claims',[]):
            claim['events']=[i+event_offset for i in claim['events']]
            claim['evidence']=[i+offset for i in claim['evidence']]
            claims.append(claim)
    value=dict(events=events)
    if any('claims' in p['prediction'] for p in parts):value['claims']=claims
    return validate(value,parent_tokens,require_types=True,require_claims=bool(claims))

def recover(record,folder,invoke,max_tokens=96,depth=0):
    """invoke(messages) returns the actual served response; no outside scientific edits."""
    folder=Path(folder)/'split_recovery'/record['id'];parts=split_record(record,max_tokens=max_tokens);results=[]
    for part in parts:
        child=part['record'];messages=request(child);key=fingerprint(messages)
        atomic_json(folder/(child['id']+'.request.json'),dict(messages=messages,key=key,parent_token_range=[part['start'],part['end']]))
        saved={};attempts=[]
        for attempt in range(2):
            try:
                saved=invoke(messages)
                if saved.get('finish_reason')!='stop':raise ValueError('Incomplete split response')
                value,_=parse_response(saved['raw'])
                if record.get('orientation'):
                    from atomic_claims import ground_claim_windows
                    value,_=ground_claim_windows(value,child['tokens'])
                from extraction_validation import validate_with_uncertainty
                value,uncertain=validate_with_uncertainty(value,child['tokens'],require_claims=bool(record.get('orientation')))
                saved['annotation_uncertainties']=uncertain
                saved.update(status='valid',prediction=value,parent_token_range=[part['start'],part['end']]);part['prediction']=value
                break
            except (ValueError,KeyError,TypeError) as exc:
                attempts.append(dict(saved,status='failed',error_type=type(exc).__name__,validation_error=str(exc)))
                atomic_json(folder/(child['id']+'.attempt_'+str(attempt)+'.json'),attempts[-1])
                messages=request(child)+[dict(role='assistant',content=saved.get('raw','')),dict(role='user',content=prompt_text("extraction_recovery", "chunk_schema_repair")+str(exc)+'. Token spans are [start,end), 0 <= start < end <= '+str(len(child['tokens']))+'. Scoped about/reference/outcome indices address this event participants, not tokens. Qualifier kind must be negation|modality|condition|time|location|other. Every event belongs to a claim. Return valid JSON only.')]
                atomic_json(folder/(child['id']+'.repair.request.json'),dict(messages=messages,key=fingerprint(messages)))
                saved=dict(status='failed',error_type=type(exc).__name__,parent_token_range=[part['start'],part['end']])
            except Exception as exc:
                saved=dict(status='failed',error_type=type(exc).__name__,parent_token_range=[part['start'],part['end']]);break
        saved['repair_attempts']=len(attempts)
        atomic_json(folder/(child['id']+'.response.json'),saved);results.append(saved)
    complete=all(p.get('status')=='valid' for p in results)
    report=dict(policy=POLICY,parts=len(parts),valid_parts=sum(r['status']=='valid' for r in results),complete=complete,parent_tokens=len(record['tokens']),coverage=[r['parent_token_range'] for r in results if r['status']=='valid'],limitation='Cross-chunk relations are unresolved; failed chunks never count as explained knowledge.')
    atomic_json(folder/'summary.json',report)
    return (merge_predictions(parts,record['tokens']) if complete else None),report
