"""Local upload/status/view API over the real PDF pipeline; no canned graph results."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import json
import shutil
import threading
import uuid
from pathlib import Path

from kg_bundle import FILES, concept_detail, digest, select_view, storage_schema, validate_bundle, write_json
from demo_runtime import ROOT, add_run_arguments, pipeline
from learning_layers import (TABLES as LEARNING_FILES, build_layers, learning_summary, objective_detail)


def create_app(run_root=None, options=None):
    from fastapi import FastAPI, HTTPException, UploadFile, File, Form
    from fastapi.responses import FileResponse, HTMLResponse, Response, RedirectResponse
    from fastapi.staticfiles import StaticFiles
    from starlette.concurrency import run_in_threadpool
    # FastAPI resolves annotations in module globals.
    globals()["UploadFile"] = UploadFile
    root = Path(run_root or ROOT/"outputs/demo_api_runs").resolve()
    root.mkdir(parents=True,exist_ok=True)
    defaults = argparse.ArgumentParser()
    add_run_arguments(defaults)
    settings = vars(defaults.parse_args(["--textbook","unused","--paper","unused","--output-dir","unused"]))
    settings.update(options or {})
    if "thinking_mode" in settings:
        import os
        os.environ["GRAPHANCHOR_QWEN_THINKING"]=settings["thinking_mode"]
    from priority_work import PriorityWorkPool,scope_steps
    pool = PriorityWorkPool()
    states, learning_states, proposition_states, semantic_states, event_states, relation_states, lock = {}, {}, {}, {}, {}, {}, threading.Lock()
    from learning_library import LearningLibrary,describe_sources,source_book
    library=LearningLibrary(root)
    reading_states={}
    readiness_states={}
    question_slot=threading.Semaphore(1)
    @asynccontextmanager
    async def lifespan(app):
        yield
        pool.shutdown(wait=False,cancel_futures=True)
    app = FastAPI(title="GraphANCHOR typed KG pipeline",version="1.0",lifespan=lifespan)
    app.state.executor = pool
    frontend = ROOT/"web/demo"
    app.mount("/assets", StaticFiles(directory=frontend), name="assets")

    @app.get("/", include_in_schema=False)
    def frontend_page():
        return RedirectResponse("/kg")

    @app.get("/kg", include_in_schema=False, response_class=HTMLResponse)
    def focused_frontend_page():
        # Share the real upload/graph engine without changing the original demo.
        page = (frontend/"index.html").read_text(encoding="utf-8")
        page = page.replace("</head>", '<link rel="stylesheet" href="/assets/kg-focus.css">\n'
                            '<script defer src="/assets/kg-focus.js"></script>\n'
                            '<link rel="stylesheet" href="/assets/propositions.css">\n'
                            '<script defer src="/assets/propositions.js"></script>\n'
                            '<script defer src="/assets/vendor/dagre.min.js"></script>\n'
                            '<script defer src="/assets/graph-viewport.js"></script>\n'
                            '<link rel="stylesheet" href="/assets/event-kg.css">\n'
                            '<script defer src="/assets/event-kg.js"></script>\n'
                            '<script defer src="/assets/event-concepts.js"></script>\n'
                            '<script defer src="/assets/focused-relations.js"></script>\n'
                            '<script defer src="/assets/background-requirements.js"></script>\n'
                            '<link rel="stylesheet" href="/assets/reading-comparison.css">\n'
                            '<script defer src="/assets/source-proposition-comparison.js"></script>\n'
                            '<script defer src="/assets/knowledge-set-overview.js"></script>\n'
                            '<script defer src="/assets/source-graph-overlay.js"></script>\n'
                            '<script defer src="/assets/inline-source-pdfs.js"></script>\n'
                            '<script defer src="/assets/source-pdf.js"></script>\n'
                            '<script defer src="/assets/reading-scope.js"></script>\n</head>')
        page=page.replace('</head>','<link rel="stylesheet" href="/assets/reading-workspace.css">\n<script defer src="/assets/reading-workspace.js"></script>\n<script defer src="/assets/reading-interactions.js"></script>\n<link rel="stylesheet" href="/assets/textbook-map.css">\n<script defer src="/assets/textbook-map.js"></script>\n</head>')
        page=page.replace('</head>','<link rel="stylesheet" href="/assets/paper-readiness.css">\n<script defer src="/assets/paper-readiness-map.js"></script>\n<script defer src="/assets/paper-readiness.js"></script>\n<script defer src="/assets/paper-relations.js"></script>\n<script defer src="/assets/reading-map-navigation.js"></script>\n</head>')
        page=page.replace('</head>','<link rel="stylesheet" href="/assets/learning-library.css">\n<script defer src="/assets/learning-library.js"></script>\n</head>')
        page=page.replace('</head>','<link rel="stylesheet" href="/assets/reading-polish.css">\n<script defer src="/assets/reading-polish.js"></script>\n</head>')
        return HTMLResponse(page.replace("<body>", '<body class="kg-focus">'))

    @app.get("/api/runs")
    def list_runs():
        result = []
        for folder in root.iterdir():
            if not (folder/"job.json").is_file(): continue
            try:
                job = json.loads((folder/"job.json").read_text(encoding="utf-8"))
                current = status(folder.name)
                result.append(dict(run_id=folder.name, textbook_name=job.get("textbook_name","Textbook.pdf"),
                    paper_name=job.get("paper_name","Paper.pdf"), status=current["status"],
                    created_at=folder.stat().st_ctime))
            except (ValueError, KeyError, OSError, HTTPException):
                continue
        return dict(runs=sorted(result,key=lambda r:r["created_at"],reverse=True))

    @app.get("/api/library/books")
    def library_list(include_archived:bool=False):return dict(books=library.list(include_archived))

    @app.post("/api/library/books",status_code=201)
    async def library_register(pdf:UploadFile=File(...),title:str=Form(""),course:str=Form("")):
        if not pdf.filename or Path(pdf.filename).suffix.lower()!=".pdf":raise HTTPException(422,"PDF 교재를 선택해 주세요.")
        library.root.mkdir(parents=True,exist_ok=True)
        temporary=library.root/("upload_"+uuid.uuid4().hex+".pdf")
        try:
            size=0
            with temporary.open('wb') as handle:
                while chunk:=await pdf.read(1024*1024):
                    size+=len(chunk)
                    if size>256*1024*1024:raise HTTPException(413,"PDF exceeds 256 MiB")
                    handle.write(chunk)
            try:return await run_in_threadpool(library.register,temporary,pdf.filename,title,course)
            except (ValueError,RuntimeError) as exc:raise HTTPException(422,"읽을 수 있는 PDF 교재를 선택해 주세요.") from exc
        finally:temporary.unlink(missing_ok=True)

    @app.post("/api/library/books/{book_id}")
    async def library_update(book_id:str,title:str=Form(...),course:str=Form(""),archived:bool=Form(None)):
        try:return library.update(book_id,title,course,archived)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc

    @app.post("/api/library/relevance")
    async def library_relevance(paper:UploadFile=File(...),library_books:str=Form(...)):
        try:
            ids=json.loads(library_books)
            if not isinstance(ids,list) or not ids or any(not isinstance(i,str) for i in ids):raise ValueError()
            for identifier in ids:library.get(identifier)
        except (ValueError,TypeError):raise HTTPException(422,"사용할 교재를 선택해 주세요.")
        identifier=uuid.uuid4().hex;folder=root/'_preflight'/identifier;folder.mkdir(parents=True)
        pdf=folder/'paper.pdf';size=0
        try:
            with pdf.open('wb') as handle:
                while chunk:=await paper.read(1024*1024):
                    size+=len(chunk)
                    if size>256*1024*1024:raise HTTPException(413,"PDF exceeds 256 MiB")
                    handle.write(chunk)
            import fitz
            with fitz.open(pdf) as doc:
                if not doc.is_pdf or doc.needs_pass or not len(doc):raise ValueError('Unreadable PDF')
            from book_relevance import inspect
            value=await run_in_threadpool(inspect,library,pdf,ids)
            value['preflight_id']=identifier;write_json(folder/'report.json',value)
            return value
        except (ValueError,RuntimeError) as exc:
            shutil.rmtree(folder)
            raise HTTPException(422,'읽을 수 있는 논문 PDF를 선택해 주세요.') from exc
        except Exception:
            shutil.rmtree(folder)
            raise

    @app.get("/api/library/books/{book_id}/pdf")
    def library_pdf(book_id:str):
        try:return FileResponse(library.pdf(book_id),media_type='application/pdf',filename=library.get(book_id)['filename'],content_disposition_type='inline')
        except ValueError as exc:raise HTTPException(404,"Unknown textbook") from exc

    @app.get("/api/library/books/{book_id}/cover")
    def library_cover(book_id:str):
        try:path=library.pdf(book_id)
        except ValueError as exc:raise HTTPException(404,"Unknown textbook") from exc
        import fitz
        with fitz.open(path) as document:
            image=document[0].get_pixmap(matrix=fitz.Matrix(.4,.4),alpha=False).tobytes('png')
        return Response(image,media_type='image/png',headers={'Cache-Control':'private, max-age=86400'})

    @app.get("/api/runs/{run_id}/library")
    def run_library(run_id:str):
        run=job_folder(run_id);path=run/'inputs/textbook_sources.json'
        if path.is_file():
            value=json.loads(path.read_text())
            for book in value['books']:
                try:current=library.get(book['id']);book.update(title=current['title'],course=current['course'],color=current.get('color'),color_origin=current.get('color_origin'))
                except ValueError:pass
            hint=run/'inputs/book_relevance.json';review=run/'analysis/independent_background/report.json'
            from prepared_background import read_prepared
            reviewed=read_prepared(run) if review.is_file() else {}
            return dict(value,registered=True,preflight=json.loads(hint.read_text()).get('books',[]) if hint.is_file() else [],book_states=reviewed.get('book_states',[]))
        return dict(books=[],registered=False,legacy_textbook=(run/'inputs/textbook.pdf').is_file())

    @app.post("/api/runs/{run_id}/library",status_code=201)
    def import_run_book(run_id:str):
        run=job_folder(run_id);pdf=run/'inputs/textbook.pdf';binding=run/'inputs/textbook_sources.json'
        if binding.is_file():return dict(books=json.loads(binding.read_text())['books'])
        if not pdf.is_file():raise HTTPException(404,"이 논문에는 연결된 교재가 없습니다.")
        job=json.loads((run/'job.json').read_text());book=library.register(pdf,job.get('textbook_name','Textbook.pdf'),job.get('textbook_name','').removesuffix('.pdf'))
        atomic=dict(version=1,books=[dict(book,offset=0)],textbook_sha256=digest(pdf))
        from stable_qwen import atomic_json
        atomic_json(binding,atomic)
        return dict(books=atomic['books'])

    @app.post("/api/runs/{run_id}/read-with-library",status_code=202)
    def read_with_library(run_id:str):
        original=job_folder(run_id);books=library.list()
        if not books:raise HTTPException(422,"배운 교재를 먼저 추가해 주세요.")
        binding=original/'inputs/textbook_sources.json'
        if binding.is_file() and [b['id'] for b in json.loads(binding.read_text())['books']]==[b['id'] for b in books]:
            return dict(run_id=run_id,cached=True,status=status(run_id)['status'])
        if settings.get('proposition_provider')=='topdown' and settings.get('event_provider')=='qwen' and not llm_available():raise HTTPException(422,"분석 서버 연결을 확인해 주세요.")
        paper=original/'inputs/paper.pdf'
        if not paper.is_file():raise HTTPException(404,"논문 원문을 찾을 수 없습니다.")
        identifier=str(uuid.uuid4());folder=root/identifier;(folder/'inputs').mkdir(parents=True)
        try:
            shutil.copy2(paper,folder/'inputs/paper.pdf');snapshot=library.compose(folder,[b['id'] for b in books])
            job=json.loads((original/'job.json').read_text())
            write_json(folder/'job.json',dict(run_id=identifier,status='queued',paper_name=job.get('paper_name','Paper.pdf'),textbook_name=' · '.join(b['title'] for b in snapshot),library_book_ids=[b['id'] for b in snapshot],previous_run=run_id))
            config=dict(settings,textbook=folder/'inputs/textbook.pdf',paper=folder/'inputs/paper.pdf',output_dir=folder/'analysis',seed_limit=job.get('seed_limit',5),scope_units=job.get('scope_units',20),knowledge_provider='extractive',catalog=None)
            config['native_document']=config.get('proposition_provider')=='topdown' and config.get('event_provider')=='qwen'
            config['defer_events']=config.get('event_provider','qwen')=='qwen' and not config['native_document']
            with lock:states[identifier]=dict(status='queued')
            pool.submit(execute,identifier,folder,config)
        except Exception:
            shutil.rmtree(folder);raise
        return dict(run_id=identifier,status='queued',cached=False)

    @app.get("/api/schema")
    def schema(): return storage_schema()

    loaded_source_hash=digest(Path(__file__))
    @app.get("/api/runtime")
    def runtime():
        import os
        return dict(pid=os.getpid(),run_root=str(root),
            proposition_provider=settings.get("proposition_provider"),
            event_provider=settings.get("event_provider"),semantic_provider=settings.get("semantic_provider"),
            thinking_mode=settings.get("thinking_mode","server_default"),
            loaded_source_hash=loaded_source_hash,disk_source_hash=digest(Path(__file__)),
            restart_required=loaded_source_hash!=digest(Path(__file__)))

    def job_folder(run_id):
        try:
            if str(uuid.UUID(run_id)) != run_id: raise ValueError()
        except ValueError:
            raise HTTPException(404,"Unknown run")
        folder = root/run_id
        if not folder.is_dir(): raise HTTPException(404,"Unknown run")
        return folder

    def execute(run_id,folder,config):
        with lock: states[run_id] = {"status":"running"}
        try:
            pipeline(argparse.Namespace(**config))
            with lock: states[run_id] = {"status":"complete"}
            if config.get("defer_events") and (folder/"analysis/propositions/manifest.json").is_file():
                generate_event_graph(run_id)
        except Exception as exc:
            with lock: states[run_id] = {"status":"failed","error":str(exc)}

    @app.post("/api/runs",status_code=202)
    async def upload(paper: UploadFile=File(...), textbook: UploadFile=File(None),
                     seed_limit:int=Form(5),scope_units:int=Form(20),knowledge_provider:str=Form("extractive"),library_books:str=Form(None),preflight_id:str=Form(None)):
        if not 0 <= seed_limit <= 1000 or not 1 <= scope_units <= 500:
            raise HTTPException(422,"Invalid seed/scope budget")
        if knowledge_provider not in {"extractive","llm"}: raise HTTPException(422,"Unknown learning provider")
        if knowledge_provider=="llm" and not llm_available(): raise HTTPException(422,"LLM connection is not configured")
        if settings.get("proposition_provider")=="topdown" and settings.get("event_provider")=="qwen" and not llm_available():
            raise HTTPException(422,"Qwen 연결을 설정한 뒤 논문 전체 분석을 시작해 주세요.")
        selected_books=None
        if library_books is not None:
            try:
                selected_books=json.loads(library_books)
                if not isinstance(selected_books,list) or not selected_books or any(not isinstance(i,str) for i in selected_books):raise ValueError()
                if textbook is not None:raise ValueError()
                for identifier in selected_books:library.get(identifier)
            except (ValueError,TypeError):raise HTTPException(422,"책장에서 사용할 교재를 선택해 주세요.")
        run_id = str(uuid.uuid4())
        folder = root/run_id
        folder.mkdir()
        incoming = folder/"inputs"
        incoming.mkdir()
        try:
            for name,source in (("textbook",textbook),("paper",paper)):
                if source is None: continue
                if not source.filename or Path(source.filename).suffix.lower() != ".pdf":
                    raise HTTPException(422,"Both uploads must be PDF files")
                target = incoming/(name+".pdf")
                count = 0
                with target.open("wb") as handle:
                    while chunk := await source.read(1024*1024):
                        count += len(chunk)
                        if count > 256*1024*1024: raise HTTPException(413,"PDF exceeds 256 MiB")
                        handle.write(chunk)
                with target.open("rb") as handle:
                    if handle.read(5) != b"%PDF-": raise HTTPException(422,"Invalid PDF signature")
        except Exception:
            # Only the newly created, fixed UUID job directory is removed.
            shutil.rmtree(folder)
            raise
        if selected_books:
            try:book_snapshot=await run_in_threadpool(library.compose,folder,selected_books)
            except Exception:
                shutil.rmtree(folder);raise
        if selected_books:
            # The saved hint is bound to the exact uploaded paper and chosen books.
            from book_relevance import inspect
            hint=None
            if preflight_id and len(preflight_id)==32 and all(c in '0123456789abcdef' for c in preflight_id):
                path=root/'_preflight'/preflight_id/'report.json'
                if path.is_file():
                    saved=json.loads(path.read_text())
                    if saved.get('paper_sha256')==digest(incoming/'paper.pdf') and set(selected_books)<={b['book_id'] for b in saved.get('books',[])}:
                        hint=dict(saved,books=[b for b in saved['books'] if b['book_id'] in selected_books])
            if hint is None:hint=await run_in_threadpool(inspect,library,incoming/'paper.pdf',selected_books)
            write_json(folder/'inputs/book_relevance.json',hint)
        textbook_present=bool(textbook or selected_books)
        config = dict(settings,textbook=incoming/"textbook.pdf" if textbook_present else None,paper=incoming/"paper.pdf",
                      output_dir=folder/"analysis",seed_limit=seed_limit,scope_units=scope_units,knowledge_provider=knowledge_provider)
        config["native_document"]=config.get("proposition_provider")=="topdown" and config.get("event_provider")=="qwen"
        config["defer_events"]=config.get("event_provider","qwen")=="qwen" and not config["native_document"]
        # A configured catalog is an optimization for a matching textbook, never reused across other PDFs.
        if config.get("catalog") and textbook_present:
            c = Path(config["catalog"])
            expected = json.loads((c/"catalog_manifest.json").read_text(encoding="utf-8"))["pdf_sha256"]
            if await run_in_threadpool(digest,config["textbook"]) != expected: config["catalog"] = None
        with lock: states[run_id] = {"status":"queued"}
        write_json(folder/"job.json",dict(run_id=run_id,status="queued",seed_limit=seed_limit,scope_units=scope_units,
            textbook_name=" · ".join(b['title'] for b in book_snapshot) if selected_books else Path(textbook.filename.replace("\\","/")).name if textbook else "교과서 미제공",
            library_book_ids=selected_books or [],
            paper_name=Path(paper.filename.replace("\\","/")).name))
        pool.submit(execute,run_id,folder,config)
        return dict(run_id=run_id,status="queued",status_url=f"/api/runs/{run_id}")

    @app.get("/api/runs/{run_id}")
    def status(run_id:str):
        folder = job_folder(run_id)
        status_file = folder/"analysis/pipeline_status.json"
        if status_file.exists():
            saved = json.loads(status_file.read_text(encoding="utf-8"))
            event_progress=folder/"analysis/event_progress.json"
            if saved.get("stage") in {"event_graph","fresh_paper_D","failed"} and event_progress.is_file():
                try:saved["analysis_progress"]=json.loads(event_progress.read_text(encoding="utf-8"))
                except (OSError,ValueError):pass
            if saved.get("stage")=="document_flow":
                progress=folder/"analysis/document_flow/progress.json"
                if progress.is_file():
                    detail=json.loads(progress.read_text(encoding="utf-8"))
                    saved["analysis_progress"]=dict(detail,done=detail.get("summarized",0),total=detail.get("paragraphs",0))
            if saved.get("stage") in {"paper_inference","base_inference"}:
                source=saved["stage"].split("_")[0]
                progress=folder/"analysis/work"/(source+"_predictions")/"inference_progress.json"
                if progress.is_file():
                    try: saved["inference_progress"]=json.loads(progress.read_text(encoding="utf-8"))
                    except (ValueError,OSError): pass
            with lock: active = run_id in states
            worker_pid=saved.get("external_worker_pid")
            if not active and not worker_pid and saved.get('status')=='running':
                queue=root.parent/'queue_status.json'
                if queue.is_file():
                    try:
                        queued=json.loads(queue.read_text(encoding='utf-8'))
                        if any(c.get('run_id')==run_id and c.get('status')=='analyzing' for c in queued.get('cases',[])):
                            worker_pid=queued.get('pid')
                    except (OSError,ValueError):pass
            if not active and isinstance(worker_pid,int) and worker_pid>0:
                import ctypes
                import os
                pid=worker_pid
                if os.name=="nt":
                    kernel=ctypes.windll.kernel32
                    handle=kernel.OpenProcess(0x1000,False,pid)
                    if handle:
                        code=ctypes.c_ulong();active=bool(kernel.GetExitCodeProcess(handle,ctypes.byref(code))) and code.value==259
                        kernel.CloseHandle(handle)
                else:
                    try:os.kill(pid,0);active=True
                    except ProcessLookupError:active=False
                    except PermissionError:active=True
            if saved["status"] == "running" and not active:
                saved.update(status="interrupted",error="Server restarted during generation")
            return dict(run_id=run_id,**saved)
        with lock: current = states.get(run_id)
        return dict(run_id=run_id,**(current or {"status":"interrupted","error":"Server restarted before persisted pipeline status"}))

    def bundle_folder(run_id):
        folder = job_folder(run_id)
        status_file = folder/"analysis/pipeline_status.json"
        if not status_file.exists() or json.loads(status_file.read_text(encoding="utf-8"))["status"] != "complete":
            raise HTTPException(409,"KG generation is not complete")
        return folder/"analysis/bundle"

    @app.get("/api/runs/{run_id}/view")
    def view(run_id:str,mode:str="integrated",purpose:str="overview",limit:int=20,min_score:float=0,
             target:str=None,depth:int=2,ontology:str="",relations:str="",objective:str=None):
        try:
            if objective and not learning_folder(run_id).is_dir(): raise HTTPException(409,"Learning analysis is not complete")
            focus=objective_detail(bundle_folder(run_id),learning_folder(run_id),objective)["concept_ids"] if objective else None
            return select_view(bundle_folder(run_id),mode,purpose,limit,min_score,target,depth,
                               ontology.split(",") if ontology else None,relations.split(",") if relations else None,focus,
                               learning_folder(run_id) if learning_folder(run_id).is_dir() else None)
        except ValueError as exc: raise HTTPException(422,str(exc))

    def llm_available():
        import os
        return bool((os.environ.get("GRAPHANCHOR_LLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL")) and
                    (settings.get("knowledge_model") or os.environ.get("GRAPHANCHOR_LLM_MODEL") or os.environ.get("OPENAI_MODEL")))

    @app.get("/api/runs/{run_id}/paper-readiness")
    def paper_readiness(run_id:str):
        from paper_readiness import snapshot
        run=job_folder(run_id)
        try:
            value=snapshot(run)
        except (ValueError,OSError,KeyError) as exc:
            raise HTTPException(409,"논문 원문과 분석 결과의 대응을 확인할 수 없습니다. 원본 PDF와 실행 폴더를 확인해 주세요.") from exc
        with lock:active=readiness_states.get(run_id)
        progress=run/"analysis/document_flow/progress.json"
        saved_job=json.loads(progress.read_text(encoding="utf-8")) if progress.is_file() else dict(status="not_generated")
        value["job"]=dict(saved_job,**active) if active else saved_job
        if not active and value["job"].get("status") in {"queued","running"}:
            value["job"]=dict(status="interrupted")
        value["llm_available"]=llm_available()
        unavailable=run/"analysis/document_background/unavailable.json"
        value["background_analysis"]=json.loads(unavailable.read_text(encoding="utf-8")) if unavailable.is_file() else None
        return describe_sources(run,value)

    @app.post("/api/runs/{run_id}/paper-readiness",status_code=202)
    def generate_paper_readiness(run_id:str):
        from document_flow import execute as build_flow
        from paper_readiness import inventory
        if not llm_available():raise HTTPException(422,"Qwen 연결을 설정한 뒤 논문 흐름을 분석해 주세요.")
        run=job_folder(run_id)
        try:inventory(run)
        except (ValueError,OSError,KeyError) as exc:raise HTTPException(409,"원문과 분석 결과를 먼저 확인해 주세요.") from exc
        with lock:
            if run_id in readiness_states:return dict(readiness_states[run_id])
            if any(jobs.get(run_id,{}).get("status") in {"queued","running"} for jobs in (states,event_states,relation_states,reading_states,proposition_states)):
                raise HTTPException(409,"이 논문의 다른 분석이 진행 중입니다.")
            readiness_states[run_id]=dict(status="queued")
        def work():
            try:
                with lock:readiness_states[run_id]=dict(status="running")
                build_flow(run)
            except Exception as exc:
                from stable_qwen import atomic_json
                atomic_json(run/"analysis/document_flow/progress.json",dict(status="failed",error_type=type(exc).__name__))
            finally:
                with lock:readiness_states.pop(run_id,None)
        pool.submit(work)
        return dict(status="queued")

    def learning_folder(run_id):
        analysis=job_folder(run_id)/"analysis"
        pointer=analysis/"learning_current.json"
        if not pointer.exists(): return analysis/"analysis_layers"
        relative=json.loads(pointer.read_text(encoding="utf-8"))["directory"]
        folder=(analysis/relative).resolve()
        if not folder.is_relative_to(analysis.resolve()): raise HTTPException(409,"Invalid learning revision path")
        return folder

    @app.get("/api/learning-capabilities")
    def learning_capabilities():
        return dict(providers=["extractive","llm"] if llm_available() else ["extractive"],llm_configured=llm_available())

    @app.get("/api/runs/{run_id}/learning")
    def learning_status(run_id:str):
        bundle=bundle_folder(run_id)
        analysis=job_folder(run_id)/"analysis"
        saved=analysis/"learning_status.json"
        # A poll may race with a Windows file handle opened by the worker.
        # While active, return its in-memory snapshot, not a partially written file.
        with lock:
            if run_id in learning_states: return dict(learning_states[run_id])
        folder=learning_folder(run_id)
        if saved.exists():
            current=json.loads(saved.read_text(encoding="utf-8"))
            if current["status"]=="failed": return dict(current,previous_available=folder.exists())
        if (folder/"learning_manifest.json").is_file():
            try: return learning_summary(bundle,folder)
            except ValueError as exc: raise HTTPException(409,str(exc))
        if saved.exists():
            value=json.loads(saved.read_text(encoding="utf-8"))
            with lock: active=run_id in learning_states
            if value["status"] in {"queued","running"} and not active: value.update(status="interrupted",error="Server restarted during learning analysis")
            return value
        return dict(status="not_generated")

    @app.post("/api/runs/{run_id}/learning",status_code=202)
    def generate_learning(run_id:str,provider:str="extractive",force:bool=False):
        bundle=bundle_folder(run_id);analysis=job_folder(run_id)/"analysis"
        if provider not in {"extractive","llm"}: raise HTTPException(422,"Unknown learning provider")
        if provider=="llm" and not llm_available(): raise HTTPException(422,"LLM connection is not configured")
        with lock:
            if run_id in learning_states: return dict(status="running")
            if learning_folder(run_id).exists() and not force: return dict(status="complete")
            learning_states[run_id]=dict(status="queued",provider=provider)
        write_json(analysis/"learning_status.json",dict(status="queued",provider=provider))
        def work():
            try:
                with lock: learning_states[run_id]=dict(status="running",provider=provider)
                write_json(analysis/"learning_status.json",dict(status="running",provider=provider))
                relative="learning_revisions/"+str(uuid.uuid4())
                build_layers(bundle,analysis/relative,provider,settings.get("knowledge_model"))
                from knowledge_composition import persist_composition
                persist_composition(bundle,analysis/relative/"knowledge_composition",analysis/relative)
                write_json(analysis/"learning_current.json",dict(directory=relative))
                write_json(analysis/"learning_status.json",dict(status="complete",provider=provider))
            except Exception as exc:
                write_json(analysis/"learning_status.json",dict(status="failed",error=str(exc),provider=provider))
            finally:
                with lock: learning_states.pop(run_id,None)
        pool.submit(work)
        return dict(status="queued")

    @app.get("/api/runs/{run_id}/learning/objectives/{objective_id}")
    def learning_objective(run_id:str,objective_id:str):
        bundle=bundle_folder(run_id);folder=learning_folder(run_id)
        if not folder.is_dir(): raise HTTPException(409,"Learning analysis is not complete")
        try: return objective_detail(bundle,folder,objective_id)
        except ValueError as exc: raise HTTPException(422,str(exc))

    @app.get("/api/runs/{run_id}/learning/files/{filename}")
    def learning_artifact(run_id:str,filename:str):
        if filename not in set(LEARNING_FILES)|{"learning_manifest.json"}: raise HTTPException(404,"Unknown learning artifact")
        bundle=bundle_folder(run_id);folder=learning_folder(run_id)
        if not folder.is_dir(): raise HTTPException(409,"Learning analysis is not complete")
        from learning_layers import validate_layers
        try: validate_layers(bundle,folder)
        except ValueError as exc: raise HTTPException(409,str(exc))
        return FileResponse(folder/filename,filename=filename)

    @app.get("/api/runs/{run_id}/files/{filename}")
    def artifact(run_id:str,filename:str):
        if filename not in set(FILES) | {"run_manifest.json"}: raise HTTPException(404,"Unknown artifact")
        folder = bundle_folder(run_id)
        validate_bundle(folder)
        return FileResponse(folder/filename,filename=filename)

    @app.get("/api/runs/{run_id}/evidence/{subject_id}")
    def evidence(run_id:str,subject_id:str):
        data = validate_bundle(bundle_folder(run_id))
        return dict(evidence=[r for r in data["evidence.csv"] if r["subject_id"]==subject_id])

    @app.get("/api/runs/{run_id}/concepts/{node_id}")
    def concept(run_id:str,node_id:str):
        data = validate_bundle(bundle_folder(run_id))
        try: return concept_detail(data,node_id)
        except ValueError as exc: raise HTTPException(404,str(exc))

    @app.get("/api/runs/{run_id}/comparison")
    def comparison(run_id:str):
        from knowledge_overlap import summarize_overlap
        return summarize_overlap(validate_bundle(bundle_folder(run_id)))

    def source_path(run_id, source):
        if source not in {"base", "paper"}: raise HTTPException(422,"Unknown PDF source")
        folder=job_folder(run_id)
        path=folder/"inputs"/("textbook.pdf" if source=="base" else "paper.pdf")
        if not path.is_file(): raise HTTPException(404,"Uploaded source PDF is unavailable")
        # Never serve a manifest-provided arbitrary filesystem path or symlink.
        if (not (folder/"inputs").resolve().is_relative_to(folder.resolve()) or
                not path.resolve().is_relative_to((folder/"inputs").resolve())):
            raise HTTPException(404,"Invalid source PDF path")
        return path

    @app.get("/api/runs/{run_id}/source-pdf")
    def source_pdf(run_id:str,source:str):
        return FileResponse(source_path(run_id,source),media_type="application/pdf",
            filename="textbook.pdf" if source=="base" else "paper.pdf",content_disposition_type="inline")

    @app.get("/api/runs/{run_id}/propositions/highlights")
    def proposition_highlights(run_id:str):
        from proposition_pipeline import read_result
        from proposition_highlights import rank_for_views
        try: raw=read_result(bundle_folder(run_id),proposition_folder(run_id))
        except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))
        events=None
        if (event_folder(run_id)/"manifest.json").is_file():
            from event_graph import read_events
            try: events=read_events(bundle_folder(run_id),proposition_folder(run_id),event_folder(run_id))
            except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))
        from paper_abstract import extract_abstract
        return rank_for_views(raw["propositions"],events,extract_abstract(source_path(run_id,"paper")),paper_path=source_path(run_id,"paper"))

    @app.get("/api/runs/{run_id}/source-page/image")
    def source_image(run_id:str,source:str,page:int):
        from source_pdf import render_page
        try: image=render_page(source_path(run_id,source),page)
        except (ValueError,RuntimeError) as exc: raise HTTPException(422,str(exc))
        return Response(image,media_type="image/png",headers={"Cache-Control":"private, no-store"})

    @app.get("/api/runs/{run_id}/source-page")
    def source_page(run_id:str,source:str,page:int,event_id:str="",proposition_ids:str="",knowledge_id:str=""):
        from source_pdf import page_metadata
        path=source_path(run_id,source);quote=""
        if knowledge_id:
            if event_id or proposition_ids:raise HTTPException(422,"Select one highlight reference")
            from paper_readiness import source_unit
            try: quote=source_unit(job_folder(run_id),knowledge_id,source,page)['quote']
            except KeyError as exc:raise HTTPException(404,"Unknown saved knowledge source") from exc
            except (ValueError,OSError) as exc:raise HTTPException(422,"Saved source/page could not be verified") from exc
        if event_id:
            from event_graph import read_events
            try: result=read_events(bundle_folder(run_id),proposition_folder(run_id),event_folder(run_id))
            except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))
            event=next((e for e in result["events"] if e["event_id"]==event_id),None)
            if not event: raise HTTPException(404,"Unknown event")
            if event["source"]!=source or str(event.get("pdf_page"))!=str(page):
                raise HTTPException(422,"Event source/page mismatch")
            quote=event["quote"]
        try: result=page_metadata(path,page,quote)
        except (ValueError,RuntimeError) as exc: raise HTTPException(422,str(exc))
        if proposition_ids:
            ids=proposition_ids.split(",")
            if len(ids)>30: raise HTTPException(422,"At most 30 highlights per page")
            from proposition_pipeline import read_result
            try: raw=read_result(bundle_folder(run_id),proposition_folder(run_id))
            except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))
            selected={p["proposition_id"]:p for p in raw["propositions"]}
            results=[]
            for pid in dict.fromkeys(ids):
                p=selected.get(pid)
                if not p: raise HTTPException(404,"Unknown proposition")
                if p["source"]!=source or str(p.get("pdf_page"))!=str(page):
                    raise HTTPException(422,"Proposition source/page mismatch")
                meta=page_metadata(path,page,p["quote"])
                results.append(dict(proposition_id=pid,highlights=meta["highlights"],match_status=meta["match_status"]))
            result["proposition_highlights"]=results
        return dict(result,source=source,event_id=event_id,quote=quote,textbook=source_book(job_folder(run_id),page) if source=="base" else None)

    def proposition_folder(run_id):
        analysis=job_folder(run_id)/"analysis"
        event_pointer=analysis/"events_current.json"
        if event_pointer.is_file():
            event_revision=(analysis/json.loads(event_pointer.read_text(encoding="utf-8"))["directory"]).resolve()
            if not event_revision.is_relative_to(analysis.resolve()):raise HTTPException(409,"Invalid event revision")
            claims=event_revision/"claim_propositions"
            if (claims/"manifest.json").is_file():return claims
        pointer=analysis/"propositions_current.json"
        if not pointer.exists(): return analysis/"propositions"
        folder=(analysis/json.loads(pointer.read_text(encoding="utf-8"))["directory"]).resolve()
        if not folder.is_relative_to(analysis.resolve()): raise HTTPException(409,"Invalid proposition revision")
        return folder

    @app.get("/api/runs/{run_id}/propositions")
    def propositions(run_id:str):
        from proposition_pipeline import read_result
        bundle=bundle_folder(run_id)
        with lock: current=proposition_states.get(run_id)
        if current: return dict(current)
        output=proposition_folder(run_id)
        saved=job_folder(run_id)/"analysis/propositions_status.json"
        if saved.exists():
            prior=json.loads(saved.read_text(encoding="utf-8"))
            if prior["status"]=="failed": return dict(prior,previous_available=(output/"manifest.json").is_file())
        if not (output/"manifest.json").is_file():
            value=json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else dict(status="not_generated")
            if value["status"] in {"queued","running"}: value.update(status="interrupted",error="Server restarted during proposition analysis")
            return value
        try: return dict(status="complete",**read_result(bundle,output))
        except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))

    @app.post("/api/runs/{run_id}/propositions",status_code=202)
    def generate_propositions(run_id:str,provider:str="syntax"):
        import subprocess
        bundle=bundle_folder(run_id);analysis=job_folder(run_id)/"analysis"
        if provider not in {"syntax","llm"}: raise HTTPException(422,"Unknown proposition provider")
        if provider=="llm" and not llm_available(): raise HTTPException(422,"LLM connection is not configured")
        with lock:
            if run_id in proposition_states: return dict(proposition_states[run_id])
            proposition_states[run_id]=dict(status="queued",provider=provider)
        def work():
            saved=analysis/"propositions_status.json"
            try:
                with lock: proposition_states[run_id]=dict(status="running",provider=provider)
                write_json(saved,dict(status="running",provider=provider))
                relative="proposition_revisions/"+str(uuid.uuid4())
                command=[str(settings["prepare_python"]),"-X","utf8",str(ROOT/"scripts/proposition_pipeline.py"),
                         "--bundle",str(bundle),"--output",str(analysis/relative),"--provider",provider]
                if settings.get("knowledge_model"): command += ["--model",settings["knowledge_model"]]
                with (analysis/"propositions_worker.log").open("w",encoding="utf-8") as log:
                    subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
                write_json(analysis/"propositions_current.json",dict(directory=relative))
                write_json(saved,dict(status="complete",provider=provider))
            except Exception as exc:
                message=str(exc);log=analysis/"propositions_worker.log"
                if log.is_file(): message += "\n"+log.read_text(encoding="utf-8")[-2500:]
                write_json(saved,dict(status="failed",provider=provider,error=message))
            finally:
                with lock: proposition_states.pop(run_id,None)
        pool.submit(work)
        return dict(status="queued",provider=provider)

    @app.get("/api/runs/{run_id}/propositions/context")
    def proposition_context(run_id:str,paper_id:str,base_id:str=""):
        from proposition_pipeline import context_view, read_result
        bundle=bundle_folder(run_id)
        if not (proposition_folder(run_id)/"manifest.json").is_file(): raise HTTPException(409,"Proposition analysis is not complete")
        try: return context_view(bundle,read_result(bundle,proposition_folder(run_id)),paper_id,base_id)
        except (ValueError,KeyError) as exc: raise HTTPException(422,str(exc))

    @app.get("/api/runs/{run_id}/propositions/files/{filename}")
    def proposition_artifact(run_id:str,filename:str):
        if filename not in {"manifest.json","propositions.json","alignments.json","proposition_concepts.csv","concept_edge_propositions.csv"}: raise HTTPException(404,"Unknown proposition artifact")
        from proposition_pipeline import read_result
        bundle=bundle_folder(run_id);output=proposition_folder(run_id)
        if not output.exists(): raise HTTPException(409,"Proposition analysis is not complete")
        try: read_result(bundle,output)
        except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))
        return FileResponse(output/filename,filename=filename)

    def event_folder(run_id):
        analysis=job_folder(run_id)/"analysis";pointer=analysis/"events_current.json"
        if not pointer.exists():return analysis/"events"
        folder=(analysis/json.loads(pointer.read_text(encoding="utf-8"))["directory"]).resolve()
        if not folder.is_relative_to(analysis.resolve()):raise HTTPException(409,"Invalid event revision")
        return folder

    @app.get("/api/runs/{run_id}/proposition-comparison")
    def proposition_comparison(run_id:str,limit:int=4,base_target:str="",paper_target:str="",reading:bool=False,
                               core_limit:int=0,target:str="",categories:str="",depth:int=1,background_limit:int=0,concept:str="",knowledge_types:str="",background_target:str="",connection:str="",expansions:str="",question_expansions:str="",book_unit:str=""):
        from event_graph import read_events
        from source_proposition_graphs import build_comparison
        if not 1<=limit<=2000: raise HTTPException(422,"Invalid source proposition budget")
        bundle=bundle_folder(run_id);folder=event_folder(run_id)
        with lock: active=event_states.get(run_id)
        if active and not active.get("preview_ready"): return dict(active)
        if not (folder/"manifest.json").is_file(): return dict(status="not_generated")
        try: result=read_events(bundle,proposition_folder(run_id),folder)
        except (ValueError,OSError) as exc: raise HTTPException(409,str(exc))
        try:
            reading_view=None
            if reading:
                reading_view=event_graph(run_id,target,"concepts",core_limit,categories,depth,background_limit,knowledge_types,background_target,expansions,question_expansions)
                if reading_view.get("status")!="complete":return reading_view
                # Collapsing background on the map is a display choice, not a
                # deletion of textbook knowledge from source comparison.
                base_target=base_target if any(e["event_id"]==base_target for e in result["events"]) else ""
                if not base_target:
                    sources={e["event_id"]:e["source"] for e in result["events"]}
                    base_target=next((p["background_event_id"] for p in reading_view["paths"]
                        if sources.get(p["background_event_id"])=="base"),"")
                paper_target=paper_target if any(e["event_id"]==paper_target for e in result["events"]) else ""
                if target and any(e["event_id"]==target for e in result["events"]):paper_target=target
            from background_claim_relations import effective_review,reviewed_result
            connections=effective_review(job_folder(run_id)/"analysis",result)
            from reading_questions import read_report as read_question_map
            map_questions=read_question_map(job_folder(run_id)/'analysis',result)
            if connections:result=reviewed_result(result,connections)
            comparison=build_comparison(result,limit,base_target,paper_target)
            comparison["background_connections"]=connections
            from textbook_knowledge_map import textbook_map
            comparison['textbook_map']=textbook_map(result,job_folder(run_id)/'inputs/textbook.pdf',connections,map_questions)
            if book_unit in {u['proposition_id'] for u in comparison['textbook_map']['units']}:
                comparison['selected_textbook_unit_id']=book_unit
            if connections and connection:
                chosen=next((c for c in connections["links"] if c["id"]==connection),None)
                if chosen:
                    comparison["selected_connection_id"]=connection
            if reading_view:
                comparison["reading_scope"]=reading_view["reading_scope"]
                comparison["reading_focus"]=dict(concept_id=concept,event_ids=[e["event_id"] for e in reading_view["events"]],
                    scope="all_analyzed_source_knowledge_independent_of_collapsed_map_background")
            comparison["proposition_bridges"]=dict(status="not_used",pairs=[])
            comparison["source_event_manifest_sha256"]=digest(folder/"manifest.json")
            from knowledge_overlap import summarize_overlap
            comparison["vocabulary"]=summarize_overlap(validate_bundle(bundle))
            return comparison
        except ValueError as exc: raise HTTPException(422,str(exc))

    @app.get("/api/runs/{run_id}/event-graph")
    def event_graph(run_id:str,target:str="",mode:str="overview",limit:int=0,categories:str="",depth:int=1,background_limit:int=0,knowledge_types:str="",background_target:str="",expansions:str="",question_expansions:str=""):
        from event_graph import project,read_events
        if not 0<=limit<=2000 or not 0<=background_limit<=2000 or depth not in (0,1,2) or mode not in {"overview","pkb","concepts"}:raise HTTPException(422,"Invalid event view settings")
        bundle=bundle_folder(run_id);analysis=job_folder(run_id)/"analysis"
        with lock:active=event_states.get(run_id)
        if active and not active.get("preview_ready"):
            progress=analysis/"event_progress.json"
            return dict(active,progress=json.loads(progress.read_text(encoding="utf-8")) if progress.exists() else {})
        folder=event_folder(run_id)
        saved=analysis/"event_status.json";saved_status={}
        if saved.exists():
            saved_status=json.loads(saved.read_text(encoding="utf-8"))
            if saved_status["status"]=="failed" and not saved_status.get("preview_ready"):return saved_status
        if not (folder/"manifest.json").exists():return dict(status="not_generated")
        try:result=read_events(bundle,proposition_folder(run_id),folder)
        except (ValueError,OSError) as exc:raise HTTPException(409,str(exc))
        try:
            if mode=="concepts":
                from proposition_pipeline import read_result
                from proposition_highlights import rank_for_views
                from concept_event_projection import project_concepts
                from paper_abstract import extract_abstract
                ranking=rank_for_views(read_result(bundle,proposition_folder(run_id))["propositions"],result,extract_abstract(source_path(run_id,"paper")),paper_path=source_path(run_id,"paper"))
                preparation=folder/"initial_relations.json"
                ready=json.loads(preparation.read_text(encoding="utf-8")) if preparation.is_file() else None
                from background_requirements import read_report
                from reading_scope import project_reading
                background=read_report(analysis,result)
                from reading_questions import read_report as read_questions
                questions=read_questions(analysis,result)
                from background_claim_relations import effective_review,reviewed_result
                relations=effective_review(analysis,result,background)
                if relations:result=reviewed_result(result,relations)
                selected_categories=None if not categories else set() if categories=="none" else set(categories.split(","))
                selected_types=None if not knowledge_types else set() if knowledge_types=="none" else set(knowledge_types.split(","))
                if len(expansions)>20000 or len(question_expansions)>20000:raise ValueError("Expansion settings exceed resource budget")
                expansion_settings=json.loads(expansions) if expansions else None
                view=project_reading(result,ranking,background,target=target or None,limit=limit,
                                     categories=selected_categories,depth=depth,background_limit=background_limit,
                                     knowledge_types=selected_types,background_target=background_target or None,relation_review=relations,expansions=expansion_settings,
                                     question_expansions=json.loads(question_expansions) if question_expansions else None)
                from paper_claim_relations import read_report as read_paper_relations,project as project_paper_relations
                view['paper_relations']=project_paper_relations(read_paper_relations(job_folder(run_id)),view['claims'])
                has_answers=questions and any(a['status'] in {'direct','partial'} for g in questions['goals'] for q in g['questions'] for a in q['answers'])
                view['reading_questions']=questions if has_answers else None
                view['reading_questions_status']=dict(counts=questions['counts'],generation_counts=questions['generation_counts'],activated=bool(has_answers)) if questions else dict(activated=False)
                view['reading_questions_available']=bool(questions)
                if questions and not has_answers:view['reading_questions_plan']=questions
                need_status=analysis/"background_requirements_status.json"
                view["background_requirements_status"]=json.loads(need_status.read_text(encoding="utf-8")) if need_status.exists() else dict(status="not_generated")
                return dict(status="complete",background_analysis=active or (saved_status if saved_status.get("preview_ready") else None),
                            revision=folder.name,preparation=({"counts":ready["counts"],"goals":ready["scope"]["selected_sentences"],
                                "pairs":len(ready["pairs"]),"complete":all(r["status"]=="valid" for r in ready["pairs"])} if ready else None),
                            **view)
            return dict(status="complete",**project(result,target or None,limit or 1,mode))
        except ValueError as exc:raise HTTPException(422,str(exc))

    @app.post("/api/runs/{run_id}/event-graph",status_code=202)
    def generate_event_graph(run_id:str,paper_limit:int=None,base_limit:int=None):
        import subprocess
        bundle=bundle_folder(run_id);raw=proposition_folder(run_id);analysis=job_folder(run_id)/"analysis"
        paper_budget = settings["qwen_paper_limit"] if paper_limit is None else paper_limit
        base_budget = settings["qwen_base_limit"] if base_limit is None else base_limit
        if not 1 <= paper_budget <= 500 or not 0 <= base_budget <= 500:
            raise HTTPException(422,"Analysis budgets must be paper 1..500 and textbook 0..500")
        if not (raw/"manifest.json").is_file():raise HTTPException(409,"Extract source propositions first")
        with lock:
            if run_id in event_states:return dict(event_states[run_id])
            event_states[run_id]=dict(status="queued")
        provider="qwen"
        steps=list(scope_steps(paper_budget,base_budget)) if provider=="qwen" else [(paper_budget,base_budget)]
        session=str(uuid.uuid4())
        def work(index=0, previous=None):
            try:
                with lock:event_states[run_id]=dict(status="running",preview_ready=index>0,
                    phase=index+1,phases=len(steps),requested=dict(paper=paper_budget,base=base_budget))
                write_json(analysis/"event_status.json",dict(event_states[run_id]))
                relative="event_revisions/"+str(uuid.uuid4())
                current_paper,current_base=steps[index]
                script="kg_native_demo_build.py"
                command=[str(settings["prepare_python"]),"-X","utf8",str(ROOT/"scripts"/script),"--bundle",str(bundle),"--raw",str(raw),
                         "--output",str(analysis/relative),"--progress-file",str(analysis/"event_progress.json")]
                if provider=="qwen":
                    command += ["--paper-limit",str(current_paper),"--base-limit",str(current_base),"--effort",settings["qwen_effort"]]
                    if previous:command += ["--seed-cache",str(previous/"qwen_requests"/settings["qwen_effort"])]
                with (analysis/f"event_worker_{session}_{index}.log").open("w",encoding="utf-8") as log:subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=3600)
                if provider=="qwen":
                    write_json(analysis/"event_progress.json",dict(stage="qwen_core_relations",status="running"))
                    relation_command=[str(settings["prepare_python"]),"-X","utf8",str(ROOT/"scripts/run_focused_claim_relations.py"),
                        "--run",str(job_folder(run_id)),"--event-revision",relative,
                        "--report",str(analysis/relative/"initial_relations.json"),"--limit","3","--expanded"]
                    with (analysis/f"event_worker_{session}_{index}.log").open("a",encoding="utf-8") as log:
                        subprocess.run(relation_command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=900)
                write_json(analysis/"events_current.json",dict(directory=relative));write_json(analysis/"event_status.json",dict(status="complete"))
                if provider=="qwen" and index+1==len(steps):
                    def background_work():
                        with (analysis/"background_requirements_worker.log").open("a",encoding="utf-8") as log:
                            try:
                                for script in ('run_reading_questions.py',):
                                    command=[str(settings['prepare_python']),'-X','utf8',str(ROOT/'scripts'/script),'--run',str(job_folder(run_id))]
                                    if script=='run_reading_questions.py':command.append('--prepare-only')
                                    subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=3600)
                            except Exception as exc:write_json(analysis/"background_requirements_status.json",dict(status="failed",error_type=type(exc).__name__))
                    write_json(analysis/"background_requirements_status.json",dict(status="queued"))
                    pool.submit(background_work,priority=20)
                if index+1<len(steps):
                    with lock:event_states[run_id]=dict(status="queued",preview_ready=True,phase=index+2,phases=len(steps))
                    # Let the browser enqueue the visible claims' E request first.
                    import time
                    time.sleep(5)
                    pool.submit(work,index+1,analysis/relative,priority=20)
                    return
            except Exception as exc:
                log=analysis/f"event_worker_{session}_{index}.log";message=str(exc)
                if log.exists():message+="\n"+log.read_text(encoding="utf-8")[-1800:]
                write_json(analysis/"event_status.json",dict(status="failed",error=message,preview_ready=index>0))
            finally:
                with lock:
                    if event_states.get(run_id,{}).get("status")!="queued":event_states.pop(run_id,None)
        pool.submit(work);return dict(status="queued")

    @app.get("/api/runs/{run_id}/event-graph/progress")
    def event_analysis_progress(run_id:str):
        analysis=job_folder(run_id)/"analysis"
        with lock:active=event_states.get(run_id)
        saved=analysis/"event_status.json"
        status=json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else dict(status="not_generated")
        folder=event_folder(run_id)
        return dict(revision=folder.name if (folder/"manifest.json").is_file() else None,
                    background_analysis=active or (status if status.get("preview_ready") else None),
                    status=active["status"] if active else status["status"])

    @app.get("/api/runs/{run_id}/reading-expansion")
    def reading_expansion_status(run_id:str):
        analysis=job_folder(run_id)/"analysis"
        with lock:active=reading_states.get(run_id)
        saved=analysis/"textbook_retrieval_status.json"
        return active or (json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else dict(status="not_generated"))

    @app.post("/api/runs/{run_id}/reading-expansion",status_code=202)
    def expand_reading(run_id:str,core_limit:int=0,target:str="",paragraph_budget:int=0):
        if not 0<=core_limit<=100 or not 0<=paragraph_budget<=100:raise HTTPException(422,"Invalid explicit analysis budget")
        if not llm_available():raise HTTPException(422,"Qwen connection is not configured")
        run=job_folder(run_id)
        from run_textbook_requirement_retrieval import find_catalog,execute
        if not (run/"inputs/textbook.pdf").is_file() or find_catalog(run) is None:
            raise HTTPException(422,"A source-verified textbook catalog is needed for background expansion")
        # Validate targets before queuing a paid model job.
        event_graph(run_id,target,"concepts",core_limit)
        with lock:
            if run_id in reading_states:return dict(reading_states[run_id])
            if run_id in event_states or run_id in relation_states:raise HTTPException(409,"Another analysis is running for this document")
            reading_states[run_id]=dict(status="queued")
        def work():
            try:
                with lock:reading_states[run_id]=dict(status="running")
                execute(run,paragraph_budget,core_limit,target or None)
                from run_reading_questions import execute as prepare_questions
                prepare_questions(run,prepare_only=True)
            except Exception as exc:
                write_json(run/"analysis/textbook_retrieval_status.json",dict(status="failed",error_type=type(exc).__name__))
            finally:
                with lock:reading_states.pop(run_id,None)
        pool.submit(work)
        return dict(status="queued",core_limit=core_limit,paragraph_budget=paragraph_budget,
                    policy="zero_budget=one_unique_top_candidate_per_requirement; not_exhaustive")

    @app.get('/api/runs/{run_id}/reading-questions')
    def question_status(run_id:str):
        run=job_folder(run_id)
        with lock:active=reading_states.get(run_id)
        path=run/'analysis/reading_questions_status.json'
        if active and active.get('stage')=='index_foundations':
            progress=run/'analysis/textbook_retrieval_status.json'
            detail=json.loads(progress.read_text(encoding='utf-8')) if progress.exists() else {}
            return dict(active,stage=detail.get('stage','textbook_index'),seconds=detail.get('seconds'))
        return dict(active or (json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(status='not_generated')))

    @app.post('/api/runs/{run_id}/reading-questions',status_code=202)
    def analyze_question(run_id:str,question_id:str,retry_failed:bool=False,expand_book:bool=False,paragraph_budget:int=0):
        from reading_questions import read_report as question_report
        from run_focused_claim_relations import load
        from run_reading_questions import execute
        if not llm_available():raise HTTPException(422,'Qwen connection is not configured')
        run=job_folder(run_id);result,_,_=load(run);report=question_report(run/'analysis',result)
        chosen=next(((g,q) for g in (report or {}).get('goals',[]) for q in g['questions'] if q['id']==question_id),None)
        if chosen is None:raise HTTPException(422,'Unknown or stale reading question')
        goal,question=chosen
        document_coverage=question.get('document_coverage_status')
        if document_coverage and expand_book:raise HTTPException(422,'Document coverage reuses shared textbook D; request additional E without expand_book')
        if not 0<=paragraph_budget<=100:raise HTTPException(422,'Invalid paragraph budget')
        if expand_book:
            from run_textbook_requirement_retrieval import find_catalog
            if question['purpose']!='concept_review' or not (run/'inputs/textbook.pdf').is_file() or find_catalog(run) is None:
                raise HTTPException(422,'Textbook expansion needs a textbook and its source-verified index catalog')
        if document_coverage and document_coverage!='not_reviewed':return dict(status='complete',question_id=question_id,cached=True)
        if not document_coverage and (question['mode']=='source_location' or (not question['candidates'] and not expand_book)):return dict(status='complete',question_id=question_id)
        if not document_coverage and not expand_book and question['answers'] and all(a['status'] in {'direct','partial','related','scope_mismatch','insufficient'} for a in question['answers']):return dict(status='complete',question_id=question_id,cached=True)
        with lock:
            if run_id in reading_states:return dict(reading_states[run_id])
            if run_id in event_states or run_id in relation_states:raise HTTPException(409,'Another analysis is running for this document')
            reading_states[run_id]=dict(status='queued',question_id=question_id,**({'stage':'index_foundations'} if expand_book else {}))
        def work():
            try:
                with question_slot:
                    with lock:reading_states[run_id]=dict(status='running',question_id=question_id,**({'stage':'index_foundations'} if expand_book else {}))
                    if expand_book:
                        from run_textbook_requirement_retrieval import execute as expand
                        evaluation=expand(run,paragraph_budget,1,goal['event_id'],wide=True,verification_requests=2)
                        updated,_,_=load(run);expanded=question_report(run/'analysis',updated)
                        new_goal=next((g for g in (expanded or {}).get('goals',[]) if g['target']['id']==goal['target']['id']),None)
                        alternatives=[q for q in (new_goal or {}).get('questions',[]) if q.get('foundation_policy') and q['kind']==question['kind']]
                        resolved=next((q['id'] for q in reversed(alternatives) if any(a['status'] in {'direct','partial'} for a in q['answers'])),alternatives[-1]['id'] if alternatives else question_id)
                        write_json(run/'analysis/reading_questions_status.json',dict(status='complete',expanded=True,resolved_question_id=resolved,requested_question_id=question_id,evaluation=evaluation))
                    elif document_coverage:
                        from shared_textbook_background import review_selected
                        evaluation=review_selected(run,[goal['target']['id']])
                        write_json(run/'analysis/reading_questions_status.json',dict(status='complete',question_id=question_id,evaluation=evaluation))
                    else:execute(run,max_requests=1,retry_failed=retry_failed,batch_by='question',question_id=question_id)
            except Exception as exc:
                write_json(run/'analysis/reading_questions_status.json',dict(status='failed',error_type=type(exc).__name__,question_id=question_id))
            finally:
                with lock:reading_states.pop(run_id,None)
        pool.submit(work)
        return dict(status='queued',question_id=question_id)

    def focused_relation_input(run_id,limit,target,concept,expanded):
        from event_graph import read_events
        from proposition_pipeline import read_result
        from proposition_highlights import rank_for_views
        from paper_abstract import extract_abstract
        from focused_claim_relations import make_plan,cache_folder
        if not 2<=limit<=6:raise HTTPException(422,"Invalid relation goal budget")
        bundle=bundle_folder(run_id);raw=proposition_folder(run_id)
        try:
            result=read_events(bundle,raw,event_folder(run_id))
            props=read_result(bundle,raw)["propositions"]
            ranking=rank_for_views(props,result,extract_abstract(source_path(run_id,"paper")),paper_path=source_path(run_id,"paper"))
            plan=make_plan(result,props,ranking,limit,target or None,concept or None,expanded)
        except (ValueError,OSError) as exc:raise HTTPException(409,str(exc))
        return plan,cache_folder(job_folder(run_id)/"analysis",result)

    @app.get("/api/runs/{run_id}/claim-relations")
    def claim_relations(run_id:str,limit:int=3,target:str="",concept:str="",expanded:bool=False):
        from focused_claim_relations import snapshot
        plan,folder=focused_relation_input(run_id,limit,target,concept,expanded)
        with lock:active=relation_states.get(run_id)
        job=folder/"latest_job.json"
        return dict(snapshot(plan,folder),status=active["status"] if active else "idle",llm_available=llm_available(),
            job=json.loads(job.read_text(encoding="utf-8")) if job.exists() else None)

    @app.post("/api/runs/{run_id}/claim-relations",status_code=202)
    def generate_claim_relations(run_id:str,limit:int=3,target:str="",concept:str="",expanded:bool=False,retry_failed:bool=False):
        from focused_claim_relations import infer
        from stable_qwen import atomic_json
        if not llm_available():raise HTTPException(422,"Qwen connection is not configured")
        plan,folder=focused_relation_input(run_id,limit,target,concept,expanded)
        with lock:
            if run_id in relation_states:return dict(relation_states[run_id])
            relation_states[run_id]=dict(status="queued")
        def work():
            try:
                with lock:relation_states[run_id]=dict(status="running")
                report=infer(plan,folder,retry_failed)
                atomic_json(folder/"latest_job.json",dict(status="complete",counts=report["counts"],seconds=report["invocation_seconds"],
                    new_pairs=report["new_pairs"],new_requests=report["new_requests"],cached_pairs=report["cached_pairs"]))
            except Exception as exc:
                atomic_json(folder/"latest_job.json",dict(status="failed",error_type=type(exc).__name__))
            finally:
                with lock:relation_states.pop(run_id,None)
        pool.submit(work)
        return dict(status="queued",pair_budget=plan["pair_budget"],selected_pairs=len(plan["pairs"]))

    @app.get("/api/runs/{run_id}/event-graph/files/{filename}")
    def event_file(run_id:str,filename:str):
        if filename not in {"manifest.json","events.json","concepts.json","event_relations.json","audit.json","explanation_plan.json"}:raise HTTPException(404,"Unknown event artifact")
        from event_graph import read_events
        folder=event_folder(run_id)
        try:read_events(bundle_folder(run_id),proposition_folder(run_id),folder)
        except (ValueError,OSError) as exc:raise HTTPException(409,str(exc))
        if not (folder/filename).is_file():raise HTTPException(404,"Rebuild event analysis to create this artifact")
        return FileResponse(folder/filename,filename=filename)

    return app


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--run-root",type=Path,default=ROOT/"outputs/demo_api_runs")
    parser.add_argument("--catalog",type=Path)
    for option in ("prepare-python",):
        parser.add_argument("--"+option,type=Path)
    parser.add_argument("--threads",type=int)
    parser.add_argument("--knowledge-provider",choices=["extractive","llm"],default="extractive")
    parser.add_argument("--knowledge-model")
    parser.add_argument("--proposition-provider",choices=["topdown"],default="topdown")
    parser.add_argument("--semantic-provider",choices=["off"],default="off")
    parser.add_argument("--event-provider",choices=["qwen"],default="qwen")
    parser.add_argument("--qwen-paper-limit",type=int,default=12)
    parser.add_argument("--qwen-base-limit",type=int,default=18)
    parser.add_argument("--qwen-effort",choices=["low","none"],default="low")
    parser.add_argument("--thinking-mode",choices=["server_default","disabled"],default="server_default")
    parser.add_argument("--cache-policy",choices=["exact","off"],default="exact")
    args = parser.parse_args()
    options={k:v for k,v in vars(args).items() if k not in {"run_root","port"} and v is not None}
    uvicorn.run(create_app(args.run_root,options),host="127.0.0.1",port=args.port)
