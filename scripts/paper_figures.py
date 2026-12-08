"""Figure/table captions and literal callouts; no image interpretation or novelty score."""
import re
from stable_qwen import fingerprint

START=re.compile(r'^(Fig(?:ure)?\.?|Table)\s*(S?\d+)\b',re.I)
CALLOUT=re.compile(r'\b(Figs?(?:ures?)?\.?|Tables?)\s*((?:S?\d+[A-Za-z]?)(?:\s*(?:,|and|&|[-–])\s*(?:S?\d+[A-Za-z]?|[A-Za-z]\b))*)',re.I)


def callouts(text):
    out=[]
    for match in CALLOUT.finditer(text):
        kind='table' if match[1].lower().startswith('table') else 'figure'
        supplement=bool(re.search(r'(?:supplementary|supplemental|supporting)\s*$',text[max(0,match.start()-30):match.start()],re.I))
        for number in re.findall(r'S?\d+',match[2],re.I):
            if supplement and not number.upper().startswith('S'):number='S'+number
            key=kind+'_'+number.upper()
            if key not in out:out.append(key)
    return out


def inventory(structure,pdf_hash):
    rows=[];seen=set()
    for block in structure['paragraphs']:
        if block.get('section_role')!='caption':continue
        match=START.match(block['text'])
        if not match:continue
        kind='table' if match[1].lower().startswith('table') else 'figure';number=match[2].upper();id=kind+'_'+number
        if id in seen:continue
        seen.add(id);label=('Table ' if kind=='table' else 'Figure ')+number
        source=dict(id='paper_caption_'+fingerprint([pdf_hash,block['unit_id'],block['text']])[:20],source='paper',quote=block['text'],pdf_page=block['page_1_based'],heading_path=[label],types=[],frames=[],event_ids=[],source_kind='paper_caption_locator')
        rows.append(dict(id=id,label=label,kind=kind,number=number,source=source,unit_id=block['unit_id'],
                         interpretation='caption_text_and_body_references_only_not_image_analysis'))
    return rows


def attach(figures,knowledge):
    by_id={f['id']:f for f in figures}
    for unit in knowledge:
        # Verified experimental/context quotations supply explicit figure callouts.
        texts=[unit['quote'],*[r['source']['quote'] for r in unit.get('supporting_sentences',[])]]
        ids=list(dict.fromkeys(id for text in texts for id in callouts(text)))
        unit['figures']=[by_id[id] for id in ids if id in by_id]
        unit['unavailable_figure_references']=[id for id in ids if id not in by_id]
    return [dict(f,knowledge_ids=[u['id'] for u in knowledge if any(v['id']==f['id'] for v in u['figures'])]) for f in figures]
