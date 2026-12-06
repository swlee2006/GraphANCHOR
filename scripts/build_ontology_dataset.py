#!/usr/bin/env python
"""
Build an ontology-ready dataset from existing nodes, edges, and graph metrics outputs.

Example:
    python scripts/build_ontology_dataset.py ^
      --nodes outputs/ears_manual_v3/nodes.csv ^
      --edges outputs/ears_manual_v3/edges.csv ^
      --metrics outputs/ears_manual_v3/graph_metrics.csv ^
      --output-dir outputs/ears_manual_v3/ontology_dataset_v1 ^
      --textbook-label "Recommender Systems Chapter 1" ^
      --paper-label "EARS"
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
from typing import Dict, List, Sequence


METHOD_TERMS = {
    "algorithm",
    "algorithms",
    "architecture",
    "approach",
    "approaches",
    "engineering",
    "editing",
    "embedding",
    "embeddings",
    "factorization",
    "filtering",
    "framework",
    "fusion",
    "interaction",
    "interactions",
    "model",
    "modeling",
    "models",
    "processing",
    "representation",
    "representations",
    "therapy",
    "tool",
    "tools",
    "technique",
    "techniques",
}

PROCESS_TERMS = {
    "activation",
    "cleavage",
    "differentiation",
    "expression",
    "interference",
    "maturation",
    "processing",
    "regulation",
    "replication",
    "repair",
    "response",
    "synthesis",
    "transcription",
    "translation",
}

CONTEXT_TERMS = {
    "context",
    "context-aware",
    "environment",
    "setting",
    "situation",
    "type",
    "phase",
    "condition",
    "conditions",
}

EXTENSION_TERMS = {
    "deep",
    "embedding",
    "embeddings",
    "fusion",
    "latent",
    "matrix",
    "neural",
    "novel",
    "representation",
    "representations",
}

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


# 이 함수는 CSV 파일을 읽어 행 딕셔너리 목록으로 반환한다.
def read_csv_rows(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# 이 함수는 텍스트 파일을 UTF-8 기준으로 읽고 실패 시 대체 인코딩을 시도한다.
def read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8-sig")


# 이 함수는 숫자처럼 보이는 문자열을 안전하게 float로 변환한다.
def to_float(value: str | None) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)


# 이 함수는 공백을 정리해 text unit 비교와 저장에 일관성을 만든다.
def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# 이 함수는 개념 매칭을 위해 label을 정규표현식으로 안전하게 변환한다.
def concept_pattern(label: str) -> re.Pattern[str]:
    normalized = re.escape(label.lower())
    normalized = normalized.replace(r"\-", r"[- ]")
    normalized = normalized.replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![a-z0-9]){normalized}(?![a-z0-9])", re.IGNORECASE)


# 이 함수는 문단 텍스트를 문장 단위로 나눈다.
def split_sentences(text: str) -> List[str]:
    parts = [normalize_space(part) for part in SENTENCE_SPLIT_RE.split(text)]
    return [part for part in parts if part]


# 이 함수는 문서 텍스트를 heading, paragraph, sentence 단위의 text unit으로 변환한다.
def build_text_units(document_id: str, document_type: str, source_path: Path) -> List[dict]:
    raw_text = read_text_file(source_path)
    lines = raw_text.splitlines()

    text_units: List[dict] = []
    heading_counter = 0
    paragraph_counter = 0
    sentence_counter = 0
    current_heading = ""
    paragraph_buffer: List[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph_counter, sentence_counter, paragraph_buffer
        paragraph_text = normalize_space(" ".join(paragraph_buffer))
        if not paragraph_text:
            paragraph_buffer = []
            return

        paragraph_counter += 1
        paragraph_id = f"{document_id}_paragraph_{paragraph_counter:04d}"
        text_units.append(
            {
                "textunit_id": paragraph_id,
                "document_id": document_id,
                "document_type": document_type,
                "textunit_type": "paragraph",
                "parent_textunit_id": current_heading,
                "order_index": paragraph_counter,
                "text": paragraph_text,
            }
        )

        for sentence in split_sentences(paragraph_text):
            sentence_counter += 1
            text_units.append(
                {
                    "textunit_id": f"{document_id}_sentence_{sentence_counter:04d}",
                    "document_id": document_id,
                    "document_type": document_type,
                    "textunit_type": "sentence",
                    "parent_textunit_id": paragraph_id,
                    "order_index": sentence_counter,
                    "text": sentence,
                }
            )

        paragraph_buffer = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            continue

        if stripped.startswith("#"):
            flush_paragraph()
            heading_counter += 1
            heading_id = f"{document_id}_heading_{heading_counter:04d}"
            heading_text = normalize_space(stripped.lstrip("#").strip())
            current_heading = heading_id
            text_units.append(
                {
                    "textunit_id": heading_id,
                    "document_id": document_id,
                    "document_type": document_type,
                    "textunit_type": "heading",
                    "parent_textunit_id": document_id,
                    "order_index": heading_counter,
                    "text": heading_text,
                }
            )
            continue

        paragraph_buffer.append(stripped)

    flush_paragraph()
    return text_units


# 이 함수는 JSON과 CSV를 함께 저장하기 위해 행 목록을 파일로 기록한다.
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


# 이 함수는 metrics를 concept label 기준으로 빠르게 조회할 수 있게 만든다.
def build_metric_map(metric_rows: Sequence[dict]) -> Dict[str, dict]:
    return {row["label"]: row for row in metric_rows}


# 이 함수는 개념의 주된 지식 역할을 점수와 source를 기준으로 정한다.
def primary_knowledge_class(node_row: dict, metric_row: dict) -> str:
    prerequisite = to_float(metric_row.get("prerequisite_score"))
    bridge = to_float(metric_row.get("bridge_score"))
    extension = to_float(metric_row.get("extension_score"))
    source_type = node_row.get("source_type", "unknown")
    label = node_row.get("label", "").lower()
    tokens = set(label.replace("-", " ").split())

    if source_type == "textbook":
        return "FoundationalConcept"

    if source_type == "paper":
        return "ExtendedConcept"

    if source_type == "both":
        if extension >= max(prerequisite, bridge) * 1.15 and (
            tokens & EXTENSION_TERMS or extension - max(prerequisite, bridge) >= 0.5
        ):
            return "ExtendedConcept"
        if bridge >= prerequisite * 0.92:
            return "BridgeConcept"
        return "FoundationalConcept"

    best_role = max(
        [
            ("FoundationalConcept", prerequisite),
            ("BridgeConcept", bridge),
            ("ExtendedConcept", extension),
        ],
        key=lambda item: item[1],
    )[0]
    return best_role


# 이 함수는 어휘 패턴과 relation 신호를 바탕으로 기능적 class를 부여한다.
def functional_classes(label: str, metric_row: dict) -> List[str]:
    classes: List[str] = []
    lower_label = label.lower()
    tokens = set(lower_label.replace("-", " ").split())

    if tokens & METHOD_TERMS:
        classes.append("MethodConcept")

    if tokens & PROCESS_TERMS:
        classes.append("ProcessConcept")

    if "context" in lower_label or tokens & CONTEXT_TERMS:
        classes.append("ContextConcept")

    if not classes:
        classes.append("EntityConcept")

    return classes


# 이 함수는 node/metric 정보를 ontology-ready concept row로 변환한다.
def build_ontology_concepts(node_rows: Sequence[dict], metric_map: Dict[str, dict]) -> List[dict]:
    concept_rows: List[dict] = []

    for node_row in node_rows:
        label = node_row["label"]
        metric_row = metric_map.get(label, {})
        primary_class = primary_knowledge_class(node_row, metric_row)
        extra_classes = functional_classes(label, metric_row)
        class_memberships = [primary_class]
        for extra_class in extra_classes:
            if extra_class not in class_memberships:
                class_memberships.append(extra_class)

        concept_rows.append(
            {
                "concept_id": node_row["concept_id"],
                "label": label,
                "primary_class": primary_class,
                "class_memberships": class_memberships,
                "source_type": node_row.get("source_type", "unknown"),
                "appears_in_textbook": node_row.get("appears_in_textbook", ""),
                "appears_in_paper": node_row.get("appears_in_paper", ""),
                "importance_score": to_float(metric_row.get("weighted_degree")),
                "degree_centrality": to_float(metric_row.get("degree_centrality")),
                "betweenness_centrality": to_float(metric_row.get("betweenness_centrality")),
                "pagerank": to_float(metric_row.get("pagerank")),
                "prerequisite_score": to_float(metric_row.get("prerequisite_score")),
                "bridge_score": to_float(metric_row.get("bridge_score")),
                "extension_score": to_float(metric_row.get("extension_score")),
                "generic_penalty": to_float(metric_row.get("generic_penalty")),
                "provenance_level": "document",
            }
        )

    return concept_rows


# 이 함수는 기존 relation type을 일반 ontology relation type으로 매핑한다.
def map_relation_types(edge_row: dict) -> List[str]:
    relations: List[str] = []

    if to_float(edge_row.get("hierarchical_relation_count")) > 0:
        relations.append("part_of")
    if to_float(edge_row.get("method_relation_count")) > 0:
        relations.append("used_for")
    if to_float(edge_row.get("definition_relation_count")) > 0:
        relations.append("related_to")
    if (
        to_float(edge_row.get("sentence_co_occurrence_count")) > 0
        or to_float(edge_row.get("paragraph_co_occurrence_count")) > 0
    ):
        relations.append("co_occurs_with")

    if not relations:
        relations.append("related_to")

    return relations


# 이 함수는 raw edge row를 ontology-ready relation row로 변환한다.
def build_ontology_edges(edge_rows: Sequence[dict]) -> List[dict]:
    ontology_edges: List[dict] = []

    for index, edge_row in enumerate(edge_rows, start=1):
        ontology_edges.append(
            {
                "relation_id": f"relation_{index:04d}",
                "source_concept": edge_row["source_concept"],
                "target_concept": edge_row["target_concept"],
                "ontology_relations": map_relation_types(edge_row),
                "document_source": edge_row.get("document_source", "unknown"),
                "edge_weight": to_float(edge_row.get("edge_weight")),
                "sentence_co_occurrence_count": to_float(edge_row.get("sentence_co_occurrence_count")),
                "paragraph_co_occurrence_count": to_float(edge_row.get("paragraph_co_occurrence_count")),
                "hierarchical_relation_count": to_float(edge_row.get("hierarchical_relation_count")),
                "definition_relation_count": to_float(edge_row.get("definition_relation_count")),
                "method_relation_count": to_float(edge_row.get("method_relation_count")),
                "provenance_level": "document",
            }
        )

    return ontology_edges


# 이 함수는 문서 메타데이터를 ontology-ready document rows로 정리한다.
def build_document_rows(textbook_label: str, paper_label: str, textbook_path: str | None, paper_path: str | None) -> List[dict]:
    return [
        {
            "document_id": "document_textbook",
            "label": textbook_label,
            "document_type": "textbook",
            "source_path": textbook_path or "",
        },
        {
            "document_id": "document_paper",
            "label": paper_label,
            "document_type": "paper",
            "source_path": paper_path or "",
        },
    ]


# 이 함수는 concept와 text unit 사이의 등장 관계를 근사적으로 연결한다.
def build_concept_textunit_links(concept_rows: Sequence[dict], text_units: Sequence[dict]) -> List[dict]:
    links: List[dict] = []
    unit_types_for_matching = {"heading", "paragraph", "sentence"}

    for concept_row in concept_rows:
        pattern = concept_pattern(concept_row["label"])
        source_type = concept_row.get("source_type", "unknown")

        for text_unit in text_units:
            if text_unit["textunit_type"] not in unit_types_for_matching:
                continue
            if source_type == "textbook" and text_unit["document_type"] != "textbook":
                continue
            if source_type == "paper" and text_unit["document_type"] != "paper":
                continue

            if pattern.search(text_unit["text"]):
                links.append(
                    {
                        "concept_id": concept_row["concept_id"],
                        "concept_label": concept_row["label"],
                        "textunit_id": text_unit["textunit_id"],
                        "document_type": text_unit["document_type"],
                        "textunit_type": text_unit["textunit_type"],
                        "link_type": "appears_in",
                    }
                )

    return links


# 이 함수는 relation과 text unit 사이의 근거 연결을 같은 문맥 출현 기준으로 근사한다.
def build_relation_textunit_links(relation_rows: Sequence[dict], text_units: Sequence[dict]) -> List[dict]:
    links: List[dict] = []
    paragraph_or_sentence = {"paragraph", "sentence"}

    for relation_row in relation_rows:
        source_pattern = concept_pattern(relation_row["source_concept"])
        target_pattern = concept_pattern(relation_row["target_concept"])
        document_source = relation_row.get("document_source", "unknown")

        for text_unit in text_units:
            if text_unit["textunit_type"] not in paragraph_or_sentence:
                continue
            if document_source in {"textbook", "paper"} and text_unit["document_type"] != document_source:
                continue

            text = text_unit["text"]
            if source_pattern.search(text) and target_pattern.search(text):
                links.append(
                    {
                        "relation_id": relation_row["relation_id"],
                        "source_concept": relation_row["source_concept"],
                        "target_concept": relation_row["target_concept"],
                        "textunit_id": text_unit["textunit_id"],
                        "document_type": text_unit["document_type"],
                        "textunit_type": text_unit["textunit_type"],
                        "link_type": "supported_by",
                    }
                )

    return links


# 이 함수는 schema class와 relation 정의를 데이터셋에 함께 저장하기 위한 행으로 만든다.
def build_schema_rows() -> tuple[List[dict], List[dict]]:
    class_rows = [
        {"class_id": "Concept", "description": "Root class for all extracted concepts."},
        {"class_id": "FoundationalConcept", "description": "Background or prerequisite knowledge concept."},
        {"class_id": "ExtendedConcept", "description": "Paper-emphasized or extended knowledge concept."},
        {"class_id": "BridgeConcept", "description": "Concept that connects foundational and extended knowledge."},
        {"class_id": "MethodConcept", "description": "Concept describing an approach, model, or procedure."},
        {"class_id": "ProcessConcept", "description": "Concept describing an action, event, transformation, or mechanism."},
        {"class_id": "ContextConcept", "description": "Concept describing a setting, condition, or context."},
        {"class_id": "EntityConcept", "description": "Concept describing an object, signal, or target of discussion."},
        {"class_id": "Document", "description": "Source document such as textbook or paper."},
        {"class_id": "TextUnit", "description": "Structural document unit such as heading, paragraph, or sentence."},
    ]

    relation_rows = [
        {"relation_type": "co_occurs_with", "description": "Two concepts appear in the same local textual context."},
        {"relation_type": "part_of", "description": "One concept is part of a larger concept or structure."},
        {"relation_type": "is_a", "description": "One concept belongs to a more general class."},
        {"relation_type": "defined_in", "description": "A concept is defined or explained in a specific text unit."},
        {"relation_type": "used_for", "description": "A method-like concept is used for a target concept or purpose."},
        {"relation_type": "extends", "description": "A paper concept extends an existing foundational concept."},
        {"relation_type": "requires", "description": "A concept depends on another concept as prerequisite knowledge."},
        {"relation_type": "appears_in", "description": "A concept appears in a document or text unit."},
        {"relation_type": "related_to", "description": "Fallback relation for associated concepts."},
    ]
    return class_rows, relation_rows


# 이 함수는 source 기준으로 Base KG와 Paper KG 분리본을 만든다.
def build_split_kgs(concept_rows: Sequence[dict], relation_rows: Sequence[dict]) -> tuple[List[dict], List[dict], List[dict], List[dict]]:
    base_concepts = [row for row in concept_rows if row.get("appears_in_textbook") in {True, "True", "true"}]
    paper_concepts = [row for row in concept_rows if row.get("appears_in_paper") in {True, "True", "true"}]

    base_relations = [row for row in relation_rows if row.get("document_source") == "textbook"]
    paper_relations = [row for row in relation_rows if row.get("document_source") == "paper"]

    return base_concepts, paper_concepts, base_relations, paper_relations


# 이 함수는 ontology-ready dataset 생성 전체 파이프라인을 실행한다.
def main() -> None:
    parser = argparse.ArgumentParser(description="Build an ontology-ready dataset from graph outputs.")
    parser.add_argument("--nodes", required=True, help="Path to nodes.csv")
    parser.add_argument("--edges", required=True, help="Path to edges.csv")
    parser.add_argument("--metrics", required=True, help="Path to graph_metrics.csv")
    parser.add_argument("--output-dir", required=True, help="Directory to save ontology dataset files")
    parser.add_argument("--textbook-label", required=True, help="Display label for the textbook source")
    parser.add_argument("--paper-label", required=True, help="Display label for the paper source")
    parser.add_argument("--textbook-path", help="Optional original textbook file path")
    parser.add_argument("--paper-path", help="Optional original paper file path")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    node_rows = read_csv_rows(Path(args.nodes))
    edge_rows = read_csv_rows(Path(args.edges))
    metric_rows = read_csv_rows(Path(args.metrics))

    metric_map = build_metric_map(metric_rows)
    concept_rows = build_ontology_concepts(node_rows, metric_map)
    ontology_edge_rows = build_ontology_edges(edge_rows)
    document_rows = build_document_rows(args.textbook_label, args.paper_label, args.textbook_path, args.paper_path)
    class_rows, relation_rows = build_schema_rows()
    text_units: List[dict] = []

    if args.textbook_path:
        text_units.extend(
            build_text_units(
                "document_textbook",
                "textbook",
                Path(args.textbook_path),
            )
        )
    if args.paper_path:
        text_units.extend(
            build_text_units(
                "document_paper",
                "paper",
                Path(args.paper_path),
            )
        )

    concept_textunit_links = build_concept_textunit_links(concept_rows, text_units)
    relation_textunit_links = build_relation_textunit_links(ontology_edge_rows, text_units)
    base_concepts, paper_concepts, base_relations, paper_relations = build_split_kgs(concept_rows, ontology_edge_rows)

    summary_rows = [
        {
            "dataset_name": args.paper_label,
            "concept_count": len(concept_rows),
            "relation_count": len(ontology_edge_rows),
            "document_count": len(document_rows),
            "textunit_count": len(text_units),
            "concept_textunit_link_count": len(concept_textunit_links),
            "relation_textunit_link_count": len(relation_textunit_links),
            "base_concept_count": len(base_concepts),
            "paper_concept_count": len(paper_concepts),
            "base_relation_count": len(base_relations),
            "paper_relation_count": len(paper_relations),
        }
    ]

    write_rows(output_dir, "ontology_concepts", concept_rows)
    write_rows(output_dir, "ontology_relations", ontology_edge_rows)
    write_rows(output_dir, "ontology_documents", document_rows)
    write_rows(output_dir, "ontology_text_units", text_units)
    write_rows(output_dir, "ontology_concept_textunit_links", concept_textunit_links)
    write_rows(output_dir, "ontology_relation_textunit_links", relation_textunit_links)
    write_rows(output_dir, "ontology_classes", class_rows)
    write_rows(output_dir, "ontology_relation_types", relation_rows)
    write_rows(output_dir, "ontology_base_concepts", base_concepts)
    write_rows(output_dir, "ontology_paper_concepts", paper_concepts)
    write_rows(output_dir, "ontology_base_relations", base_relations)
    write_rows(output_dir, "ontology_paper_relations", paper_relations)
    write_rows(output_dir, "ontology_dataset_summary", summary_rows)

    print(f"Saved ontology-ready dataset to: {output_dir}")


if __name__ == "__main__":
    main()
