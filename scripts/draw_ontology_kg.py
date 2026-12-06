#!/usr/bin/env python
"""
Draw an ontology-style KG from concept and relation tables.

Example:
    python scripts/draw_ontology_kg.py ^
      --concepts outputs/ears_manual_v3/ontology_dataset_v1/ontology_base_concepts.csv ^
      --relations outputs/ears_manual_v3/ontology_dataset_v1/ontology_base_relations.csv ^
      --output-dir outputs/ears_manual_v3/ontology_dataset_v1 ^
      --output-stem base_kg ^
      --title "Base KG"
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib.pyplot as plt
import networkx as nx


CLASS_COLORS = {
    "FoundationalConcept": "#4F8EDC",
    "BridgeConcept": "#A66BFF",
    "ExtendedConcept": "#F28CB1",
}

LAYER_COLORS = {
    "base": "#4F8EDC",
    "bridge": "#A66BFF",
    "paper": "#F28CB1",
}


# 이 함수는 CSV 파일을 읽어 행 딕셔너리 목록으로 만든다.
def read_csv_rows(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# 이 함수는 비어 있을 수 있는 숫자 문자열을 float로 변환한다.
def to_float(value: str | None) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)


# 이 함수는 row 정보로부터 노드 색을 결정한다.
def concept_color(row: dict) -> str:
    if row.get("kg_layer"):
        return LAYER_COLORS.get(row.get("kg_layer", "bridge"), "#A66BFF")
    return CLASS_COLORS.get(row.get("primary_class", "ExtendedConcept"), "#F28CB1")


# 이 함수는 concept와 relation 테이블을 networkx 그래프로 변환한다.
def build_graph(concept_rows: List[dict], relation_rows: List[dict]) -> nx.Graph:
    graph = nx.Graph()

    for row in concept_rows:
        graph.add_node(
            row["label"],
            color=concept_color(row),
            importance_score=to_float(row.get("importance_score")),
            group=row.get("kg_layer", row.get("primary_class", "")),
        )

    for row in relation_rows:
        source = row["source_concept"]
        target = row["target_concept"]
        if source not in graph.nodes or target not in graph.nodes:
            continue
        graph.add_edge(source, target, weight=to_float(row.get("edge_weight")))

    return graph


# 이 함수는 그래프의 중요도에 따라 노드 크기를 계산한다.
def node_sizes(graph: nx.Graph) -> List[float]:
    sizes: List[float] = []
    for node in graph.nodes:
        importance = graph.nodes[node].get("importance_score", 0.0)
        label_bonus = min(len(node), 36) * 24.0
        sizes.append(1400 + min(importance, 160.0) * 16.0 + label_bonus)
    return sizes


# 이 함수는 엣지 가중치에 따라 엣지 두께를 계산한다.
def edge_widths(graph: nx.Graph) -> List[float]:
    widths: List[float] = []
    for source, target in graph.edges:
        weight = to_float(graph[source][target].get("weight"))
        widths.append(0.8 + min(weight, 30.0) * 0.14)
    return widths


# 이 함수는 긴 라벨을 여러 줄로 나눠 노드 안에서 읽기 쉽게 만든다.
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


# 이 함수는 ontology KG를 시각화해서 PNG와 SVG로 저장한다.
def draw_graph(graph: nx.Graph, output_dir: Path, output_stem: str, title: str) -> None:
    plt.figure(figsize=(16, 11))
    axis = plt.gca()
    axis.set_facecolor("white")

    pos = nx.spring_layout(graph, seed=42, weight="weight", k=1.15)
    nx.draw_networkx_edges(
        graph,
        pos,
        width=edge_widths(graph),
        edge_color="#C5CBD6",
        alpha=0.75,
    )
    nx.draw_networkx_nodes(
        graph,
        pos,
        node_color=[graph.nodes[node].get("color", "#A66BFF") for node in graph.nodes],
        node_size=node_sizes(graph),
        edgecolors="#333333",
        linewidths=1.1,
    )
    nx.draw_networkx_labels(graph, pos, labels=wrapped_labels(graph), font_size=9, font_family="sans-serif")

    axis.set_title(title, fontsize=16, pad=18)
    axis.axis("off")
    plt.tight_layout()
    plt.savefig(output_dir / f"{output_stem}.png", dpi=220, bbox_inches="tight")
    plt.savefig(output_dir / f"{output_stem}.svg", bbox_inches="tight")
    plt.close()


# 이 함수는 CLI 인자를 받아 ontology KG 그림 생성 전체를 실행한다.
def main() -> None:
    parser = argparse.ArgumentParser(description="Draw a KG from ontology concept/relation tables.")
    parser.add_argument("--concepts", required=True, help="Path to ontology concept CSV")
    parser.add_argument("--relations", required=True, help="Path to ontology relation CSV")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--output-stem", required=True, help="Output file stem")
    parser.add_argument("--title", required=True, help="Figure title")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    concept_rows = read_csv_rows(Path(args.concepts))
    relation_rows = read_csv_rows(Path(args.relations))
    graph = build_graph(concept_rows, relation_rows)
    draw_graph(graph, output_dir, args.output_stem, args.title)
    print(f"Saved ontology KG figure to: {output_dir}")


if __name__ == "__main__":
    main()
