"""Recover row labels and cells on already retrieved pages; never infer table content."""
import json,re,threading
from pathlib import Path
import fitz
from kg_bundle import digest
from stable_qwen import atomic_json,fingerprint
from source_pdf import locate_quote

POLICY='publisher-table-row-cells-v1'
_LOCK=threading.RLock()

def source_pdf(database):
    return next((p/'inputs/textbook.pdf' for p in Path(database).resolve().parents if (p/'inputs/textbook.pdf').is_file()),None)

def cells_on_page(pdf,page,cache):
    pdf=Path(pdf);stat=pdf.stat();key=fingerprint([POLICY,str(pdf.resolve()),stat.st_size,stat.st_mtime_ns,page])
    path=Path(cache)/(key+'.json')
    with _LOCK:
        if path.is_file():return json.loads(path.read_text())
        cells=[]
        with fitz.open(pdf) as document:
            current=document[page-1]
            for table_index,table in enumerate(current.find_tables().tables):
                for row_index,row in enumerate(table.extract()):
                    label=' '.join((row[0] or '').split()) if row else ''
                    if not label or len(label.split())>12:continue
                    for column,cell in enumerate(row[1:],1):
                        text=' '.join((cell or '').split())
                        if not 12<=len(text.split())<=240 or not locate_quote(current,text)[0]:continue
                        cells.append(dict(id=f'table_{page}_{table_index}_{row_index}_{column}',page=page,kind='body',text=text,row_label=label,extra=dict(source='publisher_table_cell',table_index=table_index,row_index=row_index,column=column,table_bbox=list(table.bbox))))
        atomic_json(path,cells);return cells

def candidates(database,requirement,ranked,limit=4):
    pdf=source_pdf(database)
    if pdf is None:return []
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    words=lambda s:set(re.findall(r'[a-z][a-z-]{2,}',s.casefold()))-ENGLISH_STOP_WORDS
    query=words(requirement['label']+' '+' '.join(requirement['terms']));out=[];seen=set()
    for row in ranked:
        page=row.get('page')
        if not page or page in seen:continue
        seen.add(page)
        for cell in cells_on_page(pdf,page,Path(database).parent/'table_cells'):
            matched=query&words(cell['text']+' '+cell['row_label'])
            if len(matched)<2:continue
            score=len(matched)/max(1,len(query))+len(query&words(cell['row_label']))
            out.append(dict(cell,heading=row.get('heading','')+' > '+cell['row_label'],retrieval_score=score,query_coverage=len(matched)/max(1,len(query))))
        if len(seen)>=12:break
    selected=[];rows=set()
    for cell in sorted(out,key=lambda p:(-p['retrieval_score'],p['page'],p['extra']['row_index'],p['extra']['column'])):
        key=(cell['page'],cell['extra']['table_index'],cell['extra']['row_index'])
        if key in rows:continue
        selected.append(cell);rows.add(key)
        if len(selected)>=limit:break
    return selected
