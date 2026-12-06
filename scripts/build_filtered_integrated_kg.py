#!/usr/bin/env python
"""
Build a filtered integrated KG from an ontology-ready dataset.

Example:
    python scripts/build_filtered_integrated_kg.py ^
      --concepts outputs/ears_manual_v3/ontology_dataset_v1/ontology_concepts.csv ^
      --relations outputs/ears_manual_v3/ontology_dataset_v1/ontology_relations.csv ^
      --output-dir outputs/ears_manual_v3/filtered_integrated_kg_v1
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Sequence, Set, Tuple
import math

import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, Patch
import matplotlib.patheffects as path_effects
from matplotlib.lines import Line2D
import networkx as nx
from networkx.algorithms.community import greedy_modularity_communities


LAYER_COLORS = {
    "base": "#4F8EDC",
    "bridge": "#A66BFF",
    "paper": "#F28CB1",
}

LAYER_TARGET_X = {"base": -0.7, "bridge": 0.0, "paper": 0.7}

COMMUNITY_COLORS = ["#D7F0DA", "#FCE3A5", "#F8D7E8", "#D9E8FF", "#E4D8FF"]
PRIMARY_SHAPES = {
    "FoundationalConcept": "o",
    "BridgeConcept": "s",
    "ExtendedConcept": "D",
}
GENERIC_CLUSTER_TOKENS = {
    "algorithm",
    "algorithms",
    "approach",
    "approaches",
    "based",
    "chapter",
    "concept",
    "concepts",
    "data",
    "function",
    "functions",
    "information",
    "item",
    "items",
    "knowledge",
    "method",
    "methods",
    "model",
    "modeling",
    "models",
    "paper",
    "performance",
    "problem",
    "problems",
    "recommendation",
    "recommendations",
    "recommender",
    "recommenders",
    "signal",
    "signals",
    "system",
    "systems",
    "technique",
    "techniques",
    "using",
    "user",
    "users",
    "values",
}

COMPACT_KEEP_RATIO = 0.82
COMPACT_MIN_DEGREE = 2
COMPACT_MIN_EDGE_WEIGHT = 3.0
MIN_STRONG_BRIDGE_SCORE = 2.0
BRIDGE_MARGIN_RATIO = 1.18
BRIDGE_MIN_IMPORTANCE = 18.0


def read_csv_rows(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def to_float(value: str | None) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)


def write_rows(output_dir: Path, stem: str, rows: Sequence[dict]) -> None:
    csv_path = output_dir / f"{stem}.csv"
    json_path = output_dir / f"{stem}.json"

    fieldnames: List[str] = []
    seen = set()
    for row in rows:
        for key in row.keys():
            if key not in seen:
                fieldnames.append(key)
                seen.add(key)

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            normalized = {
                key: ("; ".join(value) if isinstance(value, list) else value)
                for key, value in row.items()
            }
            writer.writerow(normalized)

    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(list(rows), handle, ensure_ascii=False, indent=2)


def parse_memberships(raw_value: str | List[str] | None) -> List[str]:
    if raw_value is None:
        return []
    if isinstance(raw_value, list):
        return [item for item in raw_value if item]
    return [item.strip() for item in str(raw_value).split(";") if item.strip()]


def concept_layer(concept_row: dict) -> str:
    primary_class = concept_row.get("primary_class", "")
    if primary_class == "FoundationalConcept":
        return "base"
    if primary_class == "BridgeConcept":
        return "bridge"
    return "paper"


def concept_cluster_group(concept_row: dict) -> str:
    memberships = set(parse_memberships(concept_row.get("class_memberships")))
    if "ContextConcept" in memberships:
        return "ContextCluster"
    if "MethodConcept" in memberships:
        return "MethodCluster"
    return "EntityCluster"


def is_strong_bridge_anchor(concept_row: dict) -> bool:
    source_type = concept_row.get("source_type", "unknown")
    bridge = to_float(concept_row.get("bridge_score"))
    prerequisite = to_float(concept_row.get("prerequisite_score"))
    extension = to_float(concept_row.get("extension_score"))
    importance = to_float(concept_row.get("importance_score"))
    generic_penalty = to_float(concept_row.get("generic_penalty"))

    if source_type != "both":
        return False
    if bridge < MIN_STRONG_BRIDGE_SCORE:
        return False
    if importance < BRIDGE_MIN_IMPORTANCE:
        return False
    if generic_penalty > 1.0:
        return False

    strongest_other = max(prerequisite, extension, 0.01)
    return bridge >= strongest_other * BRIDGE_MARGIN_RATIO


def informative_tokens(label: str) -> Set[str]:
    tokens = {
        token
        for token in label.lower().replace("-", " ").split()
        if len(token) >= 3 and token not in GENERIC_CLUSTER_TOKENS
    }
    return tokens


def label_tokens(label: str) -> List[str]:
    return [token for token in label.lower().replace("-", " ").split() if len(token) >= 3]


def label_bigrams(label: str) -> List[Tuple[str, str]]:
    tokens = [token for token in label_tokens(label) if token not in GENERIC_CLUSTER_TOKENS]
    return list(zip(tokens, tokens[1:]))


def select_anchor_concepts(concept_rows: Sequence[dict]) -> Set[str]:
    selected: Set[str] = set()
    for row in concept_rows:
        primary_class = row.get("primary_class")
        if primary_class == "ExtendedConcept":
            selected.add(row["label"])
        elif primary_class == "BridgeConcept" and is_strong_bridge_anchor(row):
            selected.add(row["label"])
    return selected


def build_adjacency(relation_rows: Sequence[dict]) -> Dict[str, List[Tuple[str, dict]]]:
    adjacency: Dict[str, List[Tuple[str, dict]]] = {}
    for row in relation_rows:
        source = row["source_concept"]
        target = row["target_concept"]
        adjacency.setdefault(source, []).append((target, row))
        adjacency.setdefault(target, []).append((source, row))
    return adjacency


def compute_layer_limits(layer_counts: Dict[str, int], target_keep_count: int) -> Dict[str, int]:
    layer_limits = {layer: 0 for layer in layer_counts}

    for layer, count in layer_counts.items():
        if count <= 0:
            continue
        proportional = target_keep_count * (count / max(sum(layer_counts.values()), 1))
        layer_limits[layer] = max(1, min(count, int(round(proportional))))

    assigned = sum(layer_limits.values())
    if assigned > target_keep_count:
        for layer in sorted(layer_limits, key=lambda item: layer_limits[item], reverse=True):
            while assigned > target_keep_count and layer_limits[layer] > 1:
                layer_limits[layer] -= 1
                assigned -= 1
    elif assigned < target_keep_count:
        for layer in sorted(layer_limits, key=lambda item: layer_counts[item] - layer_limits[item], reverse=True):
            while assigned < target_keep_count and layer_limits[layer] < layer_counts[layer]:
                layer_limits[layer] += 1
                assigned += 1

    return layer_limits


def select_base_support_concepts(
    concept_rows: Sequence[dict],
    adjacency: Dict[str, List[Tuple[str, dict]]],
    anchor_labels: Set[str],
    generic_penalty_threshold: float,
    min_anchor_neighbors: int,
    strong_edge_weight: float,
) -> Set[str]:
    selected: Set[str] = set()
    concept_map = {row["label"]: row for row in concept_rows}

    for row in concept_rows:
        if row.get("primary_class") != "FoundationalConcept":
            continue

        label = row["label"]
        neighbors = adjacency.get(label, [])
        anchor_links = [edge_row for neighbor, edge_row in neighbors if neighbor in anchor_labels]
        if not anchor_links:
            continue

        anchor_neighbor_count = len({neighbor for neighbor, _ in neighbors if neighbor in anchor_labels})
        max_weight = max(to_float(edge_row.get("edge_weight")) for edge_row in anchor_links)
        generic_penalty = to_float(concept_map[label].get("generic_penalty"))

        keep = False
        if generic_penalty < generic_penalty_threshold:
            keep = True
        if anchor_neighbor_count >= min_anchor_neighbors:
            keep = True
        if max_weight >= strong_edge_weight:
            keep = True

        if keep:
            selected.add(label)

    return selected


def select_target_sized_labels(
    concept_rows: Sequence[dict],
    relation_rows: Sequence[dict],
    selected_labels: Set[str],
    target_count: int,
) -> Set[str]:
    total_selected = len(selected_labels)
    if total_selected <= 1:
        return set(selected_labels)

    target_keep_count = max(3, min(total_selected, int(target_count)))
    if target_keep_count >= total_selected:
        return set(selected_labels)

    concept_map = {row["label"]: row for row in concept_rows if row["label"] in selected_labels}
    local_degree = {label: 0 for label in selected_labels}
    for row in relation_rows:
        source = row["source_concept"]
        target = row["target_concept"]
        if source in selected_labels and target in selected_labels:
            local_degree[source] += 1
            local_degree[target] += 1

    layer_labels: Dict[str, List[str]] = {"base": [], "bridge": [], "paper": []}
    for label, row in concept_map.items():
        layer_labels[concept_layer(row)].append(label)

    layer_counts = {layer: len(labels) for layer, labels in layer_labels.items()}
    layer_limits = compute_layer_limits(layer_counts, target_keep_count)

    layer_score_key = {
        "base": "prerequisite_score",
        "bridge": "bridge_score",
        "paper": "extension_score",
    }

    keep_labels: Set[str] = set()
    for layer, labels in layer_labels.items():
        score_key = layer_score_key[layer]
        ranked_labels = sorted(
            labels,
            key=lambda label: (
                -to_float(concept_map[label].get(score_key)),
                -to_float(concept_map[label].get("importance_score")),
                -local_degree.get(label, 0),
                label,
            ),
        )
        keep_labels.update(ranked_labels[: layer_limits[layer]])

    return keep_labels


def build_filtered_dataset(
    concept_rows: Sequence[dict],
    relation_rows: Sequence[dict],
    selected_labels: Set[str],
) -> Tuple[List[dict], List[dict]]:
    filtered_concepts: List[dict] = []
    filtered_relations: List[dict] = []

    for row in concept_rows:
        if row["label"] in selected_labels:
            copied = dict(row)
            copied["kg_layer"] = concept_layer(row)
            copied["cluster_group"] = concept_cluster_group(row)
            copied["is_backbone"] = copied["kg_layer"] == "bridge"
            filtered_concepts.append(copied)

    for row in relation_rows:
        if row["source_concept"] in selected_labels and row["target_concept"] in selected_labels:
            filtered_relations.append(dict(row))

    return filtered_concepts, filtered_relations


def filter_link_rows(link_rows: Sequence[dict], keep_keys: Set[str], key_name: str) -> List[dict]:
    return [dict(row) for row in link_rows if row.get(key_name) in keep_keys]


def build_graph(concept_rows: Sequence[dict], relation_rows: Sequence[dict]) -> nx.Graph:
    graph = nx.Graph()

    for row in concept_rows:
        graph.add_node(
            row["label"],
            kg_layer=row["kg_layer"],
            cluster_group=row.get("cluster_group", "EntityCluster"),
            primary_class=row.get("primary_class", "BridgeConcept"),
            class_memberships=parse_memberships(row.get("class_memberships")),
            importance_score=to_float(row.get("importance_score")),
            bridge_score=to_float(row.get("bridge_score")),
            is_backbone=str(row.get("is_backbone", "")).lower() == "true" or row.get("is_backbone") is True,
        )

    for row in relation_rows:
        graph.add_edge(
            row["source_concept"],
            row["target_concept"],
            weight=to_float(row.get("edge_weight")),
        )

    return graph


def compact_graph(graph: nx.Graph, target_node_count: int | None = None) -> nx.Graph:
    keep_nodes: Set[str] = set()
    total_nodes = graph.number_of_nodes()
    if total_nodes <= 1:
        return graph.copy()

    if target_node_count is None:
        target_keep_count = max(3, min(total_nodes, math.ceil(total_nodes * COMPACT_KEEP_RATIO)))
    else:
        target_keep_count = max(3, min(total_nodes, int(target_node_count)))
    layer_counts = {
        layer: len([node for node in graph.nodes if graph.nodes[node].get("kg_layer") == layer])
        for layer in ["base", "bridge", "paper"]
    }
    layer_limits = compute_layer_limits(layer_counts, target_keep_count)

    for layer, limit in layer_limits.items():
        layer_nodes = [node for node in graph.nodes if graph.nodes[node].get("kg_layer") == layer]
        ranked_nodes = sorted(
            layer_nodes,
            key=lambda node: (
                -graph.nodes[node].get("importance_score", 0.0),
                -graph.degree(node),
                node,
            ),
        )
        keep_nodes.update(ranked_nodes[:limit])

    if target_node_count is None:
        for node in graph.nodes:
            if graph.degree(node) >= COMPACT_MIN_DEGREE and graph.nodes[node].get("importance_score", 0.0) >= 10.0:
                keep_nodes.add(node)

    compact = graph.subgraph(keep_nodes).copy()

    weak_edges = [
        (source, target)
        for source, target, data in compact.edges(data=True)
        if data.get("weight", 0.0) < COMPACT_MIN_EDGE_WEIGHT
    ]
    compact.remove_edges_from(weak_edges)

    isolates = [node for node in compact.nodes if compact.degree(node) == 0]
    compact.remove_nodes_from(isolates)
    return compact


def compute_layout(graph: nx.Graph) -> Dict[str, Tuple[float, float]]:
    pos = nx.spring_layout(graph, seed=42, weight="weight", k=1.4, iterations=200)

    for layer, target_x in LAYER_TARGET_X.items():
        layer_nodes = [node for node in graph.nodes if graph.nodes[node].get("kg_layer") == layer]
        if not layer_nodes:
            continue
        centroid_x = sum(pos[node][0] for node in layer_nodes) / len(layer_nodes)
        shift_x = (target_x - centroid_x) * 0.28
        for node in layer_nodes:
            x, y = pos[node]
            pos[node] = (x + shift_x, y)

    return pos


def node_sizes(graph: nx.Graph) -> List[float]:
    sizes: List[float] = []
    for node in graph.nodes:
        importance = graph.nodes[node].get("importance_score", 0.0)
        label_bonus = min(len(node), 44) * 40.0
        sizes.append(1900 + min(importance, 160.0) * 16.0 + label_bonus)
    return sizes


def spread_overlapping_nodes(
    pos: Dict[str, Tuple[float, float]],
    size_map: Dict[str, float],
) -> Dict[str, Tuple[float, float]]:
    adjusted = {node: [coords[0], coords[1]] for node, coords in pos.items()}
    if len(adjusted) < 2:
        return {node: (coords[0], coords[1]) for node, coords in adjusted.items()}

    # Use a lightweight force pass so big labeled nodes stop sitting on top of each other.
    for _ in range(80):
        moved = False
        nodes = list(adjusted.keys())
        for index, node_a in enumerate(nodes):
            x_a, y_a = adjusted[node_a]
            radius_a = math.sqrt(max(size_map.get(node_a, 1600.0), 1.0)) / 165.0
            for node_b in nodes[index + 1 :]:
                x_b, y_b = adjusted[node_b]
                radius_b = math.sqrt(max(size_map.get(node_b, 1600.0), 1.0)) / 165.0
                dx = x_b - x_a
                dy = y_b - y_a
                distance = math.hypot(dx, dy)
                min_distance = radius_a + radius_b + 0.16

                if distance >= min_distance:
                    continue

                if distance == 0:
                    angle = (index + 1) * 0.73
                    dx = math.cos(angle)
                    dy = math.sin(angle)
                    distance = 1.0

                overlap = (min_distance - distance) / 2.0
                ux = dx / distance
                uy = dy / distance
                adjusted[node_a][0] -= ux * overlap
                adjusted[node_a][1] -= uy * overlap
                adjusted[node_b][0] += ux * overlap
                adjusted[node_b][1] += uy * overlap
                moved = True

        if not moved:
            break

    # Re-center softly so the graph does not drift too far after separation.
    mean_x = sum(coords[0] for coords in adjusted.values()) / len(adjusted)
    mean_y = sum(coords[1] for coords in adjusted.values()) / len(adjusted)
    return {
        node: (coords[0] - mean_x * 0.15, coords[1] - mean_y * 0.15)
        for node, coords in adjusted.items()
    }


def edge_widths(graph: nx.Graph) -> List[float]:
    edge_weights = [to_float(graph[source][target].get("weight")) for source, target in graph.edges]
    if not edge_weights:
        return []

    max_weight = max(edge_weights) or 1.0
    widths: List[float] = []
    for source, target in graph.edges:
        weight = to_float(graph[source][target].get("weight"))
        normalized = weight / max_weight
        widths.append(0.5 + (normalized ** 1.9) * 6.0)
    return widths


def split_edges_by_strength(graph: nx.Graph) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    weighted_edges: List[Tuple[Tuple[str, str], float]] = [
        ((source, target), to_float(graph[source][target].get("weight")))
        for source, target in graph.edges
    ]
    if not weighted_edges:
        return [], []

    sorted_weights = sorted(weight for _, weight in weighted_edges)
    threshold_index = max(int(len(sorted_weights) * 0.7), 0)
    threshold = sorted_weights[threshold_index]

    weak_edges: List[Tuple[str, str]] = []
    strong_edges: List[Tuple[str, str]] = []
    for edge, weight in weighted_edges:
        if weight >= threshold:
            strong_edges.append(edge)
        else:
            weak_edges.append(edge)
    return weak_edges, strong_edges


def wrapped_labels(graph: nx.Graph) -> Dict[str, str]:
    labels: Dict[str, str] = {}
    for node in graph.nodes:
        words = node.split()
        if len(node) <= 18 or len(words) <= 2:
            labels[node] = node
            continue

        lines: List[str] = []
        current: List[str] = []
        for word in words:
            tentative = " ".join(current + [word]).strip()
            if len(tentative) <= 16:
                current.append(word)
            else:
                if current:
                    lines.append(" ".join(current))
                current = [word]
        if current:
            lines.append(" ".join(current))
        labels[node] = "\n".join(lines)
    return labels


def build_semantic_similarity_graph(graph: nx.Graph) -> nx.Graph:
    semantic_graph = nx.Graph()
    semantic_graph.add_nodes_from(graph.nodes(data=True))
    nodes = list(graph.nodes)

    for index, node_a in enumerate(nodes):
        attrs_a = graph.nodes[node_a]
        memberships_a = set(attrs_a.get("class_memberships", []))
        tokens_a = informative_tokens(node_a)

        for node_b in nodes[index + 1 :]:
            attrs_b = graph.nodes[node_b]
            memberships_b = set(attrs_b.get("class_memberships", []))
            tokens_b = informative_tokens(node_b)

            bonus_weight = 0.0
            shared_memberships = (memberships_a & memberships_b) - {
                "EntityConcept",
                "FoundationalConcept",
                "BridgeConcept",
                "ExtendedConcept",
            }
            if shared_memberships:
                bonus_weight += 0.45
            if tokens_a and tokens_b and (tokens_a & tokens_b):
                bonus_weight += 0.65

            if bonus_weight < 0.55:
                continue

            if semantic_graph.has_edge(node_a, node_b):
                semantic_graph[node_a][node_b]["weight"] = semantic_graph[node_a][node_b].get("weight", 1.0) + bonus_weight
            else:
                semantic_graph.add_edge(node_a, node_b, weight=bonus_weight)

    return semantic_graph


def cluster_name(graph: nx.Graph, nodes: Sequence[str]) -> str:
    all_tokens = set()
    for node in nodes:
        all_tokens.update(informative_tokens(node))

    if {"amino", "acid"} <= all_tokens:
        if "pam" in all_tokens:
            return "Sequence-Level Molecular Concepts"
        return "Amino Acid Sequence Concepts"
    if "strand" in all_tokens:
        return "DNA Strand Orientation"
    if "rna" in all_tokens:
        if {"guide", "polymerase"} & all_tokens:
            return "RNA Guidance / Transcription"
        return "RNA-Related Concepts"
    if "gene" in all_tokens or "genetic" in all_tokens:
        if "genetic" in all_tokens and "markers" in all_tokens:
            return "Genetic Engineering / Markers"
        if {"editing", "engineering", "therapy"} & all_tokens:
            return "Gene Editing / Engineering"
        if "expression" in all_tokens:
            return "Gene Expression Concepts"
        return "Gene-Level Concepts"
    if "dna" in all_tokens:
        if {"cleavage", "target", "pam", "plasmid"} & all_tokens:
            return "DNA Targeting / Cleavage"
        if {"sequence", "sequences", "base", "pairs"} & all_tokens:
            return "DNA Sequence Concepts"
        return "DNA-Related Concepts"

    representative_label = max(
        nodes,
        key=lambda node: (
            graph.nodes[node].get("importance_score", 0.0),
            graph.degree(node),
            -len(node),
        ),
    )

    bigram_scores: Dict[Tuple[str, str], float] = {}
    bigram_support: Dict[Tuple[str, str], int] = {}
    token_scores: Dict[str, float] = {}
    token_support: Dict[str, int] = {}
    class_counts: Dict[str, int] = {}

    for node in nodes:
        importance = graph.nodes[node].get("importance_score", 0.0)
        for membership in graph.nodes[node].get("class_memberships", []):
            class_counts[membership] = class_counts.get(membership, 0) + 1
        for token in informative_tokens(node):
            token_scores[token] = token_scores.get(token, 0.0) + max(1.0, importance)
            token_support[token] = token_support.get(token, 0) + 1
        seen_bigrams = set(label_bigrams(node))
        for bigram in seen_bigrams:
            bigram_scores[bigram] = bigram_scores.get(bigram, 0.0) + max(1.0, importance)
            bigram_support[bigram] = bigram_support.get(bigram, 0) + 1

    viable_bigrams = [
        (bigram, score)
        for bigram, score in bigram_scores.items()
        if bigram_support.get(bigram, 0) >= 2
    ]
    if viable_bigrams:
        best_bigram = sorted(
            viable_bigrams,
            key=lambda item: (-item[1], -bigram_support[item[0]], item[0]),
        )[0][0]
        return f"{best_bigram[0].title()} {best_bigram[1].title()} Concepts"

    viable_tokens = [
        (token, score)
        for token, score in token_scores.items()
        if token_support.get(token, 0) >= 2
    ]
    if viable_tokens:
        top_tokens = sorted(
            viable_tokens,
            key=lambda item: (-item[1], -token_support[item[0]], item[0]),
        )[:3]
        token_names = [token.title() for token, _ in top_tokens]
        if "ProcessConcept" in class_counts:
            suffix = "Process"
        elif "MethodConcept" in class_counts:
            suffix = "Method"
        elif "ContextConcept" in class_counts:
            suffix = "Context"
        else:
            suffix = "Knowledge Unit"
        if len(token_names) >= 2:
            return f"{token_names[0]} / {token_names[1]} {suffix}"
        return f"{token_names[0]} {suffix}"

    representative_tokens = label_tokens(representative_label)
    if representative_tokens:
        trimmed = representative_tokens[:3]
        return f"{' '.join(token.title() for token in trimmed)} Concepts"

    for candidate in ["ContextConcept", "MethodConcept", "EntityConcept"]:
        if candidate in class_counts:
            return candidate.replace("Concept", "")
    return "Cluster"


def semantic_clusters(graph: nx.Graph) -> List[dict]:
    if graph.number_of_nodes() < 4 or graph.number_of_edges() < 3:
        return []

    semantic_graph = build_semantic_similarity_graph(graph)
    clusters: List[dict] = []
    for component_nodes in nx.connected_components(semantic_graph):
        if len(component_nodes) < 3:
            continue
        component_graph = semantic_graph.subgraph(component_nodes)
        communities = greedy_modularity_communities(component_graph, weight="weight")
        for community in communities:
            if len(community) >= 3:
                community_nodes = sorted(community)
                clusters.append(
                    {
                        "nodes": community_nodes,
                        "name": cluster_name(graph, community_nodes),
                    }
                )
    return clusters


def draw_cluster_regions(graph: nx.Graph, pos: Dict[str, Tuple[float, float]], axis: plt.Axes) -> None:
    legend_handles: List[Patch] = []
    for index, cluster in enumerate(semantic_clusters(graph)):
        region_nodes = cluster["nodes"]
        xs = [pos[node][0] for node in region_nodes]
        ys = [pos[node][1] for node in region_nodes]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        width = max((max_x - min_x) + 0.28, 0.64)
        height = max((max_y - min_y) + 0.24, 0.58)
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0
        color = COMMUNITY_COLORS[index % len(COMMUNITY_COLORS)]

        ellipse = Ellipse(
            (center_x, center_y),
            width=width,
            height=height,
            facecolor=color,
            edgecolor=color,
            linewidth=1.0,
            alpha=0.20,
            zorder=0,
        )
        axis.add_patch(ellipse)
        label_y = center_y + (height / 2.0) + 0.08
        text = axis.text(
            center_x,
            label_y,
            cluster["name"],
            ha="center",
            va="bottom",
            fontsize=10,
            color="#374151",
            zorder=5,
        )
        text.set_path_effects(
            [
                path_effects.Stroke(linewidth=3, foreground="white", alpha=0.9),
                path_effects.Normal(),
            ]
        )


def draw_filtered_graph(
    graph: nx.Graph,
    output_dir: Path,
    title: str,
    target_node_count: int | None = None,
) -> None:
    plt.figure(figsize=(18, 12))
    axis = plt.gca()
    axis.set_facecolor("white")

    visual_graph = compact_graph(graph, target_node_count=target_node_count)
    size_map = {node: size for node, size in zip(visual_graph.nodes, node_sizes(visual_graph))}
    pos = spread_overlapping_nodes(compute_layout(visual_graph), size_map)

    draw_cluster_regions(visual_graph, pos, axis)
    weak_edges, strong_edges = split_edges_by_strength(visual_graph)
    width_map = {edge: width for edge, width in zip(visual_graph.edges, edge_widths(visual_graph))}

    if weak_edges:
        nx.draw_networkx_edges(
            visual_graph,
            pos,
            edgelist=weak_edges,
            width=[width_map[edge] for edge in weak_edges],
            edge_color="#D4DAE3",
            alpha=0.55,
        )
    if strong_edges:
        nx.draw_networkx_edges(
            visual_graph,
            pos,
            edgelist=strong_edges,
            width=[width_map[edge] for edge in strong_edges],
            edge_color="#98A6BA",
            alpha=0.9,
        )

    for primary_class, shape in PRIMARY_SHAPES.items():
        nodes = [node for node in visual_graph.nodes if visual_graph.nodes[node].get("primary_class") == primary_class]
        if not nodes:
            continue
        node_color_list = [LAYER_COLORS.get(visual_graph.nodes[node].get("kg_layer", "bridge"), "#A66BFF") for node in nodes]
        nx.draw_networkx_nodes(
            visual_graph,
            pos,
            nodelist=nodes,
            node_shape=shape,
            node_color=node_color_list,
            node_size=[size_map[node] for node in nodes],
            edgecolors="#333333",
            linewidths=1.15,
        )
    text_items = nx.draw_networkx_labels(
        visual_graph,
        pos,
        labels=wrapped_labels(visual_graph),
        font_size=9,
        font_family="sans-serif",
    )
    for text in text_items.values():
        text.set_path_effects(
            [
                path_effects.Stroke(linewidth=2.8, foreground="white", alpha=0.95),
                path_effects.Normal(),
            ]
        )

    axis.axis("off")

    color_handles = [
        Patch(facecolor=LAYER_COLORS["base"], edgecolor="none", label="Foundational"),
        Patch(facecolor=LAYER_COLORS["bridge"], edgecolor="none", label="Bridge"),
        Patch(facecolor=LAYER_COLORS["paper"], edgecolor="none", label="Extended"),
    ]
    shape_handles = [
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#FFFFFF", markeredgecolor="#333333", markersize=9, label="Foundational"),
        Line2D([0], [0], marker="s", color="none", markerfacecolor="#FFFFFF", markeredgecolor="#333333", markersize=9, label="Bridge"),
        Line2D([0], [0], marker="D", color="none", markerfacecolor="#FFFFFF", markeredgecolor="#333333", markersize=9, label="Extended"),
    ]

    color_legend = axis.legend(
        handles=color_handles,
        title="Color",
        loc="lower right",
        bbox_to_anchor=(1.0, 0.16),
        frameon=True,
        fancybox=True,
        framealpha=0.92,
        fontsize=9,
        title_fontsize=10,
    )
    axis.add_artist(color_legend)
    shape_legend = axis.legend(
        handles=shape_handles,
        title="Shape",
        loc="lower right",
        bbox_to_anchor=(1.0, 0.01),
        frameon=True,
        fancybox=True,
        framealpha=0.92,
        fontsize=9,
        title_fontsize=10,
    )
    axis.add_artist(shape_legend)

    plt.title(title, fontsize=16, pad=18)
    plt.tight_layout()
    plt.savefig(output_dir / "filtered_integrated_kg.png", dpi=220, bbox_inches="tight")
    plt.savefig(output_dir / "filtered_integrated_kg.svg", bbox_inches="tight")
    plt.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a filtered integrated KG from ontology-ready tables.")
    parser.add_argument("--concepts", required=True, help="Path to ontology_concepts.csv")
    parser.add_argument("--relations", required=True, help="Path to ontology_relations.csv")
    parser.add_argument("--output-dir", required=True, help="Directory to save filtered KG outputs")
    parser.add_argument("--concept-textunit-links", help="Optional path to ontology_concept_textunit_links.csv")
    parser.add_argument("--relation-textunit-links", help="Optional path to ontology_relation_textunit_links.csv")
    parser.add_argument("--title", help="Optional figure title")
    parser.add_argument(
        "--selection-size",
        "--selection-target-count",
        dest="selection_target_count",
        type=int,
        help="Optional target size for pre-filter node selection. This changes which nodes enter the filtered KG itself.",
    )
    parser.add_argument(
        "--target-node-count",
        type=int,
        help="Optional target node count for compact filtered KG view. If omitted, uses ratio-based compacting.",
    )
    parser.add_argument("--generic-penalty-threshold", type=float, default=1.5, help="Keep foundational concepts if generic penalty is lower than this")
    parser.add_argument("--min-anchor-neighbors", type=int, default=1, help="Minimum number of anchor neighbors to keep a foundational concept")
    parser.add_argument("--strong-edge-weight", type=float, default=3.0, help="Edge-weight threshold for keeping a foundational concept")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    concept_rows = read_csv_rows(Path(args.concepts))
    relation_rows = read_csv_rows(Path(args.relations))
    concept_textunit_links = read_csv_rows(Path(args.concept_textunit_links)) if args.concept_textunit_links else []
    relation_textunit_links = read_csv_rows(Path(args.relation_textunit_links)) if args.relation_textunit_links else []

    anchor_labels = select_anchor_concepts(concept_rows)
    adjacency = build_adjacency(relation_rows)
    base_labels = select_base_support_concepts(
        concept_rows,
        adjacency,
        anchor_labels,
        args.generic_penalty_threshold,
        args.min_anchor_neighbors,
        args.strong_edge_weight,
    )

    selected_labels = set(anchor_labels) | set(base_labels)
    if args.selection_target_count is not None:
        selected_labels = select_target_sized_labels(
            concept_rows,
            relation_rows,
            selected_labels,
            args.selection_target_count,
        )

    filtered_concepts, filtered_relations = build_filtered_dataset(concept_rows, relation_rows, selected_labels)

    selected_relation_ids = {row["relation_id"] for row in filtered_relations}
    filtered_concept_links = filter_link_rows(concept_textunit_links, {row["concept_id"] for row in filtered_concepts}, "concept_id")
    filtered_relation_links = filter_link_rows(relation_textunit_links, selected_relation_ids, "relation_id")

    base_count = sum(1 for row in filtered_concepts if row["kg_layer"] == "base")
    bridge_count = sum(1 for row in filtered_concepts if row["kg_layer"] == "bridge")
    paper_count = sum(1 for row in filtered_concepts if row["kg_layer"] == "paper")

    summary_rows = [
        {
            "filtered_concept_count": len(filtered_concepts),
            "filtered_relation_count": len(filtered_relations),
            "base_concept_count": base_count,
            "bridge_concept_count": bridge_count,
            "paper_concept_count": paper_count,
            "concept_textunit_link_count": len(filtered_concept_links),
            "relation_textunit_link_count": len(filtered_relation_links),
            "selection_target_count": args.selection_target_count or "",
            "render_target_node_count": args.target_node_count or "",
        }
    ]

    write_rows(output_dir, "filtered_integrated_concepts", filtered_concepts)
    write_rows(output_dir, "filtered_integrated_relations", filtered_relations)
    write_rows(output_dir, "filtered_integrated_concept_textunit_links", filtered_concept_links)
    write_rows(output_dir, "filtered_integrated_relation_textunit_links", filtered_relation_links)
    write_rows(output_dir, "filtered_integrated_summary", summary_rows)

    graph = build_graph(filtered_concepts, filtered_relations)
    render_target_count = args.target_node_count
    if render_target_count is None and args.selection_target_count is not None:
        render_target_count = len(filtered_concepts)

    draw_filtered_graph(
        graph,
        output_dir,
        args.title or "Filtered Integrated KG",
        target_node_count=render_target_count,
    )

    print(f"Saved filtered integrated KG to: {output_dir}")


if __name__ == "__main__":
    main()
