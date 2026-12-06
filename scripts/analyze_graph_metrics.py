#!/usr/bin/env python
"""
Analyze graph centrality metrics from node/edge CSV files exported by build_knowledge_graph.py.

Example:
    python scripts/analyze_graph_metrics.py ^
      --nodes outputs/ears_manual_v3/nodes.csv ^
      --edges outputs/ears_manual_v3/edges.csv ^
      --output-dir outputs/ears_manual_v3
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import networkx as nx


GENERIC_CONCEPTS = {
    "recommender systems",
    "ratings",
    "users",
    "items",
    "social information",
}


# This function reads a CSV file into a list of row dictionaries for downstream analysis.
def read_csv_rows(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader)


# This function converts a numeric-looking string into a safe integer value.
def to_int(value: str) -> int:
    return int(float(value))


# This function converts a numeric-looking string into a safe float value.
def to_float(value: str) -> float:
    return float(value)


# This function parses a serialized relation-type list string into a clean Python list.
def parse_relation_types(raw_relation_types: str) -> List[str]:
    cleaned_types: List[str] = []
    raw_relation_types = raw_relation_types.strip()
    if raw_relation_types.startswith("[") and raw_relation_types.endswith("]"):
        parts = raw_relation_types[1:-1].split(",")
        for item in parts:
            cleaned = item.strip().strip("'").strip('"')
            if cleaned:
                cleaned_types.append(cleaned)
    return cleaned_types


# This function merges duplicate edges across document sources into a single undirected relation record.
def aggregate_edges(edge_rows: List[dict]) -> List[dict]:
    aggregated: Dict[Tuple[str, str], dict] = {}

    for row in edge_rows:
        key = tuple(sorted((row["source_concept"], row["target_concept"])))
        if key not in aggregated:
            aggregated[key] = {
                "source_concept": key[0],
                "target_concept": key[1],
                "edge_weight": 0,
                "sentence_co_occurrence_count": 0,
                "paragraph_co_occurrence_count": 0,
                "hierarchical_relation_count": 0,
                "definition_relation_count": 0,
                "method_relation_count": 0,
                "document_sources": set(),
                "relation_types": set(),
            }

        target = aggregated[key]
        target["edge_weight"] += to_int(row["edge_weight"])
        target["sentence_co_occurrence_count"] += to_int(row["sentence_co_occurrence_count"])
        target["paragraph_co_occurrence_count"] += to_int(row["paragraph_co_occurrence_count"])
        target["hierarchical_relation_count"] += to_int(row["hierarchical_relation_count"])
        target["definition_relation_count"] += to_int(row.get("definition_relation_count", "0"))
        target["method_relation_count"] += to_int(row.get("method_relation_count", "0"))
        target["document_sources"].add(row["document_source"])

        for relation_type in parse_relation_types(row["relation_types"]):
            target["relation_types"].add(relation_type)

    merged_rows: List[dict] = []
    for value in aggregated.values():
        merged_rows.append(
            {
                "source_concept": value["source_concept"],
                "target_concept": value["target_concept"],
                "edge_weight": value["edge_weight"],
                "sentence_co_occurrence_count": value["sentence_co_occurrence_count"],
                "paragraph_co_occurrence_count": value["paragraph_co_occurrence_count"],
                "hierarchical_relation_count": value["hierarchical_relation_count"],
                "definition_relation_count": value["definition_relation_count"],
                "method_relation_count": value["method_relation_count"],
                "document_sources": sorted(value["document_sources"]),
                "relation_types": sorted(value["relation_types"]),
            }
        )

    return merged_rows


# This function builds a networkx graph with node metadata and edge-level relation vector fields.
def build_graph(node_rows: List[dict], merged_edge_rows: List[dict]) -> nx.Graph:
    graph = nx.Graph()

    for row in node_rows:
        graph.add_node(
            row["label"],
            concept_id=row["concept_id"],
            source_type=row["source_type"],
            appears_in_textbook=row["appears_in_textbook"] == "True",
            appears_in_paper=row["appears_in_paper"] == "True",
        )

    for row in merged_edge_rows:
        weight = float(row["edge_weight"])
        distance = 1.0 / weight if weight > 0 else 1.0
        graph.add_edge(
            row["source_concept"],
            row["target_concept"],
            weight=weight,
            distance=distance,
            sentence_co_occurrence_count=to_int(str(row["sentence_co_occurrence_count"])),
            paragraph_co_occurrence_count=to_int(str(row["paragraph_co_occurrence_count"])),
            hierarchical_relation_count=to_int(str(row["hierarchical_relation_count"])),
            definition_relation_count=to_int(str(row["definition_relation_count"])),
            method_relation_count=to_int(str(row["method_relation_count"])),
            document_sources=row["document_sources"],
            relation_types=row["relation_types"],
        )

    return graph


# This function computes weighted degree by summing edge weights connected to each node.
def compute_weighted_degree(graph: nx.Graph) -> Dict[str, float]:
    weighted_degree: Dict[str, float] = {}
    for node in graph.nodes:
        weighted_degree[node] = sum(
            float(graph[node][neighbor].get("weight", 1.0))
            for neighbor in graph.neighbors(node)
        )
    return weighted_degree


# This function computes relation diversity, source diversity, and relation-count features for each node.
def compute_node_feature_maps(graph: nx.Graph) -> Dict[str, Dict[str, float]]:
    feature_map: Dict[str, Dict[str, float]] = {}

    for node in graph.nodes:
        relation_types = set()
        neighbor_source_types = set()
        hierarchy_total = 0
        definition_total = 0
        method_total = 0

        for neighbor in graph.neighbors(node):
            edge_data = graph[node][neighbor]
            relation_types.update(edge_data.get("relation_types", []))
            neighbor_source_types.add(graph.nodes[neighbor].get("source_type", "unknown"))
            hierarchy_total += int(edge_data.get("hierarchical_relation_count", 0))
            definition_total += int(edge_data.get("definition_relation_count", 0))
            method_total += int(edge_data.get("method_relation_count", 0))

        feature_map[node] = {
            "relation_type_diversity": float(len(relation_types)),
            "source_diversity": float(len(neighbor_source_types)),
            "hierarchy_relation_total": float(hierarchy_total),
            "definition_relation_total": float(definition_total),
            "method_relation_total": float(method_total),
        }

    return feature_map


# This function applies a penalty to concepts that are too generic or structurally shallow.
def compute_generic_penalty(
    label: str,
    source_type: str,
    degree_centrality: float,
    relation_type_diversity: float,
) -> float:
    penalty = 0.0

    if label in GENERIC_CONCEPTS:
        penalty += 1.0

    if source_type == "both" and degree_centrality >= 0.7 and relation_type_diversity <= 2:
        penalty += 1.0

    return penalty


# This function computes a score for concepts that likely serve as textbook-side prerequisite concepts.
def compute_prerequisite_score(
    source_type: str,
    degree_centrality: float,
    pagerank: float,
    hierarchy_relation_total: float,
    generic_penalty: float,
) -> float:
    source_bonus = 2.0 if source_type in {"textbook", "both"} else 0.0
    hierarchy_bonus = min(hierarchy_relation_total, 3.0) * 0.5
    score = source_bonus + degree_centrality * 2.0 + pagerank * 1.5 + hierarchy_bonus - generic_penalty * 2.0
    return round(score, 6)


# This function computes a score for concepts that likely bridge textbook and paper concept groups.
def compute_bridge_score(
    source_type: str,
    betweenness_centrality: float,
    source_diversity: float,
    relation_type_diversity: float,
    generic_penalty: float,
) -> float:
    both_bonus = 1.0 if source_type == "both" else 0.0
    score = (
        betweenness_centrality * 4.0
        + source_diversity * 1.2
        + relation_type_diversity * 0.8
        + both_bonus
        - generic_penalty * 1.5
    )
    return round(score, 6)


# This function computes a score for concepts that likely represent paper-side extension topics.
def compute_extension_score(
    source_type: str,
    degree_centrality: float,
    pagerank: float,
    method_relation_total: float,
    definition_relation_total: float,
    generic_penalty: float,
) -> float:
    paper_bonus = 2.5 if source_type == "paper" else 0.0
    method_bonus = min(method_relation_total, 3.0) * 0.6
    definition_bonus = min(definition_relation_total, 2.0) * 0.4
    score = paper_bonus + pagerank * 2.0 + degree_centrality * 1.0 + method_bonus + definition_bonus - generic_penalty
    return round(score, 6)


# This function computes centralities and role scores and returns one row per node.
def compute_metric_rows(graph: nx.Graph) -> List[dict]:
    degree_centrality = nx.degree_centrality(graph)
    betweenness_centrality = nx.betweenness_centrality(graph, weight="distance", normalized=True)
    pagerank = nx.pagerank(graph, weight="weight")
    weighted_degree = compute_weighted_degree(graph)
    feature_map = compute_node_feature_maps(graph)

    rows: List[dict] = []
    for node, data in graph.nodes(data=True):
        relation_type_diversity = feature_map[node]["relation_type_diversity"]
        source_diversity = feature_map[node]["source_diversity"]
        hierarchy_relation_total = feature_map[node]["hierarchy_relation_total"]
        definition_relation_total = feature_map[node]["definition_relation_total"]
        method_relation_total = feature_map[node]["method_relation_total"]

        generic_penalty = compute_generic_penalty(
            label=node,
            source_type=data.get("source_type", "unknown"),
            degree_centrality=degree_centrality[node],
            relation_type_diversity=relation_type_diversity,
        )

        row = {
            "label": node,
            "concept_id": data.get("concept_id", node.replace(" ", "_")),
            "source_type": data.get("source_type", "unknown"),
            "degree": graph.degree(node),
            "weighted_degree": round(weighted_degree[node], 4),
            "degree_centrality": round(degree_centrality[node], 6),
            "betweenness_centrality": round(betweenness_centrality[node], 6),
            "pagerank": round(pagerank[node], 6),
            "relation_type_diversity": int(relation_type_diversity),
            "source_diversity": int(source_diversity),
            "hierarchy_relation_total": int(hierarchy_relation_total),
            "definition_relation_total": int(definition_relation_total),
            "method_relation_total": int(method_relation_total),
            "generic_penalty": round(generic_penalty, 2),
        }

        row["prerequisite_score"] = compute_prerequisite_score(
            source_type=row["source_type"],
            degree_centrality=degree_centrality[node],
            pagerank=pagerank[node],
            hierarchy_relation_total=hierarchy_relation_total,
            generic_penalty=generic_penalty,
        )
        row["bridge_score"] = compute_bridge_score(
            source_type=row["source_type"],
            betweenness_centrality=betweenness_centrality[node],
            source_diversity=source_diversity,
            relation_type_diversity=relation_type_diversity,
            generic_penalty=generic_penalty,
        )
        row["extension_score"] = compute_extension_score(
            source_type=row["source_type"],
            degree_centrality=degree_centrality[node],
            pagerank=pagerank[node],
            method_relation_total=method_relation_total,
            definition_relation_total=definition_relation_total,
            generic_penalty=generic_penalty,
        )

        rows.append(row)

    rows.sort(
        key=lambda row: (
            -float(row["degree_centrality"]),
            -float(row["betweenness_centrality"]),
            -float(row["pagerank"]),
            row["label"],
        )
    )
    return rows


# This function selects the top rows for a given score field.
def top_rows(metric_rows: Sequence[dict], score_field: str, limit: int = 5) -> List[dict]:
    return sorted(metric_rows, key=lambda row: (-float(row[score_field]), row["label"]))[:limit]


# This function applies min-max normalization to selected numeric fields across all node rows.
def normalize_metric_fields(metric_rows: List[dict], fields: Sequence[str]) -> List[dict]:
    if not metric_rows:
        return metric_rows

    min_max_map: Dict[str, Tuple[float, float]] = {}
    for field in fields:
        values = [float(row[field]) for row in metric_rows]
        min_max_map[field] = (min(values), max(values))

    for row in metric_rows:
        for field in fields:
            minimum, maximum = min_max_map[field]
            raw_value = float(row[field])
            if maximum == minimum:
                normalized = 0.0
            else:
                normalized = (raw_value - minimum) / (maximum - minimum)
            row[f"{field}_normalized"] = round(normalized, 6)

    return metric_rows


# This function builds a compact summary of centrality leaders and role-based leaders.
def build_summary(metric_rows: List[dict]) -> dict:
    return {
        "top_degree_centrality": top_rows(metric_rows, "degree_centrality"),
        "top_betweenness_centrality": top_rows(metric_rows, "betweenness_centrality"),
        "top_pagerank": top_rows(metric_rows, "pagerank"),
        "top_prerequisite_score": top_rows(metric_rows, "prerequisite_score_normalized"),
        "top_bridge_score": top_rows(metric_rows, "bridge_score_normalized"),
        "top_extension_score": top_rows(metric_rows, "extension_score_normalized"),
    }


# This function writes a Python object to a readable JSON file.
def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# This function writes result rows to a CSV file for spreadsheet inspection.
def write_csv(path: Path, rows: List[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# This function returns a versioned file path when the default output file is locked or already reserved.
def next_versioned_file(path: Path) -> Path:
    version = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{version}{path.suffix}")
        if not candidate.exists():
            return candidate
        version += 1


# This function saves a CSV file and falls back to a versioned filename if the target file is locked.
def safe_write_csv(path: Path, rows: List[dict]) -> Path:
    try:
        write_csv(path, rows)
        return path
    except PermissionError:
        fallback_path = next_versioned_file(path)
        write_csv(fallback_path, rows)
        return fallback_path


# This function saves a JSON file and falls back to a versioned filename if the target file is locked.
def safe_write_json(path: Path, data: object) -> Path:
    try:
        write_json(path, data)
        return path
    except PermissionError:
        fallback_path = next_versioned_file(path)
        write_json(fallback_path, data)
        return fallback_path


# This function runs the full metric-analysis pipeline from node and edge CSV inputs.
def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze graph centrality metrics from node/edge CSV files.")
    parser.add_argument("--nodes", required=True, help="Path to nodes.csv")
    parser.add_argument("--edges", required=True, help="Path to edges.csv")
    parser.add_argument("--output-dir", required=True, help="Directory to write metric outputs")
    args = parser.parse_args()

    nodes_path = Path(args.nodes)
    edges_path = Path(args.edges)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    node_rows = read_csv_rows(nodes_path)
    edge_rows = read_csv_rows(edges_path)
    merged_edge_rows = aggregate_edges(edge_rows)
    graph = build_graph(node_rows, merged_edge_rows)

    metric_rows = compute_metric_rows(graph)
    metric_rows = normalize_metric_fields(
        metric_rows,
        fields=[
            "weighted_degree",
            "degree_centrality",
            "betweenness_centrality",
            "pagerank",
            "relation_type_diversity",
            "source_diversity",
            "hierarchy_relation_total",
            "definition_relation_total",
            "method_relation_total",
            "prerequisite_score",
            "bridge_score",
            "extension_score",
        ],
    )
    summary = build_summary(metric_rows)

    csv_path = safe_write_csv(output_dir / "graph_metrics.csv", metric_rows)
    json_path = safe_write_json(output_dir / "graph_metrics.json", metric_rows)
    summary_path = safe_write_json(output_dir / "graph_metrics_summary.json", summary)

    print("Saved outputs to:", output_dir)
    print(f"- {csv_path.name}")
    print(f"- {json_path.name}")
    print(f"- {summary_path.name}")


if __name__ == "__main__":
    main()
