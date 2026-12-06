"""Source vocabulary overlap, not knowledge mastery or semantic equivalence."""
from collections import defaultdict


def summarize_overlap(data):
    groups = {}
    for source in ("base", "paper"):
        index = defaultdict(list)
        for node in data[source + "_nodes.csv"]:
            index[node["normalized_label"]].append(node)
        groups[source] = index
    base, paper = set(groups["base"]), set(groups["paper"])
    common, union = base & paper, base | paper

    def records(keys):
        result = []
        for key in keys:
            nodes = groups["base"].get(key, []) + groups["paper"].get(key, [])
            result.append(dict(key=key, label=nodes[0]["label"],
                base_ids=[n["node_id"] for n in groups["base"].get(key, [])],
                paper_ids=[n["node_id"] for n in groups["paper"].get(key, [])],
                mention_count=sum(int(n.get("mention_count") or 0) for n in nodes)))
        return sorted(result, key=lambda n: (-n["mention_count"], n["key"]))

    return dict(basis="unique_normalized_label_intersection_in_analyzed_scope",
        base_count=len(base), paper_count=len(paper), common_count=len(common),
        base_only_count=len(base-paper), paper_only_count=len(paper-base), union_count=len(union),
        paper_shared_ratio=len(common)/len(paper) if paper else None,
        jaccard=len(common)/len(union) if union else None,
        common=records(common), base_only=records(base-paper), paper_only=records(paper-base),
        scope="selected_textbook_scope_and_analyzed_paper",
        readiness_status="not_assessed", semantic_equivalence="not_verified")
