"""Create source-bound storage for the current native pipeline."""
from pathlib import Path
from kg_bundle import FILES,SCHEMA_VERSION,digest,write_rows,write_json,validate_bundle

def initialize(analysis,paper,book=None):
    """Shared empty storage for native CLI and upload; never reuse a PURE inventory."""
    analysis,paper=Path(analysis),Path(paper)
    analysis.mkdir(parents=True,exist_ok=True)
    bundle=analysis/'bundle';bundle.mkdir();files={};inputs={}
    for name,fields in FILES.items():
        write_rows(bundle/name,[],fields);files[name]=dict(rows=0,sha256=digest(bundle/name))
    for source in ('paper','base'):
        prepared=analysis/'work'/(source+'_prepared');prepared.mkdir(parents=True)
        (prepared/'textunits.jsonl').write_text('',encoding='utf-8')
        inputs[source]=dict(status='not_provided' if source=='base' and book is None else 'deferred_to_native_D',prepared=str(prepared.resolve()),hashes={'textunits.jsonl':digest(prepared/'textunits.jsonl')})
    write_json(bundle/'run_manifest.json',dict(schema_version=SCHEMA_VERSION,status='complete',execution_mode='fresh_PDF_native_D_not_PURE',inputs=inputs,files=files,
        counts=dict(base_nodes=0,paper_nodes=0,base_edges=0,paper_edges=0,alignments=0,evidence=0),
        metadata=dict(paper_pdf=str(paper.resolve()),textbook_pdf=str(Path(book).resolve()) if book is not None else None,
            paper_sha256=digest(paper),textbook_sha256=digest(book) if book is not None else None,textbook_status='provided' if book is not None else 'not_provided',scope_method='verified_catalog_index_BM25',
            source_inventory='empty_bootstrap_native_D_outputs_are_authoritative'),
        limitations=['No PURE concept inventory reused. Empty CSV bootstrap is not an extracted KG.']))
    validate_bundle(bundle)
