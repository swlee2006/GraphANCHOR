"""Conservative scope checks for specific known cross-domain explanation errors.

These checks never establish a new explanation; they only withhold overgeneralization.
"""
import re

def scope_issue(row):
    sources=row.get('sources') or ([row['source']] if row.get('source') else [])
    source=' '.join(s.get('quote','') for s in sources).casefold()
    target=' '.join(str(row.get(k,'')) for k in ['target_span','anchor']).casefold()
    explanation=' '.join(str(row.get(k,'')) for k in ['explanation','bridge']).casefold()
    if ('plasmid' in target and 'uncut genomic dna' in source and 'plasmid' not in source and
        re.search(r'너무 커|상단.{0,25}(?:하나|단일|큰).{0,10}밴드|too large|single.{0,15}band',explanation)):
        return '거대 게놈 DNA가 겔 상단에 남는 설명을 작은 플라스미드의 절단·위상별 밴드로 확장할 수 없어 이 연결을 보류합니다.'
    if ('response bias' in target and 'response bias' not in source and
        any(s in source for s in ['feelings and view of the world','distort your memory of past events'])):
        return '감정·세계관에 의한 기억 왜곡과 판별 과제의 반응 편향은 구분해야 하므로 이 설명 연결을 보류합니다.'
    return None
