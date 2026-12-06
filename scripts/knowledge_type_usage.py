"""Source-preserving UI catalog over D assertions, not new model inference."""
from collections import Counter,defaultdict
import re
import unicodedata
from concept_event_projection import core_ids
from knowledge_scopes import resolved_scopes


def mentions(events, concepts):
    """Attach only D role-bound source spans; never global keyword guessing."""
    rows={}
    for event in events:
        quote=event["quote"]
        for arg in event.get("arguments",[]):
            start,end=arg.get("start"),arg.get("end")
            if (arg["role"].startswith("ARGM") or type(start) is not int or type(end) is not int
                    or not 0<=start<end<=len(quote) or quote[start:end]!=arg.get("text")):
                continue
            text=quote[start:end]
            pieces=[unicodedata.normalize("NFKC",c).casefold() for c in text]
            normalized="".join(pieces)
            offsets=[i for i,piece in enumerate(pieces) for _ in piece]
            for cid in arg.get("concept_ids",[]):
                label=concepts.get(cid,{}).get("label","")
                needle=unicodedata.normalize("NFKC",label).casefold()
                found=False
                if needle.strip():
                    pattern=r"(?<!\w)"+r"\s+".join(re.escape(s) for s in needle.split())+r"(?!\w)"
                    for match in re.finditer(pattern,normalized):
                        a,b=start+offsets[match.start()],start+offsets[match.end()-1]+1
                        rows[(a,b,cid)]=dict(start=a,end=b,concept_id=cid,label=label,
                            text=quote[a:b],basis="D_role_bound_surface",event_id=event["event_id"])
                        found=True
                binding=arg.get("context_resolution") or {}
                if not found and binding.get("status")=="resolved" and len(arg.get("concept_ids",[]))==1:
                    rows[(start,end,cid)]=dict(start=start,end=end,concept_id=cid,label=label,
                        text=text,basis="resolved_reference_candidate",event_id=event["event_id"])
    # Prefer complete, specific phrases over overlapping shorter mentions.
    selected=[]
    for row in sorted(rows.values(),key=lambda r:(-(r["end"]-r["start"]),r["start"],r["concept_id"])):
        if not any(row["start"]<r["end"] and r["start"]<row["end"] for r in selected):selected.append(row)
    return sorted(selected,key=lambda r:r["start"])


def catalog(result, goal_ids=()):
    concepts={c["concept_id"]:c for c in result.get("concepts",[])}
    groups=defaultdict(list)
    for event in result["events"]:
        if not event.get("reporting_event") and not event.get("diagnostics"):
            groups[event["proposition_id"]].append(event)
    units=[]
    for pid,events in groups.items():
        first=events[0]
        frames=[dict(event_id=e["event_id"],predicate=e["predicate"]["text"],
            type_scopes=resolved_scopes(e),
            types=e.get("knowledge_types",[]),typing_status=e.get("typing_status","not_analyzed"),
            concept_ids=sorted(core_ids(e)),definition_concept_id=e.get("definition_concept_id"),
            typing_basis=e.get("typing_basis","legacy_untyped")) for e in events]
        units.append(dict(id=pid,source=first["source"],quote=first["quote"],pdf_page=first.get("pdf_page"),
            section_role=first.get("section_role","unknown"),heading_path=first.get("heading_path",[]),abstract_basis=first.get("abstract_basis"),
            mentions=mentions(events,concepts),mention_offset_unit="unicode_codepoint",
            event_ids=[e["event_id"] for e in events],frames=frames,
            concept_ids=sorted(set().union(*(core_ids(e) for e in events))),
            types=sorted({t for frame in frames for t in frame["types"]}),
            primary=pid in goal_ids))
    return dict(units=units,concept_labels={cid:c["label"] for cid,c in concepts.items()},
        counts=dict(Counter(t for u in units for t in u["types"])),
        event_typing=dict(Counter(e.get("typing_status","not_analyzed") for e in result["events"])),
        note="D model type candidates; publisher glossary retained separately; absence is not missing knowledge")
