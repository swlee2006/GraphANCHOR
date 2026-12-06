"""Redraw unchanged Base KG comparisons at presentation scale."""
import argparse
import csv
import hashlib
import json
import math
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.lines import Line2D
from matplotlib.text import Text
from matplotlib.transforms import Bbox

ROOT = Path("outputs/biology_case/campbell_retrieval_comparison")
BACKGROUND = "#F7F4ED"


def read_rows(path):
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def place_labels(fig, ax, graph, positions, nodes, fontsize=12, node_areas=None):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    node_boxes = []
    for key, point in positions.items():
        x, y = ax.transData.transform(point)
        radius = max(23, math.sqrt(node_areas[key]) * fig.dpi / 144 + 4) if node_areas is not None else 23
        node_boxes.append(Bbox.from_extents(x - radius, y - radius, x + radius, y + radius))
    boxes = []
    collisions = 0
    order = sorted(graph, key=lambda key: (-graph.degree(key), nodes[key]["label"]))
    offsets = [(x, y) for radius in (25, 42, 60, 80, 100, 125)
               for x, y in [(radius * math.cos(angle), radius * math.sin(angle))
                            for angle in [i * math.pi / 4 for i in range(8)]]]
    for key in order:
        artist = ax.annotate(textwrap.fill(nodes[key]["label"], 18), positions[key],
                             xytext=(0, 0), textcoords="offset points", ha="center", va="center",
                             fontsize=fontsize, fontweight="semibold", color="#172130",
                             bbox=dict(facecolor=BACKGROUND, edgecolor="none", alpha=.96, pad=1.2),
                             arrowprops=dict(arrowstyle="-", color="#8A9298", lw=.65), zorder=5)
        best, best_cost = offsets[0], float("inf")
        for offset in offsets:
            artist.set_position(offset)
            artist.update_positions(renderer)
            box = Text.get_window_extent(artist, renderer).expanded(1.06, 1.08)
            overlap = sum(box.overlaps(prior) for prior in boxes)
            node_overlap = sum(box.overlaps(prior) for prior in node_boxes)
            outside = not ax.bbox.contains(box.x0, box.y0) or not ax.bbox.contains(box.x1, box.y1)
            cost = overlap * 10000 + node_overlap * 2000 + outside * 100000 + math.hypot(*offset)
            if cost < best_cost:
                best, best_cost = offset, cost
            if not overlap and not node_overlap and not outside:
                break
        artist.set_position(best)
        artist.update_positions(renderer)
        box = Text.get_window_extent(artist, renderer).expanded(1.06, 1.08)
        collisions += sum(box.overlaps(prior) for prior in boxes)
        boxes.append(box)
    return int(collisions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", choices=["cas9", "cas9-four", "three-papers", "ips"], default="cas9")
    args = parser.parse_args()
    multi = Path("outputs/biology_case/multi_paper_v2")
    if args.comparison in ("cas9", "cas9-four"):
        methods = ("bm25", "bge", "bge-mmr", "gte") if args.comparison == "cas9-four" else ("bge", "bge-mmr", "gte")
        panels = [(method, "BGE + MMR" if method == "bge-mmr" else method.upper(), ROOT / method)
                  for method in methods]
        title = "Cas9 / Campbell Biology / Base KG"
        output = ROOT / ("cas9_bm25_bge_mmr_gte_readable" if args.comparison == "cas9-four" else "cas9_bge_mmr_gte_readable")
    elif args.comparison == "three-papers":
        panels = [("cas9/bge", "Cas9 / BGE", ROOT / "bge"),
                  ("rnai/bge", "RNAi / BGE", multi / "rnai_fire_1998/bge"),
                  ("ips/bge", "iPS / BGE", multi / "ips_takahashi_2006/bge")]
        title = "Different papers / Campbell Biology / BGE Base KG"
        output = multi / "comparison/three_paper_bge_base_kg_readable"
    else:
        panels = [(method, "BGE + MMR" if method == "bge-mmr" else "BGE",
                   multi / "ips_takahashi_2006" / method) for method in ("bge", "bge-mmr")]
        title = "iPS / Campbell Biology / Base KG"
        output = multi / "ips_takahashi_2006/bge_vs_mmr_readable"
    if args.comparison == "cas9-four":
        fig, axes = plt.subplots(2, 2, figsize=(20, 19), facecolor=BACKGROUND)
        axes = axes.ravel()
        fig.subplots_adjust(left=.025, right=.975, bottom=.07, top=.91, wspace=.12, hspace=.25)
    else:
        fig, axes = plt.subplots(1, len(panels), figsize=(8 * len(panels), 9), facecolor=BACKGROUND)
        fig.subplots_adjust(left=.025, right=.975, bottom=.12, top=.84, wspace=.12)
    metadata = {}
    for ax, (method, name, run_folder) in zip(axes, panels):
        folder = run_folder / "kg_cooccurrence"
        nodes = {row["concept_id"]: row for row in read_rows(folder / "core_nodes.csv")}
        edges = read_rows(folder / "core_relations.csv")
        graph = nx.MultiDiGraph()
        graph.add_nodes_from(sorted(nodes))
        for row in edges:
            graph.add_edge(row["source_concept_id"], row["target_concept_id"], **row)
        positions = nx.spring_layout(graph.to_undirected(), seed=23, k=1.65, iterations=350, scale=2.8)
        ax.set_facecolor(BACKGROUND)
        sizes = [450 + min(250, 35 * int(nodes[key]["mention_count"])) for key in graph]
        nx.draw_networkx_edges(graph, positions, ax=ax, arrows=False, edge_color="#667989",
                               width=[2.0 + .3 * int(data["evidence_count"]) for _, _, data in graph.edges(data=True)],
                               alpha=.85, style="dashed")
        nx.draw_networkx_nodes(graph, positions, ax=ax, node_size=sizes, node_color="#4F8EDC",
                               edgecolors="#273240", linewidths=1.2)
        xs, ys = zip(*positions.values())
        ax.set_xlim(min(xs) - .65, max(xs) + .65)
        ax.set_ylim(min(ys) - .65, max(ys) + .65)
        ax.set_axis_off()
        ax.set_title(f"{name}\n{len(nodes)} nodes / {len(edges)} co-occurrence edges", fontsize=18, pad=18, weight="semibold")
        count = place_labels(fig, ax, graph, positions, nodes)
        metadata[method] = dict(nodes=len(nodes), edges=len(edges), label_collisions=count,
                               node_positions={key: point.tolist() for key, point in positions.items()},
                               input_sha256={name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
                                             for name in ("core_nodes.csv", "core_relations.csv")})
    fig.suptitle(title, fontsize=25, y=.965, weight="semibold")
    legend = [Line2D([], [], marker="o", color="none", markerfacecolor="#4F8EDC", markeredgecolor="#273240", markersize=12, label="Textbook concept"),
              Line2D([], [], color="#667989", ls="--", lw=2, label="Same-sentence co-occurrence"),
              Line2D([], [], color="#8A9298", lw=.65, label="Label connector (not a KG edge)")]
    fig.legend(handles=legend, loc="lower center", bbox_to_anchor=(.5, .045), ncol=3, frameon=False, fontsize=12)
    fig.text(.5, .025, "Same nodes and relations; original spring-layout settings retained. Positions do not indicate prerequisite order.",
             ha="center", fontsize=11, color="#48515A")
    output.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("png", "svg", "pdf"):
        fig.savefig(output.with_suffix("." + suffix), dpi=220, facecolor=BACKGROUND)
    plt.close(fig)
    output.with_suffix(".json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({method: {key: value for key, value in data.items() if key in ("nodes", "edges", "label_collisions")}
                      for method, data in metadata.items()}, indent=2))


if __name__ == "__main__":
    main()
