"""Source-grounded n-ary relation objects and a concept-centric projection."""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from kg_bundle import digest,uid,validate_bundle,write_json
from proposition_pipeline import read_result
from semantic_propositions import fragment_reason

ROOT=Path(__file__).resolve().parents[1]
VERSION="nary_role_events_v1"
REPORTING={"show","find","report","observe","suggest","test","examine","demonstrate","identify","highlight","reveal","conclude","propose"}
ROLE_LABELS={"ARG0":"주체 후보","ARG1":"대상 후보","ARG2":"추가 참여자","ARGM-CND":"조건","ARGM-NEG":"부정","ARGM-MOD":"양태","ARGM-LOC":"위치","ARGM-TMP":"시간","DEFINED":"정의 대상","DESCRIPTION":"정의 내용"}


def normal(text):return re.sub(r"\s+"," ",text.strip()).casefold()


def nominal_participants(doc, start, end, predicate_index=None):
    """Source-grounded primary participants shared by production and evaluation."""
    output = []
    for chunk in doc.noun_chunks:
        if not (start <= chunk.start_char and chunk.end_char <= end and chunk.root.pos_ in {"NOUN", "PROPN"}):
            continue
        verb = next((t for t in chunk.root.ancestors if t.pos_ in {"VERB", "AUX"}), None)
        if predicate_index is not None and verb is not None and verb.i != predicate_index and start <= verb.idx < end:
            continue
        first = chunk.start + int(chunk[0].pos_ == "DET")
        span = doc[first:chunk.end]
        if span.text and len(span.text.split()) <= 9 and not fragment_reason(span.text):
            output.append(dict(label=span.text, start=span.start_char, end=span.end_char))
    return output


def spans_from_bio(tags):
    output=[];current=None
    for i,tag in enumerate(tags+["O"]):
        if tag=="O" or tag.startswith("B-") or current and tag[2:]!=current["role"]:
            if current:output.append(current);current=None
        if tag!="O":
            if current is None:current=dict(role=tag[2:],start_token=i,end_token=i+1)
            else:current["end_token"]=i+1
    return output


def validate_objects(events,concepts):
    ids={e["event_id"] for e in events};lookup={c["concept_id"]:c for c in concepts}
    if len(ids)!=len(events):raise ValueError("Duplicate event identity")
    for event in events:
        text=event["quote"]
        for part in [event["predicate"]]+event["arguments"]:
            if part.get("implicit") or part.get("external_subject"):
                if part["text"] or part["start"] or part["end"]:raise ValueError("Implicit predicate/subject must not fabricate a span")
                continue
            a,b=part["start"],part["end"]
            if not 0<=a<b<=len(text) or text[a:b]!=part["text"]:raise ValueError("Ungrounded event span")
        for arg in event["arguments"]:
            if any(c not in lookup for c in arg["concept_ids"]):raise ValueError("Missing participant")
            if any(c not in ids or c==event["event_id"] for c in arg.get("event_ids",[])):raise ValueError("Invalid nested reference")


def relation_objects(events,explicit=()):
    relations=[]
    def add(a,b,kind,concepts=(),basis=""):
        relations.append(dict(relation_id=uid("er",a["event_id"],b["event_id"],kind),source=a["event_id"],target=b["event_id"],kind=kind,
                              concept_ids=sorted(concepts),basis=basis,epistemic_status="structural_link_not_verified_prerequisite"))
    def core(e):return {c for a in e["arguments"] if a["role"].startswith("ARG") and not a["role"].startswith("ARGM") for c in a["concept_ids"]}
    for i,a in enumerate(events):
        left=core(a)
        for b in events[i+1:]:
            right=core(b);shared=left&right
            for definition,other in ((a,b),(b,a)):
                targets={c for arg in definition["arguments"] if arg["role"]=="DEFINED" for c in arg["concept_ids"]}
                overlap=targets&core(other)
                if overlap:add(definition,other,"defines_participant",overlap,"publisher_glossary_subject_and_exact_participant_identity")
            if shared:
                signature=lambda e:sorted((arg["role"],tuple(sorted(arg["concept_ids"]))) for arg in e["arguments"] if arg["role"].startswith("ARG") and arg["concept_ids"])
                same=a["predicate"]["lemma"]==b["predicate"]["lemma"] and signature(a)==signature(b) and a["modifiers"]==b["modifiers"]
                add(a,b,"same_role_structure_candidate" if same else "shared_participant",shared,"predicate_roles_and_modifiers_match" if same else "shared_participant_identity_only_not_causation_or_entailment")
            elif event_terms(a)&event_terms(b):
                add(a,b,"shared_term",event_terms(a)&event_terms(b),"source_grounded_term_overlap_not_same_event_or_entailment")
    by_id={e["event_id"]:e for e in events}
    for event in events:
        for arg in event["arguments"]:
            for target in arg.get("event_ids",[]):add(by_id[target],event,"embedded_content",(),"event_predicate_inside_parent_argument_span")
    relations.extend(explicit)
    return relations


