"""Frozen full-demo sentence inputs and resumable school-server D extraction.

The imported PDF/proposition scope is immutable; failed or missing responses are
never replaced with SRL predictions. This module needs only the OpenAI SDK online.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

from scientific_claim_component import SYSTEM, SchemaLLM, request_key, validate_prediction
from kg_bundle import digest, write_json

EXPECTED_MODEL="Qwen3.8-Flash-Next-NVFP4"


def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))


def infer(folder, max_requests=None, model=None, max_tokens=4096, retry_requests=False):
    records,schema=read(folder/"inputs.json"),read(folder/"schema.json")
    protocol=read(folder/"protocol.json")
    if protocol["inputs_sha256"]!=digest(folder/"inputs.json") or protocol["schema_sha256"]!=digest(folder/"schema.json"):
        raise ValueError("Frozen demo inputs/schema changed")
    if max_requests is not None and max_requests<1:raise ValueError("Positive request budget required")
    llm=SchemaLLM(model,max_tokens,json_mode=False,reasoning_effort="low")
    if llm.model!=EXPECTED_MODEL:raise ValueError("This demo expects "+EXPECTED_MODEL+"; do not silently substitute another model")
    metadata=dict(model=llm.model,endpoint_fingerprint=llm.endpoint_fingerprint,max_tokens=max_tokens,
        json_mode=False,reasoning_effort="low",system=SYSTEM,inputs_sha256=protocol["inputs_sha256"],
        schema_sha256=protocol["schema_sha256"],component_sha256=digest(Path(__file__).with_name("scientific_claim_component.py")),
        annotation_sha256=digest(Path(__file__).with_name("claim_annotation_protocol.py")),
        runner_sha256=digest(__file__))
    manifest=folder/"inference_manifest.json"
    if manifest.exists() and read(manifest)!=metadata:raise ValueError("Different inference settings; use a new run")
    write_json(manifest,metadata)
    cache=folder/"responses";cache.mkdir(exist_ok=True)
    requested=0;statuses=Counter()
    for i,r in enumerate(records):
        key=request_key(r,schema,llm.model,llm.endpoint_fingerprint,max_tokens,False,"low")
        path=cache/(r["id"]+".json")
        if path.exists():
            response=read(path)
            if response["request_key"]!=key:raise ValueError("Response belongs to another request")
            if retry_requests and response["status"]=="request_failed":
                history=folder/"request_failure_history";history.mkdir(exist_ok=True)
                write_json(history/(r["id"]+"_"+hashlib.sha256(json.dumps(response,sort_keys=True).encode()).hexdigest()[:12]+".json"),response)
                response=None
        else:response=None
        if response is None and max_requests is not None and requested>=max_requests:
            statuses["pending"]+=1;continue
        if response is None:
            try:response=llm.predict(r,schema)
            except Exception as exc:response=dict(status="request_failed",error_type=type(exc).__name__)
            response.update(record_id=r["id"],request_key=key)
            write_json(path,response);requested+=1
        if response["status"]=="predicted":validate_prediction(response["prediction"],r["tokens"],schema)
        statuses[response["status"]]+=1
        print(json.dumps(dict(done=i+1,total=len(records),new_requests=requested,record_id=r["id"],status=response["status"])),flush=True)
        if response["status"]=="request_failed":break
    summary=dict(total=len(records),saved_responses=len(list(cache.glob("*.json"))),statuses=dict(statuses),
        new_requests=requested,scope=protocol["scope"],semantic_accuracy="not_evaluated")
    write_json(folder/"server_summary.json",summary)
    if statuses["request_failed"]:raise RuntimeError("Server request failed; stopped without changing inputs. Check connection before resume.")
    return summary


def verified_predictions(folder):
    records,schema,protocol,metadata=map(read,[folder/"inputs.json",folder/"schema.json",folder/"protocol.json",folder/"inference_manifest.json"])
    if metadata["model"]!=EXPECTED_MODEL:raise ValueError("Unexpected extraction model for the Qwen demo")
    if digest(folder/"inputs.json")!=protocol["inputs_sha256"] or digest(folder/"schema.json")!=protocol["schema_sha256"]:
        raise ValueError("Changed frozen inputs")
    if metadata["inputs_sha256"]!=protocol["inputs_sha256"] or metadata["schema_sha256"]!=protocol["schema_sha256"] or metadata["system"]!=SYSTEM:
        raise ValueError("Inference/input mismatch")
    for key,name in [("component_sha256","scientific_claim_component.py"),("annotation_sha256","claim_annotation_protocol.py"),("runner_sha256","qwen_demo_component.py")]:
        if metadata[key]!=digest(Path(__file__).with_name(name)):raise ValueError("Different component code: "+name)
    result={};statuses={}
    for r in records:
        path=folder/"responses"/(r["id"]+".json")
        if not path.exists():statuses[r["id"]]="missing_response";continue
        response=read(path)
        expected=request_key(r,schema,metadata["model"],metadata["endpoint_fingerprint"],metadata["max_tokens"],False,metadata["reasoning_effort"])
        if response.get("request_key")!=expected or response.get("record_id")!=r["id"]:raise ValueError("Response key mismatch")
        statuses[r["id"]]=response["status"]
        if response["status"]=="predicted":
            if response.get("finish_reason")!="stop" or response.get("served_model")!=metadata["model"]:raise ValueError("Wrong/incomplete served model")
            parsed=validate_prediction(json.loads(response["raw"]),r["tokens"],schema)
            if parsed!=response["prediction"]:raise ValueError("Stored prediction differs from raw response")
            result[r["id"]]=parsed
    return records,result,statuses,metadata


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",type=Path,required=True)
    p.add_argument("--max-requests",type=int)
    p.add_argument("--model")
    p.add_argument("--max-tokens",type=int,default=4096)
    p.add_argument("--retry-requests",action="store_true",help="Retry communication failures only; previous responses are preserved")
    a=p.parse_args();print(json.dumps(infer(a.run,a.max_requests,a.model,a.max_tokens,a.retry_requests),ensure_ascii=False))
