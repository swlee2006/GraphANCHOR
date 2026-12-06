"""Build a dictionary-based evidence KG and render controlled retrieval comparisons."""
import argparse
import csv
import itertools
import json
import re
import copy
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.lines import Line2D

from retrieve_textbook_by_index import dictionary_matcher, load, sha256, dump, csv_rows, key
from plot_cas9_readable_comparison import place_labels, BACKGROUND


def read_rows(path):
    with path.open(encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def canonicalize_publisher_pairs(concepts):
    """Merge only explicit reciprocal name forms, e.g. DNA(X) and X(DNA)."""
    groups={}
    for item in concepts:
        match=re.fullmatch(r"(.+?)\s*\(([^()]+)\)",item["label"])
        if match and any(re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}",x.strip()) for x in match.groups()):
            signature=tuple(sorted(key(x) for x in match.groups()))
        else:
            signature=(item["concept_id"],)
        groups.setdefault(signature,[]).append(item)
    merged,audit=[],[]
    for members in groups.values():
        base=copy.deepcopy(sorted(members,key=lambda c:(not bool(c["index_entry_ids"]),c["label"]))[0])
        for field in ["definitions","glossary_ids","index_entry_ids"]:
            base[field]=list(dict.fromkeys(x for member in members for x in member[field]))
        base["references"]=[r for member in members for r in member["references"]]
        base["index_cross_references"]=[r for member in members for r in member["index_cross_references"]]
        base["publisher_labels"]=[c["label"] for c in members]
        merged.append(base)
        for member in members:
            if len(members)>1:
                audit.append(dict(raw_concept_id=member["concept_id"],raw_label=member["label"],canonical_id=base["concept_id"],
                                  canonical_label=base["label"],basis="publisher supplied reciprocal abbreviation/full-name pair"))
    return merged,audit


def publisher_matcher(concepts):
    candidate_matcher=dictionary_matcher(concepts)
    checks={}
    for item in concepts:
        labels=item.get("publisher_labels",[item["label"]])
        forms=set(labels)
        for label in labels:
            forms.add(re.sub(r"\([^()]+\)","",label).strip())
            forms.update(re.findall(r"\(([^()]+)\)",label))
        patterns=[]
        for form in forms:
            normalized=key(form)
            if len(normalized)<2:
                continue
            sensitive=bool(re.fullmatch(r"[A-Z][A-Z0-9+-]{1,7}",form.strip()))
            patterns.append(re.compile(r"(?<!\w)"+re.escape(normalized.upper() if sensitive else normalized)+r"(?!\w)",
                                       0 if sensitive else re.I))
        checks[item["concept_id"]]=patterns
    def match(text):
        original_case=re.sub(r"[^A-Za-z0-9]+"," ",text).strip()
        return [cid for cid in candidate_matcher(text) if any(p.search(original_case) for p in checks[cid])]
    return match


def render(panels, output, title):
    count = len(panels)
    rows, cols = (2, 2) if count == 4 else (1, count)
    fig, axes = plt.subplots(rows, cols, figsize=(10*cols, 10*rows), facecolor=BACKGROUND, squeeze=False)
    fig.subplots_adjust(left=.03, right=.97, bottom=.10 if rows == 1 else .06, top=.86 if rows == 1 else .88,
                        wspace=.15, hspace=.25)
    metadata = {}
    for ax, (name, folder) in zip(axes.ravel(), panels):
        nodes = {r["concept_id"]: r for r in read_rows(folder / "core_nodes.csv")}
        edges = read_rows(folder / "core_relations.csv")
        graph = nx.MultiDiGraph()
        graph.add_nodes_from(sorted(nodes))
        for edge in edges:
            graph.add_edge(edge["source_concept_id"], edge["target_concept_id"], **edge)
        pos = nx.spring_layout(graph.to_undirected(), seed=23, k=1.65, iterations=350, scale=2.8)
        ax.set_facecolor(BACKGROUND)
        nx.draw_networkx_nodes(graph, pos, ax=ax, node_size=[450+min(250, 35*int(nodes[k]["mention_count"])) for k in graph],
                               node_color="#4F8EDC", edgecolors="#273240", linewidths=1.2)
        nx.draw_networkx_edges(graph, pos, ax=ax, arrows=False, edge_color="#667989", style="dashed",
                               alpha=.35 if len(edges)>60 else .8, width=1.2 if len(edges)>60 else 2)
        xs, ys = zip(*pos.values())
        ax.set_xlim(min(xs)-.7, max(xs)+.7)
        ax.set_ylim(min(ys)-.7, max(ys)+.7)
        ax.axis("off")
        ax.set_title(f"{name}\n{len(nodes)} nodes / {len(edges)} co-occurrence edges", fontsize=19, weight="semibold", pad=22)
        collisions = place_labels(fig, ax, graph, pos, nodes)
        metadata[name] = dict(nodes=len(nodes), edges=len(edges), isolated=nx.number_of_isolates(graph),
                              labels=[nodes[k]["label"] for k in graph], label_collisions=collisions,
                              inputs={p:sha256(folder/p) for p in ["core_nodes.csv", "core_relations.csv"]})
    fig.suptitle(title, fontsize=25, weight="semibold", y=.97)
    fig.legend(handles=[Line2D([],[],marker="o",color="none",markerfacecolor="#4F8EDC",label="Textbook concept"),
                        Line2D([],[],ls="--",color="#667989",label="Same-sentence co-occurrence"),
                        Line2D([],[],color="#8A9298",label="Label connector (not an edge)")],
               loc="lower center", bbox_to_anchor=(.5,.04 if rows == 1 else .025), ncol=3, frameon=False, fontsize=12)
    fig.text(.5,.025 if rows == 1 else .012, "Positions and edge counts do not establish prerequisites or accuracy.",ha="center",fontsize=11)
    output.parent.mkdir(parents=True,exist_ok=True)
    for suffix in ["png","svg","pdf"]:
        fig.savefig(output.with_suffix("."+suffix), dpi=200, facecolor=BACKGROUND)
    plt.close(fig)
    dump(output.with_suffix(".json"),metadata)
    return metadata


def build(args):
    raw_concepts = load(args.catalog / "concept_dictionary.jsonl")
    concepts,normalization = canonicalize_publisher_pairs(raw_concepts)
    sentences = load(args.sentences)
    scope = load(args.scope_run / "selected_scope.jsonl")
    scope_ids = {s["unit_id"] for s in scope}
    if any(s["parent_textunit_id"] not in scope_ids for s in sentences):
        raise ValueError("Prepared sentences do not belong to selected scope")
    matcher = publisher_matcher(concepts)
    dictionary = {c["concept_id"]:c for c in concepts}
    mentions, counts, texts = [], Counter(), {}
    pairs, evidence = Counter(), {}
    docs = {c["concept_id"]:[] for c in concepts}
    for sentence in sentences:
        ids = matcher(sentence["text"])
        texts[sentence["textunit_id"]] = sentence
        for cid in ids:
            counts[cid] += 1
            docs[cid].append(sentence["textunit_id"])
            mentions.append(dict(concept_id=cid,label=dictionary[cid]["label"],textunit_id=sentence["textunit_id"],
                                 page_1_based=sentence["page_1_based"],text=sentence["text"]))
        for pair in itertools.combinations(ids,2):
            pairs[pair] += 1
            evidence.setdefault(pair,[]).append(sentence["textunit_id"])
    all_nodes = [dict(concept_id=cid,label=dictionary[cid]["label"],source_type="textbook",model_types="PublisherTerm",
                      mention_count=counts[cid],raw_concept_count=1,raw_labels=dictionary[cid]["label"],displayable=True)
                 for cid in counts]
    all_nodes.sort(key=lambda n:(-n["mention_count"],n["label"]))
    core = all_nodes[:args.core_limit]
    core_ids = {n["concept_id"] for n in core}
    edges = [dict(source_concept_id=a,target_concept_id=b,source_concept=dictionary[a]["label"],
                  target_concept=dictionary[b]["label"],relation_type="CO-OCCURS",directed=False,semantic=False,
                  evidence_count=count,document_sources="textbook",textunit_ids=";".join(evidence[(a,b)]))
             for (a,b),count in sorted(pairs.items())]
    core_edges = [e for e in edges if e["source_concept_id"] in core_ids and e["target_concept_id"] in core_ids]
    out = args.output_dir
    out.mkdir(parents=True,exist_ok=True)
    fields = ["concept_id","label","source_type","model_types","mention_count","raw_concept_count","raw_labels","displayable"]
    relation_fields = ["source_concept_id","target_concept_id","source_concept","target_concept","relation_type","directed",
                       "semantic","evidence_count","document_sources","textunit_ids"]
    csv_rows(out/"normalized_nodes.csv",all_nodes,fields)
    csv_rows(out/"core_nodes.csv",core,fields)
    csv_rows(out/"sentence_cooccurrence_edges.csv",edges,relation_fields)
    csv_rows(out/"core_relations.csv",core_edges,relation_fields)
    csv_rows(out/"mentions.csv",mentions,["concept_id","label","textunit_id","page_1_based","text"])
    # Prefer publisher definitions; fallback body context is explicitly weaker.
    corpus = []
    for node in core:
        item = dictionary[node["concept_id"]]
        body = [texts[sid] for sid in docs[node["concept_id"]]]
        definitions = item["definitions"]
        locations = [ref["pdf_page"] for ref in item["references"] if ref["pdf_page"] and ref["defined_here"]]
        corpus.append(dict(**node, definitions=definitions, definition_text=" ".join(definitions),
                           explanation_text=" ".join(definitions) if definitions else " ".join(s["text"] for s in body),
                           explanation_source="glossary" if definitions else "shared_body_context_fallback",
                           first_explanation_pdf_page=min(locations) if locations else min(s["page_1_based"] for s in body),
                           body_evidence=body,glossary_ids=item["glossary_ids"]))
    from retrieve_textbook_scope import write_jsonl
    write_jsonl(out/"canonical_dictionary.jsonl",concepts)
    csv_rows(out/"publisher_normalization_audit.csv",normalization,["raw_concept_id","raw_label","canonical_id","canonical_label","basis"])
    write_jsonl(out/"concept_explanations.jsonl",corpus)
    summary = dict(scope_units=len(scope),normalized_concepts=len(all_nodes),core_nodes=len(core),core_edges=len(core_edges),
                   concept_source="index/glossary dictionary; no textbook NER",edge_source="same prepared sentence co-occurrence",
                   scope_sha256=sha256(args.scope_run/"selected_scope.jsonl"),sentences_sha256=sha256(args.sentences),
                   catalog_sha256=sha256(args.catalog/"concept_dictionary.jsonl"),prerequisite_status="not_inferred",
                   lexical_policy="Publisher names; case-sensitive short uppercase abbreviations; explicit reciprocal pairs only",
                   code_sha256=sha256(Path(__file__)))
    dump(out/"summary.json",summary)
    render([("Index scope / publisher dictionary",out)],out/"dictionary_textbook_kg","Cas9 / Campbell / dictionary evidence KG")
    print(json.dumps(summary,indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="stage",required=True)
    b=sub.add_parser("build")
    b.add_argument("--catalog",type=Path,required=True)
    b.add_argument("--scope-run",type=Path,required=True)
    b.add_argument("--sentences",type=Path,required=True)
    b.add_argument("--output-dir",type=Path,required=True)
    b.add_argument("--core-limit",type=int,default=20)
    b.set_defaults(func=build)
    c=sub.add_parser("compare")
    c.add_argument("--panels",nargs="+",required=True,help="Name=KG_folder pairs")
    c.add_argument("--output",type=Path,required=True)
    c.set_defaults(func=lambda a:render([(s.split("=",1)[0],Path(s.split("=",1)[1])) for s in a.panels],a.output,
                                       "Cas9 / fixed seeds / retrieval and extractor comparison"))
    args=p.parse_args()
    args.func(args)


if __name__=="__main__":
    main()
