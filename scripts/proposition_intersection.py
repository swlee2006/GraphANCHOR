"""Shared concept/role structures, never a semantic equivalence verdict."""
from collections import defaultdict

from concept_event_projection import core_ids
from kg_bundle import uid, norm


def roles(event):
    result=defaultdict(set)
    for argument in event["arguments"]:
        if not argument["role"].startswith("ARGM"):
            result[argument["role"]].update(argument["concept_ids"])
    return result


def modifiers(event):
    return sorted((a["role"],norm(a["text"])) for a in event["arguments"] if a["role"].startswith("ARGM"))


def find_intersections(result,catalogs):
    events={e["event_id"]:e for e in result["events"]}
    concepts={c["concept_id"]:c for c in result["concepts"]}
    owners={eid:sentence for source in catalogs.values() for sentence in source for eid in sentence["member_event_ids"]}
    base_index=defaultdict(set)
    for sentence in catalogs["base"]:
        for eid in sentence["member_event_ids"]:
            for cid in core_ids(events[eid]):base_index[cid].add(eid)
    pairs={}
    for sentence in catalogs["paper"]:
        for pid in sentence["member_event_ids"]:
            p=events[pid];pids=core_ids(p);candidate_ids=set()
            for cid in pids:candidate_ids.update(base_index[cid])
            for bid in sorted(candidate_ids):
                b=events[bid];shared=sorted(pids & core_ids(b))
                if len(shared)<2:continue
                pr,br=roles(p),roles(b)
                bindings={role:sorted(pr[role]&br[role]) for role in sorted(pr.keys()&br.keys()) if pr[role]&br[role]}
                same_predicate=norm(p["predicate"]["lemma"])==norm(b["predicate"]["lemma"])
                same_modifiers=modifiers(p)==modifiers(b)
                # Two matching concepts inside one argument are not two
                # matching participant roles or a shared binary claim.
                structural=same_predicate and len(bindings)>=2
                kind="shared_role_structure_candidate" if structural and same_modifiers else "shared_structure_different_modifiers" if structural else "shared_concepts_only"
                item=dict(paper_event_id=pid,base_event_id=bid,
                    shared_concept_ids=shared,shared_role_bindings=bindings,
                    same_predicate=same_predicate,same_modifiers=same_modifiers,kind=kind,
                    paper_modifiers=modifiers(p),base_modifiers=modifiers(b))
                key=(sentence["proposition_id"],owners[bid]["proposition_id"])
                pairs.setdefault(key,[]).append(item)
    output=[]
    for (pp,bp),items in pairs.items():
        items.sort(key=lambda x:(x["kind"]!="shared_role_structure_candidate",not x["same_predicate"],-len(x["shared_role_bindings"]),-len(x["shared_concept_ids"]),x["paper_event_id"],x["base_event_id"]))
        item=items[0];p,b=owners[item["paper_event_id"]],owners[item["base_event_id"]]
        output.append(dict(item,intersection_id=uid("proposition_intersection",pp,bp),
            paper_proposition_id=pp,base_proposition_id=bp,paper_quote=p["quote"],base_quote=b["quote"],
            paper_page=p["pdf_page"],base_page=b["pdf_page"],
            shared_concepts=[dict(concept_id=cid,label=concepts[cid]["label"]) for cid in item["shared_concept_ids"]],
            matches=items,map_target_event_id=p["event_id"] if p["can_open_map"] else None,
            semantic_equivalence="not_verified"))
    return sorted(output,key=lambda x:(x["kind"]!="shared_role_structure_candidate",not x["same_predicate"],-len(x["shared_role_bindings"]),-len(x["shared_concept_ids"]),x["intersection_id"]))
