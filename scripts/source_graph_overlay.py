"""Source graph union with exact role-frame identity, not semantic equivalence."""
import json
from collections import defaultdict
from concept_event_projection import core_ids, predicate_label
from kg_bundle import uid


def graph_overlay(result, catalogs):
    events={e["event_id"]:e for e in result["events"]}
    concepts={c["concept_id"]:c for c in result["concepts"]}
    nodes={};edges={};frames={};concept_sources=defaultdict(set)
    for source,catalog in catalogs.items():
        for sentence in catalog:
            for eid in sentence["member_event_ids"]:
                event=events[eid]
                roles=sorted((a["role"],tuple(sorted(a["concept_ids"]))) for a in event["arguments"] if not a["role"].startswith("ARGM"))
                modifiers=sorted((a["role"]," ".join(a["text"].lower().split())) for a in event["arguments"] if a["role"].startswith("ARGM"))
                signature=json.dumps([event["predicate"]["text"].lower(),roles,modifiers],ensure_ascii=True)
                fid=uid("overlay_frame",signature)
                frame=frames.setdefault(fid,dict(id=fid,label=predicate_label(event),kind="event",sources=set(),evidence=[]))
                frame["sources"].add(source)
                frame["evidence"].append(dict(event_id=eid,proposition_id=sentence["proposition_id"],source=source,pdf_page=sentence["pdf_page"],quote=sentence["quote"]))
                for cid in core_ids(event): concept_sources[cid].add(source)
                for argument in event["arguments"]:
                    if argument["role"].startswith("ARGM"): continue
                    for cid in argument["concept_ids"]:
                        incoming=argument["role"] in {"ARG0","DEFINED"}
                        start,end=(cid,fid) if incoming else (fid,cid)
                        key=uid("overlay_role",fid,cid,argument["role"])
                        edge=edges.setdefault(key,dict(id=key,source=start,target=end,kind="argument",role=argument["role"],label=argument["role"],frame_id=fid,sources=set()))
                        edge["sources"].add(source)
    for cid,sources in concept_sources.items():
        nodes[cid]=dict(id=cid,label=concepts.get(cid,{}).get("label",cid),kind="concept",sources=sorted(sources))
    for frame in frames.values():frame["sources"]=sorted(frame["sources"]);nodes[frame["id"]]=frame
    for edge in edges.values():edge["sources"]=sorted(edge["sources"])
    return dict(nodes=list(nodes.values()),edges=list(edges.values()),
        counts=dict(shared_nodes=sum(len(s)==2 for s in concept_sources.values()),
            shared_frames=sum(len(f["sources"])==2 for f in frames.values()),
            shared_edges=sum(len(e["sources"])==2 for e in edges.values()),
            base_edges=sum("base" in e["sources"] for e in edges.values()),
            paper_edges=sum("paper" in e["sources"] for e in edges.values())),
        equivalence="exact_predicate_role_concept_modifier_structure_not_verified_semantics")
