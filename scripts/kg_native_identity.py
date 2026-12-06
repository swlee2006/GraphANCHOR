"""Conservative corpus identity binding; never infer scientific equivalence."""
from collections import defaultdict
import re

from event_graph import normal
from kg_bundle import uid


def bind_concepts(events, concepts, nlp, core_nodes=()):
    """Merge inflections and explicitly expanded abbreviations, retaining evidence."""
    def key(text):
        return " ".join(t.lemma_.lower() if t.pos_ in {"NOUN", "ADJ"} else t.text.lower()
                        for t in nlp(text) if not t.is_punct and t.pos_ != "DET").strip()
    aliases = defaultdict(set); evidence = defaultdict(list); preferred = {}
    for event in events:
        # A long form must appear literally before its abbreviation in the source.
        for match in re.finditer(r"\b([A-Za-z][A-Za-z -]{2,80})\s*\(([A-Za-z][A-Za-z0-9-]{1,9})\)\s*([A-Za-z]+)?", event["quote"]):
            words = match.group(1).split(); short = match.group(2)
            initials = re.sub(r"[^a-z]", "", short.lower())
            for size in range(1, min(len(words), len(initials)+1)+1):
                tail = words[-size:]
                if "".join(w[0].lower() for w in tail) != initials: continue
                suffix = " " + match.group(3) if match.group(3) else ""
                left, right = key(" ".join(tail)+suffix), key(short+suffix)
                aliases[right].add(left)
                evidence[right].append(dict(proposition_id=event["proposition_id"], quote=match.group(0), long_form=left))
                inline = key(" ".join(tail)+" ("+short+")"+suffix)
                aliases[inline].add(left)
                evidence[inline].append(dict(proposition_id=event["proposition_id"], quote=match.group(0), long_form=left))
                break
        for match in re.finditer(r"\b([A-Za-z][A-Za-z0-9-]{1,9})\s*\(([A-Za-z][A-Za-z -]{2,80})\)\s*([A-Za-z]+)?", event["quote"]):
            short,long_form,suffix=match.groups()
            if "".join(w[0].lower() for w in long_form.split()) != short.lower():continue
            suffix=" "+suffix if suffix else ""
            left=key(long_form+suffix)
            for right in (key(short+suffix),key(short+" ("+long_form+")"+suffix)):
                aliases[right].add(left)
                evidence[right].append(dict(proposition_id=event["proposition_id"],quote=match.group(0),long_form=left))
            preferred[left]=short+suffix
    dictionary = defaultdict(list)
    for node in core_nodes:dictionary[key(node["label"])].append(node["node_id"])
    remap = {}; merged = {}; audit = []
    for old, concept in concepts.items():
        canonical = key(concept["label"]) or normal(concept["label"])
        basis = "noun_inflection_and_article_normalization_not_semantic_equivalence"
        proof = []
        if len(aliases[canonical]) == 1:
            proof = evidence[canonical]; canonical = next(iter(aliases[canonical])); basis = "explicit_source_abbreviation"
        cid = uid("concept", canonical); remap[old] = cid
        current = merged.setdefault(cid, dict(concept, concept_id=cid, identity_basis=basis, sources=[],core_node_ids=[]))
        if canonical in preferred:current["label"]=preferred[canonical]
        current["sources"] = sorted(set(current["sources"]) | set(concept["sources"]))
        current["core_node_ids"] = sorted(set(current["core_node_ids"]) | set(concept.get("core_node_ids", [])) | set(dictionary[canonical]))
        audit.append(dict(original_id=old,concept_id=cid,label=concept["label"],canonical=canonical,basis=basis,evidence=proof))
    for event in events:
        if event.get("definition_concept_id"):
            event["definition_concept_id"] = remap[event["definition_concept_id"]]
        for argument in event["arguments"]:
            for field in ("concept_ids", "mentioned_concept_ids"):
                argument[field] = sorted({remap.get(cid,cid) for cid in argument.get(field, [])})
        if not event.get("definition_concept_id"):
            event["display_eligible"] = len({cid for arg in event["arguments"] for cid in arg["concept_ids"]}) >= 2 and not event.get("diagnostics")
    return merged, audit
