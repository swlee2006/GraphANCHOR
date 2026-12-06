"""Evidence-derived background propositions, not inferred pedagogical necessities.

P is a paper event clause. K is an explicitly identified background clause from
the textbook. B is the exact passage witnessing K. Retrieval proposes K -> P;
it does not prove that K is necessary or that B entails the whole paper claim.
"""
import re
from collections import Counter

from kg_bundle import uid
from retrieve_textbook_scope import build_bm25_index, bm25_scores, lexical_tokens
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

VERSION = "proposition_explanation_paths_v2"
GENERIC = {"be", "have", "provide", "use", "do", "include", "contain"}


def terms(event):
    return {c for a in event["arguments"] if not a["role"].startswith("ARGM")
            for c in a.get("concept_ids", []) + a.get("mentioned_concept_ids", [])}


def clause(event):
    """Use source-order SRL spans; never rewrite negation, modality or conditions."""
    if event.get("definition_concept_id"):
        return event["quote"]
    spans = [(a["start"], a["end"]) for a in event["arguments"]
             if not a.get("external_subject") and a.get("end", 0) > a.get("start", 0)]
    predicate = event["predicate"]
    spans.append((predicate["start"], predicate["end"]))
    spans.sort()
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    # The envelope preserves connecting words between predicted roles. Returning
    # disconnected spans as a fluent paraphrase would alter the source claim.
    text = event["quote"][merged[0][0]:merged[-1][1]]
    return text or event["quote"]


def compact(text, length=210):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= length else text[:length].rsplit(" ", 1)[0] + " …"


def build_plan(result):
    events = result["events"]
    eligible = [e for e in events if e["display_eligible"] and not e["reporting_event"]]
    paper = [e for e in eligible if e["source"] == "paper" and len({
        a["role"] for a in e["arguments"] if a["role"].startswith("ARG")
        and not a["role"].startswith("ARGM") and not a["role"].startswith("R-")}) >= 2]
    base = [e for e in eligible if e["source"] == "base" and not e.get("definition_concept_id")
            and len({a["role"] for a in e["arguments"] if re.fullmatch(r"ARG\d", a["role"])}) >= 2]
    # Reuse the automatic source paragraph, not a manually authored research goal.
    anchor_ids = set(result["manifest"].get("anchor", {}).get("proposition_ids", []))
    paper.sort(key=lambda e: (-(3 * (e["proposition_id"] in anchor_ids)
                               + e.get("ranking_score", 0)
                               - (1.5 if e["predicate"]["lemma"] in GENERIC else 0)), e["event_id"]))
    # A source paragraph can contain several predicates. Keep independent
    # ARG0/ARG1 frames, but do not let a single long sentence fill the overview.
    ordered, deferred, per_sentence = [], [], Counter()
    for e in paper:
        if per_sentence[e["proposition_id"]] < 1:
            ordered.append(e)
            per_sentence[e["proposition_id"]] += 1
        else:
            deferred.append(e)
    anchor_main = [e for e in ordered if e["proposition_id"] in anchor_ids]
    other_main = [e for e in ordered if e["proposition_id"] not in anchor_ids]
    paper = anchor_main + [e for e in deferred if e["proposition_id"] in anchor_ids] + other_main + [e for e in deferred if e["proposition_id"] not in anchor_ids]
    candidates = {}
    sentences = {e["proposition_id"]: e["quote"] for e in base}
    sentence_ids = sorted(sentences)
    index = build_bm25_index([dict(text=sentences[pid]) for pid in sentence_ids], include_context=False)
    for p in paper:
        matches = []
        lexical_scores = dict(zip(sentence_ids, bm25_scores(clause(p), index)))
        query_terms = set(lexical_tokens(clause(p))) - ENGLISH_STOP_WORDS
        for b in base:
            shared = terms(p) & terms(b)
            lexical_shared = query_terms & (set(lexical_tokens(clause(b))) - ENGLISH_STOP_WORDS)
            if len(lexical_shared) < 2:
                continue
            same_predicate = p["predicate"]["lemma"] == b["predicate"]["lemma"]
            # Lexical context alone (e.g. 'single RNA') cannot create K -> P.
            if len(shared) < 2:
                continue
            score = lexical_scores[b["proposition_id"]]
            same_role = [a["role"] for a in p["arguments"] if any(
                a["role"] == ba["role"] and set(a.get("concept_ids", [])) & set(ba.get("concept_ids", []))
                for ba in b["arguments"])]
            matches.append(dict(background_event_id=b["event_id"], score=round(score, 5),
                                shared_concept_ids=sorted(shared), same_predicate=same_predicate,
                                lexical_shared_terms=sorted(lexical_shared),
                                frame_preference=(int(same_predicate), int(b["predicate"]["lemma"] not in GENERIC), len(same_role)),
                                shared_role_bindings=sorted(set(same_role)),
                                basis="bm25_source_sentence_retrieval_with_explicit_role_and_lexical_evidence",
                                status="background_proposition_candidate_not_verified_prerequisite"))
        matches.sort(key=lambda x: (-int(x["same_predicate"]), -len(x["shared_concept_ids"]), -x["score"], tuple(-v for v in x["frame_preference"]), x["background_event_id"]))
        distinct, seen = [], set()
        by_id = {e["event_id"]: e for e in base}
        for match in matches:
            pid = by_id[match["background_event_id"]]["proposition_id"]
            if pid not in seen:
                distinct.append(match)
                seen.add(pid)
        candidates[p["event_id"]] = distinct
    return dict(version=VERSION, paper_event_ids=[e["event_id"] for e in paper],
                candidates=candidates, method="bm25_passage_retrieval_then_predicate_frame_selection_not_entailment",
                k_origin="textbook_derived_explicit_background_proposition",
                limitations=["Implicit prerequisites are not inferred by this method.",
                             "Participant overlap retrieves candidates; it does not prove explanation or necessity.",
                             "B and K share a source: B is the passage, K is its structured clause, not independent corroboration."])


