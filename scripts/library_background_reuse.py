"""Retain verified foundations when a student adds another learned textbook.

Only exact paper + target matches and identity-bound single-book reviews qualify.
This is evidence reuse, never a new inference about coverage or student mastery.
"""
import json
from copy import deepcopy
from pathlib import Path
from kg_bundle import digest
from stable_qwen import fingerprint
from learning_library import source_book

def evidence_key(run,row):
    evidence=[]
    for source in row.get('sources') or ([row['source']] if row.get('source') else []):
        origin=source_book(run,source['pdf_page'])
        if not origin:return None
        evidence.append((origin['id'],origin['page'],' '.join(source['quote'].lower().split())))
    return (row['target'],row.get('intent'),row.get('knowledge_type'),tuple(sorted(evidence))) if evidence else None

def merge(run,report):
    run=Path(run)
    from execution_protocol import cache_allowed,model_matches
    if not cache_allowed(run):return report
    path=run/'inputs/textbook_sources.json'
    if not path.is_file():return report
    books=json.loads(path.read_text())['books']
    if len(books)<2:return report
    selected={b['id']:b for b in books};targets={t['id']:t['quote'] for t in report['targets']}
    paper_hash=digest(run/'inputs/paper.pdf');rows=list(report['requirements']);seen={evidence_key(run,r) for r in rows if r['status'] in {'confirmed','partial'}};reused=[]
    from prepared_background import read_prepared
    from background_explanation_precision import KEY
    for binding in sorted(run.parent.glob('*/inputs/textbook_sources.json')):
        origin=binding.parent.parent
        if origin==run:continue
        source_books=json.loads(binding.read_text()).get('books',[])
        precision=origin/'analysis/background_explanation_precision/report.json'
        if len(source_books)!=1 or source_books[0]['id'] not in selected or not precision.is_file():continue
        if json.loads(precision.read_text()).get('prompt_key')!=KEY:continue
        if digest(origin/'inputs/paper.pdf')!=paper_hash:continue
        candidate=read_prepared(origin,include_reuse=False)
        if not model_matches(run,candidate):continue
        if {t['id']:t['quote'] for t in candidate.get('targets',[])}!=targets:continue
        for original in candidate.get('requirements',[]):
            if original['status'] not in {'confirmed','partial'} or not original.get('precision_review'):continue
            key=evidence_key(origin,original)
            if key is None or key in seen:continue
            row=deepcopy(original);sources=row.get('sources') or [row['source']]
            for source in sources:
                location=source_book(origin,source['pdf_page'])
                if not location or location['id'] not in selected:break
                source['reused_from']=dict(run_id=origin.name,pdf_page=source['pdf_page'])
                source['pdf_page']=selected[location['id']]['offset']+location['page']
                source.pop('textbook',None)
            else:
                row['sources']=sources;row['source']=sources[0]
                row['id']='libprep_'+fingerprint(key)[:20]
                row['route']='verified_book_reuse'
                row['evidence_reuse']=dict(source_run=origin.name,source_requirement=original['id'],paper_sha256=paper_hash,book_id=source_books[0]['id'],policy='same_paper_targets_and_verified_single_book_evidence')
                rows.append(row);reused.append(row['evidence_reuse']);seen.add(key)
    out=dict(report,requirements=rows,library_evidence_reuse=dict(count=len(reused),sources=reused))
    from reading_foundations import counts
    out['counts']=dict(report.get('counts',{}),**counts(rows))
    return out
