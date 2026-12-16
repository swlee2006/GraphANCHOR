"""Final source-bound scope check; narrowing only, with immutable raw evidence."""
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import re
import httpx
from openai import APIError
from stable_qwen import atomic_json,fingerprint
from reading_foundations import safe_call

from reading_prompts import PRECISION
from prompt_store import prompt_text

PROMPT=PRECISION + """
Required positive JSON fields, with literal example field types:
{"id":"1","keep":true,"target_part":0,"status":"partial","reason":"...","explanation":"...","bridge":"...","limitation":"..."}
Rewrite a flawed proposal if the supplied quotes independently answer the question or a useful
narrower part of it. Color only the exact part explained. A textbook foundation can explain a
concept or relationship used in a paper method without explaining the method's implementation.
Reject if the quotes do not explain even a useful narrower part of the question.
"""
GRAPH_PROMPT=prompt_text("reading_prompts","PRECISION_graph_aspects")
BASE_KEY=fingerprint([PROMPT,"generic-source-grounding-v3"])
PRIOR_ALIGNMENT_KEY=fingerprint([BASE_KEY,GRAPH_PROMPT,"independent-map-locators-v1"])
KEY=fingerprint([BASE_KEY,GRAPH_PROMPT,"independent-map-locators-v2"])
STORED_KEYS={
 KEY,
 PRIOR_ALIGNMENT_KEY,
 BASE_KEY,
 'fb4bced7c391656675e2cebe91c77e3f082d138c916931306657afb4f2c75e2a',
 '2b4c17faaea3f16f288e08844abd859369ae6305253a4c1a5b3db4f71b9ca365',
}

def unqualified_performance_claim(span):
    """A general superiority claim is not a background concept or measurement definition."""
    return bool(re.fullmatch(
        r'(?:statistically\s+)?(?:significantly\s+)?(?:superior|better|improved|higher|outstanding|state-of-the-art)\s+'
        r'(?:results?|performance|accuracy|scores?)',
        span.strip().casefold(),
    ))

def parts(target,row):
 from document_flow import evidence_span
 from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
 candidates=[row.get('target_span',''),row.get('anchor','')]
 for frame in target.get('frames',[]):
  candidates.extend(r['text'] for r in frame.get('roles',[]))
  candidates.append(frame.get('predicate',{}).get('text','') if isinstance(frame.get('predicate'),dict) else frame.get('predicate'))
 for phrase in tuple(candidates):
  if phrase:
   candidates.extend(re.split(r'\b(?:between|among|using)\b',phrase,flags=re.I))
 for phrase in tuple(candidates):
  if phrase and re.search(r'\b(?:and|or)\b',phrase,re.I):
   candidates.extend(re.split(r'\b(?:and|or)\b',phrase,flags=re.I))
 candidates.extend(re.split(r'[,;]|\b(?:whereas|that|which|when|by using)\b',target['quote']))
 # Semantic alignment can survive a vocabulary mismatch. Offer meaningful words
 # independently of lexical overlap with the source, including coordinated modifiers.
 for match in re.finditer(r'\b[A-Za-z][A-Za-z0-9-]{2,}\b',target['quote']):
  word=match.group()
  if word.casefold() not in ENGLISH_STOP_WORDS:
   candidates.append(word)
 # Exact local spans only; scientific review chooses, no heuristic confirmation.
 out=[]
 for text in candidates:
  span=evidence_span(target['quote'],text.strip()) if text else None
  if span and len(span)>=3 and span not in out and not unqualified_performance_claim(span):out.append(span)
 return out

def apply(run,entries,*,require_review=False):
 path=Path(run)/'analysis/background_explanation_precision/report.json'
 report=json.loads(path.read_text()) if path.is_file() else {}
 if report.get('prompt_key') not in STORED_KEYS:
  if not require_review:return entries
  report={}
 edits={r['evidence_key']:r for r in report.get('reviews',[])};out=[]
 for original in entries:
  row=deepcopy(original);edit=edits.get(fingerprint(original))
  if edit:
   if edit['keep'] and unqualified_performance_claim(edit['target_span']):
    row.update(status='needs_review',source=None,sources=[],not_for_preparation=True,limitation='교재 근거로 논문의 성능 우위를 확인할 수 없습니다.')
   elif edit['keep']:
    row.update({k:edit[k] for k in ['target_span','explanation','bridge','limitation']})
    for field in ('graph_spans','graph_evidence'):
     if field in edit:row[field]=edit[field]
    if edit['status']=='partial':row['status']='partial'
   else:
    row.update(status='needs_review',source=None,sources=[],not_for_preparation=not edit.get('validation_incomplete',False),scope_validation_pending=edit.get('validation_incomplete',False),limitation=edit['reason'])
   row['precision_review']=dict(reason=edit['reason'],evidence_key=edit['evidence_key'])
  elif require_review and row['status'] in {'confirmed','partial'}:
   row.update(status='needs_review',source=None,sources=[],scope_validation_pending=True,limitation='최종 원문·설명 범위 검토가 완료되지 않아 표시를 보류합니다.')
  out.append(row)
 return out

