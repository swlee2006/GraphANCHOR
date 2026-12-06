#!/usr/bin/env python
"""
Run the end-to-end KG pipeline for one paper into a single paper-specific folder.

Example:
    python scripts/run_paper_pipeline.py ^
      --textbook data/textbook_ch1.md ^
      --paper data/Neural Collaborative Filtering.pdf ^
      --output-root outputs/papers
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Sequence


ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def slugify(text: str) -> str:
    lowered = text.lower()
    lowered = re.sub(r"[^a-z0-9]+", "_", lowered)
    lowered = re.sub(r"_+", "_", lowered).strip("_")
    return lowered or "paper"


def run_command(args: Sequence[str]) -> None:
    completed = subprocess.run(args, cwd=ROOT, check=False)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def ensure_text_input(source_path: Path, target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)

    if source_path.suffix.lower() == ".pdf":
        run_command(
            [
                sys.executable,
                str(SCRIPTS / "extract_pdf_text.py"),
                "--input",
                str(source_path),
                "--output",
                str(target_path),
            ]
        )
        return target_path

    text = source_path.read_text(encoding="utf-8")
    target_path.write_text(text, encoding="utf-8")
    return target_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the KG pipeline for one paper into one paper folder.")
    parser.add_argument("--textbook", required=True, help="Path to textbook file")
    parser.add_argument("--paper", required=True, help="Path to paper file (.pdf, .md, .txt)")
    parser.add_argument("--output-root", default="outputs/papers", help="Root directory for paper folders")
    parser.add_argument("--top-k", type=int, default=20, help="Top-k concepts for rule-based extraction")
    args = parser.parse_args()

    textbook_path = Path(args.textbook).resolve()
    paper_path = Path(args.paper).resolve()
    output_root = Path(args.output_root).resolve()

    paper_slug = slugify(paper_path.stem)
    paper_label = paper_path.stem
    paper_dir = output_root / paper_slug

    source_dir = paper_dir / "source"
    build_dir = paper_dir / "build"
    metrics_dir = paper_dir / "metrics"
    graph_dir = paper_dir / "graph"
    ontology_dir = paper_dir / "ontology"
    filtered_dir = paper_dir / "filtered"

    for directory in [source_dir, build_dir, metrics_dir, graph_dir, ontology_dir, filtered_dir]:
        directory.mkdir(parents=True, exist_ok=True)

    textbook_text_path = ensure_text_input(textbook_path, source_dir / f"textbook{'.md' if textbook_path.suffix.lower() != '.pdf' else '_extracted.md'}")
    paper_text_path = ensure_text_input(paper_path, source_dir / f"{paper_slug}_raw.md")
    paper_cleaned_path = source_dir / f"{paper_slug}_cleaned.md"

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "pdf_text_cleanup.py"),
            "--input",
            str(paper_text_path),
            "--output",
            str(paper_cleaned_path),
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "build_knowledge_graph.py"),
            "--textbook",
            str(textbook_text_path),
            "--paper",
            str(paper_cleaned_path),
            "--output-dir",
            str(build_dir),
            "--top-k",
            str(args.top_k),
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "analyze_graph_metrics.py"),
            "--nodes",
            str(build_dir / "nodes.csv"),
            "--edges",
            str(build_dir / "edges.csv"),
            "--output-dir",
            str(metrics_dir),
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "draw_knowledge_graph.py"),
            "--nodes",
            str(build_dir / "nodes.csv"),
            "--edges",
            str(build_dir / "edges.csv"),
            "--metrics",
            str(metrics_dir / "graph_metrics.csv"),
            "--output-dir",
            str(graph_dir),
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "build_ontology_dataset.py"),
            "--nodes",
            str(build_dir / "nodes.csv"),
            "--edges",
            str(build_dir / "edges.csv"),
            "--metrics",
            str(metrics_dir / "graph_metrics.csv"),
            "--output-dir",
            str(ontology_dir),
            "--textbook-label",
            "Recommender Systems Chapter 1",
            "--paper-label",
            paper_label,
            "--textbook-path",
            str(textbook_text_path),
            "--paper-path",
            str(paper_cleaned_path),
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "draw_ontology_kg.py"),
            "--concepts",
            str(ontology_dir / "ontology_base_concepts.csv"),
            "--relations",
            str(ontology_dir / "ontology_base_relations.csv"),
            "--output-dir",
            str(ontology_dir),
            "--output-stem",
            "base_kg",
            "--title",
            "Base KG",
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "draw_ontology_kg.py"),
            "--concepts",
            str(ontology_dir / "ontology_paper_concepts.csv"),
            "--relations",
            str(ontology_dir / "ontology_paper_relations.csv"),
            "--output-dir",
            str(ontology_dir),
            "--output-stem",
            "paper_kg",
            "--title",
            "Paper KG",
        ]
    )

    run_command(
        [
            sys.executable,
            str(SCRIPTS / "build_filtered_integrated_kg.py"),
            "--concepts",
            str(ontology_dir / "ontology_concepts.csv"),
            "--relations",
            str(ontology_dir / "ontology_relations.csv"),
            "--concept-textunit-links",
            str(ontology_dir / "ontology_concept_textunit_links.csv"),
            "--relation-textunit-links",
            str(ontology_dir / "ontology_relation_textunit_links.csv"),
            "--output-dir",
            str(filtered_dir),
        ]
    )

    manifest = {
        "paper_slug": paper_slug,
        "paper_label": paper_label,
        "textbook_source": str(textbook_path),
        "paper_source": str(paper_path),
        "paths": {
            "source_dir": str(source_dir),
            "build_dir": str(build_dir),
            "metrics_dir": str(metrics_dir),
            "graph_dir": str(graph_dir),
            "ontology_dir": str(ontology_dir),
            "filtered_dir": str(filtered_dir),
        },
    }
    (paper_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Saved paper pipeline outputs to: {paper_dir}")


if __name__ == "__main__":
    main()
