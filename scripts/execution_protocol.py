"""Source/model/prompt-bound execution records and an explicit inference-cache policy."""
from functools import lru_cache
import json,os,time
from pathlib import Path
from kg_bundle import digest
from stable_qwen import atomic_json,fingerprint

VERSION='graphanchor-execution-v1'

@lru_cache(maxsize=64)
def _policy(path,mtime):return json.loads(Path(path).read_text())

def protocol_for(path):
    path=Path(path).resolve()
    for parent in [path,*path.parents]:
        candidate=parent/'execution_protocol.json'
        if candidate.is_file():return _policy(str(candidate),candidate.stat().st_mtime_ns)
        candidate=parent/'analysis/execution_protocol.json'
        if candidate.is_file():return _policy(str(candidate),candidate.stat().st_mtime_ns)
    return {}

def cache_allowed(path):return protocol_for(path).get('cache_policy','exact')=='exact'

def current_model():return os.environ.get('OPENAI_MODEL') or os.environ.get('GRAPHANCHOR_LLM_MODEL')

def model_matches(path,saved):
    expected=protocol_for(path).get('model') or current_model()
    return bool(expected) and saved.get('model')==expected

def write_protocol(run,cache_policy='exact',thinking='server_default'):
    if cache_policy not in {'exact','off'}:raise ValueError('Unknown cache policy')
    run=Path(run);model=current_model()
    if not model:raise ValueError('Configure the model before starting analysis')
    import reading_prompts,kg_native_qwen,topdown_paragraphs,paper_content_roles,paper_claim_relations,paper_support
    prompts={name:fingerprint(getattr(reading_prompts,name)) for name in ['PLAN','DISCOVER','TRIAGE','REVIEW','ADJUDICATE','PRECISION','GAP_PLAN','ADAPT']}
    from prompt_store import paragraph_example, structured_prompt
    prompts.update(
        D=fingerprint(kg_native_qwen.SYSTEM + topdown_paragraphs.PARAGRAPH_INSTRUCTIONS + paragraph_example()),
        content_roles=fingerprint([paper_content_roles.SYSTEM, paper_content_roles.SELECT, structured_prompt("paper_roles_and_selection")]),
        paper_relations=fingerprint([structured_prompt("paper_relations"), paper_claim_relations.FINAL]),
        paper_support=fingerprint(paper_support.SYSTEM),
        bookshelf_questions=fingerprint(structured_prompt("paper_needs")),
        bookshelf_evidence=fingerprint(structured_prompt("book_evidence")),
    )
    root=Path(__file__).parent
    code={name:digest(root/name) for name in ['prompt_store.py','prompt_texts.json','book_background.py','book_relevance.py','book_palette.py','compare_textbooks.py','learning_library.py','kg_native_identity.py','proposition_pipeline.py','pdf_blocks.py','atomic_claims.py','topdown_paragraphs.py','extraction_validation.py','extraction_recovery.py','native_extraction.py','paper_content_roles.py','paper_claim_relations.py','paper_support.py','table_passages.py','textbook_catalog.py','execution_protocol.py','reading_prompts.py','paper_structure.py','kg_native_qwen.py','kg_native_demo_build.py','native_document_pipeline.py','prepared_background.py','reading_foundations.py','background_explanation_precision.py','textbook_requirement_retrieval.py']}
    snapshot=run/'analysis/code_snapshots'/fingerprint(code)
    snapshot.mkdir(parents=True,exist_ok=True)
    for name in code:(snapshot/name).write_bytes((root/name).read_bytes())
    value=dict(version=VERSION,started_at=time.time(),model=model,endpoint_fingerprint=fingerprint(os.environ.get('OPENAI_BASE_URL','')),temperature=0,thinking_mode=thinking,thinking_modes=dict(paper_extraction=thinking,textbook_review='disabled',paper_role_review='disabled'),cache_policy=cache_policy,prompt_policy=reading_prompts.POLICY_VERSION,prompt_hashes=prompts,prompt_bundle_sha256=fingerprint(prompts),code_sha256=code,code_snapshot=str(snapshot.relative_to(run)),manual_structure_overrides=False,case_specific_aliases=False,case_specific_prompt_rules=False,source_sha256={name:digest(run/'inputs'/name) for name in ['paper.pdf','textbook.pdf'] if (run/'inputs'/name).is_file()})
    path=run/'analysis/execution_protocol.json'
    if path.is_file():atomic_json(run/'analysis/prior_protocols'/(str(time.time_ns())+'.json'),json.loads(path.read_text()))
    atomic_json(path,value);return value

def request_metadata(folder,model,messages,max_tokens,thinking):
    protocol=protocol_for(folder)
    return dict(model=model,prompt_sha256=fingerprint(messages[0]['content']),request_sha256=fingerprint(messages),temperature=0,max_tokens=max_tokens,thinking_mode=thinking,cache_policy=protocol.get('cache_policy','exact'),execution_prompt_bundle_sha256=protocol.get('prompt_bundle_sha256'),created_at=time.time())
