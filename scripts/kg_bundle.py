"""Versioned source-bound storage, typed relations and reproducible views."""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import math
import re
import os
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

SCHEMA_VERSION = "1.0"
NODE_FIELDS = ["node_id", "document_id", "source", "label", "normalized_label", "ontology_class",
               "ontology_basis", "model_types", "mention_count", "sentence_count", "definition_text",
               "dictionary_status", "seed_rank", "importance_score", "importance_method"]
EDGE_FIELDS = ["edge_id", "source_node_id", "target_node_id", "relation_type", "relation_family",
               "directed", "polarity", "score", "score_kind", "support_count", "method", "status"]
ALIGN_FIELDS = ["alignment_id", "base_node_id", "paper_node_id", "alignment_type", "direction",
                "score", "score_kind", "polarity", "support_count", "method", "status"]
EVIDENCE_FIELDS = ["evidence_id", "source", "document_id", "textunit_id", "pdf_page", "kind",
                   "subject_type", "subject_id", "text", "method", "upstream_id"]
FILES = {"base_nodes.csv": NODE_FIELDS, "paper_nodes.csv": NODE_FIELDS,
         "base_edges.csv": EDGE_FIELDS, "paper_edges.csv": EDGE_FIELDS,
         "alignments.csv": ALIGN_FIELDS, "evidence.csv": EVIDENCE_FIELDS}
ONTOLOGY = {"EntityConcept", "ProcessConcept", "MethodConcept", "ToolConcept", "MetricConcept",
            "ContextConcept", "TaskConcept", "UnclassifiedConcept"}
RELATIONS = {"CO_OCCURS": "context", "DEFINITION_REFERENCES": "definition",
             "PREREQUISITE_HYPOTHESIS": "prerequisite", "USED_FOR": "semantic",
             "FEATURE_OF": "semantic", "PART_OF": "semantic", "COMPARE": "semantic",
             "EVALUATE_FOR": "semantic", "CONJUNCTION": "semantic", "HYPONYM_OF": "semantic"}
ALIGN_TYPES = {"LEXICAL_MATCH_CANDIDATE", "PREREQUISITE_HYPOTHESIS"}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def uid(prefix, *values):
    return prefix + "_" + hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()[:20]


def norm(value):
    # Keep punctuation and short acronym case; never infer synonyms or singulars.
    value = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()
    return value if re.fullmatch(r"[A-Z][A-Z0-9+-]{1,7}", value) else value.casefold()


def rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl(path):
    with Path(path).open(encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_json(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False,suffix=".tmp") as handle:
        handle.write(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
        temporary = Path(handle.name)
    try:
        for attempt in range(5):
            try:
                os.replace(temporary,path)
                break
            except PermissionError:
                if attempt == 4: raise
                time.sleep(.02)
    finally:
        temporary.unlink(missing_ok=True)


def storage_schema():
    return dict(schema_version=SCHEMA_VERSION,files=FILES,ontology_classes=sorted(ONTOLOGY),
                relations=dict(RELATIONS,EXPLANATION_ANCHOR_CANDIDATE="explanation"),alignment_types=sorted(ALIGN_TYPES),
                version_policy="Unknown types require a registry/schema change, never silent related_to fallback")


def write_rows(path, values, fields):
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(values)


def classify(types):
    mapping = {"Method": "MethodConcept", "Metric": "MetricConcept", "Material": "EntityConcept", "Task": "TaskConcept"}
    classes = {mapping[t] for t in types if t in mapping}
    return next(iter(classes)) if len(classes) == 1 else "UnclassifiedConcept"


def select_seed_ids(nodes, degree, limit):
    if limit < 0:
        raise ValueError("seed_limit cannot be negative")
    eligible = sorted((c for c,n in nodes.items() if set(n["model_types"].split("|")) - {"Generic"}
                       and len(n["normalized_label"]) >= 2 and any(ch.isalpha() for ch in n["label"])),
                      key=lambda c:(-degree[c],-nodes[c]["sentence_count"],c))
    return eligible[:limit] if limit else eligible










def validate_bundle(folder):
    folder = Path(folder)
    manifest = json.loads((folder/"run_manifest.json").read_text(encoding="utf-8"))
    if manifest["schema_version"] != SCHEMA_VERSION or manifest["status"] != "complete":
        raise ValueError("Unsupported or incomplete bundle")
    data = {}
    for name,fields in FILES.items():
        with (folder/name).open(encoding="utf-8-sig",newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != fields:
                raise ValueError("Schema mismatch: "+name)
            data[name] = list(reader)
        if digest(folder/name) != manifest["files"][name]["sha256"] or len(data[name]) != manifest["files"][name]["rows"]:
            raise ValueError("Hash/count mismatch: "+name)
    owners = {"node":set(),"edge":set(),"alignment":set()}
    def remember(kind,value):
        if value in owners[kind]:
            raise ValueError("Duplicate ID: "+value)
        owners[kind].add(value)
    for source in ("base","paper"):
        for n in data[source+"_nodes.csv"]:
            remember("node",n["node_id"])
            if n["source"] != source or n["ontology_class"] not in ONTOLOGY:
                raise ValueError("Invalid node ontology/source")
            if not math.isfinite(float(n["importance_score"])) or not 0 <= float(n["importance_score"]) <= 100:
                raise ValueError("Invalid importance score")
        ids = {n["node_id"] for n in data[source+"_nodes.csv"]}
        for e in data[source+"_edges.csv"]:
            remember("edge",e["edge_id"])
            if e["source_node_id"] not in ids or e["target_node_id"] not in ids or e["source_node_id"]==e["target_node_id"]:
                raise ValueError("Invalid within-source edge endpoints")
            if RELATIONS.get(e["relation_type"]) != e["relation_family"] or e["directed"] not in {"True","False"}:
                raise ValueError("Invalid relation type/family/direction")
            if e["score"] and not math.isfinite(float(e["score"])):
                raise ValueError("Nonfinite edge score")
            expected_direction = e["relation_type"] not in {"CO_OCCURS","COMPARE","CONJUNCTION"}
            if (e["directed"] == "True") != expected_direction or int(e["support_count"]) < 1:
                raise ValueError("Invalid relation direction/support")
            if e["score"] and (float(e["score"]) < 0 or (e["score_kind"] == "reference_asymmetry" and float(e["score"]) > 1)):
                raise ValueError("Invalid relation score range")
    base_ids = {n["node_id"] for n in data["base_nodes.csv"]}
    paper_ids = {n["node_id"] for n in data["paper_nodes.csv"]}
    for a in data["alignments.csv"]:
        remember("alignment",a["alignment_id"])
        if a["base_node_id"] not in base_ids or a["paper_node_id"] not in paper_ids or a["alignment_type"] not in ALIGN_TYPES:
            raise ValueError("Invalid alignment endpoints/type")
        if a["direction"] not in {"undirected","base_to_paper","paper_to_base"} or not math.isfinite(float(a["score"])):
            raise ValueError("Invalid alignment direction/score")
        if not 0 <= float(a["score"]) <= 1 or int(a["support_count"]) < 1:
            raise ValueError("Invalid alignment score/support")
        if (a["alignment_type"] == "LEXICAL_MATCH_CANDIDATE") != (a["direction"] == "undirected"):
            raise ValueError("Alignment direction incompatible with its type")
    ids = set()
    supported = set()
    for e in data["evidence.csv"]:
        if e["evidence_id"] in ids or e["subject_id"] not in owners.get(e["subject_type"],set()):
            raise ValueError("Duplicate or dangling evidence")
        ids.add(e["evidence_id"])
        if e["source"] not in {"base","paper"} or not e["text"].strip():
            raise ValueError("Invalid evidence source/text")
        supported.add((e["subject_type"],e["subject_id"]))
    for kind,values in owners.items():
        if any((kind,v) not in supported for v in values):
            raise ValueError("Object without evidence: "+kind)
    return data


def concept_detail(data, node_id):
    """Glossary definitions and typed neighbors, never an inferred concept identity."""
    nodes = {n["node_id"]: n for source in ("base", "paper") for n in data[source+"_nodes.csv"]}
    if node_id not in nodes:
        raise ValueError("Unknown concept")
    node = nodes[node_id]
    definitions = []
    for candidate in nodes.values():
        if candidate["source"] != "base" or not candidate["definition_text"]:
            continue
        if candidate["normalized_label"] != node["normalized_label"]:
            continue
        records = [r for r in data["evidence.csv"] if r["subject_id"] == candidate["node_id"] and r["kind"] == "glossary_definition"]
        definitions.append(dict(text=candidate["definition_text"], source_node_id=candidate["node_id"],
                                basis="own_glossary" if node_id == candidate["node_id"] else "textbook_same_form_not_verified_sense",
                                evidence=records))
    related = []
    for source in ("base", "paper"):
        for edge in data[source+"_edges.csv"]:
            a, b = edge["source_node_id"], edge["target_node_id"]
            if node_id not in (a, b):
                continue
            other = nodes[b if a == node_id else a]
            related.append(dict(node_id=other["node_id"], label=other["label"], source=other["source"],
                                relation_type=edge["relation_type"], directed=edge["directed"],
                                direction="outgoing" if a == node_id else "incoming"))
    return dict(node=node, definitions=definitions, related=related,
                evidence=[r for r in data["evidence.csv"] if r["subject_id"] == node_id])


def select_view(folder, mode="integrated", purpose="overview", limit=20, min_score=0,
                target=None, depth=2, ontology=None, relations=None, focus_nodes=None, learning_folder=None):
    import networkx as nx
    if mode not in {"base","paper","integrated"} or purpose not in {"overview","background","experiment","paper_specific"}:
        raise ValueError("Unsupported view")
    if not 1 <= limit <= 1000 or not 0 <= depth <= 20 or not 0 <= min_score <= 100:
        raise ValueError("Invalid view budget, depth or threshold")
    ontology = set(ontology or [])
    relations = set(relations or [])
    if not ontology <= ONTOLOGY or not relations <= (RELATIONS.keys() | {"EXPLANATION_ANCHOR_CANDIDATE"}):
        raise ValueError("Unsupported ontology/relation filter")
    data = validate_bundle(folder)
    sources = ["base","paper"] if mode == "integrated" else [mode]
    nodes = {n["node_id"]:dict(n,importance_score=float(n["importance_score"])) for s in sources for n in data[s+"_nodes.csv"]}
    graph = nx.DiGraph()
    graph.add_nodes_from(nodes)
    for s in sources:
        for e in data[s+"_edges.csv"]:
            if e["relation_type"] == "PREREQUISITE_HYPOTHESIS":
                graph.add_edge(e["source_node_id"],e["target_node_id"])
    if mode == "integrated":
        for a in data["alignments.csv"]:
            if a["alignment_type"] == "PREREQUISITE_HYPOTHESIS":
                first,second = a["base_node_id"],a["paper_node_id"]
                if a["direction"] == "paper_to_base": first,second = second,first
                graph.add_edge(first,second)
    if target:
        if target not in nodes: raise ValueError("Target not in selected source")
        ancestors = nx.single_source_shortest_path_length(graph.reverse(copy=False),target,cutoff=depth)
        allowed = set(ancestors)
    else:
        allowed = set(nodes)
    if focus_nodes is not None:
        allowed &= set(focus_nodes)
    matched = {a["paper_node_id"] for a in data["alignments.csv"] if a["alignment_type"] == "LEXICAL_MATCH_CANDIDATE"}
    candidates = []
    for cid,n in nodes.items():
        if cid not in allowed or n["importance_score"] < min_score or (ontology and n["ontology_class"] not in ontology): continue
        if purpose == "experiment": boost = n["ontology_class"] in {"MethodConcept","ToolConcept","MetricConcept"}
        elif purpose == "background": boost = n["source"] == "base"
        elif purpose == "paper_specific": boost = n["source"] == "paper" and cid not in matched
        else: boost = False
        candidates.append((cid,bool(boost)))
    candidates.sort(key=lambda item:(item[0]!=target,not item[1],-nodes[item[0]]["importance_score"],item[0]))
    from knowledge_composition import compose, choose, organize
    composition = compose(data, learning_folder, folder)
    candidates = [(c,p) for c,p in candidates if composition["nodes"][c]["overview_eligible"] or c==target]
    composition["lexical_pairs"] = [(a["base_node_id"],a["paper_node_id"]) for a in data["alignments.csv"] if a["alignment_type"]=="LEXICAL_MATCH_CANDIDATE"]
    chosen_order = choose(candidates,nodes,composition,limit,mode,target,purpose)
    chosen = set(chosen_order)
    edges = [e for s in sources for e in data[s+"_edges.csv"] if e["source_node_id"] in chosen and e["target_node_id"] in chosen and
             (not relations or e["relation_type"] in relations)]
    alignments = [a for a in data["alignments.csv"] if mode == "integrated" and a["base_node_id"] in chosen and a["paper_node_id"] in chosen and
                  (not relations or a["alignment_type"] in relations or a["alignment_type"]=="LEXICAL_MATCH_CANDIDATE")]
    view_graph = graph.subgraph(chosen)
    condensed = nx.condensation(view_graph)
    ranks = {}
    for component in nx.topological_sort(condensed):
        rank = max((ranks[parent]+1 for parent in condensed.predecessors(component)),default=0)
        ranks[component] = rank
    mapping = condensed.graph["mapping"]
    selected = [dict(nodes[c],mention_count=int(nodes[c]["mention_count"]),sentence_count=int(nodes[c]["sentence_count"]),
                     seed_rank=int(nodes[c]["seed_rank"]) if nodes[c]["seed_rank"] else None,
                     layer=ranks[mapping[c]] if view_graph.degree(c) else None,
                     **composition["nodes"][c]) for c in chosen_order]
    edges = [dict(e,directed=e["directed"]=="True",score=float(e["score"]) if e["score"] else None,
                  support_count=int(e["support_count"])) for e in edges]
    alignments = [dict(a,score=float(a["score"]),support_count=int(a["support_count"])) for a in alignments]
    matched_nodes = {a[key] for a in data["alignments.csv"] if a["alignment_type"] == "LEXICAL_MATCH_CANDIDATE"
                     for key in ("base_node_id","paper_node_id")}
    groups = organize(selected,edges,alignments,composition)
    for source in sources:
        source_nodes=[n for n in selected if n["source"]==source]
        for i,node in enumerate(source_nodes):
            node["overview_importance"] = round(100*(len(source_nodes)-1-i)/max(1,len(source_nodes)-1),4)
            node["overview_importance_basis"] = "within_source_composition_rank_not_mastery_or_probability"
    for node in selected:
        cid=node["node_id"]
        node["anchor_targets"] = sorted({a["paper_node_id"] for a in composition["anchors"] if a["base_node_id"]==cid and a["paper_node_id"] in chosen} |
            {p for b,p in composition["lexical_pairs"] if b==cid and p in chosen}) if node["source"]=="base" else []
        node["selection_reason"] = ("선택된 논문 목표의 표기 대응·설명 후보 연결점" if node["anchor_targets"] else
            "교과서 개요 예산 내 보완 개념; 선택 논문 개념과의 설명 연결은 미확정") if node["source"]=="base" else (
            "논문 자동 Seed" if node["seed_rank"] else "자동 Seed와의 의미·공출현 연결 및 명제 근거 순위")
    organization_edges = []
    if mode == "integrated" and (not relations or "EXPLANATION_ANCHOR_CANDIDATE" in relations):
        for a in composition["anchors"]:
            if a["eligible_for_reading"] and a["base_node_id"] in chosen and a["paper_node_id"] in chosen:
                organization_edges.append(dict(a,edge_id=uid("explanation_anchor",a["base_node_id"],a["paper_node_id"]),
                    source_node_id=a["base_node_id"],target_node_id=a["paper_node_id"],directed=True,
                    support_count=len(a["evidence_records"]),score_kind="goal_requirement_coverage_tfidf_not_sufficiency" if a.get("coverage_id") else "statement_context_tfidf_cosine_not_sufficiency",
                    method=composition["policy"],status="unreviewed",polarity="unspecified"))
    goals=composition.get("reading_goals",[])
    shared_goals={p for _,p in composition["lexical_pairs"] if p in goals}
    review_goals={a["paper_node_id"] for a in composition["anchors"] if a["eligible_for_reading"] and a["paper_node_id"] in goals}-shared_goals
    gaps=set(goals)-shared_goals-review_goals
    node_lookup={n["node_id"]:n for s in ("base","paper") for n in data[s+"_nodes.csv"]}
    axis_basis=[e for e in composition.get("spine_basis",[]) if e["source"] in chosen and e["target"] in chosen]
    axis_edge_ids=[uid("explanation_anchor",e["source"],e["target"]) if e["kind"]=="explanation" else e["id"] for e in axis_basis]
    reading_axis=dict(node_ids=[c for c in composition.get("selection_spine",[]) if c in chosen],edge_ids=axis_edge_ids,
        steps=groups,basis=axis_basis,status="candidate_not_validated_learning_order",
        shared_goals=[node_lookup[c]["label"] for c in sorted(shared_goals)],
        review_goals=[node_lookup[c]["label"] for c in sorted(review_goals)],unresolved_goals=[node_lookup[c]["label"] for c in sorted(gaps)],
        review_concepts=[n["label"] for n in selected if n["source"]=="base" and n.get("anchor_targets")],
        learner_mastery="not_assessed",hidden_disconnected=len(composition.get("hidden_disconnected",[])))
    return dict(schema_version=SCHEMA_VERSION,mode=mode,purpose=purpose,nodes=selected,edges=edges,alignments=alignments,
                reading_axis=reading_axis,
                organization_edges=organization_edges,overview_groups=groups,
                knowledge_organization=dict(policy=composition["policy"],statement_origin=composition["statement_origin"],
                    source_counts={s:sum(n["source"]==s for n in selected) for s in sources},
                    domain="grounded concepts and propositions",inference="typed semantic relations, reference hypotheses and explanation anchors",task="paper goals select textbook explanation endpoints",),
                matched_node_ids=sorted(chosen & matched_nodes),
                total_nodes=len(nodes),eligible_nodes=len(candidates),displayed_nodes=len(chosen),
                purpose_priority_count=sum(priority for _,priority in candidates),
                selection_policy="evidence-adaptive anchors and bounded preparation spine; no source quota or unrelated Base fill",
                warnings=["Paper-specific is not a scientific novelty judgment", "Unclassified nodes are not forced into experiment types",
                          "Budget/threshold can omit intermediate prerequisites; not an optimized learning path",
                          "Layers are prerequisite candidates, not source columns or semantic certainty"])
