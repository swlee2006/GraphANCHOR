"""Source-bound narrowing after developer review; raw model records stay untouched."""
from copy import deepcopy
import json
import re
from pathlib import Path
from stable_qwen import fingerprint


def quote_issue(quote):
    if re.search(r'\b(?:Visualize how|LINK TO LEARNING|Visit this (?:site|website))\b',quote):return '원문 추출에서 학습 안내 문구가 본문 설명에 섞여 있어 이 인용의 범위를 다시 확인해야 합니다.'
    if quote.count('(')!=quote.count(')') or quote.count('[')!=quote.count(']'):return '인용문이 괄호·그림 참조 중간에서 끊겨 있어 완전한 근거 문장을 다시 확인해야 합니다.'
    return None


def apply(run,stage,entries):
    path=Path(run)/'analysis'/stage/'editorial_reviews.json'
    edits={e.get('evidence_key'):e for e in json.loads(path.read_text()).get('reviews',[])} if path.is_file() else {}
    out=[]
    for original in entries:
        row=deepcopy(original);key=fingerprint(original);edit=edits.get(key,{})
        sources=row.get('sources') or ([row['source']] if row.get('source') else [])
        issue=next((reason for s in sources if (reason:=quote_issue(s.get('quote','')))),None)
        if issue:
            if stage=='paper_support':continue
            row.update(status='needs_review',source=None,sources=[],limitation=issue)
            row['source_integrity_issue']=issue
        from evidence_scope import scope_issue
        scope_problem=scope_issue(row)
        if scope_problem:
            row.update(status='needs_review',source=None,sources=[],limitation=scope_problem,not_for_preparation=True)
            row['scope_review_issue']=scope_problem
        if edit and isinstance(edit.get('reason'),str) and len(edit['reason'])>=8:
            # Quotes, target spans, source IDs/pages, and question intent cannot be edited.
            wording=edit.get('wording',{})
            if set(wording)<={'explanation','bridge','limitation'} and all(isinstance(s,str) and 8<=len(s)<=1200 for s in wording.values()):
                if edit.get('reject') is True:
                    if stage=='paper_support':continue
                    row.update(status='needs_review',source=None,sources=[],limitation=edit['reason'],not_for_preparation=True)
                else:
                    row.update(wording)
                    if edit.get('status')=='partial' and row.get('status')=='confirmed':row['status']='partial'
                row['editorial_review']=dict(evidence_key=key,reason=edit['reason'])
        text=' '.join([row.get('label',''),*row.get('terms',[])])
        for field in ['question','explanation','bridge','limitation','answered_question']:
            if not isinstance(row.get(field),str):continue
            for wrong,right in {'세제한말효소': '제한효소', '논문는': '논문은', '논문의前一天이 아닌 하루 전': '논문의 하루 전', '시 stein': '시스테인', '촉성 잔기': '촉매 잔기', '기억 과제가受损되는가':'기억 과제 수행이 저하되는가', '受损된다':'저하된다', '受损된다는':'저하된다는', '受损':'손상'}.items():row[field]=row[field].replace(wrong,right)
            row[field]=row[field].replace('确立','확립').replace('TARGET','논문').replace('SOURCE','교과서').replace('응고화','공고화')
            if 'consolidat' in text.lower() or ('기억' in row[field] and '응고' in row[field]):
                row[field]=row[field].replace('응고','공고화')
        out.append(row)
    return out
