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
from source_text import fragment_reason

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
