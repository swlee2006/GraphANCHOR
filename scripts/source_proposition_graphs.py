"""Independent source inventories before cross-source candidate anchoring."""
from collections import defaultdict

from concept_event_projection import project_groups, core_ids
from kg_bundle import uid
from proposition_paths import build_plan, clause, compact


def source_catalog(result, source):
    events=defaultdict(list)
    for event in result["events"]:
        if event["source"]==source and event["display_eligible"] and not event["reporting_event"]:
            events[event["proposition_id"]].append(event)
    plan=result.get("explanation_plan") or build_plan(result)
    goal_ids=set(plan["paper_event_ids"])
    catalog=[]
    for pid, members in events.items():
        if not any(len(core_ids(e))>=2 or e.get("definition_concept_id") for e in members): continue
        members.sort(key=lambda e:(e["predicate"]["start"],e["event_id"]))
        representative=next((e for e in members if e["event_id"] in goal_ids),members[0])
        try: page=int(representative.get("pdf_page"))
        except (TypeError,ValueError): page=None
        catalog.append(dict(proposition_id=pid,event_id=representative["event_id"],source=source,
            quote=representative["quote"],pdf_page=page,
            short_label=compact(clause(representative),130),
            member_event_ids=[e["event_id"] for e in members],
            can_open_map=source=="paper" and representative["event_id"] in goal_ids))
    return sorted(catalog,key=lambda s:s["pdf_page"] if s["pdf_page"] is not None else float("inf"))


def summarize_sets(result, catalogs):
    """Count unique participating concepts, independently of display budgets."""
    events={e["event_id"]:e for e in result["events"]}
    concepts={c["concept_id"]:c for c in result["concepts"]}
    members={source:defaultdict(list) for source in catalogs}
    for source,catalog in catalogs.items():
        for sentence in catalog:
            ids=set().union(*(core_ids(events[eid]) for eid in sentence["member_event_ids"]))
            for cid in ids: members[source][cid].append(sentence)
    base,paper=set(members["base"]),set(members["paper"])
    shared=base & paper
    regions={}
    for name,ids in (("base_only",base-paper),("shared",shared),("paper_only",paper-base)):
        regions[name]=[dict(concept_id=cid,label=concepts.get(cid,{}).get("label",cid),
            **{source+"_pages":sorted({s["pdf_page"] for s in members[source].get(cid,[]) if s["pdf_page"] is not None}) for source in catalogs},
            **{source+"_sentences":len(members[source].get(cid,[])) for source in catalogs}) for cid in sorted(ids)]
    pages={}
    for source,catalog in catalogs.items():
        grouped=defaultdict(list)
        for sentence in catalog: grouped[sentence["pdf_page"]].append(sentence)
        pages[source]=[]
        for page,sentences in sorted(grouped.items(),key=lambda item:item[0] if item[0] is not None else float("inf")):
            ids=set().union(*(core_ids(events[eid]) for s in sentences for eid in s["member_event_ids"]))
            pages[source].append(dict(page=page,concepts=len(ids),shared_concepts=len(ids & shared),
                shared_labels=[concepts.get(cid,{}).get("label",cid) for cid in sorted(ids & shared)],sentences=len(sentences)))
    return dict(base_count=len(base),paper_count=len(paper),shared_count=len(shared),union_count=len(base|paper),
        regions=regions,pages=pages,unit="unique_core_argument_concept_id",semantic_equivalence="not_verified",
        scope="eligible_propositions_in_selected_textbook_scope_and_paper")


def select_source(catalog,limit,target):
    # Spread the initial overview over source pages, not just an abstract or a
    # few paper-selected background sentences. This is coverage, not importance.
    pages=defaultdict(list)
    for sentence in catalog: pages[sentence["pdf_page"]].append(sentence)
    chosen=[]
    for rank in range(max((len(v) for v in pages.values()),default=0)):
        for sentences in pages.values():
            if rank<len(sentences): chosen.append(sentences[rank])
    chosen=chosen[:limit]
    if target:
        selected=next((s for s in catalog if target in s["member_event_ids"]),None)
        if not selected: raise ValueError("Selected event is not in this source inventory")
        if selected not in chosen: chosen=chosen[:max(0,limit-1)]+[selected]
    return chosen