def build(bundle,raw_folder,output,role_python=None,progress_file=None):
    import spacy
    started=time.time();bundle,raw_folder,output=map(Path,(bundle,raw_folder,output))
    if output.exists():raise ValueError("Use a new event revision")
    def progress(stage,**kw):
        value=dict(status="running",stage=stage,seconds=round(time.time()-started,1),**kw)
        print(json.dumps(value),flush=True)
        if progress_file:write_json(progress_file,value)
    raw=read_result(bundle,raw_folder);data=validate_bundle(bundle)
    nlp=spacy.load("en_core_web_sm",disable=["ner"])
    all_nodes=[n for s in ("base","paper") for n in data[s+"_nodes.csv"]]
    evidence={e["evidence_id"]:e for e in data["evidence.csv"]}
    core_by_id={n["node_id"]:n for n in all_nodes}
    concepts={};core_concepts={}
    def concept(label,source,core_id=None):
        key=uid("concept",normal(label))
        if key not in concepts:concepts[key]=dict(concept_id=key,label=label,sources=[],core_node_ids=[],identity_basis="exact_normalized_label_not_disambiguated")
        c=concepts[key]
        if source not in c["sources"]:c["sources"].append(source)
        if core_id and core_id not in c["core_node_ids"]:c["core_node_ids"].append(core_id)
        return key
    for node in all_nodes:core_concepts[node["node_id"]]=concept(node["label"],"base" if node["node_id"].startswith("base_") else "paper",node["node_id"])
    docs={};eligible=[];audit=[];jobs=[]
    for p,doc in zip(raw["propositions"],nlp.pipe([p["quote"] for p in raw["propositions"]],batch_size=32)):
        reason=fragment_reason(p["quote"])
        if not p["quote"].rstrip().endswith((".","!","?",'"',"\u201d", ")")):reason=reason or "unfinished_source_fragment"
        if len(p["quote"].split())<6:reason=reason or "too_short"
        if reason:audit.append(dict(proposition_id=p["proposition_id"],status="excluded",reason=reason));continue
        docs[p["proposition_id"]]=doc;eligible.append(p)
        if p.get("source_origin")=="bundle_glossary_evidence":continue
        for token in doc:
            if token.pos_=="VERB" or token.pos_=="AUX" and token.dep_=="ROOT":
                jobs.append(dict(job_id=uid("job",p["proposition_id"],token.i),proposition_id=p["proposition_id"],predicate_index=token.i,
                                 words=[t.text for t in doc],lemma=token.lemma_))
    progress("role_model",predicates=len(jobs),propositions=len(eligible))
    with tempfile.TemporaryDirectory(prefix="roles-",dir=bundle.parent) as temporary:
        work=Path(temporary);write_json(work/"jobs.json",jobs)
        command=[str(role_python or ROOT/"external_models/pure-env/Scripts/python.exe"),"-X","utf8",str(ROOT/"scripts/role_model.py"),"--input",str(work/"jobs.json"),"--output",str(work/"roles.json"),"--cache",str(bundle.parent/"event_role_cache.json")]
        subprocess.run(command,check=True,cwd=ROOT)
        predictions=json.loads((work/"roles.json").read_text(encoding="utf-8"))
    by_job={r["job_id"]:r for r in predictions["results"]}
    by_prop={p["proposition_id"]:p for p in eligible};events=[]
    retrieval=defaultdict(dict)
    for alignment in raw["alignments"]:
        retrieval[alignment["paper_proposition_id"]][alignment["base_proposition_id"]]=alignment["score"]
    def argument(p,doc,role,a,b,predicate_index=None):
        text=p["quote"][a:b];found=[]
        for node in all_nodes:
            # Binding to a quote is required even if the upstream node exists.
            matches=list(re.finditer(r"(?<!\w)"+re.escape(node["label"])+r"(?!\w)",text,re.I))
            def local_match(match):
                span=doc.char_span(a+match.start(),a+match.end(),alignment_mode="expand")
                if span is None:return False
                verb=next((t for t in span.root.ancestors if t.pos_ in {"VERB","AUX"}),None)
                return predicate_index is None or verb is None or verb.i==predicate_index or not a<=verb.idx<b
            if any(local_match(m) for m in matches):
                cid=core_concepts[node["node_id"]]
                concept(node["label"],p["source"],node["node_id"]);found.append(cid)
        primary=[]
        for participant in nominal_participants(doc,a,b,predicate_index):
            primary.append(concept(participant["label"],p["source"]))
        primary=primary or found
        return dict(role=role,text=text,start=a,end=b,concept_ids=sorted(set(primary)),mentioned_concept_ids=sorted(set(found)),event_ids=[],
                    grounding="exact_source_span",binding_status="bound" if primary else "no_resolved_nominal_participant")
    def event(p,predicate,args,method):
        modifiers={a["role"]:[x["text"] for x in args if x["role"]==a["role"]] for a in args if a["role"].startswith("ARGM")}
        e=dict(event_id=uid("event",VERSION,p["proposition_id"],predicate["start"],method),proposition_id=p["proposition_id"],source=p["source"],
               predicate=predicate,arguments=args,modifiers=modifiers,quote=p["quote"],pdf_page=p.get("pdf_page"),unit_id=p["unit_id"],
               extraction_method=method,semantic_status="model_role_candidate" if method=="srl_bert" else "publisher_definition_binding",
               background_retrieval_scores=retrieval.get(p["proposition_id"],{}),
               diagnostics=[dict(role=a["role"],text=a["text"],reason=a["binding_status"]) for a in args if not a["concept_ids"] and not a["role"].startswith("ARGM")])
        e["display_eligible"]=len({c for a in args if not a["role"].startswith("ARGM") for c in a["concept_ids"]})>=2
        e["reporting_event"]=predicate["lemma"] in REPORTING
        events.append(e);return e
    for p in eligible:
        if p.get("source_origin")!="bundle_glossary_evidence":continue
        doc=docs[p["proposition_id"]];subject=evidence.get(p["unit_id"],{}).get("subject_id")
        if subject not in core_by_id:
            audit.append(dict(proposition_id=p["proposition_id"],status="partial",reason="glossary_subject_not_bound"));continue
        # Definition headword is an external, structured participant, not invented quote text.
        args=[argument(p,doc,"DESCRIPTION",0,len(p["quote"]))]
        e=event(p,dict(text="",start=0,end=0,lemma="defined_as",implicit=True),args,"publisher_glossary")
        e["definition_concept_id"]=core_concepts[subject]
        e["arguments"].append(dict(role="DEFINED",text="",start=0,end=0,concept_ids=[core_concepts[subject]],event_ids=[],grounding="publisher_evidence_subject_id",binding_status="bound",external_subject=True))
        e["display_eligible"]=True
    for job in jobs:
        p=by_prop[job["proposition_id"]];doc=docs[p["proposition_id"]];prediction=by_job[job["job_id"]]
        if prediction["status"]!="predicted":audit.append(dict(proposition_id=p["proposition_id"],job_id=job["job_id"],status="partial",reason=prediction["status"]));continue
        token=doc[job["predicate_index"]];parts=spans_from_bio(prediction["tags"])
        args=[]
        for span in parts:
            if span["role"]=="V":continue
            a=doc[span["start_token"]].idx;b=doc[span["end_token"]-1].idx+len(doc[span["end_token"]-1])
            args.append(argument(p,doc,span["role"],a,b,token.i))
        if not args:audit.append(dict(proposition_id=p["proposition_id"],job_id=job["job_id"],status="partial",reason="model_returned_no_arguments"));continue
        e=event(p,dict(text=token.text,start=token.idx,end=token.idx+len(token),lemma=token.lemma_,implicit=False,dependency=token.dep_),args,"srl_bert")
        if token.dep_ in {"amod","compound"}:
            e["display_eligible"]=False;e["display_suppression_reason"]="adjectival_or_compound_predicate_not_a_standalone_claim"
        e["role_model_mean_token_score"]=sum(prediction["token_scores"])/max(1,len(prediction["token_scores"]))
    by_sentence=defaultdict(list)
    for e in events:by_sentence[e["proposition_id"]].append(e)
    for e in events:
        for arg in e["arguments"]:
            if arg.get("external_subject") or arg["role"].startswith("ARGM"):continue
            arg["event_ids"]=[other["event_id"] for other in by_sentence[e["proposition_id"]] if other!=e and not other["predicate"].get("implicit") and arg["start"]<=other["predicate"]["start"]<other["predicate"]["end"]<=arg["end"] and not(other["predicate"]["start"]<=e["predicate"]["start"]<other["predicate"]["end"])]
    # External glossary subjects have no fabricated offset in the definition sentence.
    validate_objects(events,list(concepts.values()))
    explicit=[]
    for pid,sentence_events in by_sentence.items():
        doc=docs[pid]
        by_offset={e["predicate"]["start"]:e for e in sentence_events if not e["predicate"].get("implicit")}
        for token in doc:
            if token.idx not in by_offset:continue
            parent=next((a for a in token.ancestors if a.idx in by_offset),None)
            if parent is None:continue
            markers=[c for c in token.children if c.dep_ in {"mark","cc","advmod"}]
            cue=next((c for c in markers if c.lower_ in {"whereas","although","though","but","because","if","unless","when"}),None)
            if cue is None:continue
            kind="explicit_contrast" if cue.lower_ in {"whereas","although","though","but"} else "explicit_reason" if cue.lower_=="because" else "explicit_condition_or_time"
            left,right=by_offset[token.idx],by_offset[parent.idx]
            explicit.append(dict(relation_id=uid("er",left["event_id"],right["event_id"],kind),source=left["event_id"],target=right["event_id"],kind=kind,concept_ids=[],
                                 basis="dependency_clause_marker_and_governing_predicate",cue=dict(text=cue.text,start=cue.idx,end=cue.idx+len(cue)),
                                 quote=by_prop[pid]["quote"],epistemic_status="explicit_discourse_candidate_not_pedagogical_prerequisite"))
    relations=relation_objects(events,explicit)
    for e in events:
        e["qualifiers"]=[dict(role=a["role"],text=a["text"],start=a["start"],end=a["end"],method="srl_bert_argument_span") for a in e["arguments"] if a["role"].startswith("ARGM")]
        e["conditions"]=[dict(q,scope="this_predicate_candidate",kind="condition_or_time" if re.search(r"\bwhen\b",q["text"],re.I) else "conditional") for q in e["qualifiers"] if re.search(r"\b(?:if|unless|when|provided)\b",q["text"],re.I)]
        e["condition_status"]="explicit_candidates_extracted" if e["conditions"] else "no_explicit_conditional_detected_not_proof_of_unconditionality"
        e["polarity_status"]="explicit_negation_tag" if "ARGM-NEG" in e["modifiers"] else "no_explicit_negation_tag_not_truth_validation"
    represented={e["proposition_id"] for e in events}
    for p in eligible:
        if p["proposition_id"] not in represented:audit.append(dict(proposition_id=p["proposition_id"],status="partial",reason="no_recoverable_verbal_predicate_or_definition"))
    from semantic_propositions import choose_anchor
    anchor=choose_anchor(eligible,bundle)
    anchor_ids=set(anchor["proposition_ids"])
    for e in events:
        participants={c for a in e["arguments"] for c in a["concept_ids"]}
        core_roles={a["role"] for a in e["arguments"] if a["concept_ids"] and a["role"].startswith("ARG") and not a["role"].startswith("ARGM")}
        e["ranking_score"]=(3 if e["proposition_id"] in anchor_ids else 0)+min(len(participants),5)*.15+(0.4 if {"ARG0","ARG1"}<=core_roles else 0)-(2 if e["reporting_event"] else 0)-len(e["diagnostics"])*.2
    counts=dict(raw_propositions=len(raw["propositions"]),eligible_propositions=len(eligible),represented_propositions=len(represented),events=len(events),
                srl_events=sum(e["extraction_method"]=="srl_bert" for e in events),definitions=sum(e["extraction_method"]=="publisher_glossary" for e in events),
                arguments=sum(len(e["arguments"]) for e in events),bound_arguments=sum(bool(a["concept_ids"]) for e in events for a in e["arguments"]),
                relation_types=dict(Counter(r["kind"] for r in relations)),audit_reasons=dict(Counter(a["reason"] for a in audit)))
    manifest=dict(version=VERSION,raw_manifest_sha256=digest(raw_folder/"manifest.json"),bundle_sha256=digest(bundle/"run_manifest.json"),code_sha256=digest(__file__),role_adapter_sha256=digest(ROOT/"scripts/role_model.py"),
                  models=predictions["model"],anchor=anchor,counts=counts,seconds=round(time.time()-started,2),
                  references=dict(representation="https://www.w3.org/TR/swbp-n-aryRelations/",schema_inspiration_not_executed="https://github.com/siftech/SciClaim",executed_model="https://github.com/allenai/allennlp-models/blob/main/allennlp_models/structured_prediction/models/srl_bert.py"),
                  limitations=["SRL roles are predicted, not independently validated biomedical mechanisms.","ARG0/ARG1 are predicate-specific roles, not universal agent/patient labels.","K is an explicit terminology explanation request, not a verified necessary prerequisite.","Shared concepts and structural matches are not entailment or scientific support.","Exact normalized concept labels can conflate senses; scope remains the selected textbook material."])
    output.mkdir(parents=True)
    from proposition_paths import build_plan
    plan=build_plan(dict(events=events,concepts=list(concepts.values()),relations=relations,manifest=manifest))
    manifest["limitations"][2]="K is a textbook-derived background proposition candidate; educational necessity is not verified."
    manifest["explanation_plan_version"]=plan["version"]
    manifest["explanation_plan_code_sha256"]=digest(ROOT/"scripts/proposition_paths.py")
    manifest["background_retriever_code_sha256"]=digest(ROOT/"scripts/retrieve_textbook_scope.py")
    for name,value in (("events.json",events),("concepts.json",list(concepts.values())),("event_relations.json",relations),("audit.json",audit),("explanation_plan.json",plan)):write_json(output/name,value)
    manifest["files"]={p.name:digest(p) for p in output.iterdir()}
    write_json(output/"manifest.json",manifest);progress("complete",counts=counts)
    return manifest


