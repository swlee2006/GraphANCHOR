"""Compare complementary verified textbook statements without merging source citations."""

from prompt_store import prompt_text
from copy import deepcopy
from math import log
import re
from stable_qwen import fingerprint,atomic_json

BUNDLE_POLICY='complementary_comparison_sources_v2_exact_fragments'
SYSTEM=prompt_text("prepared_background_bundles", "SYSTEM")


BUNDLE_PROMPT_KEY=fingerprint([BUNDLE_POLICY,SYSTEM])


def complete(folder,targets,entries,book_hash,call,validate,words,sentences):
    atoms={r['source']['id']:r['source'] for r in entries if r['status'] in {'confirmed','partial'} and r.get('source')}
    if len(atoms)<2:return entries,[],[]
    target_by_id={t['id']:t for t in targets};jobs=[]
    for entry in entries:
        if entry.get('intent')!='compare' or entry['status']=='confirmed':continue
        terms=words(' '.join(entry['terms']))-{'process','processes','distinction','concept','function','structure'}
        coverage={key:{w for w in terms if re.search(r'(?<![a-z])'+re.escape(w)+r'(?![a-z])',source['quote'].lower())} for key,source in atoms.items()}
        weights={w:1+log((1+len(atoms))/(1+sum(w in cs for cs in coverage.values()))) for w in terms}
        selected=[];covered=set()
        for _ in range(3):
            ranked=sorted((k for k in atoms if k not in selected),key=lambda k:sum(weights[w] for w in coverage[k]-covered),reverse=True)
            if not ranked or not coverage[ranked[0]]-covered:break
            selected.append(ranked[0]);covered.update(coverage[ranked[0]])
        if len(selected)<2:continue
        jobs.append(dict(id=str(len(jobs)+1),entry=entry,target=target_by_id[entry['target']],sources=[atoms[k]for k in selected]))
    if not jobs:return entries,[],[]
    costs=[];errors=[];updates={}
    for offset in range(0,len(jobs),3):
        batch=jobs[offset:offset+3]
        payload=dict(pairs=[dict(id=j['id'],question=j['entry']['question'],target_anchor=j['entry']['anchor'],target=j['target']['quote'],context=j['target']['source_context'][:1000],sources=[dict(id=str(i+1),heading=s['heading_path'],page=s['pdf_page'],sentences=sentences(s['quote']))for i,s in enumerate(j['sources'])])for j in batch])
        value=None
        for attempt in range(2):
            try:
                system=SYSTEM+(prompt_text("prepared_background_bundles", "json_repair") if attempt else '')
                value,cost=call(folder,'complementary_comparison',system,payload,4096);costs.append(dict(stage='complementary_comparison',**cost));break
            except Exception as exc:
                if attempt:errors.append(dict(stage='complementary_comparison',error_type=type(exc).__name__,policy='verified_individual_sources_retained'))
        if value is None:continue
        rows=value.get('reviews',[]) if isinstance(value,dict) else value if isinstance(value,list) else []
        for row in rows:
            try:
                job=next(j for j in batch if j['id']==str(row['id']))
                if row['state'] not in {'clear','partial'}:continue
                evidence=row.get('evidence',[])
                if len({str(e['source'])for e in evidence})<2:raise ValueError('Comparison needs two sources')
                sources=[]
                for e in evidence:
                    index=int(e['source'])-1
                    if str(index+1)!=str(e['source']) or not 0<=index<len(job['sources']):raise ValueError('Foreign bundle source')
                    source=job['sources'][index];pair=dict(id=job['id'],target=job['target'],requirement=job['entry'],sentences=sentences(source['quote']))
                    indices=e['sentences']
                    if not isinstance(indices,list) or not indices or any(type(i)is not int for i in indices):raise ValueError('Invalid sentence indices')
                    groups=[]
                    for i in sorted(set(indices)):
                        if not groups or i!=groups[-1][-1]+1:groups.append([i])
                        else:groups[-1].append(i)
                    # Nonadjacent source selections are separate quotations, never
                    # concatenated as though omitted sentences were contiguous.
                    for group in groups:
                        valid,failed=validate(dict(reviews=[dict(row,sentences=group)]),[pair])
                        if failed or valid[job['id']]['state'] not in {'clear','partial'}:raise ValueError('Invalid joint evidence')
                        quote=valid[job['id']]['source_quote']
                        sources.append(dict(source,evidence_group=str(index+1),id='passage_'+fingerprint([book_hash,source['source_document_id'],quote])[:20],quote=quote))
                updated=deepcopy(job['entry']);updated.update(status='confirmed' if row['state']=='clear' else 'partial',knowledge_type='comparison',relation='contrasts',scope=row['scope'],explanation=row['what'],bridge=row['bridge'],limitation=row['limit'],answered_question=row['answered_question'],target_span=row['target_span'],source=sources[0],sources=sources,route='joint_textbook_comparison',triage_state=row['state'])
                updates[updated['id']]=updated
            except (KeyError,ValueError,TypeError,StopIteration):errors.append(dict(stage='complementary_comparison',error='Invalid source-bound joint review'))
    atomic_json(folder/'complementary_comparison.json',dict(policy=BUNDLE_POLICY,jobs=jobs,updates=updates))
    return [updates.get(r['id'],r) for r in entries],costs,errors
