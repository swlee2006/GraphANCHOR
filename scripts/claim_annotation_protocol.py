"""Training-only annotation guidance; no benchmark-test answer repair."""
import hashlib
import json
from pathlib import Path

from kg_bundle import digest

LEGACY = "zero_shot_v1"
GUIDED = "train_guided_v2"
GUIDANCE = """
ANNOTATION CONVENTIONS (public SciClaim schema and training examples):
- Enumerate every explicitly stated association, not just one main verb per sentence.
  A nominal predicate, comparative/value adjective, or change expression can itself
  be an association when it expresses a factor's value/change or a comparison.
- Associations may take other associations as arguments. Keep those intermediate
  nodes; do not replace the graph with a direct main-predicate-to-all-factors star.
- Mark the actual relation-bearing expression rather than a whole clause. For an
  auxiliary plus a content predicate, prefer the relation-bearing content span
  shown by the training conventions. Do not mechanically strip every copula:
  when a copula is the relation itself, reason from the schema and source.
- Degree, uncertainty and explicit negation can be magnitude modifiers. A word
  bearing comparison/change is not automatically only a magnitude. Separate
  a degree modifier from an independently relation-bearing comparison expression.
- Preserve factor detail and the explicitly delimited qualifier scope. Nested or
  overlapping spans are allowed, but an identical span has only one entity type.
- Attach each modifier/attribute to the association it modifies. Do not move every
  sign or comparison attribute onto the sentence's main association.
- The schema also permits direct factor-to-factor q+, q-, subtype edges. Predict
  these only when licensed by the stated claim; do not infer missing causal facts.
- Factors without an explicit association are valid partial extractions. Do not
  hallucinate an association to make a complete-looking graph.
- Inspect the supplied TRAINING examples for token boundaries and graph granularity.
  They are not facts about the current input and must never be copied as its answer.
Return only the original entities/relations/attributes JSON contract.
"""


def system_prompt(base, profile=None):
    if profile in (None, LEGACY):
        return base
    if profile != GUIDED:
        raise ValueError("Unknown annotation profile")
    return base + GUIDANCE


def fingerprint(tokens):
    normalized = " ".join(" ".join(tokens).casefold().split())
    return hashlib.sha256(normalized.encode()).hexdigest()


def training_examples(root, excluded_tokens, validate, schema):
    """Deterministic structural categories, using train labels only."""
    root = Path(root)
    excluded = {fingerprint(tokens) for tokens in excluded_tokens}
    candidates, skipped = [], []
    for path in sorted(root.glob("*/train*.json")):
        for index, row in enumerate(json.loads(path.read_text(encoding="utf-8"))):
            key = f"{path.parent.name}/{path.name}:{index}"
            value = dict(entities=[{k:e[k] for k in ("start", "end", "type")} for e in row["entities"]],
                         relations=row["relations"], attributes=row["attributes"])
            if fingerprint(row["tokens"]) in excluded:
                skipped.append(dict(id=key, reason="exact_normalized_text_overlap_with_evaluation"))
                continue
            try:
                validate(value, row["tokens"], schema)
            except (ValueError, TypeError, KeyError):
                skipped.append(dict(id=key, reason="training_annotation_schema_exception"))
                continue
            if len(row["tokens"]) > 60:
                continue
            assoc = {i for i,e in enumerate(value["entities"]) if e["type"] == "association"}
            categories = set()
            if any(r["head"] in assoc and r["tail"] in assoc for r in value["relations"]):
                categories.add("nested_associations")
            if any(r["type"] in {"q+", "q-", "subtype"} for r in value["relations"]):
                categories.add("direct_factor_relation")
            if not assoc:
                categories.add("partial_without_association")
            candidates.append(dict(id=key, tokens=row["tokens"], text=" ".join(row["tokens"]),
                                   answer=value, categories=categories, path=path))
    chosen, seen = [], set()
    for category in ("nested_associations", "direct_factor_relation", "partial_without_association"):
        available = [r for r in candidates if category in r["categories"] and r["id"] not in seen]
        if not available:
            raise ValueError("No training example for "+category)
        row = min(available, key=lambda r:hashlib.sha256(("annotation-profile-v2:"+r["id"]).encode()).hexdigest())
        seen.add(row["id"])
        chosen.append((category, row))
    examples = [dict(training_example_id=r["id"], text=r["text"], indexed_tokens=list(enumerate(r["tokens"])),
                     answer=r["answer"]) for _,r in chosen]
    manifest = dict(selection="one <=60-token train example per fixed structural category; lowest seeded SHA256; no semantic retrieval against test",
                    selected=[dict(id=r["id"], category=c, source_sha256=digest(r["path"])) for c,r in chosen],
                    train_files={str(p.relative_to(root)):digest(p) for p in sorted(root.glob("*/train*.json"))},
                    excluded_training_records=skipped,
                    not_claimed="Official exhaustive annotation guideline or reproduced SpERT checkpoint")
    return examples, manifest
