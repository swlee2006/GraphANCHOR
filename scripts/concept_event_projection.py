"""Concept-first view of evidence-grounded events; no new prerequisite inference."""
from collections import defaultdict
import math
import re

from kg_bundle import uid, digest
from proposition_paths import project_paths, clause, compact, GENERIC


def contrast_prefix(short, full):
    """A nested first clause with its own ID is still part of the selected sentence."""
    q=short.get('quote','')
    full_text=full.get('quote','')
    return (bool(q and short.get('parent_proposition_id'))
            and short.get('parent_proposition_id')==full.get('parent_proposition_id')
            and short.get('parent_start_char') is not None
            and short.get('parent_start_char')==full.get('parent_start_char')
            and short.get('pdf_page')==full.get('pdf_page')
            and full_text.startswith(q)
            and bool(re.match(r'\s*[,;]?\s*(?:but|yet|whereas|while|however)\b',full_text[len(q):],re.I)))


def predicate_label(event):
    parts = [(event["predicate"]["start"], event["predicate"]["text"])]
    parts.extend((a["start"], a["text"]) for a in event["arguments"]
                 if a["role"] in {"ARGM-MOD", "ARGM-NEG"} and not (event["predicate"]["start"] <= a["start"] < event["predicate"]["start"]+len(event["predicate"]["text"])))
    return " ".join(text for _, text in sorted(parts)) or "defined as"


def reading_context(event):
    """Retain source conditions and quantitative role wording alongside a frame."""
    quote = event.get("quote", "")
    contexts = []
    for item in [*event.get("qualifiers", []), *event.get("conditions", [])]:
        if not isinstance(item, dict):
            continue
        text = item.get("text", "")
        if item.get("role") in {"ARGM-NEG", "ARGM-MOD"}:
            continue
        if text and text in quote and len(text.split()) <= 12:
            contexts.append(text)
    for arg in event.get("arguments", []):
        if arg["role"].startswith("ARGM"):
            continue
        text = arg["text"]
        numeric = re.search(r'\b\d+(?:[.,]\d+)?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s+out of\b', text, re.I)
        if numeric and text in quote and len(text.split()) <= 12:
            contexts.append(text)
    return list(dict.fromkeys(contexts))


def quantified_label(text, label):
    # Only an adjacent count from the original argument may extend a concept
    # label. Keep the canonical identifier unchanged across sentence usages.
    count = r'(?:\d+(?:[.,]\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)'
    match = re.search(r'(?<!\w)'+count+r'\s+'+re.escape(label)+r'(?!\w)',text,re.I)
    return match.group() if match else label


def core_ids(event):
    return {c for a in event["arguments"] if not a["role"].startswith("ARGM")
            for c in a["concept_ids"]}


