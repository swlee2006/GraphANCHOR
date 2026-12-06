"""Compare prerequisite hypotheses after PURE import, not validated classifiers.

RefD uses the published EQUAL equation on textbook definition references, not
the original Wikipedia graph. Book features are textbook-domain adaptations.
PREAP is a review protocol; it is not silently replaced with an automatic model.
"""
import argparse
import itertools
import json
import math
from collections import Counter
from pathlib import Path

import networkx as nx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from retrieve_textbook_by_index import dictionary_matcher, load, key, sha256, csv_rows, dump
from plot_cas9_readable_comparison import place_labels, BACKGROUND
from build_index_dictionary_kg import publisher_matcher


def refd_equal(target, prerequisite, references):
    """RefD(target, prerequisite)>0 proposes prerequisite -> target."""
    left = references.get(target,set())
    right = references.get(prerequisite,set())
    def mean_reference(related, destination):
        return sum(destination in references.get(c,set()) for c in related)/len(related) if related else 0.
    return mean_reference(left,prerequisite)-mean_reference(right,target)


def pair_features(concepts, references):
    nodes = {c["concept_id"]:c for c in concepts}
    ids = sorted(nodes)
    matcher = publisher_matcher(concepts)
    term_counts = {cid:Counter(matcher(nodes[cid]["explanation_text"])) for cid in ids}
    # Counts are binary per explanation here, avoiding inflated repeated copies
    # of shared fallback paragraphs. This is not Pal et al.'s full reproduction.
    df = Counter(k for row in term_counts.values() for k in row)
    features = []
    for a,b in itertools.permutations(ids,2):
        tf = term_counts[b][a]/max(1,sum(term_counts[b].values()))
        idf = math.log((len(ids)+1)/(df[a]+1))+1
        book = tf*idf
        left_page,right_page=nodes[a]["first_explanation_pdf_page"],nodes[b]["first_explanation_pdf_page"]
        same_source=nodes[a].get("source_type","textbook")==nodes[b].get("source_type","textbook")
        order = same_source and left_page is not None and right_page is not None and left_page<right_page
        definition = float(a in references.get(b,set()))-float(b in references.get(a,set()))
        if nodes[b]["explanation_source"]!="glossary":
            definition=0
        features.append(dict(source_concept_id=a,target_concept_id=b,source_concept=nodes[a]["label"],
                             target_concept=nodes[b]["label"],definition_asymmetry=max(0,definition),
                             refd_equal=max(0,refd_equal(b,a,references)),book_tfidf=book,
                             book_tfidf_order=book if order else 0, earlier_explanation=order,
                             explanation_source=nodes[b]["explanation_source"],
                             source_document=nodes[a].get("source_type","textbook"),target_document=nodes[b].get("source_type","textbook"),
                             reference_path_witness_ids=sorted(c for c in references.get(b,set()) if a in references.get(c,set())),
                             evidence_text=nodes[b]["explanation_text"],
                             evidence_pdf_pages=sorted({s["page_1_based"] for s in nodes[b]["body_evidence"]}),
                             glossary_ids=nodes[b]["glossary_ids"]))
    return features