def project_paths(result, target=None, limit=6):
    plan = result.get("explanation_plan") or build_plan(result)
    events = {e["event_id"]: e for e in result["events"]}
    concepts = {c["concept_id"]: c for c in result["concepts"]}
    goals = [events[eid] for eid in plan["paper_event_ids"]]
    if target and target not in plan["paper_event_ids"]:
        raise ValueError("Select an eligible paper proposition")
    selected_goals, seen_sentences = [], set()
    for goal in goals:
        if goal["proposition_id"] not in seen_sentences and len(selected_goals) < min(limit, 6):
            selected_goals.append(goal)
            seen_sentences.add(goal["proposition_id"])
    if target:
        selected_goals = [events[target]]
    nodes, edges, requirements, selected, paths = [], [], [], {}, []
    row = 0
    for p_index, p in enumerate(selected_goals):
        pid = p["event_id"]
        selected[pid] = p
        matches = plan["candidates"].get(pid, [])[:1]
        p_node = dict(id=pid, kind="paper_claim", source="paper", event_id=pid,
                      label=f"P{p_index + 1} · " + compact(p["quote"], 260)
                      + ("\n[배경 연결 미확인]" if not matches else ""), claim_text=p["quote"],
                      row=row + (len(matches) - 1) / 2 if matches else row,
                      status="background_candidates_found" if matches else "no_relational_background_found")
        nodes.append(p_node)
        for match in matches:
            b = events[match["background_event_id"]]
            selected[b["event_id"]] = b
            kid = uid("background_claim", pid, b["event_id"])
            bid = uid("source_passage", pid, b["event_id"])
            k = dict(requirement_id=kid, target_event_id=pid, event_id=b["event_id"],
                     label=clause(b), kind="background_proposition_candidate", status=match["status"],
                     supports=[dict(event_id=b["event_id"], kind="exact_source_clause")],
                     mapping=match, source_quote=b["quote"], source_page=b.get("pdf_page"))
            requirements.append(k)
            nodes.append(dict(id=kid, kind="requirement", source="base", event_id=b["event_id"],
                              label=f"K{len(requirements)} · " + compact(k["label"]), row=row,
                              claim_text=k["label"], target_event_id=pid, status=k["status"]))
            nodes.append(dict(id=bid, kind="passage", source="base", event_id=b["event_id"],
                              label=f"B{len(requirements)} · PDF p. {b.get('pdf_page') or '?'}\n" + compact(b["quote"], 115), row=row))
            group = uid("explanation_path", pid, kid)
            edges.append(dict(id=group + "_b", source=bid, target=kid, kind="background",
                              label="states", group_id=group, event_id=b["event_id"]))
            edges.append(dict(id=group + "_p", source=kid, target=pid, kind="explanation_request",
                              label="background candidate for", group_id=group, requirement=k))
            paths.append(dict(path_id=group, p_event_id=pid, k_id=kid, b_event_id=b["event_id"], **match))
            row += 1
        if not matches:
            row += 1
        row += .4
    ids = set(selected)
    relations = [r for r in result["relations"] if r["source"] in ids and r["target"] in ids]
    return dict(nodes=nodes, edges=edges, events=list(selected.values()),
                goals=[dict(event_id=e["event_id"], label=compact(clause(e), 150), quote=e["quote"]) for e in goals],
                relations=relations, requirements=requirements, paths=paths, explanation_plan=plan,
                participant_labels={c: v["label"] for c, v in concepts.items()},
                target=target or "", mode="pkb", manifest=result["manifest"],
                educational_prerequisites="not_validated",
                gap_count=sum(n.get("status") == "no_relational_background_found" for n in nodes))