def complete_decision(job,row):
 if row.get('keep') is False:
  return isinstance(row.get('reason'),str) and bool(row['reason'].strip())
 index=row.get('target_part')
 return (row.get('keep') is True and type(index) is int and 0<=index<len(job['spans'])
         and row.get('status') in {'confirmed','partial'}
         and all(isinstance(row.get(key),str) and 8<=len(row[key])<=1200
                 for key in ('reason','explanation','bridge','limitation')))

def grounded_graph_links(job,links):
 from document_flow import evidence_span
 spans=job['spans']
 quotes=job['payload']['source_quotes']
 grounded=[]
 for link in links:
  if not isinstance(link,dict):
   continue
  index,source,proof=(link.get(key) for key in ('part','source','quote'))
  if type(index) is not int or not 0<=index<len(spans) or type(source) is not int or not 0<=source<len(quotes):
   continue
  if not isinstance(proof,str) or len(proof.split())<4 or not evidence_span(quotes[source],proof):
   continue
  span=spans[index]
  # Alternatives receive separate marks even when both are supported.
  if not re.search(r'\bor\b',span,re.I):
   record=dict(span=span,source=source)
   if record not in grounded:grounded.append(record)
 return grounded


def graph_grounding(job,links):
 return list(dict.fromkeys(link['span'] for link in grounded_graph_links(job,links)))

