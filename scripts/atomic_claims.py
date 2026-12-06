"""Validate model-defined claim groups and materialize exact evidence windows."""
from copy import deepcopy
import json
from pathlib import Path
from kg_bundle import uid,digest,write_json,write_rows

def ground_claim_windows(value,tokens):
    """Expand redundant claim windows to their already explicit token evidence."""
    result=deepcopy(value);audit=[]
    for index,claim in enumerate(result.get("claims",[])):
        if not isinstance(claim,dict):continue
        window=claim.get("evidence");indices=claim.get("events")
        if not isinstance(window,list) or len(window)!=2 or any(type(x)is not int for x in window) or not 0<=window[0]<window[1]<=len(tokens):continue
        if not isinstance(indices,list) or not indices or any(type(i)is not int or not 0<=i<len(result.get("events",[])) for i in indices):continue
        spans=[]
        for i in indices:
            event=result["events"][i]
            spans.extend([event.get("predicate")]+[p.get("span") for p in event.get("participants",[])]+[q.get("span") for q in event.get("qualifiers",[])])
        if any(not isinstance(s,list) or len(s)!=2 or any(type(x)is not int for x in s) or not 0<=s[0]<s[1]<=len(tokens) for s in spans):continue
        grounded=[min([window[0]]+[s[0] for s in spans]),max([window[1]]+[s[1] for s in spans])]
        if grounded!=window:
            claim["evidence"]=grounded
            audit.append(dict(claim=index,original=window,grounded=grounded,basis="exact_predicate_participant_qualifier_token_union_no_semantic_repair"))
    return result,audit

def validate_claims(value,tokens,required=False):
    claims=value.get("claims")
    if claims is None:
        if required:raise ValueError("Paragraph D must identify claim groups, not a paragraph summary")
        return
    if not isinstance(claims,list):raise ValueError("claims must be a list")
    seen=set()
    for claim in claims:
        if not isinstance(claim,dict) or set(claim)!={"events","evidence","focus"}:raise ValueError("Invalid claim fields")
        indices=claim["events"];window=claim["evidence"]
        if not isinstance(indices,list) or not indices:raise ValueError("Empty claim")
        if not isinstance(window,list) or len(window)!=2 or any(type(x)is not int for x in window) or not 0<=window[0]<window[1]<=len(tokens):raise ValueError("Invalid claim evidence")
        if not isinstance(claim["focus"],list) or any(not isinstance(x,str) or not x.strip() for x in claim["focus"]):raise ValueError("Invalid claim focus")
        for index in indices:
            if type(index)is not int or not 0<=index<len(value["events"]) or index in seen:raise ValueError("Invalid/duplicate claim event")
            seen.add(index);event=value["events"][index]
            spans=[event["predicate"]]+[p["span"] for p in event["participants"]]+[q["span"] for q in event["qualifiers"]]
            if any(a<window[0] or b>window[1] for a,b in spans):raise ValueError("Claim evidence omits event roles or qualifiers")
            if any(p["event"] is not None and p["event"] not in indices for p in event["participants"]):raise ValueError("Nested event must stay in its claim")
    if seen!=set(range(len(value["events"]))):raise ValueError("Ungrouped events")

def materialize(events,records,folder,nlp):
    rows=[];groups=[];by_parent={r["id"]:r for r in records}
    for parent,record in by_parent.items():
        path=Path(folder)/(parent+".response.json")
        saved=json.loads(path.read_text(encoding="utf-8"))
        if saved["status"]!="valid":continue
        prediction=saved["prediction"];validate_claims(prediction,record["tokens"],required=True)
        doc=nlp(record["text"])
        parent_events={uid("event","kg_native_event_scoped_v3",parent,i):i for i in range(len(prediction["events"]))}
        for index,claim in enumerate(prediction["claims"]):
            a,b=claim["evidence"];start,end=doc[a].idx,doc[b-1].idx+len(doc[b-1])
            cid=uid("claim",parent,index,claim["events"],start,end)
            members=[e for e in events if parent_events.get(e["event_id"]) in claim["events"] and e["event_id"] in parent_events]
            for event in members:
                event.update(proposition_id=cid,parent_proposition_id=parent,parent_quote=record["text"],parent_start_char=start,quote=record["text"][start:end],claim_focus=claim["focus"])
                event.update(section_role=record.get("section_role","body"),heading_path=record.get("heading_path",[]),abstract_basis=record.get("abstract_basis"))
                for part in [event["predicate"],*event["arguments"],*event.get("qualifiers",[]),*event.get("conditions",[])]:
                    if not part.get("implicit") and not part.get("external_subject"):
                        part["start"]-=start;part["end"]-=start
            rows.append(dict(proposition_id=cid,parent_proposition_id=parent,source=record["source"],quote=record["text"][start:end],statement=record["text"][start:end],unit_id=record["unit_id"],pdf_page=record.get("pdf_page"),start_char=start,end_char=end,concept_ids=sorted({c for e in members for arg in e["arguments"] for c in arg["concept_ids"]}),frames=[],cues=dict(negation=[],modality=[],conditional_markers=[],condition_fragments=[]),source_origin="model_claim_exact_paragraph_window",statement_origin="verbatim_claim_evidence",atomicity="model_semantic_claim_group",focus_concepts=claim["focus"]))
            rows[-1].update(section_role=record.get("section_role","body"),heading_path=record.get("heading_path",[]),abstract_basis=record.get("abstract_basis"))
            groups.append(dict(claim_id=cid,paragraph_id=parent,event_ids=[e["event_id"] for e in members],evidence_start=start,evidence_end=end,focus=claim["focus"]))
    return rows,groups

def write_claim_revision(raw,output,rows):
    raw,output=Path(raw),Path(output);output.mkdir()
    manifest=deepcopy(json.loads((raw/"manifest.json").read_text(encoding="utf-8")))
    write_json(output/"propositions.json",rows);write_json(output/"alignments.json",[])
    links=[dict(proposition_id=r["proposition_id"],node_id=c,basis="D_claim_participant_not_equivalence") for r in rows for c in r["concept_ids"] if not c.startswith("concept_")]
    write_rows(output/"proposition_concepts.csv",links,["proposition_id","node_id","basis"])
    write_rows(output/"concept_edge_propositions.csv",[],["edge_id","proposition_id","basis"])
    manifest.update(provider="topdown_atomic",parent_directory=str(raw.resolve()),parent_manifest_sha256=digest(raw/"manifest.json"),counts=dict(claims=len(rows),base=sum(r["source"]=="base" for r in rows),paper=sum(r["source"]=="paper" for r in rows)))
    manifest["files"]={p.name:digest(p) for p in output.iterdir()}
    write_json(output/"manifest.json",manifest)
