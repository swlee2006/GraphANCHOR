"""Project-specific source-grounded event extraction; not SciClaim evaluation."""

from prompt_store import paragraph_example, prompt_text
import json
import re

from event_graph import nominal_participants, normal, relation_objects, validate_objects
from kg_bundle import uid
from claim_content_types import CONTENT
from knowledge_scopes import validate_scopes

VERSION = "kg_native_event_scoped_v3"
SYSTEM = prompt_text("kg_native_qwen", "SYSTEM") + json.dumps(CONTENT, ensure_ascii=True)
ROLES = {"actor": "ARG0", "target": "ARG1", "other": "ARG2"}
QUALIFIERS = {"negation": "ARGM-NEG", "modality": "ARGM-MOD", "condition": "ARGM-CND",
              "time": "ARGM-TMP", "location": "ARGM-LOC", "other": "ARGM-ADV"}


def parse_response(raw):
    """Allow a complete Markdown JSON wrapper, retaining the original response separately."""
    stripped=raw.strip()
    wrapper=re.fullmatch(r"```(?:json)?\s*\n([\s\S]*?)\n```",stripped,re.IGNORECASE)
    return json.loads(wrapper.group(1) if wrapper else stripped), bool(wrapper)


def request(record):
    system=SYSTEM
    if record.get("orientation"):
        from topdown_paragraphs import PARAGRAPH_INSTRUCTIONS
        system+=PARAGRAPH_INSTRUCTIONS + paragraph_example()
    return [dict(role="system", content=system),
            dict(role="user", content=json.dumps(dict(text=record["text"],
                tokens=list(enumerate(record["tokens"])),
                **({"orientation":record["orientation"]} if record.get("orientation") else {})), ensure_ascii=False))]


def validate(value, tokens, require_types=False, require_claims=False):
    if not isinstance(value, dict) or set(value) not in ({"events"},{"events","claims"}) or not isinstance(value["events"], list):
        raise ValueError("Expected only an events list")
    def span(value):
        if (not isinstance(value, list) or len(value) != 2 or any(type(v) is not int for v in value)
                or not 0 <= value[0] < value[1] <= len(tokens)):
            raise ValueError("Invalid token span")
    for i, event in enumerate(value["events"]):
        fields = {"predicate", "participants", "qualifiers"}
        if not isinstance(event, dict) or set(event) not in (fields, fields | {"types"}, fields | {"types","type_scopes"}):
            raise ValueError("Invalid event fields")
        if require_types and "types" not in event:
            raise ValueError("D output is missing event content types")
        if require_types and "type_scopes" not in event:raise ValueError("D output is missing type scopes")
        if "types" in event:
            labels = event["types"]
            if (not isinstance(labels, list) or len(labels)>3 or
                    any(not isinstance(t,str) or t not in CONTENT for t in labels) or len(set(labels))!=len(labels)):
                raise ValueError("Invalid event content types")
        span(event["predicate"])
        if not isinstance(event["participants"], list) or not isinstance(event["qualifiers"], list):
            raise ValueError("Expected participant and qualifier lists")
        for part in event["participants"]:
            if not isinstance(part, dict) or set(part) != {"role", "span", "event"} or part["role"] not in ROLES:
                raise ValueError("Invalid participant")
            span(part["span"])
            ref = part["event"]
            if ref is not None and (type(ref) is not int or not 0 <= ref < len(value["events"]) or ref == i):
                raise ValueError("Invalid nested event reference")
        for qualifier in event["qualifiers"]:
            if not isinstance(qualifier, dict) or set(qualifier) != {"kind", "span"} or qualifier["kind"] not in QUALIFIERS:
                raise ValueError("Invalid qualifier")
            span(qualifier["span"])
        if "type_scopes" in event:validate_scopes(event["type_scopes"],event["types"],event["participants"])
    from atomic_claims import validate_claims
    validate_claims(value,tokens,required=require_claims)
    return value


