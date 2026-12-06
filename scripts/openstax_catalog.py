"""Publisher-linked OpenStax index adapter, retaining exact PDF provenance."""
import json
import re
from pathlib import Path
import fitz
from kg_bundle import digest, write_json
from retrieve_textbook_by_index import identifier, key
from retrieve_textbook_scope import clean_text, write_jsonl


def lines(page):
    return [line for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]
            if block["type"] == 0 for line in block["lines"] if line["dir"] == (1.0, 0.0)]


def linked_index(document, start):
    entries=[]
    for number in range(start, len(document)+1):
        page=document[number-1]
        links=[link for link in page.get_links() if link["kind"]==fitz.LINK_GOTO and link.get("page",-1)>=0]
        if not links:continue
        ordered=sorted(lines(page),key=lambda line:(int((line["bbox"][0]-60)//160),line["bbox"][1],line["bbox"][0]))
        pending=[];previous=None
        for line in ordered:
            rect=fitz.Rect(line["bbox"])
            text=clean_text("".join(s["text"] for s in line["spans"]))
            column=int((rect.x0-60)//160)
            if column!=previous:pending=[]
            previous=column
            if rect.y0<100 or rect.y1>page.rect.height-40 or re.fullmatch("[A-Z]",text):continue
            hits=sorted([link for link in links if rect.intersects(link["from"])],key=lambda link:link["from"].x0)
            if not hits:
                pending.append(text)
                continue
            combined=" ".join(pending+[text]);pending=[]
            label=re.sub(r"\s+[\d,\s]+$","",combined).strip()
            if not label or not re.search("[A-Za-z]",label):continue
            refs=[]
            for link in hits:
                printed=page.get_textbox(link["from"]).strip()
                if not printed.isdigit():continue
                refs.append(dict(printed_page=int(printed),pdf_page=link["page"]+1,kind="text",defined_here=False,
                                 mapping_status="publisher_pdf_internal_link"))
            if refs:entries.append(dict(entry_id=f"index_{len(entries)+1:06d}",label=label,parent_label=None,
                references=refs,cross_references=[],source_pdf_page=number,source_column=column,source_bbox=list(rect),raw_text=combined))
    if not entries:raise ValueError("No publisher-linked index entries extracted")
    return entries


def key_terms(document,toc):
    result=[]
    for i,(level,title,start) in enumerate(toc):
        if title not in {"Key Terms","Chapter Review"}:continue
        stop=min((r[2]-1 for r in toc[i+1:] if r[2]>start),default=start)
        active=title=="Key Terms";current=None
        for number in range(start,min(stop,start+5)+1):
            for line in lines(document[number-1]):
                rect=fitz.Rect(line["bbox"])
                text=clean_text("".join(s["text"] for s in line["spans"]))
                if text.casefold()=="key terms":active=True;continue
                if text.casefold() in {"summary","key equations","conceptual questions","review questions"}:
                    active=False;current=None
                if not active or rect.y1>document[number-1].rect.height-40:continue
                spans=line["spans"];leading=[]
                for span in spans:
                    if "Bold" not in span["font"]:break
                    leading.append(span["text"])
                tail=clean_text("".join(s["text"] for s in spans[len(leading):]))
                label=clean_text("".join(leading))
                if label and tail:
                    current=dict(glossary_id=f"glossary_{len(result)+1:06d}",label=label,definition=tail,
                                 source_pdf_page=number,source_column=0,source_bbox=list(rect),origin="publisher_key_terms")
                    result.append(current)
                elif current and not leading:current["definition"]+=" "+text
    return result


def build(pdf,out):
    pdf,out=Path(pdf).resolve(),Path(out)
    if (out/"catalog_manifest.json").exists():
        saved=json.loads((out/"catalog_manifest.json").read_text(encoding="utf-8"))
        if saved["pdf_sha256"]!=digest(pdf):raise ValueError("Catalog PDF mismatch")
        return saved
    out.mkdir(parents=True,exist_ok=True)
    with fitz.open(pdf) as document:
        toc=document.get_toc();starts=[r[2] for r in toc if r[1].strip().casefold()=="index"]
        if len(starts)!=1:raise ValueError("Expected one publisher Index bookmark")
        entries=linked_index(document,starts[0]);glossaries=key_terms(document,toc)
        concepts={}
        def concept(label):
            return concepts.setdefault(key(label),dict(concept_id=identifier(label),label=label,index_entry_ids=[],
                references=[],glossary_ids=[],definitions=[],index_cross_references=[]))
        for row in entries:
            item=concept(row["label"]);item["index_entry_ids"].append(row["entry_id"])
            item["references"].extend(dict(ref,source_entry_id=row["entry_id"]) for ref in row["references"])
        for row in glossaries:
            item=concept(row["label"]);item["glossary_ids"].append(row["glossary_id"]);item["definitions"].append(row["definition"])
        outline=[];stack={}
        for level,title,start in toc:
            if not 1<start<starts[0] or title.endswith(".pdf"):continue
            row=dict(section_id=f"section_{len(outline)+1:05d}",level=level,title=title,start_pdf_page=start,parent_section_id=stack.get(level-1))
            outline.append(row);stack[level]=row["section_id"];stack={k:v for k,v in stack.items() if k<=level}
        for i,row in enumerate(outline):
            row["end_pdf_page"]=min((r["start_pdf_page"]-1 for r in outline[i+1:] if r["level"]<=row["level"] and r["start_pdf_page"]>row["start_pdf_page"]),default=starts[0]-1)
        mapping={}
        for row in entries:
            for ref in row["references"]:
                values=mapping.setdefault(str(ref["printed_page"]),[])
                if ref["pdf_page"] not in values:values.append(ref["pdf_page"])
        for name,values in (("index_entries",entries),("glossary_entries",glossaries),("concept_dictionary",list(concepts.values())),("outline_sections",outline),("unresolved_page_references",[])):
            write_jsonl(out/(name+".jsonl"),values)
        write_json(out/"printed_page_map.json",mapping)
        manifest=dict(pdf=str(pdf),pdf_sha256=digest(pdf),regions=dict(index=[starts[0],len(document)]),index_entries=len(entries),
            glossary_entries=len(glossaries),dictionary_concepts=len(concepts),outline_sections=len(outline),
            page_references=sum(len(r["references"]) for r in entries),mapped_page_references=sum(len(r["references"]) for r in entries),
            parser="OpenStax publisher internal index links + explicit Key Terms; candidates, not gold annotations",code_sha256=digest(Path(__file__)))
        write_json(out/"catalog_manifest.json",manifest)
        return manifest
