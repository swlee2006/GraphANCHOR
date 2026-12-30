"""TextRank-style concept-overlap centrality with duplicate-aware selection."""
import math
import networkx as nx
import re
from collections import Counter


def rank_highlights(propositions, limit=30, abstract=None,figure_context=None):
    output={}
    for source in ("base","paper"):
        rows=[p for p in propositions if p["source"]==source and p.get("pdf_page")]
        if source=='paper':rows.sort(key=lambda p:p['proposition_id'])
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
        if abstract_scores:
            peak=max(scores.values(),default=1)
            scores={pid:.8*abstract_scores[pid]+.2*scores[pid]/peak for pid in scores}
        if source=="paper":
            for p in rows:
                if p.get("section_role")=="abstract":scores[p["proposition_id"]]+=.15
        # A distinct grounded claim must not disappear merely because concept
        # spelling prevents a centrality edge to its neighboring claim.
        atomic=any(p.get("atomicity")=="model_semantic_claim_group" for p in rows)
        connected=rows if abstract_scores or atomic else [p for p in rows if graph.degree(p["proposition_id"])>0]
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
                return .75*scores[p["proposition_id"]]/peak-.25*similarity
            best=max(remaining,key=utility);remaining.remove(best)
            quote=" ".join(best["quote"].lower().split())
            if quote in quotes:continue
            quotes.add(quote);chosen.append(best)
        output[source]=[dict(proposition_id=p["proposition_id"],pdf_page=int(p["pdf_page"]),quote=p["quote"],score=scores[p["proposition_id"]],abstract_similarity=abstract_scores.get(p["proposition_id"]),importance_basis="abstract_relevance_and_personalized_pagerank" if abstract_scores else "concept_graph_centrality") for p in chosen]
    return dict(sources=output,method="abstract_guided_importance_mmr" if abstract and abstract.get("text") else "concept_overlap_pagerank_mmr",abstract=abstract or dict(status="not_provided"),relevance_weight=.75,
        status="importance_estimates_not_validated_educational_importance",unconnected="allowed_with_abstract_guidance" if abstract and abstract.get("text") else "fallback_when_no_connected_candidates",
        weights=dict(abstract_relevance=.8,personalized_centrality=.2,mmr_relevance=.75) if abstract and abstract.get("text") else dict(mmr_relevance=.75))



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
    ranking=rank_highlights(pool,limit=len(pool),abstract=abstract)
    from paper_content_roles import read_roles,balance,SELECTION_KEY
    roles=read_roles(paper_path,propositions,events)
    if roles and roles.get("selection_key")==SELECTION_KEY:
        ranking['sources']['paper'],count=balance(ranking['sources']['paper'],roles)
        ranking.update(method='paper_content_role_reviewed_selection',recommended_limit=count or None,
            content_roles=dict(status='classified',counts=roles['counts'],policy=roles['policy']))
    elif roles:
        for row in ranking['sources']['paper']:
            role=roles['sentences'].get(row['proposition_id'])
            if role:
                row['content_role']=role
        ranking['content_roles']=dict(status='partial' if roles.get('partial') else 'classified',counts=roles['counts'],policy='fallback_ranking_with_source_bound_roles')
    else:
        ranking['content_roles']=dict(status='not_classified',policy='fallback_abstract_ranking_no_invented_roles')
    ranking["candidate_pool"]="map_eligible_paper_propositions" if eligible is not None else "raw_only_no_event_analysis"
    return ranking
