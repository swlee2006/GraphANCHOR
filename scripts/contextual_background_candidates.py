"""Model-independent passage retrieval, explicitly distinct from role matching."""
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

from proposition_paths import build_plan, clause, terms
from retrieve_textbook_scope import build_bm25_index, bm25_scores, lexical_tokens


def build_context_plan(result, require_core_anchor=False):
    plan = build_plan(result)
    events = {e["event_id"]: e for e in result["events"]}
    base = [e for e in events.values() if e["source"] == "base" and e["display_eligible"]
            and not e["reporting_event"] and not e.get("definition_concept_id")]
    passages = {e["proposition_id"]: e["quote"] for e in base}
    pids = sorted(passages)
    index = build_bm25_index([dict(text=passages[pid]) for pid in pids], include_context=False)
    clauses = [clause(e) for e in base]
    clause_index = build_bm25_index([dict(text=t) for t in clauses], include_context=False)
    for eid in plan["paper_event_ids"]:
        paper = events[eid]
        scores = dict(zip(pids, bm25_scores(paper["quote"], index)))
        query = set(lexical_tokens(paper["quote"])) - ENGLISH_STOP_WORDS
        clause_scores = bm25_scores(paper["quote"], clause_index)
        existing = {m["background_event_id"] for m in plan["candidates"][eid]}
        additional = []
        for i,event in enumerate(base):
            if event["event_id"] in existing:
                continue
            shared = query & (set(lexical_tokens(event["quote"])) - ENGLISH_STOP_WORDS)
            score = float(scores[event["proposition_id"]])
            clause_shared = query & (set(lexical_tokens(clauses[i])) - ENGLISH_STOP_WORDS)
            if len(shared) < 2 or len(clause_shared) < 2 or score <= 0:
                continue
            additional.append(dict(background_event_id=event["event_id"], score=round(float(clause_scores[i]), 5),
                passage_retrieval_score=round(score,5), clause_shared_terms=sorted(clause_shared),
                shared_concept_ids=sorted(terms(paper) & terms(event)),
                same_predicate=paper["predicate"]["lemma"] == event["predicate"]["lemma"],
                lexical_shared_terms=sorted(shared), shared_role_bindings=[],
                frame_preference=(0, 0, 0),
                basis="source_sentence_BM25_context_retrieval_NOT_role_alignment_or_entailment",
                status="contextual_background_candidate_NOT_verified_explanation",
                evidence_scope="complete_original_sentences_not_predicted_role_equivalence"))
        additional.sort(key=lambda m: (-m["score"], m["background_event_id"]))
        # Retain stricter role matches first; diversify by source sentence.
        seen = set()
        combined = []
        for match in plan["candidates"][eid] + additional:
            pid = events[match["background_event_id"]]["proposition_id"]
            if pid not in seen:
                seen.add(pid)
                combined.append(match)
        plan["candidates"][eid] = combined
    plan["method"] = "strict_role_candidates_then_source_sentence_BM25_context_candidates"
    if require_core_anchor:
        concepts={c["concept_id"]:c for c in result["concepts"]}
        rejected={}
        for eid,matches in plan["candidates"].items():
            kept=[];rejected[eid]=[]
            for match in matches:
                anchored=[cid for cid in match["shared_concept_ids"] if concepts[cid].get("core_node_ids")]
                if anchored:kept.append(dict(match,core_anchor_concept_ids=anchored))
                else:rejected[eid].append(dict(match,rejection="no_shared_participant_bound_to_source_concept_dictionary"))
            plan["candidates"][eid]=kept
        plan["rejected_candidates"]=rejected
        plan["method"]+="_with_source_dictionary_anchor_gate"
        plan["limitations"].append("Dictionary-anchor filtering improves auditability but can miss relevant explanations without shared extracted concepts.")
    plan["limitations"].append("Context retrieval candidates do not assert equivalent roles, entailment, prerequisites or known student knowledge.")
    return plan
