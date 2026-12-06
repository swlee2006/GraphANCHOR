"""Audit shared terms, preserve source roles, and export source-aware RefD views."""
import argparse
import json
import re
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx

from run_fixed_index_pure_comparison import ROOT, CASES, name_forms
from build_index_dictionary_kg import canonicalize_publisher_pairs
from retrieve_textbook_by_index import key, load, dump, csv_rows, sha256
from render_prerequisite_learning_order import load_comparisons, layered_layout, draw_panel, read_csv

PAPERS = {
    "cas9": ROOT / "outputs/biology_case/paper_auto_seed_v1/prepared",
    "rnai_fire_1998": ROOT / "outputs/biology_case/multi_paper_v2/rnai_fire_1998/paper/prepared",
    "ips_takahashi_2006": ROOT / "outputs/biology_case/multi_paper_v2/ips_takahashi_2006/paper/prepared",
}


def literal_pattern(form):
    separator = r"[\s\-\u00ad\u2013\u2014]*"
    sensitive = bool(re.fullmatch(r"[A-Z][A-Z0-9+-]{1,7}", form))
    return re.compile(r"(?<!\w)" + separator.join(re.escape(s) for s in form.split()) + r"(?!\w)", 0 if sensitive else re.I)


def publisher_forms(item):
    result = set()
    for label in item.get("publisher_labels", [item["label"]]):
        result.add(label)
        result.add(re.sub(r"\([^()]+\)", "", label).strip())
        result.update(re.findall(r"\(([^()]+)\)", label))
    return sorted(s for s in result if len(key(s)) >= 2)


def classify_coverage(dictionary_ids, book_hits, paper_hits):
    textbook = bool(dictionary_ids or book_hits)
    if textbook and paper_hits:
        return "shared_term"
    if paper_hits:
        return "paper_term_not_found_in_checked_textbook_forms"
    if textbook:
        return "textbook_term_not_found_in_checked_paper_forms"
    return "unresolved"


def correspondence(a, b, nodes):
    first, second = nodes[a], nodes[b]
    if first["document"] == second["document"]:
        return False
    same_name = key(first["original_label"]) == key(second["original_label"])
    first_ids, second_ids = first.get("dictionary_ids", []), second.get("dictionary_ids", [])
    explicit_form = len(first_ids) == len(second_ids) == 1 and first_ids == second_ids
    return same_name or explicit_form


