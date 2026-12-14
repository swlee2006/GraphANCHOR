"""Build a bounded Qwen event revision compatible with the existing web demo."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import time

import spacy

from event_graph import VERSION, nominal_participants, normal, relation_objects, validate_objects
from kg_bundle import digest, uid, validate_bundle, write_json
from proposition_highlights import rank_highlights
from contextual_background_candidates import build_context_plan
from paper_abstract import extract_abstract
from retrieve_textbook_scope import build_bm25_index, bm25_scores, lexical_tokens
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from proposition_pipeline import read_result
from native_extraction import run as infer

ROOT = Path(__file__).resolve().parents[1]


def select(propositions, paper_limit, base_limit, abstract=None, audit=None):
    ranked = rank_highlights(propositions, limit=max(len(propositions), 1), abstract=abstract)["sources"]
    lookup = {p["proposition_id"]:p for p in propositions}
    chosen = []
    for source, limit in (("paper",paper_limit),):
        eligible = [p for p in propositions if p["source"] == source and
                    p.get("source_origin") != "bundle_glossary_evidence" and len(p["quote"].split()) >= 6]
        allowed = {p["proposition_id"] for p in eligible}
        ordered = [lookup[x["proposition_id"]] for x in ranked[source] if x["proposition_id"] in allowed]
        seen = {p["proposition_id"] for p in ordered}
        ordered.extend(p for p in eligible if p["proposition_id"] not in seen)
        if limit>3 and len(ordered)>3:
            anchors=ordered[:3]
            neighbor_index=build_bm25_index([dict(text=p["quote"]) for p in ordered[3:]],include_context=False)
            scores=[0.0]*len(ordered[3:])
            for anchor in anchors:
                for i,score in enumerate(bm25_scores(anchor["quote"],neighbor_index)):
                    scores[i]+=float(score)
            # Original importance order breaks ties; no new LLM call or forced relationship.
            neighbors=sorted(enumerate(ordered[3:]),key=lambda pair:(-scores[pair[0]],pair[0]))
            ordered=anchors+[p for _,p in neighbors]
        chosen.extend(ordered[:limit])
    base = [p for p in propositions if p["source"] == "base" and
            p.get("source_origin") != "bundle_glossary_evidence" and len(p["quote"].split()) >= 6]
    index = build_bm25_index([dict(text=p["quote"]) for p in base], include_context=False)
    queues = []
    for paper in chosen:
        query = set(lexical_tokens(paper["quote"])) - ENGLISH_STOP_WORDS
        candidates = []
        for p, score in zip(base, bm25_scores(paper["quote"], index)):
            shared = sorted(query & (set(lexical_tokens(p["quote"])) - ENGLISH_STOP_WORDS))
            accepted = float(score) > 0 and len(shared) >= 2
            if audit is not None:
                audit.append(dict(paper_id=paper["proposition_id"], base_id=p["proposition_id"],
                                  bm25=float(score), shared_terms=shared, eligible=accepted))
            if accepted: candidates.append((float(score), p))
        queues.append([p for _, p in sorted(candidates, key=lambda pair: (-pair[0], pair[1]["proposition_id"]))])
    # Each paper claim gets a retrieval opportunity before consuming more scope.
    selected_base = []; seen = set()
    while len(selected_base) < base_limit and any(queues):
        for queue in queues:
            while queue and queue[0]["proposition_id"] in seen: queue.pop(0)
            if queue and len(selected_base) < base_limit:
                p = queue.pop(0); seen.add(p["proposition_id"]); selected_base.append(p)
    chosen.extend(selected_base)
    return chosen


def add_glossary(propositions, bundle_data, nlp, events, concepts):
    """Retain publisher-provided definitions without asking Qwen to recreate them."""
    evidence={e["evidence_id"]:e for e in bundle_data["evidence.csv"] if e["kind"]=="glossary_definition"}
    nodes={n["node_id"]:n for source in ("base","paper") for n in bundle_data[source+"_nodes.csv"]}
    for p in propositions:
        if p.get("source_origin")!="bundle_glossary_evidence":continue
        row=evidence.get(p["unit_id"]);node=nodes.get(row["subject_id"]) if row else None
        if not node:continue
        doc=nlp(p["quote"])
        subject=uid("concept",normal(node["label"]))
        existing=concepts.setdefault(subject,dict(concept_id=subject,label=node["label"],sources=["base"],
            core_node_ids=[],identity_basis="exact_normalized_label_not_disambiguated"))
        existing["sources"]=sorted(set(existing["sources"])|{"base"})
        existing["core_node_ids"]=sorted(set(existing.get("core_node_ids",[]))|{node["node_id"]})
        descriptions=[]
        for part in nominal_participants(doc,0,len(p["quote"])):
            cid=uid("concept",normal(part["label"]))
            existing=concepts.setdefault(cid,dict(concept_id=cid,label=part["label"],sources=["base"],
                core_node_ids=[],identity_basis="exact_normalized_label_not_disambiguated"))
            existing["sources"]=sorted(set(existing["sources"])|{"base"})
            descriptions.append(cid)
        arguments=[dict(role="DESCRIPTION",text=p["quote"],start=0,end=len(p["quote"]),
                        concept_ids=sorted(set(descriptions)),mentioned_concept_ids=[],event_ids=[],
                        grounding="publisher_definition",binding_status="publisher_definition"),
                   dict(role="DEFINED",text="",start=0,end=0,concept_ids=[subject],mentioned_concept_ids=[],
                        event_ids=[],grounding="publisher_evidence_subject_id",binding_status="bound",external_subject=True)]
        events.append(dict(event_id=uid("event","publisher_glossary",p["proposition_id"]),
            proposition_id=p["proposition_id"],source="base",predicate=dict(text="",start=0,end=0,lemma="defined_as",implicit=True),
            arguments=arguments,modifiers={},qualifiers=[],conditions=[],quote=p["quote"],pdf_page=p.get("pdf_page"),
            unit_id=p["unit_id"],extraction_method="publisher_glossary",semantic_status="publisher_definition_binding",
            definition_concept_id=subject,display_eligible=True,reporting_event=False,ranking_score=0,
            background_retrieval_scores={},diagnostics=[]))
        events[-1].update(knowledge_types=["definition"],typing_status="classified",
                          typing_basis="publisher_glossary_not_model_inference")


def build(bundle, raw, output, progress=None, paper_limit=12, base_limit=18, effort="low", reuse_responses=None,
          context_mode="previous", context_responses=None, seed_cache=None, full_document=False, timeout=None):
    started = time.perf_counter()
    if output.exists():raise ValueError("Use a fresh event revision directory")
    raw_data = read_result(bundle, raw)
    metadata = json.loads((bundle/"run_manifest.json").read_text(encoding="utf-8")).get("metadata", {})
    paper_pdf = Path(metadata.get("paper_pdf", ""))
    abstract = extract_abstract(paper_pdf) if paper_pdf.is_file() else dict(status="paper_pdf_unavailable",text="")
    retrieval_audit = []
    if raw_data["manifest"].get("provider")=="topdown":
        props=[p for source,limit in (("paper",paper_limit),("base",base_limit)) for p in
               [r for r in raw_data["propositions"] if r["source"]==source][:limit]]
    else: props = select(raw_data["propositions"],paper_limit,base_limit,abstract,retrieval_audit)
    if not any(p["source"]=="paper" for p in props):raise ValueError("No eligible paper sentences")
    nlp=spacy.load("en_core_web_sm",disable=["ner"])
    records=[dict(id=p["proposition_id"],proposition_id=p["proposition_id"],source=p["source"],
                  text=p["quote"],tokens=[t.text for t in nlp(p["quote"])],unit_id=p["unit_id"],
                  pdf_page=p.get("pdf_page"),section_role=p.get("section_role","body"),heading_path=p.get("heading_path",[]),abstract_basis=p.get("abstract_basis"),**({"orientation":p["orientation"]} if p.get("orientation") else {})) for p in props]
    output.mkdir(parents=True)
    input_path=output/"inputs.json"
    write_json(input_path,records)
    topdown=raw_data["manifest"].get("provider")=="topdown"
    write_json(output/"scope_selection.json",dict(abstract=abstract, retrieval=retrieval_audit,
               selected_ids=[p["proposition_id"] for p in props],
               basis="structural_focus_paragraph_selection" if topdown else "abstract_guided_paper_importance_then_paper_conditioned_BM25_base_round_robin",
               input_unit="paragraph" if topdown else "sentence",
               minimum_shared_nonstop_terms=None if topdown else 2, full_document=full_document))
    if progress:write_json(progress,dict(stage="qwen_extraction",total=len(records),status="running"))
    # Stored inside the new revision; no original output is overwritten.
    folder=output/"qwen_requests"/effort
    if reuse_responses is None:
        infer(effort,len(records),input_path,output/"qwen_requests",progress,max_tokens=8192 if topdown else 4096,seed_cache=seed_cache,timeout=timeout or (300 if topdown else 180),thinking_mode=os.environ.get("GRAPHANCHOR_QWEN_THINKING","server_default"),stop_on_schema_failure=not full_document)
    else:
        from kg_native_qwen import SYSTEM, adapt, request, validate
        previous=Path(reuse_responses)/"qwen_requests"/effort
        protocol=json.loads((previous/"protocol.json").read_text(encoding="utf-8"))
        old_inputs=json.loads((previous/"inputs.json").read_text(encoding="utf-8"))
        if old_inputs != records or protocol["system"] != SYSTEM or protocol["effort"] != effort:
            raise ValueError("Replay input or prompt differs; refusing to reuse responses")
        shutil.copytree(previous,folder)
        for record in records:
            saved_request=json.loads((folder/(record["id"]+".request.json")).read_text(encoding="utf-8"))
            if saved_request["messages"] != request(record):raise ValueError("Replay request differs")
            saved=json.loads((folder/(record["id"]+".response.json")).read_text(encoding="utf-8"))
            if saved["status"]=="valid":
                validate(saved["prediction"],record["tokens"])
                write_json(folder/(record["id"]+".graph.json"),adapt(record,saved["prediction"],nlp))
    summary=json.loads((folder/"summary.json").read_text(encoding="utf-8"))
    concepts={};events=[];audit=[]
    for record in records:
        response=json.loads((folder/(record["id"]+".response.json")).read_text(encoding="utf-8"))
        audit.append(dict(proposition_id=record["id"],status=response["status"],seconds=response["seconds"],
                          reason=response.get("error") or response.get("error_type"),failure_category=response.get("failure_category"),type_scope_uncertainties=len(response.get("annotation_uncertainties",[]))))
        if response["status"]!="valid":continue
        graph=json.loads((folder/(record["id"]+".graph.json")).read_text(encoding="utf-8"))
        events.extend(graph["events"])
        for concept in graph["concepts"]:
            current=concepts.setdefault(concept["concept_id"],concept)
            current["sources"]=sorted(set(current["sources"])|set(concept["sources"]))
    from kg_native_identity import bind_concepts
    bundle_data=validate_bundle(bundle)
    add_glossary(raw_data["propositions"],bundle_data,nlp,events,concepts)
    concepts, identity_audit = bind_concepts(events, concepts, nlp,
        bundle_data["base_nodes.csv"]+bundle_data["paper_nodes.csv"])
    context_summary=dict(mode=context_mode,requests=0)
    if context_mode!="off":
        from kg_native_context import prepare, infer as resolve, apply as apply_context, validate as validate_context, SYSTEM as CONTEXT_SYSTEM
        routing_audit=[]
        context_records=prepare(events,raw_data["propositions"],nlp,concepts=concepts,routing_audit=routing_audit)
        write_json(output/"context_routing_audit.json",routing_audit)
        write_json(output/"context_inputs.json",context_records)
        if progress:write_json(progress,dict(stage="qwen_context_resolution",status="running",total=len(context_records)))
        context_folder=output/"context_requests"
        if context_responses:
            cached=Path(context_responses)
            if json.loads((cached/"inputs.json").read_text(encoding="utf-8"))!=context_records:
                raise ValueError("Cached context input differs")
            protocol=json.loads((cached/"protocol.json").read_text(encoding="utf-8"))
            if protocol["system"]!=CONTEXT_SYSTEM or protocol["effort"]!=effort:raise ValueError("Cached context prompt differs")
            shutil.copytree(cached,context_folder)
            context_values={}
            for record in context_records:
                saved=json.loads((context_folder/(record["id"]+".json")).read_text(encoding="utf-8"))
                if saved["status"]=="valid":context_values[record["id"]]=validate_context(saved["prediction"],record)
        else:context_values=resolve(context_records,context_folder,effort,progress,
            seed_cache=Path(seed_cache).parents[1]/"context_requests" if seed_cache else None)
        concepts,context_audit=apply_context(events,concepts,context_records,context_values)
        concepts,post_identity=bind_concepts(events,concepts,nlp,bundle_data["base_nodes.csv"]+bundle_data["paper_nodes.csv"])
        write_json(output/"context_audit.json",context_audit)
        write_json(output/"context_identity_audit.json",post_identity)
        context_summary=dict(mode=context_mode,requests=len(context_records),valid_responses=len(context_values),
            statuses=dict(Counter(a["status"] for a in context_audit)),
            inference=json.loads((context_folder/"summary.json").read_text(encoding="utf-8")),
            replayed=context_responses is not None,semantic_status="source_grounded_candidates_not_adjudicated")
    if topdown:
        from atomic_claims import materialize,write_claim_revision
        claim_rows,claim_groups=materialize(events,records,folder,nlp)
        claim_raw=output/"claim_propositions"
        write_claim_revision(raw,claim_raw,claim_rows)
        write_json(output/"claim_groups.json",claim_groups)
        raw=claim_raw
    validate_objects(events,list(concepts.values()))
    if not any(e["source"]=="paper" and e["display_eligible"] for e in events):
        raise ValueError("Qwen did not produce a displayable paper event; inspect saved requests and audit")
    relations=relation_objects(events)
    duration=round(time.perf_counter()-started,3)
    counts=dict(events=len(events),qwen_events=sum(e["extraction_method"]!="publisher_glossary" for e in events),
                glossary_events=sum(e["extraction_method"]=="publisher_glossary" for e in events),
                source_pool=len(records),source_statuses=dict(Counter(a["status"] for a in audit)),
                candidate_counts=dict(Counter(p["source"] for p in raw_data["propositions"])),
                selected_counts=dict(Counter(p["source"] for p in props)),
                source_counts={s:dict(input_sentences=sum(r["source"]==s for r in records),
                                      events=sum(e["source"]==s for e in events)) for s in ("base","paper")})
    manifest=dict(version=VERSION,component="kg_native_qwen_v1",bundle_sha256=digest(bundle/"run_manifest.json"),
        raw_manifest_sha256=digest(raw/"manifest.json"),models=dict(model=json.loads((folder/'protocol.json').read_text(encoding='utf-8')).get('model','unspecified'),
        archive_sha256=digest(ROOT/"scripts/kg_native_qwen.py"),reasoning_effort=effort,
        thinking_mode=os.environ.get("GRAPHANCHOR_QWEN_THINKING","server_default")),
        counts=counts,seconds=duration,anchor=dict(proposition_ids=[],basis="bounded_source_centrality_selection"),
        selection=dict(method="abstract_guided_paper_then_conditioned_BM25_base",abstract=abstract,paper_limit=paper_limit,base_limit=base_limit,
            selected_ids=[p["proposition_id"] for p in props],status="bounded_not_complete_not_validated_importance"),
        limitations=["Only selected source sentences were analyzed; omitted sentences are not evidence of missing knowledge.",
            "Qwen output is unreviewed; passive roles, pronouns and logical scope may be wrong.",
            "Role edges and lexical background matches are not verified causal or educational prerequisite relations.",
            "Native source concepts derive from validated D spans; the empty CSV bootstrap is not an extracted graph.",
            "Publisher glossary definitions are preserved independently of Qwen extraction."])
    manifest["composition_code_sha256"] = {name:digest(ROOT/"scripts"/name) for name in
        ("kg_native_demo_build.py","kg_native_identity.py","kg_native_context.py","contextual_background_candidates.py","paper_abstract.py")}
    manifest["context_resolution"]=context_summary
    manifest["D_contract"] = dict(version="kg_native_event_scoped_v3",
        input_unit="paragraph" if topdown else "sentence",
        typing_granularity="event_assertion",unknown="empty_types_not_missing_knowledge",
        types_inferred_during_extraction=True)
    if full_document:
        manifest["selection"].update(method="all_recognized_paper_paragraphs",status="full_requested_scope_not_guaranteed_extraction_success")
        manifest["limitations"][0]="All recognized paper abstract/body paragraphs were requested; failed/empty D is unresolved, not missing textbook knowledge."
        if metadata.get("source_inventory")=="empty_bootstrap_native_D_outputs_are_authoritative":
            manifest["limitations"][3]="The empty CSV bootstrap contains no inferred knowledge; native D outputs are authoritative."
    manifest["inference"] = dict(reused_responses=reuse_responses is not None,
        source_revision=str(reuse_responses) if reuse_responses else None,
        original_call_seconds=sum(a["seconds"] for a in audit),
        original_run_seconds=json.loads((Path(reuse_responses)/"manifest.json").read_text(encoding="utf-8"))["seconds"] if reuse_responses else duration,
        prompt_sha256=digest(folder/"protocol.json"))
    data=dict(events=events,concepts=list(concepts.values()),relations=relations,manifest=manifest)
    plan=build_context_plan(data,require_core_anchor=True)
    manifest["quality_diagnostics"] = dict(
        shared_concepts=[c["label"] for c in concepts.values() if set(c["sources"])=={"base","paper"}],
        paper_sentences_with_background_candidates=len({e["proposition_id"] for e in events
            if e["source"]=="paper" and plan["candidates"].get(e["event_id"])}),
        background_candidate_count=sum(len(v) for v in plan["candidates"].values()),
        interpretation="Retrieval candidates and shared concepts are not proof of explanatory coverage or prerequisites.")
    manifest["explanation_plan_code_sha256"]=digest(ROOT/"scripts/proposition_paths.py")
    for name,value in (("events.json",events),("concepts.json",list(concepts.values())),
                       ("event_relations.json",relations),("audit.json",audit),("identity_audit.json",identity_audit),("explanation_plan.json",plan)):
        write_json(output/name,value)
    manifest["files"]={p.name:digest(p) for p in output.iterdir() if p.is_file() and p.name!="manifest.json"}
    write_json(output/"manifest.json",manifest)
    if progress:write_json(progress,dict(stage="complete",status="complete",seconds=duration,counts=counts))
    print(json.dumps(dict(seconds=duration,counts=counts),ensure_ascii=False),flush=True)
    return manifest


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","raw","output"):parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--progress-file",type=Path)
    parser.add_argument("--paper-limit",type=int,default=12)
    parser.add_argument("--base-limit",type=int,default=18)
    parser.add_argument("--effort",choices=["low","none"],default="low")
    parser.add_argument("--reuse-responses",type=Path,help="Offline rebuild only when every source sentence and prompt matches exactly")
    parser.add_argument("--context-mode",choices=["previous","off"],default="previous")
    parser.add_argument("--context-responses",type=Path,help="Replay exactly matching context requests without model calls")
    parser.add_argument("--seed-cache",type=Path,help="Reuse only valid D responses with identical request keys")
    args=parser.parse_args()
    if args.paper_limit<1 or args.base_limit<0:parser.error("Invalid sentence budgets")
    build(args.bundle,args.raw,args.output,args.progress_file,args.paper_limit,args.base_limit,args.effort,args.reuse_responses,args.context_mode,args.context_responses,args.seed_cache)
