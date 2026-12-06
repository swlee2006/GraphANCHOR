"""Resumable native SciClaim extraction; operational reliability is not accuracy."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import hashlib
import json
from pathlib import Path
import threading
import time
import uuid

from kg_bundle import digest, uid
from scientific_claim_component import SYSTEM, SchemaLLM, payload, request_key, validate_prediction

VERSION="stable_qwen_native_v1"
MODEL="Qwen3.8-Flash-Next-NVFP4"
TRANSIENT={"timeout","rate_limited","service_error","connection_error"}
SUCCESS={"valid","valid_empty"}


def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        temporary.replace(path)
    finally:
        if temporary.exists():temporary.unlink()


def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))


def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True).encode()).hexdigest()


def classify_exception(exc):
    code=getattr(exc,"status_code",None)
    name=type(exc).__name__
    if code in (401,403):status="auth_error"
    elif code==429:status="rate_limited"
    elif code and code>=500:status="service_error"
    elif "Timeout" in name:status="timeout"
    elif "Connection" in name:status="connection_error"
    else:status="request_error"
    return dict(status=status,error_type=name,http_status=code)


def inspect_response(response,record,schema,model):
    if response.get("served_model")!=model:return "model_mismatch",None
    if response.get("finish_reason")!="stop":return "incomplete_generation",None
    try:value=json.loads(response.get("raw",""))
    except (TypeError,ValueError):return "invalid_json",None
    try:validate_prediction(value,record["tokens"],schema)
    except (ValueError,TypeError,KeyError):return "schema_error",None
    if response.get("prediction") is not None and response["prediction"]!=value:
        raise ValueError("Stored prediction differs from raw response")
    return ("valid" if value["entities"] else "valid_empty"),value


def normalize(record,prediction):
    tokens=record["tokens"]
    entities=[dict(id=uid("qentity",record["id"],i),type=e["type"],
        token_start=e["start"],token_end=e["end"],text=" ".join(tokens[e["start"]:e["end"]]))
        for i,e in enumerate(prediction["entities"])]
    relations=[dict(source=entities[r["head"]]["id"],target=entities[r["tail"]]["id"],type=r["type"])
        for r in prediction["relations"]]
    attributes=[dict(entity=entities[a["entity"]]["id"],type=a["type"]) for a in prediction["attributes"]]
    signatures=[(r["head"],r["tail"],r["type"]) for r in prediction["relations"]]
    diagnostics=dict(association_count=sum(e["type"]=="association" for e in entities),
        long_association_count=sum(e["type"]=="association" and e["token_end"]-e["token_start"]>5 for e in entities),
        duplicate_relation_count=len(signatures)-len(set(signatures)),
        nested_role_count=sum(prediction["entities"][r["head"]]["type"]=="association" and
            prediction["entities"][r["tail"]]["type"]=="association" for r in prediction["relations"] if r["type"].startswith("arg")))
    return dict(record_id=record["id"],source=record.get("source"),proposition_id=record.get("proposition_id"),
        entities=entities,relations=relations,attributes=attributes,diagnostics=diagnostics,
        span_basis="space_joined_supplied_tokens_not_original_PDF_offsets",semantic_status="unreviewed",
        role_semantics="SciClaim_native_not_universal_agent_patient")


def close(client):
    if hasattr(client,"client"):client.client.close()


def run(records,schema,output,cache,effort="low",max_tokens=4096,workers=2,
        max_requests=3,timeout=180,retry_failed=False,transient_retries=0,client_factory=SchemaLLM):
    output,cache=Path(output),Path(cache)
    if not records or len({r.get("id") for r in records})!=len(records):raise ValueError("Unique nonempty record IDs required")
    for r in records:
        if not isinstance(r.get("id"),str) or not r["id"] or not r.get("text") or not r.get("tokens"):
            raise ValueError("Each input requires id, text and source tokens")
        if any(not isinstance(t,str) or not t for t in r["tokens"]):raise ValueError("Invalid source tokens")
    if effort not in {"low","none"} or workers not in (1,2) or max_requests<1 or max_tokens<1 or timeout<=0 or transient_retries not in (0,1):
        raise ValueError("Invalid bounded execution budget")
    output.mkdir(parents=True,exist_ok=True);cache.mkdir(parents=True,exist_ok=True)
    lock=output/"execution.lock"
    # A separate cache lock prevents two runs racing to overwrite shared entries.
    cache_lock=cache/"execution.lock"
    held=[]
    try:
        for path in (lock,cache_lock):
            with path.open("x",encoding="utf-8") as stream:stream.write("Active run; verify process termination before removing stale lock.\n")
            held.append(path)
        reference=client_factory(None,max_tokens,json_mode=False,reasoning_effort=effort,timeout=timeout)
        model,endpoint=reference.model,reference.endpoint_fingerprint
        close(reference)
        if model!=MODEL:raise ValueError("Configured model changed; do not silently substitute models")
        protocol=dict(version=VERSION,model=model,endpoint_fingerprint=endpoint,system=SYSTEM,
            input_sha256=fingerprint(records),schema_sha256=fingerprint(schema),max_tokens=max_tokens,
            reasoning_effort=effort,json_mode=False,temperature=0,
            component_sha256=digest(Path(__file__).with_name("scientific_claim_component.py")),
            annotation_sha256=digest(Path(__file__).with_name("claim_annotation_protocol.py")))
        protocol_path=output/"protocol.json"
        if protocol_path.exists() and read(protocol_path)!=protocol:raise ValueError("Changed semantic settings; use a new run folder")
        atomic_json(protocol_path,protocol);atomic_json(output/"inputs.json",records);atomic_json(output/"schema.json",schema)
        semantic_code=fingerprint({k:protocol[k] for k in ("version","component_sha256","annotation_sha256")})
        jobs={};keys={}
        for r in records:
            key=request_key(r,schema,model,endpoint,max_tokens,False,effort)
            cache_id=fingerprint(dict(request_key=key,semantic_code=semantic_code))
            keys[r["id"]]=(key,cache_id)
            jobs.setdefault(cache_id,(r,key))
            atomic_json(output/"requests"/(cache_id+".json"),dict(request_key=key,
                model=model,temperature=0,max_tokens=max_tokens,reasoning_effort=effort,
                messages=[dict(role="system",content=SYSTEM),dict(role="user",content=json.dumps(payload(r,schema),ensure_ascii=False))]))
        results={};pending=[];cache_hits=0
        for cid,(record,key) in jobs.items():
            path=cache/(cid+".json")
            if path.exists():
                saved=read(path)
                if saved.get("request_key")!=key or saved.get("semantic_code")!=semantic_code:raise ValueError("Cache request/code mismatch")
                if saved["status"] in SUCCESS:
                    status,value=inspect_response(saved["response"],record,schema,model)
                    if status!=saved["status"]:raise ValueError("Cached output no longer validates")
                if not (retry_failed and saved["status"] not in SUCCESS):
                    results[cid]=saved;cache_hits+=1;continue
            pending.append(cid)
        queue=iter(pending[:max_requests]);attempt_count=0;new_requests=0;stop=False
        started=time.perf_counter();clients=[];tls=threading.local();guard=threading.Lock()
        def task(cid):
            record,key=jobs[cid]
            if not hasattr(tls,"client"):
                tls.client=client_factory(model,max_tokens,json_mode=False,reasoning_effort=effort,timeout=timeout)
                with guard:clients.append(tls.client)
                if tls.client.model!=model or tls.client.endpoint_fingerprint!=endpoint:raise ValueError("Worker endpoint/model changed")
            attempts=[]
            for attempt in range(1+transient_retries):
                tick=time.perf_counter()
                print(json.dumps(dict(record_id=record["id"],status="request_started",attempt=attempt+1,effort=effort)),flush=True)
                try:
                    response=tls.client.predict(record,schema)
                    status,_=inspect_response(response,record,schema,model)
                    entry=dict(status=status,response=response)
                except ValueError:raise
                except Exception as exc:entry=classify_exception(exc)
                entry["wall_seconds"]=round(time.perf_counter()-tick,3)
                attempts.append(entry)
                if entry["status"] not in TRANSIENT or attempt>=transient_retries:break
                time.sleep(2)
            return cid,dict(request_key=key,semantic_code=semantic_code,**attempts[-1],attempts=attempts)
        def publish():
            rows=[]
            for record in records:
                key,cid=keys[record["id"]];saved=results.get(cid)
                if saved is None:rows.append(dict(record_id=record["id"],status="pending"));continue
                row=dict(record_id=record["id"],request_key=key,cache_id=cid,status=saved["status"])
                response=saved.get("response",{})
                row.update({k:response.get(k) for k in ("seconds","finish_reason","reasoning_chars","usage")})
                row["wall_seconds"]=saved.get("wall_seconds")
                row["error_type"]=saved.get("error_type")
                row["http_status"]=saved.get("http_status")
                if saved["status"] in {"schema_error","invalid_json","incomplete_generation"}:
                    row["validation_error"]=response.get("error")
                if saved["status"] in SUCCESS:
                    value=json.loads(response["raw"])
                    normalized=normalize(record,value)
                    atomic_json(output/"normalized"/(uid("record",record["id"])+".json"),normalized)
                    row["diagnostics"]=normalized["diagnostics"]
                atomic_json(output/"responses"/(uid("record",record["id"])+".json"),dict(row,response=response))
                rows.append(row)
            summary=dict(total_records=len(records),unique_requests=len(jobs),cache_hits=cache_hits,
                new_requests=new_requests,network_attempts=attempt_count,statuses=dict(Counter(r["status"] for r in rows)),
                elapsed_seconds=round(time.perf_counter()-started,3),records=rows,semantic_accuracy="not_evaluated")
            atomic_json(output/"summary.json",summary)
            return summary
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                active={}
                while True:
                    while not stop and len(active)<workers:
                        cid=next(queue,None)
                        if cid is None:break
                        active[pool.submit(task,cid)]=cid
                    if not active:break
                    done,_=wait(active,return_when=FIRST_COMPLETED)
                    for future in done:
                        cid,saved=future.result();active.pop(future)
                        if (cache/(cid+".json")).exists():
                            old=read(cache/(cid+".json"))
                            atomic_json(cache/"history"/(cid+"_"+fingerprint(old)+".json"),old)
                        atomic_json(cache/(cid+".json"),saved)
                        results[cid]=saved;new_requests+=1;attempt_count+=len(saved["attempts"])
                        publish()
                        print(json.dumps(dict(record_id=jobs[cid][0]["id"],status=saved["status"],seconds=saved["wall_seconds"])),flush=True)
                        if saved["status"] in {"auth_error","model_mismatch"}|TRANSIENT:stop=True
        finally:
            for client in clients:close(client)
            summary=publish()
            atomic_json(output/"execution_history"/(str(time.time_ns())+".json"),dict(
                runner_sha256=digest(__file__),workers=workers,timeout=timeout,max_requests=max_requests,
                transient_retries=transient_retries,retry_failed=retry_failed,summary=summary))
        return summary
    finally:
        for path in reversed(held):path.unlink()
