"""Source-bound rhetorical roles for a balanced paper reading map; no novelty proof."""

from prompt_store import prompt_text, structured_prompt
import argparse
from collections import Counter
import json
from pathlib import Path
from stable_qwen import atomic_json,fingerprint

ROLES={'background':'분야 배경','method':'연구 방법','contribution':'새로운 기여','result':'실험·관찰 결과','conclusion':'결론','other':'그 밖의 핵심 내용'}
# Presentation order is independent of evidence-arrow direction and model selection.
ORDER=['background','method','other','result','contribution','conclusion']
SYSTEM=prompt_text("paper_content_roles", "SYSTEM")
PROMPT_KEY=fingerprint(SYSTEM)
SELECT=prompt_text("paper_content_roles", "SELECT")
SELECTION_KEY=fingerprint(SELECT)


def candidate_rows(propositions,events=None):
    allowed=None
    if events is not None:
        ids=set(events.get('explanation_plan',{}).get('paper_event_ids',[]))
        allowed={e['proposition_id'] for e in events['events'] if e['event_id'] in ids}
    return sorted([dict(id=p['proposition_id'],quote=p['quote'],section_role=p.get('section_role'),pdf_page=p.get('pdf_page')) for p in propositions if p['source']=='paper' and p.get('pdf_page') and (allowed is None or p['proposition_id'] in allowed)],key=lambda r:r['id'])


def read_roles(paper_path,propositions,events=None):
    if paper_path is None:return {}
    from kg_bundle import digest
    path=Path(paper_path).parent.parent/'analysis/paper_content_roles/report.json'
    if not path.is_file():path=path.with_name('partial.json')
    if not path.is_file():return {}
    value=json.loads(path.read_text())
    if value.get('prompt_key')!=PROMPT_KEY or value.get('paper_sha256')!=digest(paper_path) or value.get('source_key')!=fingerprint(candidate_rows(propositions,events)):return {}
    return value


def validate(value,rows):
    if not isinstance(value,dict) or not isinstance(value.get('sentences'),list) or not all(isinstance(r,dict) for r in value['sentences']):raise ValueError('Invalid sentence list')
    expected={r['id']:r for r in rows};out={}
    for r in value.get('sentences',[]):
        id=r.get('id');roles=r.get('roles',[])
        if roles==[] and r.get('primary') in ROLES:
            roles=[r['primary']]
        primary=r.get('primary')
        # The primary is already explicitly supplied by the model. Restore it
        # to a redundant, otherwise valid list instead of discarding the batch.
        if isinstance(roles,list) and len(roles)==1 and roles[0] in ROLES and primary in ROLES and primary not in roles:
            roles=[primary,*roles]
        if id not in expected or id in out:raise ValueError('Foreign or repeated content role ID')
        if r.get('primary') not in ROLES or not isinstance(roles,list) or not 1<=len(roles)<=2 or len(set(roles))!=len(roles) or not set(roles)<=ROLES.keys() or r['primary'] not in roles:raise ValueError('Invalid paper role')
        if type(r.get('importance')) is not int or not 0<=r['importance']<=3:raise ValueError('Invalid content importance')
        out[id]=dict(id=id,primary=r['primary'],roles=roles,importance=r['importance'],evidence=expected[id]['quote'],label=ROLES[r['primary']],status='classified_author_stated_role_not_verified_novelty')
    if out.keys()!=expected.keys():raise ValueError('Missing sentence role')
    return out


def recover_batch(first, retry, rows):
    """Keep individually valid IDs across retries, never guess a missing label."""
    expected = {r['id']: r for r in rows}
    merged = {}
    for response in (first, retry):
        entries = response.get('sentences') if isinstance(response, dict) else None
        if not isinstance(entries, list):
            continue
        counts = Counter(x['id'] for x in entries if isinstance(x,dict) and isinstance(x.get('id'),str))
        for entry in entries:
            key = entry.get('id') if isinstance(entry,dict) else None
            if not isinstance(key,str) or key not in expected or counts[key]!=1:
                continue
            try:
                valid = validate({'sentences':[entry]},[expected[key]])
            except (TypeError,ValueError,KeyError):
                continue
            merged.update(valid)
    return validate({'sentences':list(merged.values())},rows)