def adapt(record, value, nlp):
    """Map validated events into the existing event_graph objects with grounded offsets."""
    validate(value, record["tokens"])
    doc = nlp(record["text"])
    if [t.text for t in doc] != record["tokens"]:
        raise ValueError("Source tokenizer changed; cannot bind source offsets")
    source = record["source"]
    prop = record.get("proposition_id") or record["id"]
    ids = [uid("event", VERSION, record["id"], i) for i in range(len(value["events"]))]
    concepts = {}
    def bounds(span):
        start, end = span
        return doc[start].idx, doc[end-1].idx + len(doc[end-1])
    def add_concept(label):
        cid = uid("concept", normal(label))
        concepts.setdefault(cid, dict(concept_id=cid, label=label, sources=[source], core_node_ids=[],
                                      identity_basis="exact_normalized_label_not_disambiguated"))
        return cid
    events = []
    for index, item in enumerate(value["events"]):
        start, end = bounds(item["predicate"])
        predicate = doc.char_span(start, end, alignment_mode="strict")
        arguments = []; diagnostics = []
        for p in item["participants"]:
            a, b = bounds(p["span"])
            span_doc = doc[p["span"][0]:p["span"][1]]
            if p["event"] is None:
                for chunk in doc.noun_chunks:
                    head=chunk.root
                    if (chunk.start_char <= a < chunk.end_char and head.idx >= b and
                            b < len(record["text"]) and doc[p["span"][1]].pos_ in {"NOUN","PROPN"}
                            and not start <= head.idx < end):
                        diagnostics.append(dict(kind="participant_boundary_review_required",text=span_doc.text,
                                                noun_chunk=chunk.text,basis="ends_before_nominal_head_not_semantic_judgment"))
            chunks = [chunk for chunk in doc.noun_chunks if a <= chunk.start_char and chunk.end_char <= b
                      and chunk.root.pos_ in {"NOUN", "PROPN"}]
            labels = []
            # Keep a complete nominal participant, even when a scientific acronym
            # is mistagged as a verb by the general-purpose dependency parser.
            nominal = all(t.pos_ in {"NOUN","PROPN","ADJ","DET","NUM"} or
                          (t.is_punct and t.text not in {",",";"}) or
                          (any(c.isupper() for c in t.text) and any(c.islower() for c in t.text))
                          for t in span_doc) and any(t.pos_ in {"NOUN","PROPN"} for t in span_doc)
            if "(" in span_doc.text and span_doc.text.count("(")==span_doc.text.count(")"):
                outside=[];depth=0
                for token in span_doc:
                    if token.text=="(":depth+=1
                    elif token.text==")":depth-=1
                    elif not depth:outside.append(token)
                nominal = nominal or (bool(outside) and all(t.pos_ in {"NOUN","PROPN","ADJ","DET","NUM"}
                    or any(c.isupper() for c in t.text) for t in outside))
            for chunk in ([span_doc] if nominal else chunks):
                tokens = list(chunk)
                while tokens and tokens[0].pos_ in {"DET", "NUM"}: tokens.pop(0)
                if tokens: labels.append(doc[tokens[0].i:tokens[-1].i+1].text)
            if not labels:
                labels = [x["label"] for x in nominal_participants(doc, a, b)
                          if any(t.pos_ in {"NOUN", "PROPN"} for t in nlp(x["label"]))]
            cids = [] if p["event"] is not None else [add_concept(label) for label in labels]
            arguments.append(dict(role=ROLES[p["role"]], text=record["text"][a:b], start=a, end=b,
                concept_ids=cids, mentioned_concept_ids=[], event_ids=[] if p["event"] is None else [ids[p["event"]]],
                grounding="exact_source_token_span", binding_status="unresolved_pronoun_or_non_nominal" if not cids and p["event"] is None else "unreviewed_model_prediction"))
        qualifiers = []
        for q in item["qualifiers"]:
            a, b = bounds(q["span"])
            arg = dict(role=QUALIFIERS[q["kind"]], text=record["text"][a:b], start=a, end=b,
                       concept_ids=[], mentioned_concept_ids=[], event_ids=[], grounding="exact_source_token_span")
            arguments.append(arg)
            qualifiers.append(dict(role=arg["role"], text=arg["text"], start=a, end=b, method=VERSION))
        participants = {cid for arg in arguments for cid in arg["concept_ids"]}
        events.append(dict(event_id=ids[index], proposition_id=prop, source=source,
            predicate=dict(text=record["text"][start:end], start=start, end=end, lemma=predicate.root.lemma_, implicit=False),
            arguments=arguments, modifiers={role:[q["text"] for q in qualifiers if q["role"]==role]
                                             for role in {q["role"] for q in qualifiers}},
            qualifiers=qualifiers, conditions=[dict(q, scope="event_candidate", kind="condition_candidate") for q in qualifiers if q["role"]=="ARGM-CND"],
            condition_status="model_candidate_not_adjudicated", polarity_status="source_qualifier_candidate",
            quote=record["text"], pdf_page=record.get("pdf_page"), unit_id=record.get("unit_id") or record["id"],
            extraction_method=VERSION, semantic_status="unreviewed_model_prediction", diagnostics=diagnostics,
            knowledge_types=item.get("types", []),
            knowledge_type_scopes=item.get("type_scopes"),
            typing_status=("classified" if item["types"] else "unclear") if "types" in item else "not_analyzed",
            typing_basis="D_event_assertion_model_candidate" if "types" in item else "legacy_untyped",
            display_eligible=len(participants)>=2 and not diagnostics, reporting_event=False, background_retrieval_scores={}, ranking_score=0,
            role_semantics="model_actor_target_candidates_not_verified_semantic_roles"))
    validate_objects(events, list(concepts.values()))
    return dict(events=events, concepts=list(concepts.values()), relations=relation_objects(events),
                manifest=dict(component=VERSION, limitations=["Source-grounded extraction; not verified fact or prerequisite."]))
