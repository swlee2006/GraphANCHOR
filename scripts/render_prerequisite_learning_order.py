"""Render stored prerequisite hypotheses without changing their selected edges."""

import argparse
import csv
import hashlib
import json
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx


BACKGROUND = "#FAF9F4"
METHODS = ["definition_asymmetry", "refd_equal", "book_tfidf",
           "book_tfidf_order", "hybrid_mean", "hybrid_consensus"]
TITLES = {
    "definition_asymmetry": "Definition asymmetry",
    "refd_equal": "RefD EQUAL",
    "book_tfidf": "Book TF-IDF",
    "book_tfidf_order": "Book TF-IDF + order",
    "hybrid_mean": "Hybrid mean / global top-20",
    "hybrid_consensus": "Hybrid consensus",
    "goal_conditioned_hybrid": "Goal-conditioned hybrid / top-3 per goal",
}


def node_color(item):
    if item.get("coverage_status") == "shared_term":
        return "#A479CE"
    return "#ED97B3" if item["document"] == "paper" else "#6398D2"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def layered_layout(graph):
    """Condense cycles, then use longest-path depth; isolates have no rank."""
    isolated = sorted(nx.isolates(graph))
    active = graph.subgraph(set(graph) - set(isolated))
    components = sorted((sorted(c) for c in nx.strongly_connected_components(active)),
                        key=lambda c: tuple(c))
    membership = {node: i for i, component in enumerate(components) for node in component}
    dag = nx.DiGraph()
    dag.add_nodes_from(range(len(components)))
    dag.add_edges_from((membership[a], membership[b]) for a, b in active.edges
                       if membership[a] != membership[b])
    depths = {}
    for component in nx.lexicographical_topological_sort(dag):
        depths[component] = max((depths[p] + 1 for p in dag.predecessors(component)), default=0)
    ranks = {node: depths[membership[node]] for node in active}
    cycles = [c for c in components if len(c) > 1 or graph.has_edge(c[0], c[0])]
    return dict(ranks=ranks, isolated=isolated, cycles=cycles, components=components)


def load_comparisons(input_dir):
    features = read_csv(input_dir / "pair_features.csv")
    nodes = {}
    lookup = {}
    for row in features:
        for side in ("source", "target"):
            cid = row[f"{side}_concept_id"]
            nodes[cid] = dict(label=row[f"{side}_concept"], document=row[f"{side}_document"])
        signature = tuple(row[k] for k in ("source_concept", "target_concept",
                                            "source_document", "target_document"))
        pair = (row["source_concept_id"], row["target_concept_id"])
        if signature in lookup and lookup[signature] != pair:
            raise ValueError(f"Ambiguous concept labels: {signature}")
        lookup[signature] = pair
    comparisons = {}
    for method in METHODS:
        comparisons[method] = []
        for row in read_csv(input_dir / f"{method}.csv"):
            signature = tuple(row[k] for k in ("source_concept", "target_concept",
                                               "source_document", "target_document"))
            source, target = lookup[signature]
            comparisons[method].append(dict(row, source_concept_id=source, target_concept_id=target))
    goal_file = input_dir / "goal_conditioned_candidates.csv"
    if goal_file.exists():
        goals = []
        for row in read_csv(goal_file):
            if row["method"] != "hybrid_mean":
                continue
            source, target = lookup[(row["source_concept"], row["target_concept"], "textbook", "paper")]
            goals.append(dict(row, source_concept_id=source, target_concept_id=target))
        comparisons["goal_conditioned_hybrid"] = goals
    return nodes, comparisons


