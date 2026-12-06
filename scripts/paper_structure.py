"""Locate paper structure before retrieval; preserve uncertain abstract candidates."""
from collections import Counter
import re
import json
import hashlib
from pathlib import Path
import fitz
from paper_abstract import extract_abstract

OVERRIDES=Path(__file__).resolve().parents[1]/"configs/paper_structure_overrides.json"

def normalized(text):return " ".join(re.findall(r"\w+",text.casefold()))

def structure_paper(pdf,blocks):
    abstract=extract_abstract(pdf)
    overrides=OVERRIDES
    override=json.loads(overrides.read_text(encoding="utf-8")).get(hashlib.sha256(Path(pdf).read_bytes()).hexdigest(),{}) if overrides.exists() else {}
    blocks=[dict(b) for b in blocks]
    if override.get("paragraph_merges"):
        lookup={b["unit_id"]:b for b in blocks};removed=set()
        for ids in override["paragraph_merges"]:
            if not ids or any(k not in lookup or k in removed for k in ids):raise ValueError("Invalid reviewed paragraph merge")
            parts=[lookup[k] for k in ids]
            if len({p["page_1_based"] for p in parts})!=1:raise ValueError("Reviewed merge crosses PDF pages")
            parts[0].update(text=" ".join(p["text"] for p in parts),block_ids=[k for p in parts for k in p["block_ids"]],
                            source_unit_ids=ids,structure_adjustment="reviewed_same_page_paragraph_reconstruction")
            removed.update(ids[1:])
        blocks=[b for b in blocks if b["unit_id"] not in removed]
    verified=next((b for b in blocks if b["unit_id"]==override.get("abstract_unit_id")),None)
    if verified:
        abstract=dict(text=verified["text"],page=verified["page_1_based"],status=override.get("abstract_status","user_verified_abstract"),basis=override["basis"])
    with fitz.open(pdf) as doc:
        toc=doc.get_toc()
        layout={};body_sizes=Counter();first=[]
        for page_no,page in enumerate(doc,1):
            for block in page.get_text("dict")["blocks"]:
                if block["type"]!=0:continue
                spans=[s for line in block["lines"] for s in line["spans"]]
                text=" ".join(s["text"] for s in spans)
                size=max((s["size"] for s in spans),default=0)
                row=dict(text=text,page=page_no,bbox=list(block["bbox"]),size=size,
                         bold=any("bold" in s["font"].lower() for s in spans))
                layout[(page_no,block["number"])]=row
                if len(text.split())>=35:
                    for s in spans:body_sizes[round(s["size"],1)]+=len(s["text"])
                if page_no==1:first.append(row)
        body=body_sizes.most_common(1)[0][0] if body_sizes else 10
        title=(override.get("title") or doc.metadata.get("title") or "").strip()
        if not title or title.casefold() in {"untitled","article"}:
            titles=[r for r in first if 3<=len(r["text"].split())<=45 and r["size"]>=body*1.15 and r["bbox"][1]<250]
            title=max(titles,key=lambda r:r["size"])["text"] if titles else ""
        if not abstract.get("text"):
            prose=[r for r in first if 60<=len(r["text"].split())<=600]
            widths=sorted(r["bbox"][2]-r["bbox"][0] for r in prose)
            median=widths[len(widths)//2] if widths else 0
            candidates=[r for r in prose if r["bbox"][2]-r["bbox"][0]>=median*1.2 and r["size"]>body*1.04]
            if candidates:
                r=min(candidates,key=lambda r:r["bbox"][1])
                abstract=dict(text=r["text"],page=1,bbox=r["bbox"],status="layout_abstract_candidate_not_verified",basis="wide_larger_type_first_page_block")
        headings=[];annotated=[];path=[];in_references=False
        toc_titles={normalized(t):level for level,t,_ in toc if normalized(t)!=normalized(title)}
        for block in blocks:
            row=layout.get((block["page_1_based"],block["block_ids"][0]),{})
            text=block["text"];n=normalized(text);words=len(text.split())
            is_title=n==normalized(title) or (normalized(title) and normalized(title) in n and words<=50)
            is_abstract=False
            if abstract.get("text") and block["page_1_based"]==abstract.get("page"):
                a=set(normalized(abstract["text"]).split());b=set(n.split())
                is_abstract=words>=20 and len(a&b)/max(1,len(b))>=.85 and len(a&b)/max(1,len(a))>=.4
            numbered_heading=bool(re.fullmatch(r"[IVX]+\.\s+[A-Z][A-Z\s–—-]+",text.strip()))
            uppercase_heading=words<=8 and text.isupper() and row.get("bold") and row.get("size",0)>=body*.98
            reference_heading=n in {"references","references and notes","bibliography"}
            explicit_role=override.get("unit_roles",{}).get(block["unit_id"])
            if explicit_role in {"metadata","caption","references"}:
                annotated.append(dict(block,section_role=explicit_role,heading_path=list(path),abstract_basis=None,
                                      structure_adjustment="source_PDF_reviewed_role"))
                continue
            is_heading=not is_title and not is_abstract and (n in toc_titles or numbered_heading or uppercase_heading or reference_heading or (1<=words<=18 and row.get("bold") and row.get("size",0)>=body*1.06))
            if re.match(r"^(?:\[1\]\s|References(?: and Notes)?\s+1\.)",text):in_references=True
            role="body"
            if is_title:role="title"
            elif is_abstract:role="abstract"
            elif is_heading:
                role="heading";level=toc_titles.get(n,2)
                path=path[:max(0,level-2)]+[text]
                headings.append(dict(title=text,level=level,page=block["page_1_based"],unit_id=block["unit_id"]))
                in_references=reference_heading or in_references
            elif explicit_role:role=explicit_role
            elif in_references:role="references"
            elif re.match(r"^(?:fig(?:ure)?\.?|table)\s*\d",text,re.I):role="caption"
            elif words<12:role="metadata"
            annotated.append(dict(block,section_role=role,heading_path=list(path),
                abstract_basis=abstract.get("basis") if is_abstract else None))
    return dict(title=title,abstract=abstract,headings=headings,paragraphs=annotated,
                limitations=["PDF blocks are paragraph candidates; cross-page/column reconstruction is not guaranteed.","Layout-only abstracts are candidates, not publisher-verified boundaries."])
