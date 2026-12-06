"""Compose source-separated KGs using grounded statements, not UI-only objectives."""
from collections import Counter, defaultdict, OrderedDict
import copy
import hashlib
import json
import math
import re
from pathlib import Path
import threading

import networkx as nx

POLICY = "evidence_adaptive_reading_axis_v2"
_COMPOSITION_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()


def compose(data, learning_folder=None, bundle=None):
    """Cache immutable analysis, not selections; changed source bytes invalidate it."""
    fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    layer_signature=()
    if learning_folder and (Path(learning_folder)/"learning_manifest.json").is_file():
        from learning_layers import TABLES
        from kg_bundle import digest
        layer_signature=tuple(digest(Path(learning_folder)/name) for name in ["learning_manifest.json",*TABLES])
    from kg_bundle import digest
    key=(fingerprint,layer_signature,digest(Path(bundle)/"run_manifest.json") if bundle else None)
    with _CACHE_LOCK:
        if key in _COMPOSITION_CACHE:
            _COMPOSITION_CACHE.move_to_end(key)
            return copy.deepcopy(_COMPOSITION_CACHE[key])
    result=_compose(data,learning_folder,bundle)
    with _CACHE_LOCK:
        _COMPOSITION_CACHE[key]=copy.deepcopy(result)
        while len(_COMPOSITION_CACHE)>4: _COMPOSITION_CACHE.popitem(last=False)
    return result


