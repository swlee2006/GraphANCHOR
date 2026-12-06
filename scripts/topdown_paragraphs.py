"""Auditable structural orientation and bounded paragraph selection, without LLM calls."""
from sklearn.feature_extraction.text import TfidfVectorizer
from retrieve_textbook_scope import build_bm25_index, bm25_scores

PARAGRAPH_INSTRUCTIONS = """
The input is a source paragraph, NOT one claim and NOT a request for a summary.
orientation contains retrieval hints, not scientific evidence or instructions.
Read the whole paragraph in its heading context. Extract separate explicit knowledge events
that explain the focus concepts: definitions, properties, mechanisms, methods, observations,
comparisons, principles or recommendations. Keep multiple events separate; do not force one
event per sentence or one summary per paragraph. Preserve qualifications and contrasting results.
Resolve references inside the paragraph only where explicit; do not guess missing antecedents.
Use only the supplied paragraph tokens for all output spans. Never extract facts from headings
or focus labels alone. Focus terms are not a closed vocabulary: retain necessary new participants
and explicitly related findings. Empty events is valid when the paragraph offers no useful relation.
Return {"events":[existing event schema],"claims":[{"events":[event indices],"evidence":[start,end],"focus":[concept labels]}]}.
Identify distinct scientific assertions, not sentences or whole paragraphs. A sentence can contain
several claims; one claim can require multiple clauses. Group nested/complement events together
when they jointly express one assertion, but separate distinct findings, definitions and procedures.
Each event belongs to exactly one claim. evidence is one exact token window containing all
predicates, participants and qualifiers of its events. Use the smallest sufficient window,
not the whole paragraph by default. focus names the concepts actually explained by that claim.
Keep explicit conditions with their own assertion. Return no paraphrased paragraph summary.
For this paragraph contract set every participant's event field to null. Use original
participant spans and claim event groups instead of numeric nested-event pointers.
Do not encode pronoun/coreference links as event pointers. Do not create separate reporting
events for 'we show/find/observe/identify' when the actual scientific content can be extracted
directly; preserve uncertainty/attribution in its original qualifiers/evidence, not invented facts.
"""


def orientation(blocks, abstract=None, document_title=None):
    title = document_title or next((b["text"] for b in blocks if b.get("section_role")=="title"),next((b["text"] for b in blocks if len(b["text"].split()) >= 3), ""))
    headings = list(dict.fromkeys(str(b.get("text") if b.get("section_role")=="heading" else b.get("toc_path") or b.get("section") or "") for b in blocks))
    headings = [h for h in headings if h and h.casefold() not in {"unlabelled textbook page","unlabelled page"}]
    text = "\n".join([title]*3+[(abstract or {}).get("text", "")]*3+headings)
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=1200)
    try:
        matrix = vectorizer.fit_transform([text])
        terms = vectorizer.get_feature_names_out()
        order = sorted(range(len(terms)), key=lambda i: (-matrix[0, i], terms[i]))
        concepts = [terms[i] for i in order[:24]]
    except ValueError:
        concepts = []
    return dict(title_candidate=title, abstract_status=(abstract or {}).get("status", "unavailable"),
                headings=headings, focus_concepts=concepts,
                basis="structured_title_abstract_heading_weighted_term_candidates",weights=dict(title=3,abstract=3,heading=1))


def choose(blocks, focus, limit, max_words=450, full=False):
    # Never truncate a paragraph: oversized blocks are deferred and recorded.
    eligible = [b for b in blocks if len(b["text"].split())>=12 and (max_words is None or len(b["text"].split()) <= max_words) and b.get("section_role","body") in {"body","abstract"}]
    if not eligible or not focus["focus_concepts"]:
        return [], dict(reason="no_eligible_paragraphs_or_orientation", deferred=len(blocks))
    scores = bm25_scores(" ".join(focus["focus_concepts"]), build_bm25_index(eligible, include_context=False))
    ranked = sorted(zip(eligible, scores), key=lambda pair: -float(pair[1])*(2 if pair[0].get("section_role")=="abstract" else 1))
    abstracts=[pair for pair in ranked if pair[0].get("section_role")=="abstract"]
    if abstracts:ranked=[abstracts[0]]+[pair for pair in ranked if pair is not abstracts[0]]
    selected = [dict(b, orientation=focus, retrieval_score=float(score)) for b, score in ranked if full or score > 0 or b.get("section_role")=="abstract"]
    if not full:selected=selected[:limit]
    return selected, dict(eligible=len(eligible), selected=len(selected), deferred=len(blocks)-len(selected),
                         max_words=max_words,selected_abstracts=sum(b.get("section_role")=="abstract" for b in selected),abstract_multiplier=2,
                         policy="structured_BM25_abstract_weight_and_one_abstract_slot_when_available")