def project_concepts(result, target=None, limit=6, ranking=None):
    overview = project_paths(result, target, limit)
    plan = overview["explanation_plan"]
    all_events = {e["event_id"]: e for e in result["events"]}
    concepts = {c["concept_id"]: c for c in result["concepts"]}
    primary = [all_events[n["event_id"]] for n in overview["nodes"] if n["kind"] == "paper_claim"]
    ranked={r["proposition_id"]:dict(r,rank=i+1) for i,r in enumerate(ranking["sources"]["paper"])} if ranking else {}
    if ranking is not None and not target:
        eligible=[all_events[eid] for eid in plan["paper_event_ids"]]
        representatives={}
        for event in eligible: representatives.setdefault(event["proposition_id"],event)
        primary=[representatives[r["proposition_id"]] for r in ranking["sources"]["paper"] if r["proposition_id"] in representatives][:limit]
    # Apply the display order after selecting the prefix, including expanded maps.
    # Selection IDs and their model importance ranks remain unchanged.
    from paper_content_roles import ORDER
    primary.sort(key=lambda p:ORDER.index((ranked.get(p['proposition_id'],{}).get('content_role') or {}).get('primary','other')))
    anchor_ids=set(result["manifest"].get("anchor",{}).get("proposition_ids",[]))
    claims, selected, path_records = [], {}, []
    selected_ids={p["proposition_id"] for p in primary}
    for index, p in enumerate(primary):
        # A sentence is a claim context; all its eligible predicate frames
        # remain distinct events, including nested actions and conditions.
        members = [e for e in all_events.values() if e["source"] == "paper"
                   and (e["proposition_id"] == p["proposition_id"] or (e["proposition_id"] not in selected_ids and contrast_prefix(e,p))) and e["display_eligible"]
                   and not e["reporting_event"]]
        for e in members:
            selected[e["event_id"]] = e
        candidates, seen_pairs = [], set()
        for e in members:
            for match in plan["candidates"].get(e["event_id"], []):
                pair = (e["event_id"], match["background_event_id"])
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                candidates.append(dict(match, explained_event_id=e["event_id"], p_event_id=p["event_id"]))
        candidates.sort(key=lambda m: (-int(m["same_predicate"]), -len(m["shared_concept_ids"]), -m["score"], m["background_event_id"]))
        shown, seen_backgrounds = [], set()
        for candidate in candidates:
            b = all_events[candidate["background_event_id"]]
            if b["proposition_id"] in seen_backgrounds:
                continue
            seen_backgrounds.add(b["proposition_id"])
            shown.append(candidate)
            selected[b["event_id"]] = b
            if len(shown) == 3:
                break
        for match in shown:
            path_records.append(dict(match, path_id=uid("concept_path", p["event_id"], match["explained_event_id"], match["background_event_id"]),
                                     k_text=clause(all_events[match["background_event_id"]]),
                                     status="background_candidate_not_verified_prerequisite"))
        labels = [concepts[c]["label"] for c in sorted(core_ids(p))]
        claims.append(dict(event_id=p["event_id"], proposition_id=p["proposition_id"],number=index + 1, quote=p["quote"],
                           short_label=compact(predicate_label(p) + " · " + " / ".join(labels), 95),
                           member_event_ids=[e["event_id"] for e in members],
                           selection_basis=dict(anchor_paragraph=p["proposition_id"] in anchor_ids,
                                                shared_importance_rank=ranked.get(p["proposition_id"],{}).get("rank"),
                                                shared_importance_score=ranked.get(p["proposition_id"],{}).get("score"),
                                                content_role=ranked.get(p['proposition_id'],{}).get('content_role'),
                                                event_frame_score=p.get("ranking_score",0),
                                                initial_sort_score=None if ranking else p.get("ranking_score",0)+3*int(p["proposition_id"] in anchor_ids)-1.5*int(p["predicate"]["lemma"] in GENERIC),
                                                generic_predicate_penalty=p["predicate"]["lemma"] in GENERIC),
                           background_count=len(shown), total_background_candidates=len(candidates),
                           status="partial_background_candidates" if shown else "no_background_match"))
    graph = project_groups(result, selected, claims, path_records)
    return dict(overview, mode="concepts", target=target or "", **graph,
                gap_count=sum(not c["background_count"] for c in claims),
                projection_version="concept_first_event_groups_v1",
                projection_code_sha256=digest(__file__),
                selection_summary=dict(method=ranking["method"] if ranking else "source_priority_and_frame_quality_heuristic_not_validated_learning_importance",
                                       abstract=ranking.get("abstract") if ranking else None,
                                       content_roles=ranking.get("content_roles") if ranking else None,
                                       shared_with_pdf=ranking is not None,
                                       selected_proposition_ids=[p["proposition_id"] for p in primary],
                                       requested_limit=limit,selected_sentences=len(claims),
                                       available_sentences=len({all_events[eid]["proposition_id"] for eid in plan["paper_event_ids"]}),
                                       source_priority="not_used_shared_pdf_ranking" if ranking else result["manifest"].get("anchor",{}).get("basis","not_recorded"),
                                       diversification="one_representative_per_source_sentence_then_include_its_member_events"),
                projection_limitations=["No new K inference or semantic validation is performed by this projection.",
                                        "Common labels indicate source overlap, not equivalent meaning or student knowledge.",
                                        "Several concepts in one argument remain one event group, not a concept-pair clique."])


