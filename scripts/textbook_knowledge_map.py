"""Locate analyzed Base KG units in the uploaded book's actual PDF outline."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re

from source_proposition_graphs import source_catalog


@lru_cache(maxsize=8)
def pdf_outline(path, size, modified):
    import fitz
    with fitz.open(path) as document:
        return document.get_toc(), len(document), document.metadata.get('title') or 'Textbook'


def outline_sections(toc, pages):
    rows=[];stack=[]
    for level,title,page in toc:
        if not isinstance(page,int) or not 1<=page<=pages:continue
        while stack and stack[-1]['level']>=level:stack.pop()
        row=dict(id='book_section_'+str(len(rows)),title=str(title),level=level,start_page=page,
            parent=stack[-1]['id'] if stack else None)
        row['chapter_id']=stack[0]['id'] if stack else row['id']
        row['path']=[s['id'] for s in stack]+[row['id']]
        rows.append(row);stack.append(row)
    for index,row in enumerate(rows):
        row['end_page']=min((s['start_page']-1 for s in rows[index+1:]
            if s['level']<=row['level'] and s['start_page']>row['start_page']),default=pages)
    return rows


def locate(page, headings, sections):
    candidates=[s for s in sections if isinstance(page,int) and s['start_page']<=page<=s['end_page']]
    if not candidates:return None,'unlocated',[]
    normalize=lambda text:re.sub(r'\W+',' ',str(text).casefold()).strip()
    titles={normalize(h) for h in headings if h}
    exact=[s for s in candidates if normalize(s['title']) in titles]
    if exact:
        depth=max(s['level'] for s in exact);deep=[s for s in exact if s['level']==depth]
        if len(deep)==1:return deep[0],'heading_and_page',[]
    # Merged PDFs can append a document-wide bookmark tree. Prefer the most
    # specific containing interval over that unrelated wrapper hierarchy.
    span=min(s['end_page']-s['start_page'] for s in candidates)
    specific=[s for s in candidates if s['end_page']-s['start_page']==span]
    depth=max(s['level'] for s in specific);deep=[s for s in specific if s['level']==depth]
    if len(deep)==1:return deep[0],'pdf_outline_page_range',[]
    common=set(deep[0]['path']).intersection(*(set(s['path']) for s in deep[1:]))
    ancestors=[s for s in sections if s['id'] in common]
    return (max(ancestors,key=lambda s:s['level']) if ancestors else None),'ambiguous_page_range',[s['id'] for s in deep]


def build_map(result, sections, title='Textbook', basis='pdf_outline', connections=None, questions=None):
    events={e['event_id']:e for e in result['events']};units=[]
    for unit in source_catalog(result,'base'):
        headings=list(dict.fromkeys(h for eid in unit['member_event_ids'] for h in events[eid].get('heading_path',[]) if h))
        section,location,alternatives=locate(unit['pdf_page'],headings,sections)
        units.append(dict(unit,section_id=section['id'] if section else 'unlocated',chapter_id=section['chapter_id'] if section else 'unlocated',
            location_basis=location,alternative_sections=alternatives))
    links=[r for r in (connections or {}).get('links',[]) if r['background']['source']=='base'
        and r['background_id'] in {u['proposition_id'] for u in units} and r['role']=='explanatory']
    counts=Counter(u['chapter_id'] for u in units)
    sections=[dict(s) for s in sections]
    if any(u['section_id']=='unlocated' for u in units):
        sections.append(dict(id='unlocated',title='목차 위치 미확인',parent=None,chapter_id='unlocated',path=['unlocated'],level=1,start_page=None,end_page=None))
    chapters=[dict(s,analyzed_units=counts[s['id']]) for s in sections if s['parent'] is None]
    unit_ids={u['proposition_id'] for u in units}
    candidates=[dict(unit_id=a['unit']['id'],paper_id=g['target']['id'],paper_event_id=g['event_id'],question_id=q['id'],
        glossary_lookup=a['status']=='definition_lookup',status='retrieval_only_not_explanation')
        for g in (questions or {}).get('goals',[]) for q in g['questions'] if q['mode']=='semantic' and q['purpose']=='concept_review'
        for a in q['answers'] if a['unit']['source']=='base' and a['unit']['id'] in unit_ids and a['status'] in {'not_reviewed','definition_lookup'}]
    return dict(title=title,basis=basis,sections=sections,chapters=chapters,units=units,candidate_locations=candidates,
        contributions=[dict(id=r['id'],unit_id=r['background_id'],paper_id=r['paper_id'],paper_event_id=r['paper_event_id'],
            function=r['relation']['function'],aspect=r['relation']['aspect'],answer_status=r.get('answer_status'),
            background_event_ids=r['relation']['background_event_ids']) for r in links],
        scope='full_outline_with_analyzed_base_KG_only',semantic_status='model_reviewed_explanations_not_verified_prerequisites')


def textbook_map(result,pdf,connections=None,questions=None):
    pdf=Path(pdf)
    if not pdf.exists():return dict(basis='unavailable',chapters=[],sections=[],units=[],contributions=[],title='교과서 없음')
    stat=pdf.stat();toc,pages,title=pdf_outline(str(pdf.resolve()),stat.st_size,stat.st_mtime_ns)
    return build_map(result,outline_sections(toc,pages),title,'pdf_outline' if toc else 'outline_unavailable',connections,questions)
