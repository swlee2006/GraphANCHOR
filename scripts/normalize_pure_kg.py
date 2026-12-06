#!/usr/bin/env python3
"""Create an auditable normalized KG from PURE prediction exports.

This script deliberately performs only deterministic formatting and an explicit
alias registry. It does not use fuzzy matching or infer synonymy.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import textwrap
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.lines import Line2D
from matplotlib.patches import Patch


SOURCE_COLORS = {"textbook": "#4F8EDC", "paper": "#EE7F9E", "both": "#9864E8"}
SEMANTIC_TYPES = {"USED-FOR", "PART-OF", "HYPONYM-OF", "FEATURE-OF", "EVALUATE-FOR"}
RELATION_COLORS = {
    "USED-FOR": "#27384B", "PART-OF": "#7255A5", "HYPONYM-OF": "#21836C",
    "FEATURE-OF": "#C36B3C", "EVALUATE-FOR": "#806C35", "CONJUNCTION": "#B5BEC8",
    "COMPARE": "#B66A86",
    "CO-OCCURS": "#708090",
}
GENERIC = {
    "it", "system", "systems", "approach", "procedure", "method", "results", "result", "can", "study",
    "studies", "technique", "complex", "complexes", "substrates", "enzymes", "nucleases", "rna",
}


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def format_key(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("–", "-").replace("—", "-")
    value = re.sub(r"([A-Za-z])\s*-\s+([A-Za-z])", r"\1\2", value)
    value = value.replace("/", "-")
    value = re.sub(r"\s*-\s*", "-", value)
    value = re.sub(r"[^A-Za-z0-9\s-]", " ", value)
    return re.sub(r"\s+", " ", value).strip().casefold()


def is_displayable(label: str) -> bool:
    key = format_key(label)
    return len(key) >= 3 and key not in GENERIC and "?" not in label and "�" not in label


def stable_id(label: str) -> str:
    return "concept_" + hashlib.sha1(label.encode("utf-8")).hexdigest()[:16]


def source_type(sources: set[str]) -> str:
    if sources == {"textbook", "paper"}:
        return "both"
    return next(iter(sources)) if sources else "unknown"


def draw_graph(
    title: str,
    graph: nx.MultiDiGraph,
    nodes: dict[str, dict],
    output: Path,
    source_ordered: bool,
) -> None:
    figure, axis = plt.subplots(figsize=(15, 9), facecolor="#F7F4ED")
    axis.set_facecolor("#F7F4ED")
    if graph.number_of_nodes() == 0:
        axis.text(0.5, 0.5, "No semantic relations after deterministic quality filtering.", ha="center", va="center")
        axis.set_axis_off()
        figure.savefig(output, dpi=220, bbox_inches="tight", facecolor=figure.get_facecolor())
        plt.close(figure)
        return

    base = nx.spring_layout(graph.to_undirected(), seed=23, k=1.65, iterations=350, scale=2.8)
    if source_ordered:
        x_target = {"textbook": -1.0, "both": 0.0, "paper": 1.0}
        positions = {key: (0.82 * xy[0] + 0.18 * x_target[nodes[key]["source_type"]], xy[1]) for key, xy in base.items()}
    else:
        positions = base

    for source in ("textbook", "both", "paper"):
        group = [key for key in graph if nodes[key]["source_type"] == source]
        if not group:
            continue
        sizes = [430 + min(900, 70 * nodes[key]["mention_count"]) for key in group]
        nx.draw_networkx_nodes(
            graph, positions, nodelist=group, node_size=sizes,
            node_color=SOURCE_COLORS[source], edgecolors="#273240", linewidths=1.25, ax=axis,
        )

    for source, target, data in graph.edges(data=True):
        relation = data["relation_type"]
        arrow_options = {"arrowsize": 13, "connectionstyle": "arc3,rad=0.07"} if data["semantic"] else {}
        nx.draw_networkx_edges(
            graph, positions, edgelist=[(source, target)], arrows=data["semantic"], **arrow_options,
            edge_color=RELATION_COLORS.get(relation, "#9AA5B1"), width=1.0 + 0.35 * data["evidence_count"],
            style="solid" if data["semantic"] else "dashed", alpha=0.8 if data["semantic"] else 0.45,
            ax=axis,
        )

    label_artists = nx.draw_networkx_labels(
        graph, positions, labels={key: textwrap.fill(nodes[key]["label"], width=15) for key in graph}, font_size=8.8,
        font_weight="semibold", font_color="#172130", ax=axis,
        bbox={"facecolor": "#F7F4ED", "edgecolor": "none", "alpha": 0.78, "pad": 0.6},
    )
    axis.set_title(title, fontsize=17, weight="bold", pad=18)
    present_sources = {nodes[key]["source_type"] for key in graph}
    source_labels = {"textbook": "Textbook", "both": "Exact normalized anchor", "paper": "Paper"}
    legend = [Patch(facecolor=SOURCE_COLORS[source], edgecolor="#273240", label=source_labels[source])
              for source in ("textbook", "both", "paper") if source in present_sources]
    relation_types = {data["relation_type"] for _, _, data in graph.edges(data=True)}
    if "CO-OCCURS" in relation_types:
        legend.append(Line2D([0], [0], color=RELATION_COLORS["CO-OCCURS"], lw=2, ls="--", label="Same-sentence evidence"))
    else:
        legend.extend([
            Line2D([0], [0], color=RELATION_COLORS["USED-FOR"], lw=2, label="PURE semantic candidate"),
            Line2D([0], [0], color=RELATION_COLORS["CONJUNCTION"], lw=2, ls="--", label="PURE context candidate"),
        ])
    axis.legend(handles=legend, loc="lower center", bbox_to_anchor=(0.5, -0.03), ncol=len(legend), frameon=False, fontsize=9)
    axis.set_axis_off()
    axis.margins(x=0.20, y=0.14)
    # Resolve label collisions without changing graph nodes or relationships.
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    placed = []
    step = (axis.get_ylim()[1] - axis.get_ylim()[0]) / 45
    for artist in label_artists.values():
        for _ in range(20):
            box = artist.get_window_extent(renderer).expanded(1.04, 1.08)
            if not any(box.overlaps(prior) for prior in placed):
                break
            x, y = artist.get_position()
            artist.set_position((x, y + step))
        placed.append(artist.get_window_extent(renderer).expanded(1.04, 1.08))
    figure.tight_layout(rect=(0.02, 0.06, 0.98, 0.96))
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, dpi=220, bbox_inches="tight", facecolor=figure.get_facecolor())
    figure.savefig(output.with_suffix(".svg"), bbox_inches="tight", facecolor=figure.get_facecolor())
    plt.close(figure)


def select_anchor_core(graph: nx.Graph, nodes: dict[str, dict], limit: int = 28) -> set[str]:
    anchors = {key for key, row in nodes.items() if row["source_type"] == "both"}
    selected: set[str] = set()
    for anchor in anchors:
        if anchor not in graph:
            continue
        selected.add(anchor)
        lengths = nx.single_source_shortest_path_length(graph, anchor, cutoff=2)
        selected.update(lengths)
    ranked = sorted(
        selected,
        key=lambda key: (-graph.degree(key), -nodes[key]["mention_count"], nodes[key]["label"]),
    )
    return set(ranked[:limit])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--aliases", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--core-limit", type=int, default=28)
    parser.add_argument("--core-policy", choices=("anchor", "frequency"), default="anchor",
                        help="Use frequency for a standalone Base KG without cross-source anchors.")
    parser.add_argument("--title-prefix", default="PURE normalized")
    parser.add_argument(
        "--edge-mode", choices=("cooccurrence", "scierc_candidate"), default="cooccurrence",
        help="Use source-faithful sentence co-occurrence or cross-domain SciERC relation-label candidates as the displayed KG edges.",
    )
    parser.add_argument("--min-cooccurrence-evidence", type=int, default=1)
    parser.add_argument(
        "--min-concept-mentions", type=int, default=2,
        help="Minimum retained PURE mentions for a node to enter the displayed core; the full normalized node table is unchanged.",
    )
    args = parser.parse_args()

    aliases = json.loads(args.aliases.read_text(encoding="utf-8"))
    alias_to_canonical = {
        format_key(alias): canonical
        for canonical, values in aliases.items()
        for alias in values + [canonical]
    }
    raw_nodes = read_rows(args.build_dir / "nodes.csv")
    raw_mentions = read_rows(args.build_dir / "mentions.csv")
    raw_relations = read_rows(args.build_dir / "semantic_relations.csv")
    raw_by_id = {row["concept_id"]: row for row in raw_nodes}

    raw_to_canonical: dict[str, str] = {}
    audit_rows: list[dict] = []
    node_accumulator: dict[str, dict] = {}
    for row in raw_nodes:
        original = row["label"]
        cleaned = format_key(original)
        label = alias_to_canonical.get(cleaned, cleaned)
        canonical_id = stable_id(label)
        raw_to_canonical[row["concept_id"]] = canonical_id
        if canonical_id not in node_accumulator:
            node_accumulator[canonical_id] = {
                "concept_id": canonical_id, "label": label, "sources": set(), "model_types": set(),
                "raw_labels": set(), "mention_count": 0, "raw_concept_count": 0,
            }
        target = node_accumulator[canonical_id]
        target["sources"].update(source for source in ("textbook", "paper") if row[f"appears_in_{source}"] == "True")
        target["model_types"].update(filter(None, row["model_types"].split(";")))
        target["raw_labels"].add(original)
        target["mention_count"] += int(row["mention_count"])
        target["raw_concept_count"] += 1
        audit_rows.append({
            "raw_concept_id": row["concept_id"], "raw_label": original, "format_key": cleaned,
            "canonical_id": canonical_id, "canonical_label": label,
            "normalization": "explicit_alias" if cleaned in alias_to_canonical else "mechanical_formatting",
            "displayable": is_displayable(label),
        })

    nodes: dict[str, dict] = {}
    normalized_node_rows: list[dict] = []
    for concept_id, value in node_accumulator.items():
        row = {
            "concept_id": concept_id, "label": value["label"], "source_type": source_type(value["sources"]),
            "model_types": ";".join(sorted(value["model_types"])), "mention_count": value["mention_count"],
            "raw_concept_count": value["raw_concept_count"], "raw_labels": " | ".join(sorted(value["raw_labels"])),
            "displayable": is_displayable(value["label"]),
        }
        nodes[concept_id] = row
        normalized_node_rows.append(row)

    relation_accumulator: dict[tuple[str, str, str, bool], dict] = {}
    for row in raw_relations:
        source = raw_to_canonical[row["source_concept_id"]]
        target = raw_to_canonical[row["target_concept_id"]]
        if source == target:
            continue
        relation = row["relation_type"]
        directed = row["directed"] == "True"
        key = (source, target, relation, directed)
        if key not in relation_accumulator:
            relation_accumulator[key] = {
                "source_concept_id": source, "target_concept_id": target, "source_concept": nodes[source]["label"],
                "target_concept": nodes[target]["label"], "relation_type": relation, "directed": directed,
                "semantic": relation in SEMANTIC_TYPES, "evidence_count": 0, "document_sources": set(), "textunit_ids": set(),
            }
        target_row = relation_accumulator[key]
        target_row["evidence_count"] += 1
        target_row["document_sources"].add(row["document_source"])
        target_row["textunit_ids"].add(row["textunit_id"])

    relation_rows: list[dict] = []
    for relation in relation_accumulator.values():
        relation["document_sources"] = ";".join(sorted(relation["document_sources"]))
        relation["textunit_ids"] = ";".join(sorted(relation["textunit_ids"]))
        relation_rows.append(relation)

    # A sentence co-occurrence edge makes a deliberately narrow claim: the two
    # normalized PURE concepts occur in the same retained source sentence. It
    # is more defensible as a first integration graph than treating a SciERC
    # relation label as a biology fact after cross-domain transfer.
    mention_groups: dict[tuple[str, str], set[str]] = defaultdict(set)
    for mention in raw_mentions:
        canonical_id = raw_to_canonical[mention["concept_id"]]
        if is_displayable(nodes[canonical_id]["label"]):
            mention_groups[(mention["document_source"], mention["textunit_id"])].add(canonical_id)
    cooccurrence_accumulator: dict[tuple[str, str], dict] = {}
    for (document_source, textunit_id), concept_ids in mention_groups.items():
        ordered = sorted(concept_ids)
        for index, source in enumerate(ordered):
            for target in ordered[index + 1:]:
                key = (source, target)
                if key not in cooccurrence_accumulator:
                    cooccurrence_accumulator[key] = {
                        "source_concept_id": source, "target_concept_id": target,
                        "source_concept": nodes[source]["label"], "target_concept": nodes[target]["label"],
                        "relation_type": "CO-OCCURS", "directed": False, "semantic": False,
                        "evidence_count": 0, "document_sources": set(), "textunit_ids": set(),
                    }
                edge = cooccurrence_accumulator[key]
                edge["document_sources"].add(document_source)
                if textunit_id not in edge["textunit_ids"]:
                    edge["textunit_ids"].add(textunit_id)
                    edge["evidence_count"] += 1
    cooccurrence_rows: list[dict] = []
    for row in cooccurrence_accumulator.values():
        if row["evidence_count"] < args.min_cooccurrence_evidence:
            continue
        row["document_sources"] = ";".join(sorted(row["document_sources"]))
        row["textunit_ids"] = ";".join(sorted(row["textunit_ids"]))
        cooccurrence_rows.append(row)

    valid_ids = {
        key for key, row in nodes.items()
        if row["displayable"] and row["mention_count"] >= args.min_concept_mentions
    }
    active_rows = cooccurrence_rows if args.edge_mode == "cooccurrence" else relation_rows
    active_graph = nx.Graph()
    active_graph.add_nodes_from(sorted(valid_ids))
    for row in active_rows:
        if row["source_concept_id"] in valid_ids and row["target_concept_id"] in valid_ids:
            # Candidate-only mode retains semantic labels for comparison, while
            # the default evidence mode contains only literal co-occurrence.
            if args.edge_mode == "cooccurrence" or row["semantic"]:
                active_graph.add_edge(row["source_concept_id"], row["target_concept_id"], weight=row["evidence_count"])
    if args.core_policy == "frequency":
        core_ids = set(sorted(valid_ids, key=lambda key: (-nodes[key]["mention_count"], nodes[key]["label"]))[:args.core_limit])
    else:
        core_ids = select_anchor_core(active_graph, nodes, args.core_limit)

    # Context relations can aid reading but are visibly separated from semantic edges.
    core_graph = nx.MultiDiGraph()
    for concept_id in sorted(core_ids):
        core_graph.add_node(concept_id)
    for row in active_rows:
        if row["source_concept_id"] in core_ids and row["target_concept_id"] in core_ids:
            core_graph.add_edge(row["source_concept_id"], row["target_concept_id"], **row)

    textbook_ids = {key for key in core_ids if nodes[key]["source_type"] in {"textbook", "both"}}
    paper_ids = {key for key in core_ids if nodes[key]["source_type"] in {"paper", "both"}}
    def induced(ids: set[str]) -> nx.MultiDiGraph:
        graph = nx.MultiDiGraph()
        graph.add_nodes_from(sorted(ids))
        for source, target, data in core_graph.edges(data=True):
            if source in ids and target in ids and (
                (data["document_sources"] == "textbook" and ids is textbook_ids) or
                (data["document_sources"] == "paper" and ids is paper_ids)
            ):
                graph.add_edge(source, target, **data)
        return graph

    args.output_dir.mkdir(parents=True, exist_ok=True)
    node_fields = ["concept_id", "label", "source_type", "model_types", "mention_count",
                   "raw_concept_count", "raw_labels", "displayable"]
    relation_fields = [
        "source_concept_id", "target_concept_id", "source_concept", "target_concept", "relation_type", "directed",
        "semantic", "evidence_count", "document_sources", "textunit_ids",
    ]
    write_rows(args.output_dir / "normalized_nodes.csv", sorted(normalized_node_rows, key=lambda row: (-row["mention_count"], row["label"])), node_fields)
    write_rows(args.output_dir / "normalization_audit.csv", audit_rows,
               ["raw_concept_id", "raw_label", "format_key", "canonical_id", "canonical_label", "normalization", "displayable"])
    write_rows(args.output_dir / "normalized_relations.csv", relation_rows, relation_fields)
    write_rows(args.output_dir / "sentence_cooccurrence_edges.csv", cooccurrence_rows, relation_fields)
    core_node_rows = [nodes[key] for key in sorted(core_ids, key=lambda key: (-nodes[key]["mention_count"], nodes[key]["label"]))]
    write_rows(args.output_dir / "core_nodes.csv", core_node_rows, node_fields)
    core_relation_rows = [data for _, _, data in core_graph.edges(data=True)]
    write_rows(args.output_dir / "core_relations.csv", core_relation_rows, relation_fields)

    mode_title = "sentence-evidence" if args.edge_mode == "cooccurrence" else "SciERC relation-candidate"
    draw_graph(f"{args.title_prefix} textbook KG | {mode_title}", induced(textbook_ids), nodes, args.output_dir / "pure_textbook_kg.png", False)
    draw_graph(f"{args.title_prefix} paper KG | {mode_title}", induced(paper_ids), nodes, args.output_dir / "pure_paper_kg.png", False)
    draw_graph(f"{args.title_prefix} integrated KG | {mode_title}", core_graph, nodes, args.output_dir / "pure_integrated_kg.png", True)

    summary = {
        "raw_concepts": len(raw_nodes), "normalized_concepts": len(nodes), "raw_relations": len(raw_relations),
        "normalized_relations": len(relation_rows), "semantic_relations": sum(row["semantic"] for row in relation_rows),
        "context_only_relations": sum(not row["semantic"] for row in relation_rows),
        "sentence_cooccurrence_edges": len(cooccurrence_rows),
        "display_edge_mode": args.edge_mode,
        "core_policy": args.core_policy,
        "core_limit": args.core_limit,
        "display_ranking_interpretation": "Display budget only; not educational importance or prerequisite order",
        "min_cooccurrence_evidence": args.min_cooccurrence_evidence,
        "min_concept_mentions_for_display": args.min_concept_mentions,
        "eligible_display_concepts": len(valid_ids),
        "exact_normalized_anchors": sum(row["source_type"] == "both" for row in nodes.values()),
        "core_nodes": len(core_ids), "core_textbook_or_anchor_nodes": len(textbook_ids),
        "core_paper_or_anchor_nodes": len(paper_ids),
        "normalization_policy": "mechanical formatting plus explicit aliases only; no fuzzy or model-inferred synonym merging",
        "scierc_candidate_edge_policy": sorted(SEMANTIC_TYPES),
        "evidence_edge_policy": "Default graph uses only normalized PURE concepts with same-sentence source evidence; SciERC relation labels remain separately exported candidates.",
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
