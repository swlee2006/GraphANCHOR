"""Final source-bound scope check; narrowing only, with immutable raw evidence."""
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from stable_qwen import atomic_json,fingerprint
from reading_foundations import safe_call

from reading_prompts import PRECISION as PROMPT
KEY=fingerprint([PROMPT,"generic-source-grounding-v1"])

def parts(target,row):
 from document_flow import evidence_span
 import re
 candidates=[row.get('target_span',''),row.get('anchor','')]
 for frame in target.get('frames',[]):candidates.extend(r['text'] for r in frame.get('roles',[]))
 candidates.extend(re.split(r'[,;]|\b(?:whereas|that|which|when|by using)\b',target['quote']))
 # Additional exact locators allow a general definition/principle to color just
 # the shared concept, rather than a complete engineered mechanism.
 from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
 evidence=' '.join(s['quote'] for s in row.get('sources') or [row['source']]).casefold()
 for match in re.finditer(r'\b[A-Za-z][A-Za-z0-9-]{2,}\b',target['quote']):
  word=match.group()
  if word.casefold() not in ENGLISH_STOP_WORDS and re.search(r'\b'+re.escape(word)+r'\b',evidence,re.I):candidates.append(word)
 # Exact local spans only; scientific review chooses, no heuristic confirmation.
 out=[]
 for text in candidates:
  span=evidence_span(target['quote'],text.strip()) if text else None
  if span and len(span)>=3 and span not in out:out.append(span)
 return out

def apply(run,entries):
 path=Path(run)/'analysis/background_explanation_precision/report.json'
 if not path.is_file():return entries
 report=json.loads(path.read_text())
 if report.get('prompt_key')!=KEY:return entries
 edits={r['evidence_key']:r for r in report.get('reviews',[])};out=[]
 for original in entries:
  row=deepcopy(original);edit=edits.get(fingerprint(original))
  if edit:
   if edit['keep']:
    row.update({k:edit[k] for k in ['target_span','explanation','bridge','limitation']})
    if edit['status']=='partial':row['status']='partial'
   else:row.update(status='needs_review',source=None,sources=[],not_for_preparation=not edit.get('validation_incomplete',False),limitation=edit['reason'])
   row['precision_review']=dict(reason=edit['reason'],evidence_key=edit['evidence_key'])
  out.append(row)
 return out

def execute(run):
 from prepared_background import read_prepared
 run=Path(run);base=read_prepared(run,include_precision=False);entries=base.get('requirements',[])
 folder=run/'analysis/background_explanation_precision';key=fingerprint(entries);path=folder/'report.json'
 from execution_protocol import cache_allowed
 if path.is_file() and cache_allowed(run):
  saved=json.loads(path.read_text())
  if saved.get('input_key')==key and saved.get('prompt_key')==KEY:return dict(cached=True,**saved['summary'])
 targets={t['id']:t for t in base.get('targets',[])};jobs=[];integrity=[]
 import fitz
 from source_pdf import locate_quote
 with fitz.open(run/'inputs/textbook.pdf') as pdf:
  for r in entries:
   if r['status'] not in {'confirmed','partial'}:continue
   sources=r.get('sources') or [r['source']]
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
   jobs.append(dict(id=str(len(jobs)+1),row=r,spans=spans,payload=dict(question=r['question'],target=target['quote'],context=target.get('source_context','')[:2200],target_parts=[dict(index=i,text=t) for i,t in enumerate(spans)],source_quotes=[s['quote'] for s in sources],proposed={k:r.get(k) for k in ['status','explanation','bridge','limitation']})))
 def review(batch):
  try:
   value,cost=safe_call(folder,'context_scope',PROMPT,dict(foundations=[dict(j['payload'],id=j['id']) for j in batch]),6144,thinking_mode='disabled')
   decisions={str(d.get('id')):d for d in value.get('decisions',[])}
  except (ValueError,TypeError) as exc:
   decisions={};cost=dict(requests=0,cached=0,error=str(exc))
  out=[]
  for j in batch:
   d=decisions.get(j['id'],{});index=d.get('target_part');valid=d.get('keep') is True and type(index) is int and 0<=index<len(j['spans']) and d.get('status') in {'confirmed','partial'} and all(isinstance(d.get(k),str) and 8<=len(d[k])<=1200 for k in ['reason','explanation','bridge','limitation'])
   if valid:out.append(dict(d,evidence_key=fingerprint(j['row']),target_span=j['spans'][index],status='partial' if j['row']['status']=='partial' else d['status']))
   else:out.append(dict(evidence_key=fingerprint(j['row']),keep=False,reason=d.get('reason') or '설명 연결의 최종 맥락 검토를 완료하지 못했습니다.',validation_incomplete=d.get('keep') is not False))
  return out,cost
 reviews=list(integrity);costs=[]
 with ThreadPoolExecutor(max_workers=2) as pool:
  for rows,cost in pool.map(review,[jobs[i:i+2] for i in range(0,len(jobs),2)]):reviews.extend(rows);costs.append(cost)
 summary=dict(checked=len(reviews),kept=sum(r['keep'] for r in reviews),withheld=sum(not r['keep'] for r in reviews),incomplete=sum(r.get('validation_incomplete',False) for r in reviews),requests=sum(c['requests'] for c in costs))
 if path.is_file():atomic_json(folder/'prior_reports'/(fingerprint(json.loads(path.read_text()))+'.json'),json.loads(path.read_text()))
 atomic_json(path,dict(prompt_key=KEY,input_key=key,reviews=reviews,costs=costs,summary=summary))
 return dict(cached=False,**summary)