def build_comparison(result,limit=4,base_target="",paper_target=""):
    if not 1<=limit<=2000: raise ValueError("Invalid source proposition budget")
    catalogs={s:source_catalog(result,s) for s in ("base","paper")}
    from proposition_intersection import find_intersections
    from source_graph_overlay import graph_overlay
    intersections=find_intersections(result,catalogs)
    events={e["event_id"]:e for e in result["events"]}
    owner={eid:sentence for catalog in catalogs.values() for sentence in catalog for eid in sentence["member_event_ids"]}
    plan=result.get("explanation_plan") or build_plan(result)
    pairs={}
    for p_id,candidates in plan["candidates"].items():
        if p_id not in owner or owner[p_id]["source"]!="paper": continue
        for match in candidates:
            b_id=match["background_event_id"]
            if b_id not in owner or owner[b_id]["source"]!="base": continue
            p,b=owner[p_id],owner[b_id]
            key=(p["proposition_id"],b["proposition_id"])
            if key not in pairs:
                pairs[key]=dict(anchor_id=uid("source_anchor",*key),
                    paper_event_id=p_id,base_event_id=b_id,paper_proposition_id=key[0],base_proposition_id=key[1],
                    paper_quote=p["quote"],base_quote=b["quote"],paper_page=p["pdf_page"],base_page=b["pdf_page"],
                    matches=[],status="background_candidate_not_verified_prerequisite")
            pairs[key]["matches"].append(dict(match,explained_event_id=p_id))
    anchors=list(pairs.values())
    anchors.sort(key=lambda a:(-(any(m["same_predicate"] for m in a["matches"])),
        -max(len(m["shared_concept_ids"]) for m in a["matches"]),
        -max(m["score"] for m in a["matches"]),a["anchor_id"]))
    anchored={a["paper_proposition_id"] for a in anchors}
    views={}
    for source,target in (("base",base_target),("paper",paper_target)):
        shown=select_source(catalogs[source],limit,target)
        claims=[]
        for number,sentence in enumerate(shown,1):
            claims.append(dict(sentence,number=number,background_count=0,
                background_event_ids=[],selection_basis=dict(policy="page_coverage_not_importance")))
        selected={eid:events[eid] for sentence in shown for eid in sentence["member_event_ids"]}
        graph=project_groups(result,selected,claims,[])
        for claim in graph["claims"]:
            claim["source_event_ids"]=claim.pop("paper_event_ids")
        for node in graph["nodes"]:
            if "paper_event_ids" in node:
                node["source_claim_ids"]=node.pop("paper_event_ids")
        views[source]=dict(graph,source=source,catalog=catalogs[source],total_sentences=len(catalogs[source]),
            total_events=sum(len(s["member_event_ids"]) for s in catalogs[source]),
            shown_sentences=len(shown),selection_policy="page_coverage_not_importance",target=target)
    return dict(status="complete",schema_version="source_proposition_graphs_v1",sources=views,anchors=anchors,intersections=intersections,
        knowledge_sets=summarize_sets(result,catalogs),
        graph_overlay=graph_overlay(result,catalogs),
        summary=dict(base_sentences=len(catalogs["base"]),paper_sentences=len(catalogs["paper"]),
                     anchored_paper_sentences=len(anchored),unmatched_paper_sentences=len(catalogs["paper"])-len(anchored),
                     anchor_pairs=len(anchors)),
        scope="previously_selected_textbook_scope_and_analyzed_paper",
        anchoring_method=plan.get("method","saved_event_candidates"),
        importance_status="not_scored_from_anchoring",revision=result["manifest"].get("version","unknown"))
