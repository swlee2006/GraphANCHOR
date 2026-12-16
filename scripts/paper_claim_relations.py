"""Bounded E review between selected paper sentences, independent of textbook coverage."""

from prompt_store import prompt_text, structured_prompt
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
from stable_qwen import atomic_json,fingerprint
from document_flow import evidence_span

TYPES={'motivates':'문제 제기','describes_method':'방법 설명','evidence_for':'뒷받침','explains':'설명','elaborates':'구체화','qualifies':'조건·한계','contrasts':'대조','same_claim':'같은 내용','none':'관계 미확인'}
SYSTEM=prompt_text("paper_claim_relations", "SYSTEM")
AUDIT=SYSTEM+prompt_text("paper_claim_relations", "AUDIT_suffix")
PROMPT_KEY=fingerprint([SYSTEM,AUDIT])
FINAL=prompt_text("paper_claim_relations", "FINAL")
FINAL_KEY=fingerprint(FINAL)


def plan(run):
    from prepared_background import initial_targets
    targets,_=initial_targets(run)
    targets=sorted(targets[:8],key=lambda t:t['id'])
    pairs=[dict(id='peer_'+fingerprint([a['id'],b['id']])[:20],left=a['id'],right=b['id']) for a,b in combinations(targets,2)]
    return targets,pairs


def validate(value,pairs,targets):
    by_id={p['id']:p for p in pairs};units={t['id']:t for t in targets};out={}
    for r in value.get('relations',[]):
        id=r.get('id');pair=by_id.get(id)
        if pair is None or id in out:raise ValueError('Foreign or repeated E pair')
        type=r.get('type');direction=r.get('direction');scope=r.get('scope')
        if type not in TYPES or direction not in {'left_to_right','right_to_left','none'} or scope not in {'compatible','different_conditions','insufficient_context'} or r.get('prominence') not in {'main','detail'}:raise ValueError('Invalid E relation fields')
        if type=='none':
            # Discard stray prose on a negative decision; never create a link to
            # satisfy formatting, and never re-call a model just to clear text.
            r=dict(r,direction='none',left_evidence='',right_evidence='',explanation='')
        else:
            if scope=='insufficient_context':raise ValueError('Uncertain scope is not a positive relation')
            if (type in {'contrasts','same_claim'})!=(direction=='none'):raise ValueError('Invalid semantic direction')
            if type=='same_claim' and scope!='compatible':raise ValueError('Different conditions cannot be same claim')
            if not isinstance(r.get('explanation'),str) or not 8<=len(r['explanation'])<=350:raise ValueError('Missing relationship explanation')
            r=dict(r)
            for field,side in [('left_evidence','left'),('right_evidence','right')]:
                if not isinstance(r.get(field),str) or len(r[field])<4:raise ValueError('Missing exact E evidence')
                actual=evidence_span(units[pair[side]]['quote'],r[field])
                if not actual:raise ValueError('E evidence is not in its source sentence')
                r[field]=actual
        out[id]=dict(r,left=pair['left'],right=pair['right'],label=TYPES[type],status='source_grounded_model_review')
    if out.keys()!=by_id.keys():raise ValueError('Missing E decisions')
    return out


def salvage(value,pairs,targets):
    """Retain valid pair decisions; failed evidence stays unassessed, never a link."""
    out={}
    for pair in pairs:
        rows=[r for r in value.get('relations',[]) if r.get('id')==pair['id']]
        try:out.update(validate(dict(relations=rows),[pair],targets))
        except (ValueError,TypeError,KeyError):
            out[pair['id']]=dict(pair,type='none',label=TYPES['none'],direction='none',scope='insufficient_context',prominence='detail',left_evidence='',right_evidence='',explanation='',status='unassessed',validation_issue='Exact source evidence or schema could not be verified')
    return out


def read_report(run,require_final=True):
    run=Path(run);path=run/'analysis/paper_claim_relations/report.json'
    if not path.is_file():return {}
    report=json.loads(path.read_text());targets,pairs=plan(run)
    if require_final and report.get('final_key')!=FINAL_KEY:return {}
    if report.get('prompt_key')!=PROMPT_KEY:return {}
    if report.get('source_key')!=fingerprint(targets):
        # An updated reading selection can retain unchanged, already reviewed pairs.
        # Bind both endpoints to the stored source context as well as the visible quote.
        stored=report.get('targets',[])
        if report.get('source_key')!=fingerprint(stored):return {}
        old={t['id']:t for t in stored}
        same={t['id'] for t in targets if old.get(t['id'])==t}
        rows=[r for r in report.get('relations',[]) if r.get('left') in same and r.get('right') in same]
        if not rows:return {}
        report=dict(report,relations=rows,counts=dict(Counter(r['type'] for r in rows)))
    return reviewed_directions(run,report)


def reviewed_directions(run,report):
    """Explicit source-bound review only; roles never automatically reverse arrows."""
    path=Path(run)/'analysis/paper_claim_relations/editorial_reviews.json'
    if not path.is_file():return report
    edits={r.get('evidence_key'):r for r in json.loads(path.read_text()).get('reviews',[])}
    rows=[]
    for original in report.get('relations',[]):
        row=dict(original);edit=edits.get(fingerprint(original),{})
        if row.get('type') not in {'none','contrasts','same_claim'} and edit.get('direction') in {'left_to_right','right_to_left'} and isinstance(edit.get('reason'),str) and 8<=len(edit['reason'])<=500:
            row.update(direction=edit['direction'],explanation=edit['reason'],editorial_review=dict(evidence_key=fingerprint(original),original_direction=original['direction'],reason=edit['reason']))
        rows.append(row)
    return dict(report,relations=rows)


