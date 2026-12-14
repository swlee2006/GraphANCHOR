"""Source-bound native extraction with bounded repairs; no demonstration-specific inputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time

from openai import OpenAI
from kg_native_qwen import VERSION, SYSTEM, adapt, parse_response, request, validate
from stable_qwen import MODEL, atomic_json, fingerprint, read
from qwen_failure_guard import FailureCircuit,safe_error

ROOT = Path(__file__).resolve().parents[1]


def run(effort, limit, inputs=None, output=None, progress=None, max_tokens=2048, seed_cache=None, timeout=180, thinking_mode="server_default",stop_on_schema_failure=True):
    if inputs is None or output is None:raise ValueError("Explicit source inputs and output are required")
    source_path = inputs
    records = read(source_path)[:limit]
    if not records or len({r["id"] for r in records}) != len(records):
        raise ValueError("Inputs must contain unique record IDs")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", r["id"]) or r.get("source") not in {"base", "paper"}
           for r in records):
        raise ValueError("Record IDs must be path-safe and source must be base or paper")
    folder = output / effort
    folder.mkdir(parents=True, exist_ok=True)
    from execution_protocol import cache_allowed,protocol_for
    caching=cache_allowed(output)
    model = os.environ["OPENAI_MODEL"]
    intended_model=os.environ.get('GRAPHANCHOR_LLM_MODEL') or MODEL
    if model != intended_model: raise ValueError("Unexpected model")
    endpoint = hashlib.sha256(os.environ["OPENAI_BASE_URL"].encode()).hexdigest()
    protocol = dict(version=VERSION, model=model, endpoint_fingerprint=endpoint, effort=effort,
        thinking_mode=thinking_mode,
        temperature=0, max_tokens=max_tokens, timeout=timeout, workers=2, system=SYSTEM,
        input_sha256=fingerprint(records), source=str(source_path),prompt_sha256=fingerprint(SYSTEM),recovery_policy="bounded-paragraph-repair-and-uncertain-type-scopes-v4",
        component_sha256=hashlib.sha256((ROOT/"scripts/kg_native_qwen.py").read_bytes()).hexdigest())
    if not stop_on_schema_failure:protocol['schema_failure_policy']='finish_bounded_document_keep_failed_paragraphs_unknown'
    if (folder/"protocol.json").exists() and read(folder/"protocol.json") != protocol:
        raise ValueError("Different settings: use a fresh run folder")
    atomic_json(folder/"protocol.json", protocol)
    atomic_json(folder/"inputs.json", records)
    jobs = []
    for record in records:
        messages = request(record)
        key = fingerprint(dict(model=model, endpoint=endpoint, messages=messages, effort=effort,
                               max_tokens=max_tokens, temperature=0, version=VERSION,recovery_policy="bounded-paragraph-repair-and-uncertain-type-scopes-v4"))
        if thinking_mode!="server_default":key=fingerprint(dict(legacy_key=key,thinking_mode=thinking_mode))
        atomic_json(folder/(record["id"]+".request.json"), dict(key=key, messages=messages))
        path = folder/(record["id"]+".response.json")
        if not path.exists() and seed_cache and caching:
            cached=Path(seed_cache)/(record["id"]+".response.json")
            if cached.is_file():
                saved=read(cached)
                if saved.get("key")==key and saved.get("status")=="valid":
                    validate(saved["prediction"],record["tokens"],require_types=True)
                    shutil.copy2(cached,path)
        if path.exists() and caching:
            if read(path)["key"] != key or read(path).get("served_model")!=model:raise ValueError("Stale or different-model cached response")
        else:
            if path.exists():atomic_json(folder/"prior_attempts"/(record["id"]+"_"+str(time.time_ns())+".response.json"),read(path))
            jobs.append((record,key,messages,path))
    started = time.perf_counter()
    progress_lock=threading.Lock()
    finished=len(records)-len(jobs)
    circuit=FailureCircuit(3)
    for record in records:
        path=folder/(record["id"]+".response.json")
        if path.exists() and caching:
            if read(path).get("status")=="valid":circuit.valid+=1
            else:circuit.failed+=1
    def publish_progress():
        if progress:
            atomic_json(progress,dict(stage="qwen_extraction",status="blocked" if circuit.tripped else "running",done=finished,total=len(records),valid=circuit.valid,failed=circuit.failed,pending=len(records)-finished,
                                      elapsed_seconds=round(time.perf_counter()-started,1)))
    publish_progress()
    def predict(job):
        nonlocal finished
        if circuit.tripped:return
        record,key,messages,path=job
        tick=time.perf_counter()
        print(json.dumps(dict(id=record["id"],effort=effort,status="started")),flush=True)
        try:
            with OpenAI(timeout=timeout,max_retries=0) as client:
                options={"extra_body":{"chat_template_kwargs":{"enable_thinking":False}}} if thinking_mode=="disabled" else {}
                response=client.chat.completions.create(model=model,messages=messages,temperature=0,
                            max_tokens=max_tokens,reasoning_effort=effort,**options)
            choice=response.choices[0]; raw=choice.message.content or ""
            output=dict(key=key,id=record["id"],raw=raw,finish_reason=choice.finish_reason,
                        served_model=response.model,usage=response.usage.model_dump() if response.usage else None,
                        reasoning_chars=len(getattr(choice.message,"reasoning_content",None) or ""))
            if response.model!=model:output["status"]="model_mismatch"
            elif choice.finish_reason!="stop":output["status"]="incomplete_generation"
            else:
                try:
                    value,unwrapped=parse_response(raw)
                    if record.get("orientation"):
                        from atomic_claims import ground_claim_windows
                        value,output["claim_window_audit"]=ground_claim_windows(value,record["tokens"])
                    from extraction_validation import validate_with_uncertainty
                    output["prediction"],output["annotation_uncertainties"]=validate_with_uncertainty(value,record["tokens"],require_claims=bool(record.get("orientation")))
                    output["markdown_wrapper_removed"]=unwrapped
                    output["status"]="valid"
                except (ValueError,TypeError,KeyError) as exc:output.update(status="invalid_output",error=str(exc))
        except Exception as exc:
            output=dict(key=key,id=record["id"],status="request_failed",error_type=type(exc).__name__,
                        http_status=getattr(exc,"status_code",None),error_detail=safe_error(exc,[os.environ.get("OPENAI_API_KEY"),os.environ.get("GRAPHANCHOR_LLM_API_KEY")]))
        if output['status']=='invalid_output':
            # One bounded model correction, with identical source validators.
            # Preserve the first response and exact repair request separately.
            stamp=str(time.time_ns());original=dict(output,seconds=round(time.perf_counter()-tick,3))
            atomic_json(folder/'prior_attempts'/(record['id']+'_'+stamp+'.response.json'),original)
            feedback=('Your previous output failed validation: '+output.get('error','Invalid schema')+
                '. Return only the corrected JSON object, no preface or Markdown. '
                'Every token span must satisfy 0 <= start < end <= '+str(len(record['tokens']))+'. '
                'type_scopes indices refer to participants within THAT event, never token indices. '
                'Every event needs types and type_scopes arrays, even when empty. '
                'Every event must belong to a claim; claim evidence must contain its event spans. '
                'Use only the exact allowed vocabulary from the system instructions. '
                'Check the supplied token indices again; do not invent or remove scientific facts to pass validation.')
            repair_messages=messages+[dict(role='assistant',content=output['raw']),dict(role='user',content=feedback)]
            repair_key=fingerprint(dict(parent_request=key,messages=repair_messages))
            atomic_json(folder/'repairs'/(record['id']+'_'+stamp+'.request.json'),dict(key=repair_key,messages=repair_messages))
            try:
                with OpenAI(timeout=timeout,max_retries=0) as client:
                    response=client.chat.completions.create(model=model,messages=repair_messages,temperature=0,
                        max_tokens=max_tokens,reasoning_effort=effort,**options)
                choice=response.choices[0]
                output=dict(key=key,id=record['id'],raw=choice.message.content or '',finish_reason=choice.finish_reason,
                    served_model=response.model,usage=response.usage.model_dump() if response.usage else None,
                    validation_repair=dict(request_key=repair_key,initial_response=str(Path('prior_attempts')/(record['id']+'_'+stamp+'.response.json'))))
                if response.model!=model:output['status']='model_mismatch'
                elif choice.finish_reason!='stop':output['status']='incomplete_generation'
                else:
                    try:
                        value,unwrapped=parse_response(output['raw'])
                        if record.get('orientation'):
                            from atomic_claims import ground_claim_windows
                            value,output['claim_window_audit']=ground_claim_windows(value,record['tokens'])
                        from extraction_validation import validate_with_uncertainty
                        output['prediction'],output['annotation_uncertainties']=validate_with_uncertainty(value,record['tokens'],require_claims=bool(record.get('orientation')))
                        output.update(status='valid',markdown_wrapper_removed=unwrapped)
                    except (ValueError,TypeError,KeyError) as exc:output.update(status='invalid_output',error=str(exc))
            except Exception as exc:
                output.update(status='request_failed',error_type=type(exc).__name__,http_status=getattr(exc,'status_code',None))
        if output['status'] in {'invalid_output','incomplete_generation'}:
            from extraction_recovery import recover
            initial=dict(output)
            atomic_json(folder/'prior_attempts'/(record['id']+'_'+str(time.time_ns())+'.response.json'),initial)
            def invoke_split(split_messages):
                with OpenAI(timeout=timeout,max_retries=0) as client:
                    response=client.chat.completions.create(model=model,messages=split_messages,temperature=0,max_tokens=min(max_tokens,4096),reasoning_effort=effort,**options)
                if response.model!=model:raise ValueError('Different model served split extraction')
                return dict(raw=response.choices[0].message.content or '',served_model=response.model,finish_reason=response.choices[0].finish_reason)
            prediction,recovery=recover(record,folder,invoke_split)
            output['recovery']=recovery
            if prediction is not None:output.update(status='valid',prediction=prediction,prediction_origin='source_bound_split_recovery',served_model=model)
        if output['status']=='invalid_output':
            try:parse_response(output.get('raw',''))
            except (ValueError,TypeError):output['failure_category']='json_parse'
            else:output['failure_category']='source_grounding' if any(term in output.get('error','').lower() for term in ['token span','evidence','claim window']) else 'schema_or_annotation'
        else:output['failure_category']='generation_truncated' if output['status']=='incomplete_generation' else 'transport_or_server' if output['status']=='request_failed' else 'served_model_mismatch' if output['status']=='model_mismatch' else None
        if output.get('annotation_uncertainties'):output['prediction_origin']='source_spans_valid_type_mapping_withheld'
        output['requested_model']=model
        output['prompt_sha256']=fingerprint(messages[0]['content'])
        output['cache_policy']='exact' if caching else 'off'
        output["seconds"]=round(time.perf_counter()-tick,3)
        atomic_json(path,output)
        with progress_lock:
            finished+=1
            if output['status']=='invalid_output' and not stop_on_schema_failure:
                # The finite full-document scope still accounts for this failed
                # paragraph. Backend/auth/model failures retain the circuit stop.
                with circuit.lock:
                    circuit.failed+=1;circuit.consecutive=0
            else:circuit.record(output["status"]=="valid")
            publish_progress()
        print(json.dumps(dict(id=record["id"],effort=effort,status=output["status"],seconds=output["seconds"])),flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in as_completed([pool.submit(predict,job) for job in jobs]):future.result()
    if circuit.tripped:
        atomic_json(folder/"circuit_stop.json",dict(reason="three_consecutive_failures",valid=circuit.valid,failed=circuit.failed,not_requested=len(records)-finished))
        raise RuntimeError("Qwen stopped after consecutive failures; inspect circuit_stop.json before resuming")
    import spacy
    nlp=spacy.load("en_core_web_sm",disable=["ner"])
    rows=[]
    for record in records:
        result=read(folder/(record["id"]+".response.json"))
        if result["status"]=="valid":
            graph=adapt(record,result["prediction"],nlp)
            atomic_json(folder/(record["id"]+".graph.json"),graph)
            result["counts"]=dict(events=len(graph["events"]),concepts=len(graph["concepts"]),relations=len(graph["relations"]))
        rows.append({key:result.get(key) for key in ("id","status","seconds","usage","counts","error","error_type","failure_category")})
    atomic_json(folder/(str(time.time_ns())+".execution.json"),dict(new_requests=len(jobs),
                elapsed_seconds=round(time.perf_counter()-started,3),records=rows))
    atomic_json(folder/"summary.json",dict(total=len(records),records=rows,quality="not_evaluated"))
    print(json.dumps(rows,ensure_ascii=False))