def project_relations(result, target=None, limit=6):
    """One local n-ary frame per clause; no shared-verb global hub."""
    paths = project_paths(result, target, limit)
    events = {e["event_id"]: e for e in result["events"]}
    goals = paths["goals"]
    selected_ids = [target] if target else [n["event_id"] for n in paths["nodes"] if n["kind"] == "paper_claim"]
    # Include explicitly connected clauses (e.g. whereas), not arbitrary
    # same-word neighbours, when inspecting one proposition.
    if target:
        for r in result["relations"]:
            if r["kind"].startswith("explicit_") and target in {r["source"], r["target"]}:
                other = r["target"] if target == r["source"] else r["source"]
                if other not in selected_ids and events[other]["source"] == "paper":
                    selected_ids.append(other)
    concepts = {c["concept_id"]: c for c in result["concepts"]}
    nodes, edges = [], []
    for row, eid in enumerate(selected_ids):
        event = events[eid]
        predicate_parts = [(event["predicate"]["start"], event["predicate"]["text"])]
        predicate_parts.extend((a["start"], a["text"]) for a in event["arguments"]
                               if a["role"] in {"ARGM-NEG", "ARGM-MOD"})
        predicate_label = " ".join(text for _, text in sorted(predicate_parts))
        nodes.append(dict(id=eid, event_id=eid, kind="event", source=event["source"],
                          label=predicate_label or "definition", row=row,
                          claim_text=clause(event), is_target=eid == target))
        for index, arg in enumerate(event["arguments"]):
            if arg["role"].startswith("ARGM") or not arg["concept_ids"]:
                continue
            # An argument is an entire phrase, not a clique of its component
            # nouns. Keep all bound concept IDs available for inspection.
            aid = uid("argument_phrase", eid, index)
            subject = arg["role"] in {"ARG0", "DEFINED"}
            label = arg["text"] or ", ".join(concepts[c]["label"] for c in arg["concept_ids"])
            nodes.append(dict(id=aid, kind="concept", concept_id=arg["concept_ids"][0],
                              concept_ids=arg["concept_ids"], event_id=eid, argument_index=index,
                              label=compact(label, 155), full_text=label, source=event["source"],
                              side="subject" if subject else "object", row=row,
                              core_node_ids=[n for cid in arg["concept_ids"] for n in concepts[cid].get("core_node_ids", [])]))
            role = arg["role"]
            role_label = "has " + role + " participant"
            # W3C-style explicit inverse for incoming edges. No claim that
            # ARG1 always means patient or ARG2 always means instrument.
            edges.append(dict(id=uid("role_edge", eid, index), source=aid if subject else eid,
                              target=eid if subject else aid, kind="argument", event_id=eid,
                              role=role, argument_index=index,
                              label="" if role in {"ARG0", "ARG1"} else role_label,
                              role_reading="is ARG0 participant in" if subject else role_label,
                              certainty=event["semantic_status"]))
    selected_set = set(selected_ids)
    relations = [r for r in result["relations"] if r["source"] in selected_set and r["target"] in selected_set
                 and r["kind"].startswith("explicit_")]
    for r in relations:
        edges.append(dict(id=r["relation_id"], source=r["source"], target=r["target"],
                          kind="inter_event", label=r["kind"], relation=r))
    return dict(paths, nodes=nodes, edges=edges, events=[events[eid] for eid in selected_ids],
                relations=relations, requirements=[], mode="overview")