def build(args):
    import fitz
    import pyvis
    catalog_path = ROOT / "outputs/biology_case/campbell_structure_v3/catalog"
    catalog_manifest = json.loads((catalog_path / "catalog_manifest.json").read_text(encoding="utf-8"))
    outlines = load(catalog_path / "outline_sections.jsonl")
    body_start = min(s["start_pdf_page"] for s in outlines if re.match(r"^1\s", s["title"]))
    pdf = Path(catalog_manifest["pdf"])
    if sha256(pdf) != catalog_manifest["pdf_sha256"]:
        raise ValueError("Catalog/PDF hash mismatch")
    catalog, _ = canonicalize_publisher_pairs(load(catalog_path / "concept_dictionary.jsonl"))
    by_form = {}
    for item in catalog:
        for form in name_forms(item):
            by_form.setdefault(form, {})[item["concept_id"]] = item
    extra = json.loads((ROOT / "configs/cas9_gap_term_forms.json").read_text(encoding="utf-8"))
    payload, terms = {}, {}
    for case in CASES:
        folder = args.root / case
        nodes, methods = load_comparisons(folder / "prerequisite_integrated")
        paper_units = load(PAPERS[case] / "textunits.jsonl")
        for cid, node in nodes.items():
            label = node["label"]
            dictionary = list(by_form.get(key(label), {}).values())
            forms = set(extra.get(label, [])) if case == "cas9" else set()
            forms.add(label)
            for item in dictionary:
                forms.update(publisher_forms(item))
            # Prefer a publisher's uppercase spelling for short scientific abbreviations.
            upper = {key(f): f for f in forms if re.fullmatch(r"[A-Z][A-Z0-9+-]{1,7}", f)}
            forms = sorted({upper.get(key(f), f) for f in forms})
            patterns = [literal_pattern(f) for f in forms]
            paper_hits = [dict(textunit_id=u["textunit_id"], text=u["text"])
                          for u in paper_units if any(p.search(u["text"]) for p in patterns)]
            terms[(case, cid)] = dict(forms=forms, patterns=patterns, book_hits=[], paper_hits=paper_hits,
                                      dictionary=dictionary)
        raw_paper = read_csv(PAPERS[case] / "build/nodes.csv")
        membership = []
        for row in raw_paper:
            matched = list(by_form.get(key(row["label"]), {}).values())
            membership.append(dict(paper_concept_id=row["concept_id"], paper_label=row["label"],
                                   dictionary_labels=[c["label"] for c in matched],
                                   status="exact_publisher_form" if matched else "no_exact_dictionary_form_unresolved",
                                   meaning_status="not_evaluated; absence from dictionary is not conceptual novelty"))
        out = args.output / case
        out.mkdir(parents=True, exist_ok=True)
        csv_rows(out / "all_pure_paper_dictionary_membership.csv", membership, list(membership[0]))
        payload[case] = dict(nodes=nodes, methods=methods, units=paper_units,
                             features=read_csv(folder / "prerequisite_integrated/pair_features.csv"))
    reused = args.reuse_coverage
    if reused:
        prior_manifest = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))
        if prior_manifest["pdf_sha256"] != catalog_manifest["pdf_sha256"]:
            raise ValueError("Coverage cache belongs to a different PDF")
        for case in CASES:
            if prior_manifest["cases"][case]["paper_textunits_sha256"] != sha256(PAPERS[case] / "textunits.jsonl"):
                raise ValueError("Coverage cache has different paper text")
            cached = json.loads((args.output / case / "coverage_evidence.json").read_text(encoding="utf-8"))
            for cid, node in payload[case]["nodes"].items():
                term = terms[(case, cid)]
                if cached[cid]["original_label"] != node["label"] or cached[cid]["forms"] != term["forms"]:
                    raise ValueError("Coverage cache has different checked terms")
                term["book_hits"] = [hit for hit in cached[cid]["textbook_evidence"]
                                     if hit["region"] != "body" or hit["pdf_page"] >= body_start]
    with fitz.open(pdf) as document:
        appendix_start = min((p for _, title, p in document.get_toc() if title.startswith("Appendix") and p > 0),
                             default=catalog_manifest["regions"]["glossary"][0])
        for number, page in enumerate(document if not reused else [], 1):
            region = "body" if body_start <= number < appendix_start else "non_instructional"
            for name, (start, end) in catalog_manifest["regions"].items():
                if start <= number <= end:
                    region = name
            if region not in ("body", "glossary", "index"):
                continue
            text = page.get_text().replace("\u00ad", "")
            for term in terms.values():
                hit = next((p.search(text) for p in term["patterns"] if p.search(text)), None)
                if hit:
                    term["book_hits"].append(dict(pdf_page=number, region=region,
                                                   text=text[max(0, hit.start() - 140):hit.end() + 260].replace("\n", " ")))
            if number % 300 == 0:
                print(f"Textbook coverage: {number}/{len(document)} pages", flush=True)
    exported = {}
    for case, data in payload.items():
        nodes = data["nodes"]
        scope_pages = {row["page_1_based"] for row in load(args.root / case / "selected_scope.jsonl")}
        audit = []
        for cid, node in nodes.items():
            term = terms[(case, cid)]
            node["original_label"] = node["label"]
            node["label"] += " [P]" if node["document"] == "paper" else " [T]"
            node["coverage_status"] = classify_coverage(term["dictionary"], term["book_hits"], term["paper_hits"])
            node["textbook_evidence"] = sorted(term["book_hits"], key=lambda hit:
                (hit["region"] == "index", hit["region"] != "glossary", hit["pdf_page"] not in scope_pages, hit["pdf_page"]))
            node["paper_evidence"] = term["paper_hits"]
            node["publisher_definitions"] = [definition for c in term["dictionary"] for definition in c["definitions"]]
            node["forms"] = term["forms"]
            node["dictionary_ids"] = [c["concept_id"] for c in term["dictionary"]]
            node["meaning_status"] = "shared_surface_requires_usage_review" if node["coverage_status"] == "shared_term" else "not_evaluated"
            audit.append(dict(node_id=cid, label=node["original_label"], source_role=node["document"],
                              coverage_status=node["coverage_status"], dictionary_ids=node["dictionary_ids"],
                              textbook_hit_pages=len(term["book_hits"]), paper_hit_units=len(term["paper_hits"]),
                              forms=term["forms"], meaning_status=node["meaning_status"]))
        methods = {}
        for method, edges in data["methods"].items():
            methods[method] = []
            for index, edge in enumerate(edges):
                a, b = edge["source_concept_id"], edge["target_concept_id"]
                methods[method].append(dict(edge, edge_id=method + "_" + str(index),
                    relation_kind="source_correspondence_candidate" if correspondence(a, b, nodes) else "prerequisite_hypothesis"))
        graph = nx.DiGraph()
        graph.add_nodes_from(nodes)
        graph.add_edges_from((e["source_concept_id"], e["target_concept_id"]) for e in methods["refd_equal"]
                             if e["relation_kind"] == "prerequisite_hypothesis")
        fig, ax = plt.subplots(figsize=(20, 13), facecolor="#FAF9F4")
        fig.subplots_adjust(left=.04, right=.96, top=.9, bottom=.075)
        pos = draw_panel(ax, "refd_equal", graph, nodes, layered_layout(graph))
        identity = [(e["source_concept_id"], e["target_concept_id"]) for e in methods["refd_equal"]
                    if e["relation_kind"] == "source_correspondence_candidate"]
        nx.draw_networkx_edges(nx.DiGraph(identity), pos, ax=ax, arrows=False, style="dotted",
                               edge_color="#A479CE", width=2.1)
        ax.set_title(f"{case} / RefD / source-aware coverage\n{len(graph.edges)} prerequisite hypotheses + {len(identity)} source correspondences", fontsize=19)
        fig.text(.5, .025, "Blue: textbook-only checked term. Purple: shared term, meaning unreviewed. Pink: paper term not found in checked forms.\n[T]/[P]: source role. Dotted purple: source correspondence, not prerequisite. Arrows remain unreviewed.", ha="center", fontsize=11)
        for ext in ("png", "svg", "pdf"):
            fig.savefig(args.output / case / f"refd_source_aware.{ext}", dpi=180, facecolor="#FAF9F4")
        plt.close(fig)
        csv_rows(args.output / case / "node_coverage.csv", audit, list(audit[0]))
        dump(args.output / case / "coverage_evidence.json", nodes)
        exported[case] = dict(nodes=nodes, methods=methods, features=data["features"])
        scope = load(args.root / case / "selected_scope.jsonl")
        dump(args.output / case / "kggen_inputs.json", dict(textbook_units=scope, paper_units=data["units"],
             input_policy="Generate separately per source; preserve unit IDs outside KGGen; no prerequisite labels implied"))
    args.output.mkdir(parents=True, exist_ok=True)
    dump(args.output / "explorer_data.json", exported)
    assets = args.output / "assets"
    assets.mkdir(exist_ok=True)
    shutil.copyfile(Path(pyvis.__file__).parent / "lib/vis-9.1.2/vis-network.min.js", assets / "vis-network.min.js")
    shutil.copyfile(ROOT / "outputs/biology_case/kg_v2/interactive/graphanchor_logo_transparent.png", assets / "logo.png")
    template = (ROOT / "scripts/templates/source_aware_explorer.html").read_text(encoding="utf-8")
    text = template.replace("__DATA__", json.dumps(exported, ensure_ascii=False).replace("<", "\\u003c"))
    (args.output / "refd_explorer.html").write_text(text, encoding="utf-8")
    dump(args.output / "manifest.json", dict(pdf_sha256=catalog_manifest["pdf_sha256"],
         matching="exact publisher forms + literal instructional PDF/PAPER text; no substring identity or semantic equivalence inference",
         novel_concepts="not_confirmed; only checked-form non-detection", meaning_shift="not_evaluated",
         textbook_hit_cache_reused=reused,
         textbook_body_start_pdf_page=body_start, context_order="glossary, retrieved body pages, other body, index",
         code_sha256=sha256(Path(__file__)), template_sha256=sha256(ROOT / "scripts/templates/source_aware_explorer.html"),
         cases={case: {"scope_sha256": sha256(args.root / case / "selected_scope.jsonl"),
                       "pair_features_sha256": sha256(args.root / case / "prerequisite_integrated/pair_features.csv"),
                       "paper_textunits_sha256": sha256(PAPERS[case] / "textunits.jsonl")} for case in CASES}))
    print("Source-aware RefD export:", args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT / "outputs/biology_case/index_pure_multi_v1")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/biology_case/index_pure_multi_v1/source_aware_refd")
    parser.add_argument("--reuse-coverage", action="store_true", help="Reuse verified full-PDF term hits, not predictions")
    parser.add_argument("--refresh-html-only", action="store_true", help="Update only HTML from saved explorer_data.json")
    args = parser.parse_args()
    if args.refresh_html_only:
        data = json.loads((args.output / "explorer_data.json").read_text(encoding="utf-8"))
        template_path = ROOT / "scripts/templates/source_aware_explorer.html"
        html = template_path.read_text(encoding="utf-8").replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
        (args.output / "refd_explorer.html").write_text(html, encoding="utf-8")
        manifest = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))
        manifest["template_sha256"] = sha256(template_path)
        dump(args.output / "manifest.json", manifest)
    else:
        build(args)
