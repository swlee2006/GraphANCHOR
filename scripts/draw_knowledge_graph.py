#!/usr/bin/env python
"""
Draw a knowledge graph image from node/edge CSV files exported by build_knowledge_graph.py.

Example:
    python scripts/draw_knowledge_graph.py ^
      --nodes outputs/ears_manual_v3/nodes.csv ^
      --edges outputs/ears_manual_v3/edges.csv ^
      --metrics outputs/ears_manual_v3/graph_metrics.csv ^
      --output-dir outputs/ears_manual_v3
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.lines import Line2D


SOURCE_COLORS = {
    "textbook": "#4F8EDC",
    "paper": "#F28CB1",
    "both": "#A66BFF",
    "unknown": "#B0B0B0",
}

ROLE_SHAPES = {
    "prerequisite": "o",
    "bridge": "s",
    "extension": "D",
}

EDGE_COLOR = "#BFC5CE"

ROLE_X_ANCHORS = {
    "prerequisite": -1.2,
    "bridge": 0.0,
    "extension": 1.2,
}

ROLE_SCORE_FIELDS = [
    "prerequisite_score_normalized",
    "bridge_score_normalized",
    "extension_score_normalized",
]


# This function reads a CSV file into a list of row dictionaries for graph drawing.
def read_csv_rows(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader)


# This function converts a numeric-looking string to a float for size and weight calculations.
def to_float(value: str) -> float:
    return float(value)


# This function parses a serialized relation-type list into a clean Python list.
def parse_relation_types(raw_relation_types: str) -> List[str]:
    relation_types: List[str] = []
    raw_relation_types = raw_relation_types.strip()
    if raw_relation_types.startswith("[") and raw_relation_types.endswith("]"):
        parts = raw_relation_types[1:-1].split(",")
        for item in parts:
            cleaned = item.strip().strip("'").strip('"')
            if cleaned:
                relation_types.append(cleaned)
    return relation_types


# This function aggregates duplicate edges across sources and keeps relation-type count vectors.
def aggregate_edges(edge_rows: List[dict]) -> List[dict]:
    merged: Dict[Tuple[str, str], dict] = {}

    for row in edge_rows:
        key = tuple(sorted((row["source_concept"], row["target_concept"])))
        if key not in merged:
            merged[key] = {
                "source_concept": key[0],
                "target_concept": key[1],
                "edge_weight": 0.0,
                "document_sources": set(),
                "sentence_co_occurrence_count": 0.0,
                "paragraph_co_occurrence_count": 0.0,
                "hierarchical_relation_count": 0.0,
                "definition_relation_count": 0.0,
                "method_relation_count": 0.0,
                "relation_types": set(),
            }

        merged[key]["edge_weight"] += to_float(row["edge_weight"])
        merged[key]["document_sources"].add(row["document_source"])
        merged[key]["sentence_co_occurrence_count"] += to_float(row.get("sentence_co_occurrence_count", "0"))
        merged[key]["paragraph_co_occurrence_count"] += to_float(row.get("paragraph_co_occurrence_count", "0"))
        merged[key]["hierarchical_relation_count"] += to_float(row.get("hierarchical_relation_count", "0"))
        merged[key]["definition_relation_count"] += to_float(row.get("definition_relation_count", "0"))
        merged[key]["method_relation_count"] += to_float(row.get("method_relation_count", "0"))

        for relation_type in parse_relation_types(row["relation_types"]):
            merged[key]["relation_types"].add(relation_type)

    merged_rows: List[dict] = []
    for row in merged.values():
        merged_rows.append(
            {
                "source_concept": row["source_concept"],
                "target_concept": row["target_concept"],
                "edge_weight": row["edge_weight"],
                "document_sources": sorted(row["document_sources"]),
                "sentence_co_occurrence_count": row["sentence_co_occurrence_count"],
                "paragraph_co_occurrence_count": row["paragraph_co_occurrence_count"],
                "hierarchical_relation_count": row["hierarchical_relation_count"],
                "definition_relation_count": row["definition_relation_count"],
                "method_relation_count": row["method_relation_count"],
                "relation_types": sorted(row["relation_types"]),
            }
        )
    return merged_rows


# This function loads metric rows into a dictionary so node styling can use role scores.
def load_metric_map(path: Path | None) -> Dict[str, dict]:
    if path is None or not path.exists():
        return {}
    rows = read_csv_rows(path)
    return {row["label"]: row for row in rows}


# This function picks the dominant role label based on the highest role score for a node.
def dominant_role(metric_row: dict) -> str:
    best_role = "bridge"
    best_score = float("-inf")
    fallback_fields = {
        "prerequisite_score_normalized": "prerequisite_score",
        "bridge_score_normalized": "bridge_score",
        "extension_score_normalized": "extension_score",
    }
    for field in ROLE_SCORE_FIELDS:
        score = to_float(metric_row.get(field, metric_row.get(fallback_fields[field], "0")))
        if score > best_score:
            best_score = score
            best_role = field.replace("_score", "")
            best_role = best_role.replace("_normalized", "")
    return best_role


# This function chooses a display edge type by prioritizing semantic relations over raw co-occurrence.
def dominant_edge_type(edge_row: dict) -> str:
    if edge_row["definition_relation_count"] > 0:
        return "definition_relation"
    if edge_row["method_relation_count"] > 0:
        return "method_relation"
    if edge_row["hierarchical_relation_count"] > 0:
        return "hierarchical_relation"
    if edge_row["sentence_co_occurrence_count"] > 0:
        return "sentence_co_occurrence"
    return "paragraph_co_occurrence"


# This function converts node rows, edge rows, and metric rows into a styled networkx graph.
def build_graph(node_rows: List[dict], merged_edge_rows: List[dict], metric_map: Dict[str, dict]) -> nx.Graph:
    graph = nx.Graph()

    for row in node_rows:
        metric_row = metric_map.get(row["label"], {})
        role = dominant_role(metric_row) if metric_row else "bridge"
        graph.add_node(
            row["label"],
            source_type=row["source_type"],
            dominant_role=role,
            degree_centrality=to_float(metric_row["degree_centrality"]) if metric_row else 0.0,
            betweenness_centrality=to_float(metric_row["betweenness_centrality"]) if metric_row else 0.0,
            pagerank=to_float(metric_row["pagerank"]) if metric_row else 0.0,
            weighted_degree=to_float(metric_row["weighted_degree"]) if metric_row else 0.0,
            prerequisite_score=to_float(metric_row["prerequisite_score"]) if metric_row else 0.0,
            bridge_score=to_float(metric_row["bridge_score"]) if metric_row else 0.0,
            extension_score=to_float(metric_row["extension_score"]) if metric_row else 0.0,
            prerequisite_score_normalized=to_float(metric_row.get("prerequisite_score_normalized", metric_row.get("prerequisite_score", "0"))) if metric_row else 0.0,
            bridge_score_normalized=to_float(metric_row.get("bridge_score_normalized", metric_row.get("bridge_score", "0"))) if metric_row else 0.0,
            extension_score_normalized=to_float(metric_row.get("extension_score_normalized", metric_row.get("extension_score", "0"))) if metric_row else 0.0,
        )

    for row in merged_edge_rows:
        edge_type = dominant_edge_type(row)
        graph.add_edge(
            row["source_concept"],
            row["target_concept"],
            weight=float(row["edge_weight"]),
            dominant_edge_type=edge_type,
            document_sources=row["document_sources"],
            relation_types=row["relation_types"],
        )

    return graph


# This function returns node fill colors based on source labels.
def node_fill_colors(graph: nx.Graph) -> List[str]:
    return [
        SOURCE_COLORS.get(graph.nodes[node].get("source_type", "unknown"), SOURCE_COLORS["unknown"])
        for node in graph.nodes
    ]


# This function computes node sizes from normalized role scores so role categories are compared on equal scale.
def node_sizes(graph: nx.Graph) -> List[float]:
    sizes: List[float] = []
    for node in graph.nodes:
        prerequisite_score = graph.nodes[node].get("prerequisite_score_normalized", 0.0)
        bridge_score = graph.nodes[node].get("bridge_score_normalized", 0.0)
        extension_score = graph.nodes[node].get("extension_score_normalized", 0.0)
        dominant_score = max(prerequisite_score, bridge_score, extension_score, 0.0)
        size = 1000 + dominant_score * 2600
        sizes.append(size)
    return sizes


# This function returns edge widths based on total edge weights.
def edge_widths(graph: nx.Graph) -> List[float]:
    widths: List[float] = []
    for source, target in graph.edges:
        weight = float(graph[source][target].get("weight", 1.0))
        widths.append(0.8 + min(weight, 30.0) * 0.16)
    return widths


# This function computes a versioned output path so newly generated images do not overwrite previous ones.
def next_versioned_path(output_dir: Path, stem: str, suffix: str) -> Path:
    version = 1
    while True:
        candidate = output_dir / f"{stem}_{version}{suffix}"
        if not candidate.exists():
            return candidate
        version += 1


# This function computes a spring layout so nodes with stronger links stay visually closer.
def compute_layout(graph: nx.Graph) -> Dict[str, Tuple[float, float]]:
    return nx.spring_layout(graph, seed=42, weight="weight", k=1.15)


# This function computes node sizes from a blended normalized centrality score.
def centrality_node_sizes(graph: nx.Graph) -> List[float]:
    sizes: List[float] = []
    for node in graph.nodes:
        degree_score = float(graph.nodes[node].get("degree_centrality", 0.0))
        betweenness_score = float(graph.nodes[node].get("betweenness_centrality", 0.0))
        pagerank_score = float(graph.nodes[node].get("pagerank", 0.0))
        blended_score = (degree_score + betweenness_score + pagerank_score) / 3.0
        sizes.append(700 + blended_score * 2800)
    return sizes


# This function computes a soft role-aware layout that gently nudges prerequisite, bridge, and extension nodes toward left-center-right regions while preserving the natural spring-layout vertical structure.
def compute_role_layout(graph: nx.Graph) -> Dict[str, Tuple[float, float]]:
    role_push_strength = {
        "prerequisite": 0.42,
        "bridge": 0.12,
        "extension": 0.42,
    }
    pos: Dict[str, Tuple[float, float]] = {}
    base_pos = nx.spring_layout(graph, seed=42, weight="weight", k=1.0)

    for node in graph.nodes:
        role = graph.nodes[node].get("dominant_role", "bridge")
        base_x, base_y = base_pos[node]
        anchor_x = ROLE_X_ANCHORS.get(role, 0.0)
        push = role_push_strength.get(role, 0.2)
        blended_x = (1.0 - push) * float(base_x) + push * anchor_x
        pos[node] = (blended_x, float(base_y))

    return pos


# This function creates source legend handles for node fill colors.
def build_source_legend_handles() -> List[Line2D]:
    return [
        Line2D([0], [0], marker="o", color="w", label="textbook", markerfacecolor=SOURCE_COLORS["textbook"], markeredgecolor="#333333", markersize=11),
        Line2D([0], [0], marker="o", color="w", label="paper", markerfacecolor=SOURCE_COLORS["paper"], markeredgecolor="#333333", markersize=11),
        Line2D([0], [0], marker="o", color="w", label="both", markerfacecolor=SOURCE_COLORS["both"], markeredgecolor="#333333", markersize=11),
    ]


# This function creates role legend handles for node shapes.
def build_role_legend_handles() -> List[Line2D]:
    return [
        Line2D([0], [0], marker=ROLE_SHAPES["prerequisite"], color="w", label="prerequisite", markerfacecolor="#777777", markeredgecolor="#333333", markersize=11),
        Line2D([0], [0], marker=ROLE_SHAPES["bridge"], color="w", label="bridge", markerfacecolor="#777777", markeredgecolor="#333333", markersize=11),
        Line2D([0], [0], marker=ROLE_SHAPES["extension"], color="w", label="extension", markerfacecolor="#777777", markeredgecolor="#333333", markersize=11),
    ]


# This function draws a source-focused baseline graph where node color shows source and node size shows centrality.
def draw_source_graph(graph: nx.Graph, output_dir: Path) -> List[Path]:
    plt.figure(figsize=(16, 10))
    axis = plt.gca()
    axis.set_facecolor("white")

    pos = compute_layout(graph)
    nx.draw_networkx_edges(
        graph,
        pos,
        width=edge_widths(graph),
        edge_color=EDGE_COLOR,
        alpha=0.7,
    )
    nx.draw_networkx_nodes(
        graph,
        pos,
        node_color=node_fill_colors(graph),
        node_size=centrality_node_sizes(graph),
        edgecolors="#333333",
        linewidths=1.2,
    )

    nx.draw_networkx_labels(
        graph,
        pos,
        font_size=9,
        font_family="sans-serif",
    )

    plt.title("Knowledge Graph: Source and Centrality", fontsize=16, pad=18)
    plt.axis("off")

    source_legend = plt.legend(handles=build_source_legend_handles(), loc="lower left", frameon=False, title="Node Fill")
    axis.add_artist(source_legend)

    plt.tight_layout()
    png_path = next_versioned_path(output_dir, "knowledge_graph", ".png")
    svg_path = next_versioned_path(output_dir, "knowledge_graph", ".svg")
    plt.savefig(png_path, dpi=220, bbox_inches="tight")
    plt.savefig(svg_path, bbox_inches="tight")
    plt.close()
    return [png_path, svg_path]


# This function draws a role-focused graph where left-center-right placement reflects learning roles and node size shows centrality.
def draw_role_graph(graph: nx.Graph, output_dir: Path) -> List[Path]:
    plt.figure(figsize=(16, 10))
    axis = plt.gca()
    axis.set_facecolor("white")

    pos = compute_role_layout(graph)
    nx.draw_networkx_edges(
        graph,
        pos,
        width=edge_widths(graph),
        edge_color=EDGE_COLOR,
        alpha=0.7,
    )

    fill_map = {node: color for node, color in zip(graph.nodes, node_fill_colors(graph))}
    size_map = {node: size for node, size in zip(graph.nodes, centrality_node_sizes(graph))}

    for role, shape in ROLE_SHAPES.items():
        role_nodes = [node for node in graph.nodes if graph.nodes[node].get("dominant_role", "bridge") == role]
        if not role_nodes:
            continue
        nx.draw_networkx_nodes(
            graph,
            pos,
            nodelist=role_nodes,
            node_shape=shape,
            node_color=[fill_map[node] for node in role_nodes],
            node_size=[size_map[node] for node in role_nodes],
            edgecolors="#333333",
            linewidths=1.2,
        )

    nx.draw_networkx_labels(
        graph,
        pos,
        font_size=9,
        font_family="sans-serif",
    )

    plt.title("Knowledge Graph: Learning Roles and Centrality", fontsize=16, pad=18)

    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.spines["left"].set_visible(False)
    axis.spines["bottom"].set_color("#666666")
    axis.spines["bottom"].set_linewidth(1.0)

    axis.set_xlabel("Learning Role (Prerequisite  ->  Bridge  ->  Extension)", fontsize=11, labelpad=14)

    axis.set_xticks(
        [
            ROLE_X_ANCHORS["prerequisite"],
            ROLE_X_ANCHORS["bridge"],
            ROLE_X_ANCHORS["extension"],
        ],
        ["Prerequisite", "Bridge", "Extension"],
    )
    axis.set_yticks([])

    axis.axvline(ROLE_X_ANCHORS["bridge"], color="#D8DDE6", lw=1.0, ls="--", zorder=0)

    xs = [point[0] for point in pos.values()]
    ys = [point[1] for point in pos.values()]
    axis.set_xlim(min(xs) - 0.8, max(xs) + 0.8)
    axis.set_ylim(min(ys) - 0.5, max(ys) + 0.5)
    axis.tick_params(axis="x", colors="#555555", labelsize=10)
    axis.tick_params(axis="y", left=False, labelleft=False)

    source_legend = plt.legend(handles=build_source_legend_handles(), loc="lower left", frameon=False, title="Node Fill")
    axis.add_artist(source_legend)
    role_legend = plt.legend(handles=build_role_legend_handles(), loc="lower center", frameon=False, title="Node Shape")
    axis.add_artist(role_legend)

    plt.tight_layout()
    png_path = next_versioned_path(output_dir, "knowledge_graph_role", ".png")
    svg_path = next_versioned_path(output_dir, "knowledge_graph_role", ".svg")
    plt.savefig(png_path, dpi=220, bbox_inches="tight")
    plt.savefig(svg_path, bbox_inches="tight")
    plt.close()
    return [png_path, svg_path]


# This function runs the full drawing pipeline and saves separate source-focused and role-focused images.
def main() -> None:
    parser = argparse.ArgumentParser(description="Draw a knowledge graph from node/edge CSV files.")
    parser.add_argument("--nodes", required=True, help="Path to nodes.csv")
    parser.add_argument("--edges", required=True, help="Path to edges.csv")
    parser.add_argument("--output-dir", required=True, help="Directory to write graph images")
    parser.add_argument("--metrics", help="Optional path to graph_metrics.csv for node sizing and role styling")
    args = parser.parse_args()

    nodes_path = Path(args.nodes)
    edges_path = Path(args.edges)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    node_rows = read_csv_rows(nodes_path)
    edge_rows = read_csv_rows(edges_path)
    merged_edge_rows = aggregate_edges(edge_rows)
    metric_map = load_metric_map(Path(args.metrics)) if args.metrics else {}
    graph = build_graph(node_rows, merged_edge_rows, metric_map)

    saved_paths = []
    saved_paths.extend(draw_source_graph(graph, output_dir))
    saved_paths.extend(draw_role_graph(graph, output_dir))

    print("Saved outputs to:", output_dir)
    for path in saved_paths:
        print(f"- {path.name}")


if __name__ == "__main__":
    main()
