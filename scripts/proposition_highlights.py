"""TextRank-style concept-overlap centrality with duplicate-aware selection."""
import math
import networkx as nx
import re
from collections import Counter


def rank_highlights(propositions, limit=30, abstract=None,figure_context=None):
    output={}
    for source in ("base","paper"):
        rows=[p for p in propositions if p["source"]==source and p.get("pdf_page")]
        if source=='paper' and (figure_context or {}).get('evidence'):rows.sort(key=lambda p:p['proposition_id'])
        concepts={p["proposition_id"]:set(p.get("concept_ids",[])) for p in rows}
        graph=nx.Graph();graph.add_nodes_from(concepts)
        for i,p in enumerate(rows):
            left=concepts[p["proposition_id"]]
            for other in rows[i+1:]:
                right=concepts[other["proposition_id"]];common=left & right
                if common:graph.add_edge(p["proposition_id"],other["proposition_id"],weight=len(common)/math.sqrt(len(left)*len(right)))
        abstract_scores={}
        if source=="paper" and abstract and abstract.get("text"):
            tokens=lambda text:Counter(re.findall(r"[a-z][a-z0-9-]{2,}",text.lower()))
            documents=[tokens(p["quote"]) for p in rows];query=tokens(abstract["text"])
            frequency=Counter(t for doc in documents for t in doc)
            idf=lambda t:math.log(1+len(rows)/(1+frequency[t]))
            q={t:n*idf(t) for t,n in query.items()};qnorm=math.sqrt(sum(v*v for v in q.values()))
            for p,doc in zip(rows,documents):
                vector={t:n*idf(t) for t,n in doc.items()};norm=math.sqrt(sum(v*v for v in vector.values()))
                abstract_scores[p["proposition_id"]]=sum(v*q.get(t,0) for t,v in vector.items())/max(1e-12,norm*qnorm)
        personal={pid:max(1e-9,abstract_scores.get(pid,0)) for pid in concepts} if abstract_scores else None
        scores=nx.pagerank(graph,weight="weight",personalization=personal) if rows else {}
        figure_scores={};text_similarity={}
        if source=='paper' and figure_context:
            from figure_importance import score_figures
            figure_scores,text_similarity=score_figures(rows,figure_context)
        has_figures=any(r['score']>0 for r in figure_scores.values())
        if abstract_scores:
            peak=max(scores.values(),default=1)
            scores={pid:(.45*abstract_scores[pid]+.35*figure_scores.get(pid,{}).get('score',0)+.2*scores[pid]/peak if has_figures else .8*abstract_scores[pid]+.2*scores[pid]/peak) for pid in scores}
        elif has_figures:
            peak=max(scores.values(),default=1)
            scores={pid:.65*figure_scores.get(pid,{}).get('score',0)+.35*scores[pid]/peak for pid in scores}
        if source=="paper":
            for p in rows:
                if p.get("section_role")=="abstract":scores[p["proposition_id"]]+=.08 if has_figures else .15
        # A distinct grounded claim must not disappear merely because concept
        # spelling prevents a centrality edge to its neighboring claim.
        atomic=any(p.get("atomicity")=="model_semantic_claim_group" for p in rows)
        connected=rows if abstract_scores or atomic or has_figures else [p for p in rows if graph.degree(p["proposition_id"])>0]
        # A single eligible claim has no graph neighbors, but is still displayable.
        if rows and not connected:connected=rows
        chosen=[];quotes=set()
        # Relevance/diversity tradeoff, not a validated measure of contribution.
        peak=max(scores.values(),default=1)
        remaining=list(connected)
        while remaining and len(chosen)<limit:
            def utility(p):
                cid=concepts[p["proposition_id"]]
                similarity=max((len(cid & concepts[q["proposition_id"]])/max(1,len(cid | concepts[q["proposition_id"]])) for q in chosen),default=0)
                if has_figures:similarity=max(similarity,max((text_similarity[p['proposition_id']][q['proposition_id']] for q in chosen),default=0))
                near_duplicate=max((text_similarity[p['proposition_id']][q['proposition_id']] for q in chosen),default=0) if has_figures else 0
                return .75*scores[p["proposition_id"]]/peak-.25*similarity-.18*max(0,near_duplicate-.7)/.3
            best=max(remaining,key=utility);remaining.remove(best)
            quote=" ".join(best["quote"].lower().split())
            if quote in quotes:continue
            quotes.add(quote);chosen.append(best)
        output[source]=[dict(proposition_id=p["proposition_id"],pdf_page=int(p["pdf_page"]),quote=p["quote"],score=scores[p["proposition_id"]],abstract_similarity=abstract_scores.get(p["proposition_id"]),figure_relevance=figure_scores.get(p['proposition_id']),importance_basis="abstract_and_figure_evidence" if has_figures else "abstract_relevance_and_personalized_pagerank" if abstract_scores else "concept_graph_centrality") for p in chosen]
    uses_figures=any(p.get('figure_relevance',{}).get('score',0)>0 for p in output['paper'] if p.get('figure_relevance'))
    return dict(sources=output,method="abstract_figure_guided_importance_mmr" if uses_figures else "abstract_guided_importance_mmr" if abstract and abstract.get("text") else "concept_overlap_pagerank_mmr",abstract=abstract or dict(status="not_provided"),figure_context=dict(status=(figure_context or {}).get('status','not_provided'),basis=(figure_context or {}).get('basis')),relevance_weight=.75,
        status="importance_estimates_not_validated_educational_importance",unconnected="allowed_with_abstract_guidance" if abstract and abstract.get("text") else "fallback_when_no_connected_candidates",
        weights=dict(abstract_relevance=.45,figure_relevance=.35,personalized_centrality=.2,abstract_sentence_bonus=.08,mmr_relevance=.75) if uses_figures and abstract and abstract.get('text') else dict(figure_relevance=.65,personalized_centrality=.35,mmr_relevance=.75) if uses_figures else dict(abstract_relevance=.8,personalized_centrality=.2,mmr_relevance=.75) if abstract and abstract.get("text") else dict(mmr_relevance=.75))


def rank_for_views(propositions, events=None, abstract=None,*,paper_path=None,figure_context=None):
    """Use one eligible paper pool and one ordering for PDF and concept map."""
    eligible=None
    if events is not None:
        plan=events.get("explanation_plan",{})
        allowed=set(plan.get("paper_event_ids",[]))
        eligible={e["proposition_id"] for e in events["events"] if e["event_id"] in allowed}
    pool=[p for p in propositions if p["source"]!="paper" or eligible is None or p["proposition_id"] in eligible]
    if figure_context is None and paper_path is not None:
        from figure_importance import extract_figure_evidence
        figure_context=extract_figure_evidence(paper_path)
    if not (abstract or {}).get('text') and (figure_context or {}).get('abstract',{}).get('text'):
        abstract=figure_context['abstract']
    if figure_context and events is not None:
        types={}
        for event in events['events']:
            types.setdefault(event['proposition_id'],set()).update(event.get('knowledge_types',[]))
        figure_context=dict(figure_context,types_by_proposition={pid:sorted(ts) for pid,ts in types.items()})
    ranking=rank_highlights(pool,limit=len(pool),abstract=abstract,figure_context=figure_context)
    ranking["candidate_pool"]="map_eligible_paper_propositions" if eligible is not None else "raw_only_no_event_analysis"
    return ranking