def read_events(bundle,raw_folder,output,include_supplement=True):
    folder=Path(output);m=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    if m["version"]!=VERSION or m["bundle_sha256"]!=digest(Path(bundle)/"run_manifest.json") or m["raw_manifest_sha256"]!=digest(Path(raw_folder)/"manifest.json"):raise ValueError("Stale event analysis; rebuild from current propositions")
    for name,sha in m["files"].items():
        if digest(folder/name)!=sha:raise ValueError("Corrupt event artifact")
    result=dict(manifest=m,events=json.loads((folder/"events.json").read_text(encoding="utf-8")),concepts=json.loads((folder/"concepts.json").read_text(encoding="utf-8")),relations=json.loads((folder/"event_relations.json").read_text(encoding="utf-8")))
    if "explanation_plan.json" in m["files"]:
        if m.get("explanation_plan_code_sha256")!=digest(ROOT/"scripts/proposition_paths.py"):raise ValueError("Explanation composition changed; rebuild event analysis")
        result["explanation_plan"]=json.loads((folder/"explanation_plan.json").read_text(encoding="utf-8"))
    analysis=next((p for p in folder.resolve().parents if p.name=="analysis"),None)
    if include_supplement and analysis is not None and (analysis/"textbook_retrieval_current.json").exists():
        from textbook_requirement_retrieval import augment
        result=augment(result,analysis)
    return result


def event_concepts(event):return {c for a in event["arguments"] if not a["role"].startswith("ARGM") for c in a["concept_ids"]}


def event_terms(event):return event_concepts(event)|{c for a in event["arguments"] if not a["role"].startswith("ARGM") for c in a.get("mentioned_concept_ids",[])}


def project(result,target=None,limit=6,mode="overview"):
    if mode not in {"overview","pkb","concepts"}:raise ValueError("Unknown event view")
    if mode=="concepts":
        from concept_event_projection import project_concepts
        return project_concepts(result,target,limit)
    from proposition_paths import project_paths,project_relations
    return project_paths(result,target,limit) if mode=="pkb" else project_relations(result,target,limit)




if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True);p.add_argument("--raw",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--role-python",type=Path);p.add_argument("--progress-file",type=Path)
    args=p.parse_args();build(args.bundle,args.raw,args.output,args.role_python,args.progress_file)