def draw_panel(ax, method, graph, nodes, layout, uniform_style=False):
    ax.set_facecolor(BACKGROUND)
    ranks = layout["ranks"]
    max_rank = max(ranks.values(), default=0)
    width = max(12, 4 * max_rank)
    positions = {}
    key = lambda cid: (nodes[cid]["label"].casefold(), cid)
    for rank in range(max_rank + 1):
        members = sorted((cid for cid, level in ranks.items() if level == rank), key=key)
        x = width * rank / max(1, max_rank) if max_rank else width / 2
        for i, cid in enumerate(members):
            positions[cid] = (x, 3 * ((len(members) - 1) / 2 - i))
    min_y = min((y for _, y in positions.values()), default=0)
    max_y = max((y for _, y in positions.values()), default=0)
    cyclic_nodes = {cid for component in layout["cycles"] for cid in component}
    cycle_membership = {cid: i for i, component in enumerate(layout["cycles"]) for cid in component}
    cycle_edges = [(a, b) for a, b in graph.edges if a in cycle_membership
                   and cycle_membership.get(a) == cycle_membership.get(b)]
    forward = [edge for edge in graph.edges if edge not in cycle_edges]
    active_graph = graph.subgraph(ranks)
    if ranks:
        nx.draw_networkx_nodes(active_graph, positions, ax=ax, node_size=260,
                               node_color=[node_color(nodes[cid]) for cid in active_graph],
                               edgecolors=["#C94C39" if cid in cyclic_nodes else "#374751" for cid in active_graph],
                               linewidths=1.5)
        for edges, color, curve in ((forward, "#65727A", .045), (cycle_edges, "#C94C39", .22)):
            nx.draw_networkx_edges(active_graph, positions, ax=ax, edgelist=edges,
                                   node_size=260, arrowsize=16, arrowstyle="-|>", width=1.4,
                                   edge_color=color, alpha=.75, connectionstyle=f"arc3,rad={curve}")
        for cid, (x, y) in positions.items():
            label = textwrap.fill(nodes[cid]["label"], width=22)
            ax.text(x, y - .45, label, ha="center", va="top", fontsize=10,
                    bbox=dict(facecolor=BACKGROUND, edgecolor="none", pad=.7))
        for rank in range(max_rank + 1):
            x = width * rank / max(1, max_rank) if max_rank else width / 2
            ax.text(x, max_y + 2, f"Layer {rank}", ha="center", fontsize=10, color="#60686D")
    isolated = sorted(layout["isolated"], key=key)
    bottom = min_y - 2.5
    if isolated:
        ax.axhline(bottom, color="#C9CCCE", linewidth=.8)
        ax.text(-1.7, bottom - .5, f"No inferred order ({len(isolated)})", fontsize=10, va="top", color="#60686D")
        columns = max(4, max_rank + 1)
        for i, cid in enumerate(isolated):
            x = width * (i % columns) / (columns - 1)
            y = bottom - 2.2 - 3 * (i // columns)
            positions[cid] = (x, y)
            ax.scatter(x, y, s=260 if uniform_style else 100, color=node_color(nodes[cid]),
                       alpha=1 if uniform_style else .55, edgecolor="#374751" if uniform_style else "#65727A",
                       linewidth=1.5 if uniform_style else 1)
            ax.text(x, y - .4, textwrap.fill(nodes[cid]["label"], width=22),
                    ha="center", va="top", fontsize=10 if uniform_style else 9,
                    color="#172130" if uniform_style else "#60686D")
        bottom = min(y for _, y in positions.values()) - 2.2
    ax.set_xlim(-2.2, width + 2.2)
    ax.set_ylim(bottom - .3, max_y + 3)
    ax.axis("off")
    goal_edges = sum(nodes[a]["document"] == "textbook" and nodes[b]["document"] == "paper" for a, b in graph.edges)
    ax.set_title(f"{TITLES[method]}\n{graph.number_of_edges()} edges | {goal_edges} textbook-to-paper | "
                 f"{len(layout['cycles'])} cyclic groups", fontsize=14, pad=16, weight="semibold")
    return positions


def render(input_dir, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    nodes, comparisons = load_comparisons(input_dir)
    records, all_layouts, edges = [], {}, []
    fig, axes = plt.subplots(4, 2, figsize=(30, 40), facecolor=BACKGROUND)
    fig.subplots_adjust(left=.035, right=.965, bottom=.025, top=.945, hspace=.27, wspace=.18)
    for ax, (method, rows) in zip(axes.flat, comparisons.items()):
        graph = nx.DiGraph()
        graph.add_nodes_from(sorted(nodes))
        graph.add_edges_from((r["source_concept_id"], r["target_concept_id"]) for r in rows)
        if graph.number_of_edges() != len(rows):
            raise ValueError(f"Duplicate candidate edges in {method}")
        layout = layered_layout(graph)
        positions = draw_panel(ax, method, graph, nodes, layout)
        all_layouts[method] = dict(layout, positions=positions)
        goals = {cid for cid, item in nodes.items() if item["document"] == "paper"}
        reached_goals = {b for a, b in graph.edges if nodes[a]["document"] == "textbook" and b in goals}
        records.append(dict(method=method, selection_policy="top3_per_goal" if method == "goal_conditioned_hybrid" else "global_top20",
                            nodes=len(nodes), edges=len(rows), ordered_nodes=len(layout["ranks"]),
                            unordered_nodes=len(layout["isolated"]), layers=max(layout["ranks"].values(), default=-1) + 1,
                            cyclic_groups=len(layout["cycles"]), is_dag=nx.is_directed_acyclic_graph(graph),
                            textbook_to_paper_edges=sum(nodes[a]["document"] == "textbook" and b in goals for a, b in graph.edges),
                            paper_goals_with_background=len(reached_goals), total_paper_goals=len(goals)))
        edges.extend(dict(comparison=method, source_concept_id=r["source_concept_id"], target_concept_id=r["target_concept_id"],
                          source_concept=nodes[r["source_concept_id"]]["label"], target_concept=nodes[r["target_concept_id"]]["label"],
                          score=r["score"]) for r in rows)
        single, single_ax = plt.subplots(figsize=(16, 12), facecolor=BACKGROUND)
        single.subplots_adjust(left=.04, right=.96, bottom=.06, top=.9)
        draw_panel(single_ax, method, graph, nodes, layout)
        single.text(.5, .018, "Arrows are unreviewed prerequisite hypotheses, not a validated learning sequence.", ha="center", fontsize=11)
        for ext in ("png", "svg"):
            single.savefig(output_dir / f"{method}_learning_order.{ext}", dpi=180, facecolor=BACKGROUND)
        plt.close(single)
    for ax in list(axes.flat)[len(comparisons):]:
        ax.axis("off")
    legend_ax = axes.flat[-1]
    legend_ax.text(.04, .85, "How to compare", transform=legend_ax.transAxes, fontsize=22, weight="semibold")
    legend_ax.text(.04, .72,
                   "Same concepts in every panel.\n\n"
                   "Blue: textbook concept. Pink: paper goal.\n"
                   "Color indicates source, not novelty.\n\n"
                   "Left to right: prerequisite hypothesis depth.\n"
                   "Each method has its own dependency layers.\n\n"
                   "Red: cycles retained within one layer.\n"
                   "No inferred order: disconnected concepts.\n\n"
                   "Goal-conditioned hybrid changes selection,\n"
                   "not the model or the hybrid scores.\n"
                   "It selects up to 3 backgrounds per paper goal.\n\n"
                   "Edge budgets differ: compare coverage and\n"
                   "structure, not accuracy or superiority.",
                   transform=legend_ax.transAxes, fontsize=16, va="top", linespacing=1.5)
    fig.suptitle("Prerequisite hypotheses / left-to-right dependency layout\nSix scoring methods + one goal-conditioned selection policy",
                 fontsize=26, weight="semibold")
    for ext in ("png", "svg", "pdf"):
        fig.savefig(output_dir / f"prerequisite_learning_order_comparison.{ext}", dpi=140, facecolor=BACKGROUND)
    plt.close(fig)
    if "goal_conditioned_hybrid" in comparisons:
        focused, focused_axes = plt.subplots(1, 2, figsize=(32, 12), facecolor=BACKGROUND)
        focused.subplots_adjust(left=.025, right=.975, bottom=.08, top=.87, wspace=.15)
        for ax, method in zip(focused_axes, ("hybrid_mean", "goal_conditioned_hybrid")):
            graph = nx.DiGraph()
            graph.add_nodes_from(sorted(nodes))
            graph.add_edges_from((r["source_concept_id"], r["target_concept_id"]) for r in comparisons[method])
            draw_panel(ax, method, graph, nodes, all_layouts[method])
        focused.suptitle("Same hybrid scores / different selection policies", fontsize=24, weight="semibold")
        focused.text(.5, .025, "Blue: textbook. Pink: paper goal. Candidate dependency order, not a validated learning path. Edge budgets differ.",
                     ha="center", fontsize=13)
        for ext in ("png", "svg", "pdf"):
            focused.savefig(output_dir / f"global_vs_goal_conditioned_learning_order.{ext}", dpi=180, facecolor=BACKGROUND)
        plt.close(focused)
    for name, rows in (("learning_order_statistics.csv", records), ("selected_edges.csv", edges)):
        with (output_dir / name).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    inputs = [input_dir / "pair_features.csv", *(input_dir / f"{m}.csv" for m in METHODS)]
    if (input_dir / "goal_conditioned_candidates.csv").exists():
        inputs.append(input_dir / "goal_conditioned_candidates.csv")
    manifest = dict(layout="SCC condensation + longest-path dependency depth; isolates unranked",
                    evaluation="Unreviewed hypotheses; descriptive coverage only", nodes=nodes,
                    methods=all_layouts, input_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                    code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (output_dir / "layout_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    render(args.input_dir, args.output_dir or args.input_dir / "learning_order")
