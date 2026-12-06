"""Prepare cited source PDFs and run the same native pipeline for three real cases."""
import argparse
import json
import os
from pathlib import Path
import shutil
import time

import fitz
import requests

from kg_bundle import digest
from stable_qwen import atomic_json

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/readiness_demo_cases_v2.json"
RUN_ROOT = ROOT / "outputs/readiness_demo_20261206/web_fixture"
SOURCE_ROOT = ROOT / "data/cross_domain_textbook_cases"


def download(url, path):
    path = Path(path)
    if path.is_file():
        with fitz.open(path) as pdf:
            if not len(pdf):raise ValueError("Empty source PDF")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".download")
    with requests.get(url, timeout=(30,180), stream=True) as response:
        response.raise_for_status()
        with part.open("wb") as handle:
            for chunk in response.iter_content(1024*1024):handle.write(chunk)
    if not part.read_bytes().startswith(b"%PDF-"):raise ValueError("Source is not a PDF")
    with fitz.open(part) as pdf:
        if not len(pdf):raise ValueError("Empty source PDF")
    part.replace(path)


def prepare(case):
    source = SOURCE_ROOT / case["id"]
    source.mkdir(parents=True, exist_ok=True)
    paper, book = source / "paper.pdf", source / "textbook.pdf"
    if not paper.exists():
        if case.get("requires_local_paper"):
            raise ValueError("Place a lawfully obtained paper PDF at "+str(paper)+"; see docs/demo-cases.md")
        download(case["paper_url"],paper)
    if not book.exists():
        shared = next((p for p in SOURCE_ROOT.glob("*/sources.json")
                       if json.loads(p.read_text(encoding="utf-8")).get("case",{}).get("textbook_slug")==case["textbook_slug"]
                       and (p.parent/"textbook.pdf").is_file()), None)
        if shared:
            shutil.copy2(shared.parent/"textbook.pdf",book)
            textbook = json.loads(shared.read_text(encoding="utf-8"))["textbook"]
        else:
            response=requests.get("https://openstax.org/apps/cms/api/v2/pages/",params={"type":"books.Book","slug":case["textbook_slug"],"fields":"*"},timeout=60)
            response.raise_for_status();items=response.json().get("items",[])
            if len(items)!=1:raise ValueError("Ambiguous official textbook source")
            metadata=items[0];download(metadata["pdf_url"],book)
            textbook=dict(title=metadata["title"],pdf_url=metadata["pdf_url"],publisher_url="https://openstax.org/details/books/"+case["textbook_slug"])
    else:
        prior=source/"sources.json"
        textbook=json.loads(prior.read_text(encoding="utf-8"))["textbook"] if prior.is_file() else dict(title=case["textbook_title"])
    with fitz.open(paper) as pdf:
        paper_info=dict(url=case["paper_url"],pages=len(pdf),sha256=digest(paper),first_page_excerpt=pdf[0].get_text()[:700])
    with fitz.open(book) as pdf:
        textbook=dict(textbook,pages=len(pdf),sha256=digest(book),toc_entries=len(pdf.get_toc()))
    provenance=dict(case=case,paper=paper_info,textbook=textbook,rights="Local analysis inputs; PDFs are not public repository deliverables")
    atomic_json(source/"sources.json",provenance)
    return source,provenance


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-only",action="store_true")
    parser.add_argument("--resume",action="store_true",help="Explicitly resume preserved incomplete runs using validated successful D responses")
    parser.add_argument("--case",choices=[c["id"] for c in json.loads(CONFIG.read_text(encoding="utf-8"))["cases"]])
    args=parser.parse_args()
    os.environ["GRAPHANCHOR_QWEN_THINKING"]="disabled"
    cases=json.loads(CONFIG.read_text(encoding="utf-8"))["cases"]
    if args.case:cases=[c for c in cases if c["id"]==args.case]
    queue=[];started=time.perf_counter()
    def save():atomic_json(RUN_ROOT.parent/("sources_status.json" if args.prepare_only else "queue_status.json"),dict(pid=os.getpid(),seconds=round(time.perf_counter()-started,2),cases=queue))
    for case in cases:
        state=dict(case=case["id"],run_id=case["run_id"],status="preparing");queue.append(state);save()
        try:
            source,provenance=prepare(case)
            if args.prepare_only:
                state.update(status="sources_ready",paper_pages=provenance["paper"]["pages"],textbook_pages=provenance["textbook"]["pages"])
                save();print(json.dumps(state),flush=True);continue
            run=RUN_ROOT/case["run_id"]
            if run.exists():
                status=run/"analysis/pipeline_status.json"
                flow=run/'analysis/document_flow/progress.json'
                if status.is_file() and json.loads(status.read_text(encoding="utf-8")).get("status")=="complete" and flow.is_file() and json.loads(flow.read_text(encoding='utf-8')).get('status')=='complete':
                    state["status"]="complete_existing";save();continue
                if not args.resume:raise ValueError("Incomplete run preserved; resume its recorded stage explicitly")
            else:
                (run/"inputs").mkdir(parents=True)
                for name in ("paper","textbook"):shutil.copy2(source/(name+".pdf"),run/"inputs"/(name+".pdf"))
                atomic_json(run/"job.json",dict(run_id=case["run_id"],status="queued",paper_name=case["paper_title"],textbook_name=case["textbook_title"]))
                atomic_json(run/"source_provenance.json",provenance)
            state["status"]="analyzing";save()
            from native_document_pipeline import pipeline
            pipeline(argparse.Namespace(output_dir=run/"analysis",paper=run/"inputs/paper.pdf",textbook=run/"inputs/textbook.pdf",resume=args.resume and (run/"analysis/bundle/run_manifest.json").is_file()))
            flow=json.loads((run/'analysis/document_flow/progress.json').read_text(encoding='utf-8'))
            state.update(status="complete" if flow['status']=='complete' else 'partial',url="http://127.0.0.1:8765/kg?run="+case["run_id"])
        except Exception as exc:
            state.update(status="failed",error_type=type(exc).__name__)
        save();print(json.dumps(state,ensure_ascii=False),flush=True)
    if any(c["status"] in {"failed","partial"} for c in queue):raise SystemExit(1)


if __name__=="__main__":main()