def _compose(data, learning_folder=None, bundle=None):
    nodes = {n["node_id"]: n for source in ("base", "paper") for n in data[source+"_nodes.csv"]}
    evidence = defaultdict(list)
    for row in data["evidence.csv"]:
        if row["kind"] in {"mention", "glossary_definition"}:
            evidence[row["subject_id"]].append(row)
    # The same statement representation feeds selection, alignment and the graph.
    from learning_layers import extractive_candidates
    statements = extractive_candidates(data)
    objective_processes = defaultdict(set)
    objective_purposes = defaultdict(set)
    goal_anchors = []
    layer_origin = "core_grounded_statement_candidates"
    if learning_folder and (Path(learning_folder)/"learning_manifest.json").is_file():
        from learning_layers import validate_layers
        tables, _ = validate_layers(bundle, learning_folder)
        statements = tables["knowledge_statements.csv"]
        links = defaultdict(list)
        for row in tables["statement_concepts.csv"]:
            links[row["statement_id"]].append(row["concept_id"])
        for statement in statements:
            statement["concept_ids"] = links[statement["statement_id"]]
        objectives = {o["objective_id"]: o for o in tables["learning_objectives.csv"]}
        for obj in objectives.values():
            for cid in links[obj["paper_claim_id"]]:
                objective_processes[cid].add(obj["cognitive_process"])
                objective_purposes[cid].add(obj["purpose"])
        requirements = {r["requirement_id"]: r for r in tables["knowledge_requirements.csv"]}
        statement_by_id = {s["statement_id"]: s for s in statements}
        layer_evidence = defaultdict(list)
        for record in tables["layer_evidence.csv"]:
            if record["subject_type"] in {"coverage", "objective"}:
                layer_evidence[record["subject_id"]].append(dict(record,kind="grounded_statement_quote"))
        pairs = {}
        for coverage in tables["coverage_links.csv"]:
            provided = coverage["provided_statement_id"]
            if not provided: continue
            req = requirements[coverage["requirement_id"]]
            objective = objectives[req["objective_id"]]
            for bid in links[provided]:
                if nodes[bid]["source"] != "base": continue
                for pid in links[objective["paper_claim_id"]]:
                    if nodes[pid]["source"] != "paper": continue
                    score = float(coverage["retrieval_score"])
                    if score <= 0: continue
                    key = (bid, pid)
                    if key not in pairs or pairs[key]["score"] < score:
                        pairs[key] = dict(base_node_id=bid,paper_node_id=pid,score=score,
                            objective_id=req["objective_id"],requirement_id=req["requirement_id"],coverage_id=coverage["coverage_id"],
                            dependency_kind=req["dependency_kind"],coverage_status=coverage["coverage_status"],
                            required_statement_id=req["required_statement_id"],provided_statement_id=provided,
                            paper_statement_id=objective["paper_claim_id"],objective_text=objective["objective_text"],
                            required_text=statement_by_id[req["required_statement_id"]]["text"],provided_text=statement_by_id[provided]["text"],
                            evidence_records=layer_evidence[coverage["coverage_id"]][:1]+layer_evidence[req["objective_id"]][:1],
                            reason="목표 → 요구 진술 후보 → 교과서 설명 검색의 연결; 필요성·충족 여부는 각 검토 상태 참조")
        for pid in sorted({p for _,p in pairs}):
            goal_anchors.extend(sorted((a for a in pairs.values() if a["paper_node_id"]==pid),key=lambda a:(-a["score"],a["base_node_id"]))[:3])
        layer_origin = "validated_learning_statement_tables"
    dimensions = defaultdict(Counter)
    propositions = defaultdict(int)
    contexts = defaultdict(list)
    proposition_rows = []
    for statement in statements:
        ids = statement.get("concept_ids", [])
        for cid in ids:
            dimensions[cid][statement["knowledge_type"]] += 1
            contexts[cid].append(statement["text"])
        if statement["predicate"] not in {"mentioned_in", "defined_in", "CONJUNCTION"}:
            for cid in ids:
                propositions[cid] += 1
            if len(ids) >= 2:
                proposition_rows.append(dict(concepts=ids, text=statement["text"], predicate=statement["predicate"]))
    ordered = sorted(nodes)
    documents = [nodes[c]["label"]+". "+" ".join(contexts[c]) for c in ordered]
    anchors = []
    if documents:
        from sklearn.feature_extraction.text import TfidfVectorizer
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        vectors = vectorizer.fit_transform(documents)
        lookup = {cid: i for i, cid in enumerate(ordered)}
        base = [c for c in ordered if nodes[c]["source"] == "base"]
        paper = [c for c in ordered if nodes[c]["source"] == "paper"]
        exact = {(a["base_node_id"], a["paper_node_id"]) for a in data["alignments.csv"] if a["alignment_type"] == "LEXICAL_MATCH_CANDIDATE"}
        if base and paper:
            similarity = (vectors[[lookup[c] for c in paper]] @ vectors[[lookup[c] for c in base]].T).tocsr()
            for i, pid in enumerate(paper):
                row = similarity.getrow(i)
                ranked = sorted(zip(row.indices, row.data), key=lambda pair: (-pair[1], base[pair[0]]))
                for j, score in ranked[:3]:
                    bid = base[j]
                    if score <= 0 or (bid, pid) in exact:
                        continue
                    anchors.append(dict(base_node_id=bid, paper_node_id=pid, score=round(float(score), 8),
                        relation_type="EXPLANATION_ANCHOR_CANDIDATE", relation_family="explanation",
                        evidence_records=evidence[bid][:1]+evidence[pid][:1],
                        reason="원문·정의·명제 문맥의 TF-IDF 대응 후보; 필요성·설명 충족 여부 미확정"))
        if goal_anchors:
            # Goal-conditioned retrieval replaces, rather than silently mixes scores
            # with, direct context retrieval for the same paper endpoint.
            goal_papers = {a["paper_node_id"] for a in goal_anchors}
            anchors = [a for a in anchors if a["paper_node_id"] not in goal_papers]
            for a in goal_anchors:
                bid,pid=a["base_node_id"],a["paper_node_id"]
                if (bid,pid) not in exact:
                    anchors.append(dict(a,relation_type="EXPLANATION_ANCHOR_CANDIDATE",relation_family="explanation"))
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    seed_ids = {c for c, n in nodes.items() if n["source"] == "paper" and n.get("seed_rank")}
    seed_connections = Counter()
    for edge in data["paper_edges.csv"]:
        if edge["relation_family"] == "prerequisite":
            continue
        a, b = edge["source_node_id"], edge["target_node_id"]
        if a in seed_ids: seed_connections[b] += 1
        if b in seed_ids: seed_connections[a] += 1
    annotations = {cid: dict(knowledge_dimensions=dict(dimensions[cid]), cognitive_processes=sorted(objective_processes[cid]),
        objective_purposes=sorted(objective_purposes[cid]),
        overview_eligible=nodes[cid]["label"].casefold() not in ENGLISH_STOP_WORDS and bool(set(nodes[cid]["model_types"].split("|")) - {"Generic",""}),
        seed_connection_count=seed_connections[cid],
        proposition_count=propositions[cid], statement_count=len(contexts[cid])) for cid in nodes}
    for anchor in anchors:
        label=nodes[anchor["base_node_id"]]["label"]
        context=anchor.get("required_text") or " ".join(contexts[anchor["paper_node_id"]])
        anchor["eligible_for_reading"] = bool(re.search(r"(?<!\w)"+re.escape(label)+r"(?!\w)",context,re.I)) and annotations[anchor["base_node_id"]]["overview_eligible"]
        anchor["eligibility_basis"] = "base_label_explicit_in_required_or_paper_context" if anchor["eligible_for_reading"] else "similarity_only_not_reading_evidence"
    dependency_edges=[]
    for source in ("base","paper"):
        for edge in data[source+"_edges.csv"]:
            if edge["relation_family"]=="prerequisite":
                dependency_edges.append(dict(source=edge["source_node_id"],target=edge["target_node_id"],id=edge["edge_id"],score=float(edge["score"] or 0),kind="prerequisite"))
    # Only base→paper cross-source prerequisite candidates can form a preparation axis.
    for edge in data["alignments.csv"]:
        if edge["alignment_type"]=="PREREQUISITE_HYPOTHESIS" and edge["direction"]=="base_to_paper":
            dependency_edges.append(dict(source=edge["base_node_id"],target=edge["paper_node_id"],id=edge["alignment_id"],score=float(edge["score"]),kind="prerequisite"))
    return dict(policy=POLICY, nodes=annotations, anchors=anchors, propositions=proposition_rows,
                dependency_edges=dependency_edges,
                content_edges=[dict(source=e["source_node_id"],target=e["target_node_id"],kind=e["relation_family"]) for s in ("base","paper") for e in data[s+"_edges.csv"] if e["relation_family"]!="prerequisite"],
                statement_origin=layer_origin, statement_count=len(statements))


