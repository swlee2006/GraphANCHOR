"""Build a catalog from this PDF only, with explicit adapter/fallback provenance."""
import json
from pathlib import Path
from types import SimpleNamespace
import fitz
from kg_bundle import digest
from stable_qwen import atomic_json

def build(pdf,output):
    pdf,output=Path(pdf),Path(output);output.mkdir(parents=True,exist_ok=True)
    manifest=output/'catalog_manifest.json'
    if manifest.is_file():
        saved=json.loads(manifest.read_text())
        if saved['pdf_sha256']!=digest(pdf):raise ValueError('Catalog PDF mismatch')
        return saved
    attempts=[]
    from openstax_catalog import build as linked
    from retrieve_textbook_by_index import build as printed
    for name,action in [('publisher_internal_links',lambda:linked(pdf,output)),
                        ('printed_index_layout',lambda:printed(SimpleNamespace(pdf=pdf,output_dir=output)))]:
        try:
            action();saved=json.loads(manifest.read_text());saved['adapter_attempts']=attempts
            atomic_json(manifest,saved);return saved
        except ValueError as exc:attempts.append(dict(adapter=name,reason=str(exc)))
    with fitz.open(pdf) as doc:
        toc=doc.get_toc();outline=[]
        for i,(level,title,start) in enumerate(toc):
            if start<1:continue
            end=next((p-1 for l,t,p in toc[i+1:] if l<=level and p>start),len(doc))
            outline.append(dict(section_id=f'section_{i}',level=level,title=title,start_pdf_page=start,end_pdf_page=end,parent_section_id=None))
        pages=len(doc)
    for name in ['outline_sections','concept_dictionary','glossary_entries','index_entries','unresolved_page_references']:
        (output/(name+'.jsonl')).write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in (outline if name=='outline_sections' else [])))
    atomic_json(output/'printed_page_map.json',{})
    saved=dict(pdf_sha256=digest(pdf),regions={'end':[pages+1,pages+1]},parser='PDF outline and full body; publisher index unavailable',adapter_attempts=attempts)
    atomic_json(manifest,saved);return saved