def execute(run):
    from run_focused_claim_relations import load
    from reading_foundations import safe_call
    from kg_bundle import digest
    run=Path(run);events,props,ranking=load(run);paper=run/'inputs/paper.pdf';rows=candidate_rows(props,events)
    if not rows:return dict(requests=0,status='no_eligible_sentences',counts={})
    saved=read_roles(paper,props,events) if __import__('execution_protocol').cache_allowed(run) else {}
    if saved.get('partial'):saved={}
    if saved and saved.get('selection_key')==SELECTION_KEY:return dict(requests=0,cached=True,counts=saved['counts'])
    folder=run/'analysis/paper_content_roles';costs=[];classified={}
    if not saved and len(rows) <= 24 and sum(len(row["quote"]) for row in rows) <= 22000:
        payload = dict(abstract=ranking.get("abstract", {}).get("text", ""),
                       sentences=[dict(id=row["id"], text=row["quote"], section=row["section_role"]) for row in rows])
        prompt = structured_prompt("paper_roles_and_selection")
        for attempt in range(2):
            value, cost = safe_call(folder, "roles_and_selection" if not attempt else "roles_and_selection_repair",
                                    prompt, payload, 4096, thinking_mode="disabled")
            costs.append(cost)
            try:
                classified = validate(value, rows)
                selected = validate_selection(value, classified)
                break
            except (ValueError, TypeError, KeyError) as exc:
                if attempt:
                    raise
                payload = dict(payload, validation_error=str(exc))
    else:
        # The complete compact inventory provides scientific context, while output
        # batches bound generation length and are individually cached for retries.
        inventory=[dict(text=r['quote'],section=r['section_role'],page=r['pdf_page']) for r in rows]
        for start in ([] if saved else range(0,len(rows),24)):
            batch=rows[start:start+24];payload=dict(abstract=ranking.get('abstract',{}).get('text',''),paper_inventory=inventory,classify_ids=[r['id'] for r in batch],classify_sentences=[dict(id=r['id'],text=r['quote']) for r in batch])
            prompt=SYSTEM+prompt_text("paper_content_roles", "batch_format")
            value,cost=safe_call(folder,'roles_'+str(start),prompt,payload,12288,thinking_mode='disabled');costs.append(cost)
            try:valid=validate(value,batch)
            except (ValueError,TypeError,KeyError):
                first=value
                value,cost=safe_call(folder,'roles_'+str(start)+'_schema_repair',prompt+prompt_text("paper_content_roles", "classification_repair"),payload,12288,thinking_mode='disabled');costs.append(cost);valid=recover_batch(first,value,batch)
            classified.update(valid)
            # A later failed batch must not erase verified roles from earlier ones.
            # Never attach a selection key or cache this as a completed review.
            atomic_json(folder/'partial.json',dict(partial=True,prompt_key=PROMPT_KEY,
                paper_sha256=digest(paper),source_key=fingerprint(rows),sentences=classified,
                counts=dict(Counter(r['primary'] for r in classified.values()))))
        if saved:classified=saved['sentences']
        payload=dict(abstract=ranking.get('abstract',{}).get('text',''),sentences=[dict(id=r['id'],text=r['quote'],primary=classified[r['id']]['primary'],importance=classified[r['id']]['importance']) for r in rows])
        value,cost=safe_call(folder,'reading_map_selection',SELECT,payload,2048,thinking_mode='disabled');costs.append(cost)
        try:updates,selected=validate_review(value,rows,classified)
        except (ValueError,TypeError,KeyError):
            value,cost=safe_call(folder,'reading_map_selection_schema_repair',SELECT+prompt_text("paper_content_roles", "selection_repair"),payload,4096,thinking_mode='disabled');costs.append(cost)
            updates,selected=validate_review(value,rows,classified)
        classified.update(updates)
    report=dict(selection_key=SELECTION_KEY,selected=selected,prompt_key=PROMPT_KEY,paper_sha256=digest(paper),source_key=fingerprint(rows),sentences=classified,costs=[*(saved.get('costs',[]) if saved else []),*costs],counts=dict(Counter(r['primary'] for r in classified.values())),policy='paper_rhetorical_roles_not_student_mastery_or_validated_novelty')
    path=folder/'report.json'
    if path.exists():atomic_json(folder/'prior_reports'/ (fingerprint(json.loads(path.read_text()))+'.json'),json.loads(path.read_text()))
    atomic_json(path,report)
    (folder/'partial.json').unlink(missing_ok=True)
    return dict(requests=sum(c['requests'] for c in costs),cached=False,counts=report['counts'])


def validate_selection(value,classified):
    selected=value.get('selected')
    if not isinstance(selected,list) or not selected or any(not isinstance(id,str) for id in selected) or len(set(selected))!=len(selected) or any(id not in classified or classified[id]['importance']<2 for id in selected):raise ValueError('Invalid reading map selection')
    if len(selected)<=8:
        return selected
    # Preserve one explicitly selected sentence per available role, then fill
    # the remaining display budget in the model's original order.
    first_by_role={}
    for id in selected:
        first_by_role.setdefault(classified[id]['primary'],id)
    kept=set(first_by_role.values())
    for id in selected:
        if len(kept)>=8:
            break
        kept.add(id)
    return [id for id in selected if id in kept]


def validate_review(value,rows,classified):
    ids=value.get('selected',[])
    if not isinstance(ids,list) or any(not isinstance(id,str) for id in ids):raise ValueError('Invalid selected IDs')
    updates=validate(dict(sentences=value.get('roles',[])),[r for r in rows if r['id'] in ids])
    return updates,validate_selection(value,{**classified,**updates})


def balance(ranked,report):
    """Use the reviewed source IDs; an incomplete review never creates role quotas."""
    labels=report.get('sentences',{});lookup={r['proposition_id']:r for r in ranked}
    if report.get('selection_key')==SELECTION_KEY and report.get('selected'):
        selected=[lookup[id] for id in report['selected'] if id in lookup]
        selected.sort(key=lambda r:ORDER.index(labels[r['proposition_id']]['primary']))
        ordered=[*selected,*[r for r in ranked if r not in selected]]
        for r in ordered:r['content_role']=labels.get(r['proposition_id'])
        return ordered,len(selected)
    return ranked,0


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);a=p.parse_args();print(json.dumps(execute(a.run),ensure_ascii=False))