def execute(run):
    from reading_foundations import safe_call
    run=Path(run);saved=read_report(run,require_final=False) if __import__('execution_protocol').cache_allowed(run) else {}
    targets,pairs=plan(run)
    complete_saved=saved and {r['id'] for r in saved.get('relations',[]) if not r.get('validation_issue')}=={p['id'] for p in pairs}
    if complete_saved and saved.get('final_key')==FINAL_KEY:return dict(requests=0,cached=True,counts=saved['counts'])
    if not pairs:return dict(requests=0,status='insufficient_selected_sentences')
    folder=run/'analysis/paper_claim_relations';costs=[];lookup={t['id']:t for t in targets}
    reviewed={r['id']:r for r in saved.get('relations',[]) if saved.get('final_key')==FINAL_KEY and not r.get('validation_issue')}
    reusable={r['id']:r for r in saved.get('relations',[]) if not r.get('validation_issue')}
    decisions=dict(reusable)
    remaining=[p for p in pairs if p['id'] not in reusable]
    for start in range(0,len(remaining),12):
        batch=remaining[start:start+12];ids={p[k] for p in batch for k in ['left','right']}
        local=[lookup[id] for id in sorted(ids)];payload=dict(sentences=local,pairs=batch)
        def checked(stage,prompt,body,expected):
            value,cost=safe_call(folder,stage,prompt,body,8192,thinking_mode='disabled');costs.append(cost)
            try:return validate(value,expected,local)
            except (ValueError,KeyError,TypeError) as exc:
                fixed,cost=safe_call(folder,stage+'_schema_repair',prompt+prompt_text("paper_claim_relations", "relation_schema_repair"),dict(body,validation_error=str(exc)),8192,thinking_mode='disabled');costs.append(cost)
                try:return validate(fixed,expected,local)
                except (ValueError,TypeError,KeyError):return salvage(fixed,expected,local)
        result = checked('pairs_'+str(start), structured_prompt("paper_relations"), payload, batch)
        decisions.update(result)
    proposed=[r for r in decisions.values() if r['type']!='none' and r['id'] not in reviewed]
    if proposed:
        value,cost=safe_call(folder,'direction_scope_check',FINAL,dict(sentences=targets,proposed=proposed),6144,thinking_mode='disabled');costs.append(cost)
        decisions.update(validate_final(value,proposed))
    report=dict(final_key=FINAL_KEY,prompt_key=PROMPT_KEY,source_key=fingerprint(targets),targets=targets,relations=list(decisions.values()),counts=dict(Counter(r['type'] for r in decisions.values())),costs=[*(saved.get('costs',[]) if saved else []),*costs],policy='sentence_relationships_not_causal_or_prerequisite_certainty_or_readiness_scores')
    path=folder/'report.json'
    if path.exists():atomic_json(folder/'prior_reports'/(fingerprint(json.loads(path.read_text()))+'.json'),json.loads(path.read_text()))
    atomic_json(path,report)
    return dict(requests=sum(c['requests'] for c in costs),cached=False,counts=report['counts'])


def validate_final(value,proposed):
    lookup={r['id']:r for r in proposed};out={}
    for d in value.get('decisions',[]):
        id=d.get('id');kind=d.get('type');actor=d.get('actor')
        if id not in lookup or id in out or kind not in TYPES or actor not in {'left','right','both','none'}:raise ValueError('Invalid final E decision')
        if (kind=='none' and actor!='none') or (kind in {'contrasts','same_claim'} and actor!='both') or (kind not in {'none','contrasts','same_claim'} and actor not in {'left','right'}):raise ValueError('Invalid E actor')
        if not isinstance(d.get('reason'),str) or not 8<=len(d['reason'])<=500:raise ValueError('Missing final E rationale')
        r=dict(lookup[id],type=kind,label=TYPES[kind],direction='left_to_right' if actor=='left' else 'right_to_left' if actor=='right' else 'none',final_review=d)
        if kind=='none':r.update(left_evidence='',right_evidence='',explanation='')
        else:r['explanation']=d['reason']
        out[id]=r
    if out.keys()!=lookup.keys():raise ValueError('Missing final E decision')
    return out


def project(report,claims):
    ids={c['proposition_id'] for c in claims};rows=[r for r in report.get('relations',[]) if r['left'] in ids and r['right'] in ids]
    missing=max(0,len(ids)*(len(ids)-1)//2-len(rows));failed=sum(bool(r.get('validation_issue')) for r in rows)
    return dict(status=('partially_reviewed' if missing or failed else 'reviewed') if report else 'not_reviewed',
                unassessed_pairs=missing+failed,relations=[r for r in rows if r['type']!='none'],
                reviewed_pairs=len(rows)-failed,counts=dict(Counter(r['type'] for r in rows)),source_key=report.get('source_key'),
                revision=fingerprint([report.get('prompt_key'),report.get('final_key'),rows]),policy='relative_explanatory_layout_not_metric_difficulty_or_mastery')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);a=p.parse_args();print(json.dumps(execute(a.run),ensure_ascii=False))