def choose(candidates, nodes, composition, limit, mode, target=None, purpose="overview"):
    """Paper goals first, then supporting Base endpoints; never a global score race."""
    priority = dict(candidates)
    def rank(cid):
        n = nodes[cid]
        process_match = purpose == "experiment" and "experiment" in composition["nodes"][cid]["objective_purposes"]
        return (cid != target, not (priority[cid] or process_match), not bool(n.get("seed_rank")), -composition["nodes"][cid]["seed_connection_count"],
                -composition["nodes"][cid]["proposition_count"], -n["importance_score"], cid)
    if mode != "integrated" or limit < 2:
        return sorted(priority, key=rank)[:limit]
    papers=sorted((c for c in priority if nodes[c]["source"]=="paper"),key=rank)
    if not papers: return sorted(priority,key=rank)[:limit]
    goals=[c for c in papers if nodes[c].get("seed_rank")] or papers[:1]
    if target and target in papers: goals=[target]+[c for c in goals if c!=target]
    composition["reading_goals"]=goals
    bridges=[dict(source=b,target=p,id="lexical:"+b+":"+p,kind="alignment",score=1) for b,p in composition.get("lexical_pairs",[]) if b in priority and p in priority]
    bridges += [dict(source=a["base_node_id"],target=a["paper_node_id"],id="explanation:"+a["base_node_id"]+":"+a["paper_node_id"],kind="explanation",score=a["score"]) for a in composition["anchors"] if a["eligible_for_reading"] and a["base_node_id"] in priority and a["paper_node_id"] in priority]
    roots={a["source"] for a in bridges if a["target"] in goals}
    routes=nx.DiGraph()
    routes.add_nodes_from(priority)
    for edge in composition["dependency_edges"]+bridges:
        a,b=edge["source"],edge["target"]
        if a in priority and b in priority and not (nodes[a]["source"]=="paper" and nodes[b]["source"]=="base"):
            routes.add_edge(a,b,**edge)
    # Background ancestors must lead to an evidenced bridge; no unrelated Base fill.
    qualified=set(roots)
    for root in sorted(roots):
        qualified.update(c for c in nx.single_source_shortest_path_length(routes.reverse(copy=False),root,cutoff=2) if nodes[c]["source"]=="base")
    choices=[]
    for gi,goal in enumerate(goals):
        paths=nx.single_source_shortest_path(routes.reverse(copy=False),goal,cutoff=4)
        for root,path in paths.items():
            if root not in qualified: continue
            path=list(reversed(path))
            distinct=len({nodes[c]["normalized_label"] for c in path})
            strengths=[routes[a][b]["score"] for a,b in zip(path,path[1:]) if routes[a][b]["kind"]=="prerequisite"]
            choices.append(((distinct<2, -min(distinct,4), -min(strengths,default=0),gi,tuple(path)),path))
    spine=min(choices,key=lambda p:p[0])[1] if choices else goals[:1]
    composition["selection_spine"]=spine[:limit]
    composition["spine_basis"]=[routes[a][b] for a,b in zip(spine,spine[1:])][:max(0,limit-1)]
    chosen=list(spine[:limit])
    for goal in goals:
        for cid in [goal]+[b["source"] for b in sorted(bridges,key=lambda b:(b["kind"]!="alignment",-b["score"],b["source"])) if b["target"]==goal][:1]:
            if cid not in chosen and len(chosen)<limit: chosen.append(cid)
    if target in priority and target not in chosen: chosen.insert(0,target);chosen=chosen[:limit]
    content=nx.Graph();content.add_nodes_from(priority)
    for edge in composition.get("content_edges",[]):
        a,b=edge["source"],edge["target"]
        if a in priority and b in priority: content.add_edge(a,b)
    content.add_edges_from((e["source"],e["target"]) for e in composition["dependency_edges"]+bridges if e["source"] in priority and e["target"] in priority)
    while len(chosen)<limit:
        qualified.update(e["source"] for e in bridges if e["target"] in chosen)
        frontier={other for c in chosen for other in content.neighbors(c) if other not in chosen and (nodes[other]["source"]=="paper" or other in qualified)}
        if not frontier: break
        paired_base={e["source"] for e in bridges if e["target"] in chosen}
        shared_paper={p for b,p in composition.get("lexical_pairs",[]) if b in priority}
        chosen.append(min(frontier,key=lambda c:(c not in paired_base,c not in shared_paper,rank(c))))
    linked=content.subgraph(chosen)
    composition["hidden_disconnected"]=[c for c in chosen if linked.degree(c)==0 and c!=target]
    visible=[c for c in chosen if linked.degree(c)>0 or c==target]
    return visible or chosen[:1]