def execute(run):
 from prepared_background import read_prepared
 run=Path(run);base=read_prepared(run,include_precision=False);entries=base.get('requirements',[])
 folder=run/'analysis/background_explanation_precision';key=fingerprint(entries);path=folder/'report.json'
 from execution_protocol import cache_allowed
 saved=json.loads(path.read_text()) if path.is_file() else {}
 reusable=cache_allowed(run) and saved.get('input_key')==key
 if reusable and saved.get('prompt_key')==KEY and not saved['summary'].get('alignment_pending'):
  return dict(cached=True,**saved['summary'])
 previous={r['evidence_key']:r for r in saved.get('reviews',[])
           if not r.get('validation_incomplete')} if reusable and saved.get('prompt_key') in {BASE_KEY,KEY} else {}
 targets={t['id']:t for t in base.get('targets',[])};jobs=[];integrity=[]
 import fitz
 from source_pdf import locate_quote
 with fitz.open(run/'inputs/textbook.pdf') as pdf:
  for r in entries:
   if r['status'] not in {'confirmed','partial'}:continue
   sources=r.get('sources') or [r['source']]
   if any(not s or type(s.get('pdf_page')) is not int or not 1 <= s['pdf_page'] <= len(pdf) for s in sources):
    integrity.append(dict(evidence_key=fingerprint(r),keep=False,validation_incomplete=True,reason='교재 근거 페이지 범위를 확인하지 못했습니다.'))
    continue
   from evidence_scope import scope_issue
   scope_problem=scope_issue(r,targets[r['target']]['quote'])
   if scope_problem:
    integrity.append(dict(evidence_key=fingerprint(r),keep=False,reason=scope_problem))
    continue
   from learning_library import publisher_heading
   import re
   if any(re.search(r'(?:^| > )(?:Answer Key|Appendix\s+[A-Z]\s+Answers|Answers)(?:$| > )',' > '.join(publisher_heading(run/'inputs/textbook.pdf',s['pdf_page'])),re.I) for s in sources):
    integrity.append(dict(evidence_key=fingerprint(r),keep=False,reason='본문 학습 위치 대신 정답 부록이 연결되어 이 근거를 복습 안내에서 제외합니다.'))
    continue
   if any(not locate_quote(pdf[s['pdf_page']-1],s['quote'])[0] for s in sources):
    integrity.append(dict(evidence_key=fingerprint(r),keep=False,validation_incomplete=True,reason='교과서 인용 구간을 PDF 원문에서 정확하게 확인하지 못해 설명 표시를 보류합니다.'))
    continue
   target=targets[r['target']];spans=parts(target,r)
   jobs.append(dict(id=str(len(jobs)+1),evidence_key=fingerprint(r),row=r,spans=spans,payload=dict(question=r['question'],target=target['quote'],context=target.get('source_context','')[:2200],target_parts=[dict(index=i,text=t) for i,t in enumerate(spans)],source_quotes=[s['quote'] for s in sources],proposed={k:r.get(k) for k in ['status','explanation','bridge','limitation']})))
 def review(batch):
  from book_background import parse_book_review
  decisions={};requests=0;pending=batch
  for stage in ('context_scope','context_scope_repair'):
   payload=dict(foundations=[dict(j['payload'],id=j['id']) for j in pending])
   if stage.endswith('repair'):
    payload['validation_error']='Return one decision per ID. Every positive decision needs all required fields, including a valid target_part index.'
   try:
    value,cost=safe_call(folder,stage,PROMPT,payload,6144,thinking_mode='disabled',json_parser=parse_book_review)
    requests+=cost['requests']
   except (ValueError,TypeError,TimeoutError,httpx.TransportError,APIError):
    continue
   rows=value.get('decisions') if isinstance(value,dict) else None
   if not isinstance(rows,list):
    continue
   for row in rows:
    if isinstance(row,dict):
     job=next((j for j in pending if j['id']==str(row.get('id'))),None)
     if job and complete_decision(job,row):
      decisions[job['id']]=row
   pending=[j for j in batch if not complete_decision(j,decisions.get(j['id'],{}))]
   if not pending:
    break
  out=[]
  for j in batch:
   decision=decisions.get(j['id'],{})
   complete=complete_decision(j,decision)
   if complete and decision['keep']:
    status='partial' if j['row']['status']=='partial' else decision['status']
    out.append(dict(decision,evidence_key=j['evidence_key'],target_span=j['spans'][decision['target_part']],status=status))
   else:
    out.append(dict(evidence_key=fingerprint(j['row']),keep=False,
                    reason=decision.get('reason') if complete else '설명 연결의 최종 맥락 검토를 완료하지 못했습니다.',
                    validation_incomplete=not complete))
  return out,dict(requests=requests)
 def align(batch):
  from book_background import parse_book_review
  tasks=[]
  for job in batch:
   data=job['payload'];answer=retained[job['evidence_key']]
   tasks.append(dict(id=job['id'],paper=data['target'],question=data['question'],
                     reviewed_answer=answer['explanation'],reviewed_limit=answer['limitation'],
                     parts=data['target_parts'],source_quotes=data['source_quotes']))
  try:
   value,cost=safe_call(folder,'graph_aspects',GRAPH_PROMPT,dict(tasks=tasks),4096,
                       thinking_mode='disabled',json_parser=parse_book_review)
  except (ValueError,TypeError,TimeoutError,httpx.TransportError,APIError):
   return {j['evidence_key']:None for j in batch},dict(requests=0)
  rows=value.get('mappings',[]) if isinstance(value,dict) else []
  links={str(r.get('id')):r['links'] for r in rows if isinstance(r,dict) and isinstance(r.get('links'),list)} if isinstance(rows,list) else {}
  return {j['evidence_key']:grounded_graph_links(j,links[j['id']]) if j['id'] in links else None for j in batch},dict(requests=cost['requests'])
 reviews=list(integrity);costs=[]
 pending=[]
 for job in jobs:
  old=previous.get(job['evidence_key'])
  if old:
   reviews.append(old)
  else:
   pending.append(job)
 with ThreadPoolExecutor(max_workers=2) as pool:
  for rows,cost in pool.map(review,[pending[i:i+2] for i in range(0,len(pending),2)]):
   reviews.extend(rows);costs.append(cost)
  retained={r['evidence_key']:r for r in reviews if r['keep']}
  positive=[job for job in jobs if job['evidence_key'] in retained and
            ('graph_spans' not in retained[job['evidence_key']] or retained[job['evidence_key']].get('alignment_pending'))]
  for locations,cost in pool.map(align,[positive[i:i+2] for i in range(0,len(positive),2)]):
   for evidence_key,links in locations.items():
    retained[evidence_key].update(graph_spans=list(dict.fromkeys(link['span'] for link in links or [])),
                                 graph_evidence=links or [],alignment_pending=links is None)
   costs.append(cost)
 summary=dict(alignment_pending=sum(r.get('alignment_pending',False) for r in reviews),checked=len(reviews),kept=sum(r['keep'] for r in reviews),withheld=sum(not r['keep'] for r in reviews),incomplete=sum(r.get('validation_incomplete',False) for r in reviews),requests=sum(c['requests'] for c in costs))
 if saved:atomic_json(folder/'prior_reports'/(fingerprint(saved)+'.json'),saved)
 atomic_json(path,dict(prompt_key=KEY,input_key=key,reviews=reviews,costs=costs,summary=summary))
 return dict(cached=False,**summary)