def analyze(args):
    concepts = load(args.kg_dir/"concept_explanations.jsonl")
    catalog_path=args.kg_dir/"canonical_dictionary.jsonl"
    catalog = load(catalog_path if catalog_path.exists() else args.catalog/"concept_dictionary.jsonl")
    if args.paper_seeds:
        seeds=json.loads(args.paper_seeds.read_text(encoding="utf-8"))["seeds"]
        for seed in seeds:
            item=dict(concept_id="paper_goal_"+seed["seed_id"],label=seed["label"],source_type="paper",mention_count=1,
                      explanation_text=seed["text"],definition_text="",definitions=[],glossary_ids=[],body_evidence=[],
                      explanation_source="paper_original_context",first_explanation_pdf_page=None,
                      original_evidence_textunit_ids=seed.get("evidence_textunit_ids",[]))
            concepts.append(item)
            catalog.append(dict(item,definitions=[seed["text"]]))
    matcher = publisher_matcher(catalog)
    references = {c["concept_id"]:set(matcher(" ".join(c["definitions"]))) - {c["concept_id"]} for c in catalog}
    features = pair_features(concepts,references)
    if not features or args.top_k<1:
        raise ValueError("At least two concepts and a positive top-k are required")
    methods = ["definition_asymmetry","refd_equal","book_tfidf","book_tfidf_order"]
    maxima = {m:max((r[m] for r in features),default=0) for m in methods}
    for row in features:
        row["support_methods"] = [m for m in methods if row[m]>0]
        row["hybrid_mean"] = sum(row[m]/maxima[m] if maxima[m] else 0 for m in methods)/len(methods)
        row["hybrid_consensus"] = row["hybrid_mean"] if len(row["support_methods"])>=2 else 0
    methods += ["hybrid_mean","hybrid_consensus"]
    out=args.output_dir
    out.mkdir(parents=True,exist_ok=True)
    alignment=[]
    if args.pure_build:
        import csv
        pure_nodes={r["concept_id"]:r for r in csv.DictReader((args.pure_build/"nodes.csv").open(encoding="utf-8"))}
        known_ids={c["concept_id"] for c in concepts}
        for relation in csv.DictReader((args.pure_build/"semantic_relations.csv").open(encoding="utf-8")):
            a=matcher(pure_nodes[relation["source_concept_id"]]["label"])
            b=matcher(pure_nodes[relation["target_concept_id"]]["label"])
            for first,second in itertools.product(a,b):
                if first in known_ids and second in known_ids and first!=second:
                    alignment.append(dict(source_concept_id=first,target_concept_id=second,
                                          pure_relation=relation["relation_type"],
                                          textunit_id=relation["textunit_id"],prerequisite_status="not_implied_by_PURE_type"))
        csv_rows(out/"pure_relation_alignment.csv",alignment,["source_concept_id","target_concept_id","pure_relation","textunit_id","prerequisite_status"])
    pure_pairs={frozenset((r["source_concept_id"],r["target_concept_id"])) for r in alignment}
    for row in features:
        row["pure_semantic_pair_present"]=frozenset((row["source_concept_id"],row["target_concept_id"])) in pure_pairs
    csv_rows(out/"pair_features.csv",features,list(features[0]))
    summary,selected={},{}
    labels={c["concept_id"]:c for c in concepts}
    for method in methods:
        ranked=sorted((dict(r,score=r[method],method=method,status="unreviewed_prerequisite_hypothesis") for r in features if r[method]>0),
                      key=lambda r:(-r["score"],r["source_concept"],r["target_concept"]))[:args.top_k]
        selected[method]=ranked
        csv_rows(out/(method+".csv"),ranked,["source_concept","target_concept","score","method","status","support_methods",
                                           "source_document","target_document","explanation_source","evidence_text","evidence_pdf_pages","glossary_ids",
                                           "reference_path_witness_ids","pure_semantic_pair_present"])
        graph=nx.DiGraph()
        graph.add_nodes_from(labels)
        graph.add_edges_from((r["source_concept_id"],r["target_concept_id"]) for r in ranked)
        reversed_pairs=sum(graph.has_edge(b,a) for a,b in graph.edges())//2
        summary[method]=dict(selected_pairs=len(ranked),candidate_pool=sum(r[method]>0 for r in features),
                             involved_concepts=len({x for r in ranked for x in (r["source_concept_id"],r["target_concept_id"])}),
                             reciprocal_pairs=reversed_pairs,is_dag=nx.is_directed_acyclic_graph(graph),
                             glossary_explanation_pairs=sum(r["explanation_source"]=="glossary" for r in ranked),
                             textbook_to_paper_pairs=sum(r["source_document"]=="textbook" and r["target_document"]=="paper" for r in ranked),
                             pure_semantic_pair_present=sum(r["pure_semantic_pair_present"] for r in ranked),
                             accuracy=None,precision=None,recall=None,f1=None)
    csv_rows(out/"method_comparison.csv",[dict(method=m,**stats) for m,stats in summary.items()],
             ["method",*next(iter(summary.values())).keys()])
    overlaps=[]
    for a,b in itertools.combinations(methods,2):
        left={(r["source_concept_id"],r["target_concept_id"]) for r in selected[a]}
        right={(r["source_concept_id"],r["target_concept_id"]) for r in selected[b]}
        overlaps.append(dict(method_a=a,method_b=b,shared_pairs=len(left&right),jaccard=len(left&right)/len(left|right) if left|right else 0))
    csv_rows(out/"method_overlap.csv",overlaps,["method_a","method_b","shared_pairs","jaccard"])
    if args.paper_seeds:
        goal_rows=[]
        paper_ids=[c["concept_id"] for c in concepts if c.get("source_type")=="paper"]
        for method in methods:
            for target in paper_ids:
                candidates=sorted((r for r in features if r["source_document"]=="textbook" and r["target_concept_id"]==target and r[method]>0),
                                  key=lambda r:(-r[method],r["source_concept"]))[:3]
                goal_rows.extend(dict(r,method=method,score=r[method],selection="top3_per_paper_goal_not_global_top20") for r in candidates)
        csv_rows(out/"goal_conditioned_candidates.csv",goal_rows,["method","source_concept","target_concept","score","selection",
                                                                 "evidence_text","reference_path_witness_ids"])
        primary=[r for r in goal_rows if r["method"]=="hybrid_mean"]
        source_ids=sorted({r["source_concept_id"] for r in primary},key=lambda k:labels[k]["label"])
        pos={k:(0,1-i/max(1,len(source_ids)-1)) for i,k in enumerate(source_ids)}
        pos.update({k:(1,1-i/max(1,len(paper_ids)-1)) for i,k in enumerate(paper_ids)})
        graph=nx.DiGraph()
        graph.add_nodes_from(pos)
        graph.add_edges_from((r["source_concept_id"],r["target_concept_id"]) for r in primary)
        fig,ax=plt.subplots(figsize=(14,10),facecolor=BACKGROUND)
        ax.set_facecolor(BACKGROUND)
        nx.draw_networkx_nodes(graph,pos,ax=ax,node_size=600,node_color=["#EF8CAE" if k in paper_ids else "#4F8EDC" for k in graph])
        nx.draw_networkx_edges(graph,pos,ax=ax,arrows=True,arrowsize=20,node_size=600,alpha=.45,width=1.7)
        for cid,(x,y) in pos.items():
            ax.text(x-.06 if x==0 else x+.06,y,labels[cid]["label"],ha="right" if x==0 else "left",va="center",fontsize=13)
        ax.set_xlim(-.55,1.55)
        ax.set_ylim(-.12,1.15)
        ax.axis("off")
        ax.set_title("Goal-conditioned prerequisite hypotheses / hybrid mean",fontsize=20,pad=20)
        fig.text(.5,.03,"Up to three background candidates per paper goal. Unreviewed hypotheses, not a validated learning path.",ha="center",fontsize=11)
        fig.savefig(out/"goal_conditioned_hypotheses.png",dpi=180,facecolor=BACKGROUND)
        plt.close(fig)
    review=[]
    for a,b in sorted({(r["source_concept_id"],r["target_concept_id"]) for rs in selected.values() for r in rs}):
        feature=next(r for r in features if r["source_concept_id"]==a and r["target_concept_id"]==b)
        review.append(dict(prerequisite=labels[a]["label"],target=labels[b]["label"],evidence=feature["evidence_text"],
                           question="Which explanation of the target cannot be understood without this concept?",
                           reviewer_1="",reviewer_2="",decision="unreviewed",rationale=""))
    csv_rows(out/"preap_review_sheet.csv",review,["prerequisite","target","evidence","question","reviewer_1","reviewer_2","decision","rationale"])
    fig,axes=plt.subplots(2,3,figsize=(33,24),facecolor=BACKGROUND)
    fig.subplots_adjust(left=.03,right=.97,top=.9,bottom=.07,wspace=.12,hspace=.25)
    positions=nx.spring_layout(nx.Graph([(r["source_concept_id"],r["target_concept_id"]) for rs in selected.values() for r in rs]),seed=23,k=1.5,iterations=350)
    for ax,method in zip(axes.ravel(),methods):
        graph=nx.DiGraph()
        graph.add_nodes_from(positions)
        graph.add_edges_from((r["source_concept_id"],r["target_concept_id"]) for r in selected[method])
        ax.set_facecolor(BACKGROUND)
        nx.draw_networkx_nodes(graph,positions,ax=ax,node_color=["#EF8CAE" if labels[k].get("source_type")=="paper" else "#4F8EDC" for k in graph],node_size=520,edgecolors="#273240")
        nx.draw_networkx_edges(graph,positions,ax=ax,arrows=True,arrowstyle="-|>",arrowsize=16,node_size=520,
                               edge_color="#526B76",alpha=.7,connectionstyle="arc3,rad=.05")
        ax.axis("off")
        ax.set_xlim(-1.35,1.35)
        ax.set_ylim(-1.35,1.35)
        ax.set_title(f"{method}\n{len(selected[method])} hypotheses",fontsize=17,weight="semibold",pad=15)
        place_labels(fig,ax,graph,positions,labels)
    fig.suptitle("Prerequisite hypotheses / same concepts and evidence / not ground truth",fontsize=24,weight="semibold")
    fig.text(.5,.025,"Blue: textbook. Pink: paper goal (not necessarily novel). Arrows: unreviewed candidates. Thin lines: label connectors.",ha="center",fontsize=13)
    for ext in ["png","svg","pdf"]:
        fig.savefig(out/("prerequisite_method_comparison."+ext),dpi=180,facecolor=BACKGROUND)
    plt.close(fig)
    dump(out/"manifest.json",dict(methods=summary,top_k=args.top_k,kg_sha256=sha256(args.kg_dir/"concept_explanations.jsonl"),
                                 pure_build=str(args.pure_build) if args.pure_build else None,
                                 paper_seeds_sha256=sha256(args.paper_seeds) if args.paper_seeds else None,
                                 pure_summary_sha256=sha256(args.pure_build/"summary.json") if args.pure_build else None,
                                 adaptations=["RefD EQUAL equation with publisher-definition graph, not Wikipedia",
                                              "Book TF-IDF uses binary concept presence in 20 concept explanations, not original study's full corpus",
                                              "Order restriction uses publisher definition/selected-context positions",
                                              "Hybrids are experimental normalized mean and two-feature consensus"],
                                 unavailable={"PREAP":"Review protocol; review sheet generated, independent human annotation not completed",
                                              "PREREQ neural model":"Requires labeled prerequisite/course data and training; no transferable biology checkpoint supplied",
                                              "burst_temporal":"Not applied: selected discontinuous scope cannot reproduce full-text temporal intervals"},
                                 gold_standard=None,evaluation="Descriptive diagnostics only; not accuracy",code_sha256=sha256(Path(__file__))))
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kg-dir",type=Path,required=True)
    p.add_argument("--catalog",type=Path,required=True)
    p.add_argument("--pure-build",type=Path)
    p.add_argument("--paper-seeds",type=Path,help="Include PURE-derived goal concepts; do not compare page order across documents")
    p.add_argument("--output-dir",type=Path,required=True)
    p.add_argument("--top-k",type=int,default=20)
    args=p.parse_args()
    analyze(args)