def organize(selected, edges, alignments, composition):
    """A bounded directed preparation spine, with related concepts around each step."""
    ids = {n["node_id"] for n in selected}
    graph = nx.Graph()
    graph.add_nodes_from(sorted(ids))
    def add(a, b, weight):
        if a in ids and b in ids and a != b:
            graph.add_edge(a, b, weight=graph.get_edge_data(a, b, {}).get("weight", 0)+weight)
    for edge in edges:
        family = edge["relation_family"]
        add(edge["source_node_id"], edge["target_node_id"], 1 if family=="prerequisite" else 2 if family in {"semantic", "definition"} else .2)
    for a in alignments:
        if a["alignment_type"] == "LEXICAL_MATCH_CANDIDATE":
            add(a["base_node_id"], a["paper_node_id"], 3)
    for a in composition["anchors"]:
        if a["eligible_for_reading"]: add(a["base_node_id"], a["paper_node_id"], a["score"])
    for statement in composition["propositions"]:
        concepts = [c for c in statement["concepts"] if c in ids]
        for a, b in zip(concepts, concepts[1:]):
            add(a, b, 2)
    by_id = {n["node_id"]: n for n in selected}
    spine=[c for c in composition.get("selection_spine",[]) if c in ids]
    if not spine and ids:
        directed=nx.DiGraph();directed.add_nodes_from(sorted(ids))
        for edge in composition["dependency_edges"]:
            if edge["source"] in ids and edge["target"] in ids: directed.add_edge(edge["source"],edge["target"],**edge)
        targets=sorted(ids,key=lambda c:(-by_id[c]["importance_score"],c))[:3]
        paths=[]
        for target in targets:
            for path in nx.single_source_shortest_path(directed.reverse(copy=False),target,cutoff=4).values():
                route=list(reversed(path));paths.append(route)
        spine=min(paths,key=lambda p:(-len(p),tuple(p))) if paths else [max(sorted(ids),key=lambda c:(graph.degree(c),by_id[c]["importance_score"]))]
        composition["selection_spine"]=spine
        composition["spine_basis"]=[directed[a][b] for a,b in zip(spine,spine[1:])]
    stages=[]
    for cid in spine:
        if stages and by_id[stages[-1][0]]["normalized_label"]==by_id[cid]["normalized_label"]:
            stages[-1].append(cid)
        else: stages.append([cid])
    groups=[dict(id=i,label=by_id[stage[-1]]["label"],node_ids=list(stage),spine_node_ids=stage,basis="directed_reading_spine_candidate") for i,stage in enumerate(stages)]
    distance={}
    for i,stage in enumerate(stages):
        distance[i]=nx.multi_source_dijkstra_path_length(graph,stage,weight=lambda a,b,d:1/max(.05,d["weight"]))
    for cid in sorted(ids-set(spine),key=lambda c:(-graph.degree(c),c)):
        correspondence={p if b==cid else b for b,p in composition.get("lexical_pairs",[]) if cid in {b,p}}
        paired_stage=next((i for i,stage in enumerate(stages) if correspondence.intersection(stage)),None)
        index=paired_stage if paired_stage is not None else min(range(len(stages)),key=lambda i:(distance[i].get(cid,1e6)+.35*len(groups[i]["node_ids"]),i))
        groups[index]["node_ids"].append(cid)
    fixed={cid:(i*420,(j-(len(stage)-1)/2)*190) for i,stage in enumerate(stages) for j,cid in enumerate(stage)}
    initial={cid:fixed.get(cid,(i*43,(-1)**i*200)) for i,cid in enumerate(sorted(ids))}
    spring=nx.spring_layout(graph,pos=initial,fixed=list(fixed),seed=23,iterations=180,k=150) if fixed else {}
    for group in groups:
        i=group["id"]
        branches=sorted(set(group["node_ids"])-set(group["spine_node_ids"]),key=lambda c:(float(spring[c][1]),c))
        for cid in group["spine_node_ids"]:
            by_id[cid].update(learning_position=dict(x=fixed[cid][0],y=fixed[cid][1]),reading_spine=True,reading_step=i+1,overview_group=i)
        for j,cid in enumerate(branches):
            x=i*420+(-105 if j%4 in {0,3} else 105)+10*math.tanh(float(spring[cid][0]-i*420)/150)
            y=(-1 if j%2==0 else 1)*(205+110*(len(group["spine_node_ids"])-1)+190*(j//4))
            by_id[cid].update(learning_position=dict(x=x,y=y),reading_spine=False,reading_step=i+1,overview_group=i)
    composition["reading_stages"]=groups
    return groups


def persist_composition(bundle, output, learning_folder=None):
    from kg_bundle import validate_bundle, write_json, write_rows, digest
    data = validate_bundle(bundle)
    result = compose(data, learning_folder, bundle)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    write_json(output/"composition.json", result)
    fields = ["base_node_id", "paper_node_id", "score", "relation_type", "reason"]
    write_rows(output/"explanation_anchors.csv", [{k: a[k] for k in fields} for a in result["anchors"]], fields)
    write_json(output/"manifest.json", dict(policy=POLICY, upstream_sha256=digest(Path(bundle)/"run_manifest.json"),
        learning_manifest_sha256=digest(Path(learning_folder)/"learning_manifest.json") if learning_folder else None,
        composition_code_sha256=digest(Path(__file__)),
        statement_origin=result["statement_origin"], statement_count=result["statement_count"], anchors=len(result["anchors"]),
        composition_sha256=digest(output/"composition.json"),
        limitations=["Source counts are evidence-adaptive; no fixed quota", "The bounded reading axis is an unreviewed recommendation from RefD and evidenced bridges, not a validated curriculum", "Explanation anchors are retrieval candidates, not prerequisites or concept identity", "Learner mastery is not assessed"]))
    return result


if __name__ == "__main__":
    import argparse
    from kg_bundle import select_view, write_json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--learning-folder", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    persist_composition(args.bundle, args.output_dir, args.learning_folder)
    view = select_view(args.bundle, learning_folder=args.learning_folder)
    write_json(args.output_dir/"overview_view.json", view)
    print(json.dumps(dict(policy=POLICY,sources=view["knowledge_organization"]["source_counts"],
        groups=len(view["overview_groups"]),explanation_edges=len(view["organization_edges"])), indent=2))
