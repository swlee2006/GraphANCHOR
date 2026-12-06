"""Versioned demo storage, PURE adapters, typed relations and reproducible views."""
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


def automatic_seeds(prepared, limit=5):
    folder = Path(prepared)
    doc = uid("doc", "paper", digest(folder/"textunits.jsonl"))
    nodes, _, body, degree, _ = import_prepared(folder,"paper",doc,{})
    ids = select_seed_ids(nodes,degree,limit)
    seeds = [dict(seed_id=f"paper_seed_{i:03d}",node_id=c,label=nodes[c]["label"],
                  text=nodes[c]["label"]+"\n"+"\n".join(u["text"] for u in sorted(body[c].values(),key=lambda u:u["textunit_id"])[:2]))
             for i,c in enumerate(ids,1)]
    return dict(seed_origin="automatic PURE distinct-sentence weighted degree; original context only",seeds=seeds)


def match_catalog(nodes, catalog):
    from build_source_aware_refd import publisher_forms
    forms = defaultdict(dict)
    for item in catalog:
        for form in publisher_forms(item):
            forms[norm(form)][item["concept_id"]] = item
    return {n["node_id"]: next(iter(candidates.values())) for n in nodes
            if len(candidates := forms.get(n["normalized_label"], {})) == 1}


def import_prepared(prepared, source, document_id, evidence):
    """Import all mentions, not a display Top-K. Validate source spans and provenance."""
    from run_research_pipeline import check_prepared
    prepared = Path(prepared)
    check_prepared(prepared)
    provenance = json.loads((prepared/"model_run.json").read_text(encoding="utf-8"))
    if provenance.get("status") != "prediction_process_completed" or provenance["gold_sha256"] != digest(prepared/"model_input.jsonl"):
        raise ValueError("Missing/stale completed PURE provenance")
    units = {r["textunit_id"]: r for r in jsonl(prepared/"textunits.jsonl")}
    upstream_source = "textbook" if source == "base" else "paper"
    mentions = [r for r in rows(prepared/"build/mentions.csv") if r["document_source"] == upstream_source]
    nodes, mentions_by_unit, mention_map, body = {}, defaultdict(set), {}, defaultdict(dict)

    def support(subject_type, subject_id, unit, kind, method, upstream_id=""):
        record = dict(evidence_id=uid("ev", source, subject_type, subject_id, kind, unit["textunit_id"], upstream_id),
                      source=source, document_id=document_id, textunit_id=unit["textunit_id"],
                      pdf_page=unit.get("page_1_based", ""), kind=kind, subject_type=subject_type,
                      subject_id=subject_id, text=unit["text"], method=method, upstream_id=upstream_id)
        evidence[record["evidence_id"]] = record

    for m in mentions:
        unit = units[m["textunit_id"]]
        start, end = int(m["start_char"]), int(m["end_char"])
        if not 0 <= start < end <= len(unit["text"]) or unit["text"][start:end] != m["surface"]:
            raise ValueError("Mention span mismatch: " + m["mention_id"])
        key = norm(m["surface"])
        cid = uid(source, document_id, key)
        item = nodes.setdefault(cid, dict(node_id=cid, document_id=document_id, source=source,
            label=m["surface"], normalized_label=key, ontology_class="UnclassifiedConcept",
            ontology_basis="PURE_SciERC_type_mapping", model_types=set(), mention_count=0,
            sentence_count=0, definition_text="", dictionary_status="not_checked", seed_rank="",
            importance_score=0.0, importance_method="automatic_seed_context_tfidf_cosine"))
        item["model_types"].add(m["model_type"])
        item["mention_count"] += 1
        mentions_by_unit[m["textunit_id"]].add(cid)
        mention_map[m["mention_id"]] = cid
        body[cid][unit["textunit_id"]] = unit
        support("node", cid, unit, "mention", m["model_id"], m["mention_id"])
    for item in nodes.values():
        item["sentence_count"] = len(body[item["node_id"]])
        item["ontology_class"] = classify(item["model_types"])
        item["model_types"] = "|".join(sorted(item["model_types"]))
    edges, degree = {}, Counter()

    def add_edge(a, b, relation, unit, method, confidence="", original=""):
        if a == b:
            return
        symmetric = relation in {"CO_OCCURS", "COMPARE", "CONJUNCTION"}
        if symmetric:
            a, b = sorted((a, b))
        eid = uid("edge", a, b, relation, method)
        edge = edges.setdefault(eid, dict(edge_id=eid, source_node_id=a, target_node_id=b,
            relation_type=relation, relation_family=RELATIONS[relation], directed=not symmetric,
            polarity="not_applicable" if relation == "CO_OCCURS" else "unspecified",
            score="", score_kind="sentence_count" if relation == "CO_OCCURS" else "model_confidence_if_provided",
            support_count=0, method=method, status="observed_context" if relation == "CO_OCCURS" else "model_candidate"))
        support("edge", eid, unit, "cooccurrence" if relation == "CO_OCCURS" else "semantic", method, original)
        # Unique support text units, not duplicate predictions in a sentence.
        edge.setdefault("_units", set()).add(unit["textunit_id"])
        edge["support_count"] = len(edge["_units"])
        if confidence != "":
            edge["score"] = max(float(confidence), float(edge["score"] or 0))
        if relation == "CO_OCCURS":
            edge["score"] = edge["support_count"]
    for unit_id, ids in mentions_by_unit.items():
        for a, b in itertools.combinations(sorted(ids), 2):
            add_edge(a, b, "CO_OCCURS", units[unit_id], "distinct_sentence_cooccurrence")
            degree[a] += 1
            degree[b] += 1
    for r in rows(prepared/"build/semantic_relations.csv"):
        if r["document_source"] != upstream_source:
            continue
        relation = r["relation_type"].replace("-", "_")
        if relation not in RELATIONS:
            raise ValueError("Unsupported PURE relation: " + relation)
        add_edge(mention_map[r["source_mention_id"]], mention_map[r["target_mention_id"]], relation,
                 units[r["textunit_id"]], r["model_id"], r["confidence"], r["relation_id"])
    return nodes, edges, body, degree, support