def project_groups(result, selected, claims, path_records):
    """Shared role projection for independent sources and anchored maps."""
    all_events = {e["event_id"]: e for e in result["events"]}
    concepts = {c["concept_id"]: c for c in result["concepts"]}
    nodes, edges = {}, []
    memberships = defaultdict(set)
    role_memberships = defaultdict(set)
    for e in selected.values():
        eid = e["event_id"]
        nodes[eid] = dict(id=eid, kind="event", event_id=eid, label=predicate_label(e), source=e["source"],
                          reading_context=reading_context(e),
                          event_ids=[eid], group_id=eid, has_conditions=bool(e.get("conditions")))
        for index, a in enumerate(e["arguments"]):
            if a["role"].startswith("ARGM"):
                continue
            for cid in a["concept_ids"]:
                if cid not in nodes:
                    c = concepts[cid]
                    sources = c.get("sources", [])
                    nodes[cid] = dict(id=cid, concept_id=cid, label=c["label"], kind="concept",
                                      source="both" if {"paper", "base"} <= set(sources) else sources[0] if sources else e["source"],
                                      event_ids=[], core_node_ids=c.get("core_node_ids", []))
                memberships[cid].add(eid)
                role_memberships[cid].add(eid)
                incoming = a["role"] in {"ARG0", "DEFINED"}
                edges.append(dict(id=uid("concept_role", eid, index, cid), source=cid if incoming else eid,
                                  target=eid if incoming else cid, kind="argument", event_id=eid, group_id=eid,
                                  role=a["role"], argument_index=index,
                                  argument_concept_ids=a["concept_ids"], label="" if a["role"] in {"ARG0", "ARG1"} else a["role"],
                                  interpretation="concept_membership_in_predicted_argument_not_independent_binary_claim"))
    # A visible keyword can occur inside another participant's phrase. Keep
    # that discoverable without treating a mention as an ARG0/ARG1 binding.
    for e in selected.values():
        mentioned = {c for a in e["arguments"] if not a["role"].startswith("ARGM")
                     for c in a.get("mentioned_concept_ids", [])} - core_ids(e)
        for cid in sorted(mentioned):
            if cid not in nodes or nodes[cid]["kind"] != "concept":
                continue
            memberships[cid].add(e["event_id"])
            edges.append(dict(id=uid("context_mention", e["event_id"], cid), source=cid, target=e["event_id"],
                              kind="context_mention", event_id=e["event_id"], group_id=e["event_id"], label="문맥 언급",
                              interpretation="source_grounded_mention_not_predicted_semantic_role"))
    for path in path_records:
        edges.append(dict(id=path["path_id"], source=path["background_event_id"], target=path["explained_event_id"],
                          kind="explanation_candidate", label="배경 후보", p_event_id=path["p_event_id"],
                          path_id=path["path_id"], status=path["status"]))
    relations = [r for r in result["relations"] if r["source"] in selected and r["target"] in selected
                 and r["kind"].startswith("explicit_")]
    for r in relations:
        edges.append(dict(id=r["relation_id"], source=r["source"], target=r["target"],
                          kind="inter_event", label=r["kind"], relation=r))
    for claim in claims:
        paths = [p for p in path_records if p["p_event_id"] == claim["event_id"]]
        paper_ids = set(claim["member_event_ids"])
        background_ids = {p["background_event_id"] for p in paths}
        focus_events = paper_ids | background_ids
        focus_edges = [e for e in edges if e.get("event_id") in focus_events
                       or e.get("p_event_id") == claim["event_id"]
                       or e["kind"] == "inter_event" and e["source"] in focus_events and e["target"] in focus_events]
        claim.update(paper_event_ids=sorted(paper_ids), background_event_ids=sorted(background_ids),
                     focus_edge_ids=[e["id"] for e in focus_edges],
                     focus_node_ids=sorted({v for edge in focus_edges for v in (edge["source"], edge["target"])} | focus_events),
                     paths=paths)
    for cid, eids in memberships.items():
        n = nodes[cid]
        if n["kind"]=="concept":
            labels={quantified_label(a["text"],n["label"]) for eid in eids for a in all_events[eid]["arguments"] if cid in a["concept_ids"]}
            if len(labels)==1:
                label=next(iter(labels))
                if label!=n["label"]:
                    n["reading_label"]=label
                    for eid in eids:
                        nodes[eid]["reading_context"]=[context for context in nodes[eid]["reading_context"] if label not in context]
        n["event_ids"] = sorted(eids)
        n["role_event_ids"] = sorted(role_memberships[cid])
        n["paper_event_ids"] = [p["event_id"] for p in claims if set(p["paper_event_ids"]) & eids or set(p["background_event_ids"]) & eids]
        n["size"] = round(28 + 12 * math.log2(1 + len(eids)), 1)
    definitions = defaultdict(list)
    for e in all_events.values():
        cid = e.get("definition_concept_id")
        if cid in nodes:
            definitions[cid].append(dict(quote=e["quote"], pdf_page=e.get("pdf_page"), event_id=e["event_id"]))
    return dict(nodes=list(nodes.values()), edges=edges, events=list(selected.values()),
                relations=relations, requirements=[], paths=path_records,
                claims=claims, definitions=dict(definitions))
