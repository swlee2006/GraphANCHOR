"""User-controlled projections over saved evidence, never a new inference pass."""
from copy import deepcopy

from background_requirements import CATEGORIES, attach, is_explanation
from concept_event_projection import core_ids, project_concepts, project_groups

KNOWLEDGE_TYPES=dict(definition="정의",property="속성·구조",mechanism="기전",procedure="절차·방법",
                     observation="관측·결과",comparison="비교",model_principle="모형·원리",recommendation="권고")


def default_limit(result):
    allowed = set(result.get("explanation_plan", {}).get("paper_event_ids", []))
    eligible = [e for e in result["events"] if e["source"] == "paper"
                and e.get("display_eligible") and not e.get("reporting_event")
                and (not allowed or e["event_id"] in allowed)]
    abstract = {e["proposition_id"] for e in eligible if e.get("section_role") in {"abstract", "summary"}}
    return max(1, len(abstract))


def project_reading(result, ranking, report=None, *, target=None, limit=0,
                    categories=None, depth=1, background_limit=0,knowledge_types=None,background_target=None,relation_review=None,expansions=None,question_expansions=None):
    if limit < 0 or background_limit < 0 or depth not in (0, 1, 2):
        raise ValueError("Invalid reading scope")
    categories = set(CATEGORIES if categories is None else categories)
    if not categories <= CATEGORIES.keys():
        raise ValueError("Unknown background category")
    if knowledge_types is not None:
        knowledge_types=set(knowledge_types)
        if not knowledge_types<=KNOWLEDGE_TYPES.keys():raise ValueError("Unknown background knowledge type")
    if expansions is not None and (not isinstance(expansions,dict) or len(expansions)>200 or any(not isinstance(v,list) or any(not isinstance(t,str) for t in v) or not set(v)<=KNOWLEDGE_TYPES.keys() for v in expansions.values())):
        raise ValueError("Invalid per-claim expansion settings")
    view = project_concepts(result, target, limit or (ranking or {}).get("recommended_limit") or default_limit(result), ranking)
    # Only reviewed explanations are drawn as explanatory paths. Old lexical
    # matches stay available in the saved inventory, not as verified background.
    empty = dict(goals=[])
    clean = deepcopy(view)
    for claim in clean["claims"]:
        claim["paths"] = []
        claim["background_count"] = 0
        claim["status"] = "background_not_reviewed_or_hidden_in_current_scope"
    numbers={c["proposition_id"]:c["number"] for c in clean["claims"]}
    display_report=dict(report or empty,goals=[dict(g,number=numbers[g["target"]["id"]])
                        for g in (report or empty)["goals"] if g["target"]["id"] in numbers])
    display_report["goals"].sort(key=lambda g:g["number"])
    explanation_report=dict(display_report,goals=[g for g in display_report["goals"]
        if not background_target or g["event_id"]==background_target])
    if relation_review:
        from background_claim_relations import project as project_relations
        filtered=relation_review
        if question_expansions is not None:
            if not isinstance(question_expansions,dict) or len(question_expansions)>200 or any(not isinstance(v,list) or len(v)>30 or any(not isinstance(q,str) for q in v) for v in question_expansions.values()):raise ValueError('Invalid question expansion settings')
            filtered=dict(relation_review,links=[l for l in relation_review['links'] if l.get('question_id') in question_expansions.get(l['paper_event_id'],[])])
        view=project_relations(clean,result,filtered,types=knowledge_types if depth else set(),target=background_target,limit=background_limit,expansions=expansions if depth else {})
        view['background_relations']=relation_review
    else:
        view = attach(clean, result, explanation_report, categories=categories if depth else set(),
                      background_limit=background_limit,knowledge_types=knowledge_types)
    view["background_requirements"]=display_report
    reviewed_ids = {p["background_event_id"] for p in view["paths"]}
    context_ids = set()
    if depth == 2 and categories and knowledge_types!=set():
        selected = {e["event_id"]: e for e in view["events"]}
        frontier_events=[e for e in selected.values() if not background_target or e["event_id"] in
            next((c["focus_node_ids"] for c in view["claims"] if c["event_id"]==background_target),[])]
        frontier = set().union(*(core_ids(e) for e in frontier_events)) if frontier_events else set()
        types = set()
        from background_requirements import AFFINITY
        for category in categories:
            types.update(AFFINITY[category])
        if knowledge_types is not None:types &= knowledge_types
        candidates = [e for e in result["events"] if e["event_id"] not in selected
                      and e.get("display_eligible") and not e.get("reporting_event")
                      and not e.get("diagnostics") and set(e.get("knowledge_types", [])) & types
                      and core_ids(e) & frontier]
        candidates.sort(key=lambda e: (-len(core_ids(e) & frontier), e["event_id"]))
        if background_limit:
            candidates = candidates[:max(0, background_limit - len(reviewed_ids))]
        for event in candidates:
            selected[event["event_id"]] = event
            context_ids.add(event["event_id"])
        graph = project_groups(result, selected, view["claims"], view["paths"])
        for edge in graph["edges"]:
            if edge["kind"] == "explanation_candidate":
                edge.update(label="설명 후보", requirement_reviewed=1)
        view.update(graph)
    goals = {g["target"]["id"]: g for g in (report or empty)["goals"]}
    available = {c["unit"]["id"] for claim in view["claims"]
                 for n in goals.get(claim["proposition_id"], {}).get("requirements", [])
                 if n["category"] in categories for c in n["candidates"]
                 if is_explanation(c, n["category"])}
    view["reading_scope"] = dict(
        categories=[dict(id=k, label=v, selected=k in categories) for k, v in CATEGORIES.items()],
        depth=depth, background_limit=background_limit, core_limit=limit,
        default_core_limit=default_limit(result), default_policy="abstract_claim_count_else_one_ranked_claim_not_validated_importance",
        reviewed_background_events=len(reviewed_ids), related_context_events=len(context_ids),
        available_reviewed_units=len(available),
        background_target=background_target or "",
        knowledge_types=[dict(id=key,label=label,selected=knowledge_types is None or key in knowledge_types,
            available_units=len({candidate["unit"]["id"] for g in explanation_report["goals"] for need in g["requirements"]
                for candidate in need["candidates"] if is_explanation(candidate,need["category"])
                and any(e["event_id"] in candidate["unit"]["event_ids"] and e.get("display_eligible")
                        and key in e.get("knowledge_types",[]) for e in result["events"])})) for key,label in KNOWLEDGE_TYPES.items()],
        unreviewed_claims=[c["proposition_id"] for c in view["claims"] if c["proposition_id"] not in goals],
        context_event_ids=sorted(context_ids),
        analyzed_source_counts={s:len({e["proposition_id"] for e in result["events"] if e["source"] == s}) for s in ("base", "paper")},
        policy="display_only; no Qwen request; no match is not absence; source overlap is not semantic equivalence")
    return view


def comparison_result(result, view, concept=None):
    selected = {e["event_id"] for e in view["events"]}
    if concept:
        relevant = {e["event_id"] for e in view["events"] if concept in core_ids(e)}
        for claim in view["claims"]:
            if relevant & set(claim["focus_node_ids"]):
                relevant.update(claim["focus_node_ids"])
        selected &= relevant
    scoped = dict(result, events=[e for e in result["events"] if e["event_id"] in selected],
                  relations=[r for r in result["relations"] if r["source"] in selected and r["target"] in selected])
    plan=deepcopy(result.get("explanation_plan",{}))
    candidates=plan.setdefault("candidates",{})
    events={e["event_id"]:e for e in result["events"]}
    for path in view["paths"]:
        p,b=path["explained_event_id"],path["background_event_id"]
        if p not in selected or b not in selected:continue
        if not any(c["background_event_id"]==b for c in candidates.get(p,[])):
            candidates.setdefault(p,[]).append(dict(background_event_id=b,same_predicate=False,
                shared_concept_ids=sorted(core_ids(events[p])&core_ids(events[b])),score=path["score"],
                status=path["status"],requirement_ids=path["requirement_ids"]))
    scoped["explanation_plan"]=plan
    return scoped