def build_bundle(base_prepared, paper_prepared, output, catalog_dir=None, seed_limit=5, metadata=None):
    import networkx as nx
    from sklearn.feature_extraction.text import TfidfVectorizer
    from build_index_dictionary_kg import publisher_matcher
    from analyze_prerequisite_candidates import refd_equal
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Bundle directory must be empty")
    evidence, nodes, edges, bodies, degrees, supports = {}, {}, {}, {}, {}, {}
    inputs = {}
    for source, prepared in (("base", base_prepared), ("paper", paper_prepared)):
        if prepared is None and source == "base":
            nodes[source], edges[source], bodies[source], degrees[source] = {}, {}, {}, Counter()
            supports[source] = None
            inputs[source] = dict(prepared=None, status="not_provided", hashes={})
            continue
        folder = Path(prepared)
        document_id = uid("doc", source, digest(folder/"textunits.jsonl"))
        nodes[source], edges[source], bodies[source], degrees[source], supports[source] = import_prepared(folder, source, document_id, evidence)
        inputs[source] = dict(prepared=str(folder.resolve()), document_id=document_id,
                             hashes={p: digest(folder/p) for p in ("textunits.jsonl", "model_input.jsonl", "model_run.json", "build/mentions.csv", "build/semantic_relations.csv")})
    catalog = jsonl(Path(catalog_dir)/"concept_dictionary.jsonl") if catalog_dir else []
    if catalog_dir and (metadata or {}).get("textbook_sha256"):
        catalog_info = json.loads((Path(catalog_dir)/"catalog_manifest.json").read_text(encoding="utf-8"))
        if catalog_info["pdf_sha256"] != metadata["textbook_sha256"]:
            raise ValueError("Catalog does not match the textbook input")
    glossary = {r["glossary_id"]: r for r in jsonl(Path(catalog_dir)/"glossary_entries.jsonl")} if catalog_dir else {}
    matches = {s: match_catalog(list(nodes[s].values()), catalog) for s in nodes}
    for source in nodes:
        for cid, node in nodes[source].items():
            node["dictionary_status"] = ("unique_catalog_form_match" if cid in matches[source] else
                                         "no_unique_catalog_form_match" if catalog else "not_checked")
    # Only the textbook's own definitions are attached to Base nodes.
    for cid, item in matches["base"].items():
        nodes["base"][cid]["definition_text"] = "\n".join(item["definitions"])
        for gid in item["glossary_ids"]:
            g = glossary[gid]
            supports["base"]("node", cid, dict(textunit_id=gid, text=g["definition"], page_1_based=g["source_pdf_page"]),
                             "glossary_definition", "publisher_unique_form", gid)
    all_nodes = {**nodes["base"], **nodes["paper"]}
    explanations = {}
    for source in nodes:
        for cid, n in nodes[source].items():
            explanations[cid] = n["definition_text"] or "\n".join(u["text"] for u in sorted(bodies[source][cid].values(), key=lambda u:u["textunit_id"])[:2])
    matcher = publisher_matcher([dict(concept_id=c, label=n["label"]) for c,n in all_nodes.items()])
    references = {cid: set(matcher(explanations[cid])) - {cid} for cid in all_nodes}
    for cid, n in nodes["base"].items():
        if not n["definition_text"]:
            continue
        for target in sorted(references[cid] & nodes["base"].keys()):
            eid = uid("edge", cid, target, "DEFINITION_REFERENCES")
            gids = matches["base"][cid]["glossary_ids"]
            matched = [glossary[g] for g in gids if target in matcher(glossary[g]["definition"])]
            if not matched:
                continue
            edges["base"][eid] = dict(edge_id=eid, source_node_id=cid, target_node_id=target,
                relation_type="DEFINITION_REFERENCES", relation_family="definition", directed=True,
                polarity="mention_only", score=len(matched), score_kind="definition_count", support_count=len(matched),
                method="publisher_definition_reference", status="observed_reference")
            for g in matched:
                supports["base"]("edge", eid, dict(textunit_id=g["glossary_id"],text=g["definition"],page_1_based=g["source_pdf_page"]),
                                 "definition_reference", "publisher_definition_reference", g["glossary_id"])
    alignments, matched_pairs = {}, set()
    paper_by_key = defaultdict(list)
    for cid,n in nodes["paper"].items():
        paper_by_key[n["normalized_label"]].append(cid)
    for b,n in nodes["base"].items():
        for p in paper_by_key[n["normalized_label"]]:
            aid = uid("alignment", b,p,"LEXICAL_MATCH_CANDIDATE")
            alignments[aid] = dict(alignment_id=aid,base_node_id=b,paper_node_id=p,
                alignment_type="LEXICAL_MATCH_CANDIDATE",direction="undirected",score=1,score_kind="exact_normalized_form",
                polarity="unspecified",support_count=2,method="exact_form_no_synonym_inference",status="unreviewed_correspondence")
            matched_pairs.add(frozenset((b,p)))
            for source,cid in (("base",b),("paper",p)):
                supports[source]("alignment",aid,next(iter(bodies[source][cid].values())),"lexical_correspondence","exact_form")
    # This is an explicit adaptation over extracted explanations, not the old full-catalog graph.
    for prerequisite, target in itertools.permutations(sorted(all_nodes),2):
        if frozenset((prerequisite,target)) in matched_pairs:
            continue
        score = refd_equal(target, prerequisite, references)
        if score <= 0:
            continue
        source = all_nodes[prerequisite]["source"]
        dest_source = all_nodes[target]["source"]
        witnesses = sorted(c for c in references[target] if prerequisite in references.get(c,set()))
        method = "RefD_EQUAL_extracted_explanations_v1"
        if source == dest_source:
            eid = uid("edge",prerequisite,target,"PREREQUISITE_HYPOTHESIS")
            edges[source][eid] = dict(edge_id=eid,source_node_id=prerequisite,target_node_id=target,
                relation_type="PREREQUISITE_HYPOTHESIS",relation_family="prerequisite",directed=True,
                polarity="unspecified",score=score,score_kind="reference_asymmetry",support_count=len(witnesses),
                method=method,status="unreviewed_hypothesis")
            subject_type, subject_id = "edge",eid
        else:
            b,p = (prerequisite,target) if source == "base" else (target,prerequisite)
            aid = uid("alignment",prerequisite,target,"PREREQUISITE_HYPOTHESIS")
            alignments[aid] = dict(alignment_id=aid,base_node_id=b,paper_node_id=p,
                alignment_type="PREREQUISITE_HYPOTHESIS",direction="base_to_paper" if source=="base" else "paper_to_base",
                score=score,score_kind="reference_asymmetry",polarity="unspecified",support_count=len(witnesses),
                method=method,status="unreviewed_hypothesis")
            subject_type, subject_id = "alignment",aid
        # Preserve both terms and every witness in evidence, not just the drawn endpoints.
        for cid in sorted(set(witnesses+[prerequisite,target])):
            s = all_nodes[cid]["source"]
            supports[s](subject_type,subject_id,dict(textunit_id="explanation:"+cid,text=explanations[cid]),
                        "refd_reference",method,cid)
    seed_ids = select_seed_ids(nodes["paper"],degrees["paper"],seed_limit)
    for rank,cid in enumerate(seed_ids,1):
        nodes["paper"][cid]["seed_rank"] = rank
    query = "\n".join(nodes["paper"][c]["label"]+" "+explanations[c] for c in seed_ids)
    if query and all_nodes:
        ids = sorted(all_nodes)
        matrix = TfidfVectorizer(stop_words="english",ngram_range=(1,2),sublinear_tf=True).fit_transform([query]+[explanations[c]+" "+all_nodes[c]["label"] for c in ids])
        for cid,score in zip(ids,(matrix[1:] @ matrix[0].T).toarray().ravel()):
            all_nodes[cid]["importance_score"] = round(100*float(score),8)
    payload = {"base_nodes.csv":list(nodes["base"].values()),"paper_nodes.csv":list(nodes["paper"].values()),
               "base_edges.csv":[{k:v for k,v in r.items() if not k.startswith("_")} for r in edges["base"].values()],
               "paper_edges.csv":[{k:v for k,v in r.items() if not k.startswith("_")} for r in edges["paper"].values()],
               "alignments.csv":list(alignments.values()),"evidence.csv":list(evidence.values())}
    for filename, fields in FILES.items():
        write_rows(output/filename,payload[filename],fields)
    manifest = dict(schema_version=SCHEMA_VERSION,status="complete",execution_mode="prepared_predictions_import",
        inputs=inputs,metadata=metadata or {},catalog_sha256=digest(Path(catalog_dir)/"concept_dictionary.jsonl") if catalog_dir else None,
        files={name:dict(rows=len(data),sha256=digest(output/name)) for name,data in payload.items()},
        ranking=dict(method="automatic_seed_context_tfidf_cosine",query_origin="PURE mentions; no researcher summary",
                     seed_limit=seed_limit,seed_node_ids=seed_ids,query=query,score_meaning="lexical relevance, not learning importance"),
        ontology=dict(classes=sorted(ONTOLOGY),mapping="PURE type mapping; no invented biological/process/tool classification"),
        catalog_binding="verified_input_pdf_hash" if catalog_dir and (metadata or {}).get("textbook_sha256") else "caller_supplied_import" if catalog_dir else "no_catalog",
        code_sha256={p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name("run_demo_pipeline.py"),Path(__file__).with_name("prepare_scope_pure.py"))},
        relation_types=RELATIONS,alignment_types=sorted(ALIGN_TYPES),
        limitations=["Base KG contains selected scope, not the entire textbook", "PURE SciERC domain transfer and prerequisite accuracy unvalidated",
                     "Generic text PDFs supported; scanned PDFs require OCR outside this pipeline", "Matching text is not conceptual equivalence or scientific novelty",
                     "RefD uses extracted explanations, not the previous full publisher dictionary reference graph",
                     "Polarity of PURE semantic predictions is unspecified; negation is not silently resolved"])
    write_json(output/"run_manifest.json",manifest)
    try:
        validate_bundle(output)
    except Exception:
        manifest["status"] = "failed_validation"
        write_json(output/"run_manifest.json",manifest)
        raise
    return manifest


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
