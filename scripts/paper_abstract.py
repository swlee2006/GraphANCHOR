"""Locate an abstract with explicit boundaries or a disclosed layout candidate."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re
import unicodedata
import fitz


@lru_cache(maxsize=24)
def _extract(path,mtime):
    with fitz.open(path) as doc:
        for number in range(min(2,len(doc))):
            page_text = doc[number].get_text(flags=fitz.TEXT_DEHYPHENATE)
            heading = re.search(r"(?im)^\s*(abstract|summary)\s*$", page_text)
            if heading:
                tail = page_text[heading.end():]
                boundary = re.search(r"(?im)^\s*(?:introduction|background|keywords|index terms)\s*[:.]?\s*$", tail)
                if boundary:
                    text = unicodedata.normalize("NFKC", " ".join(tail[:boundary.start()].split()))
                    if 30 <= len(text.split()) <= 600:
                        return dict(text=text,page=number+1,basis="explicit_"+heading.group(1).lower()+"_section",
                                    status="located_abstract")
            blocks=[b for b in doc[number].get_text("dict")["blocks"] if b["type"]==0]
            records=[]
            for b in blocks:
                spans=[s for line in b["lines"] for s in line["spans"]]
                text=" ".join(s["text"] for s in spans)
                records.append(dict(text=text,box=b["bbox"],size=max((s["size"] for s in spans),default=0),font=Counter({}).most_common()))
                records[-1]["font"]=Counter({font:sum(len(s["text"]) for s in spans if s["font"]==font) for font in {s["font"] for s in spans}}).most_common(1)[0][0] if spans else ""
            for i,r in enumerate(records):
                match=re.match(r"^\s*abstract\b\s*[:.\-–—]?\s*",r["text"],re.I)
                if match:
                    text=r["text"][match.end():]
                    if len(text.split())<30:
                        for other in records[i+1:]:
                            if re.match(r"^(?:\d+\.?\s*)?(?:introduction|keywords|index terms)\b",other["text"],re.I):break
                            text+=" "+other["text"]
                            if len(text.split())>=80:break
                    text=re.split(r"\b(?:Keywords|Index terms)\s*:",text,flags=re.I)[0]
                    if len(text.split())>=30:return dict(text=text,page=number+1,basis="explicit_abstract_heading",status="located_abstract",bbox=list(r["box"]))
            prose=[r for r in records if len(r["text"].split())>=60]
            if len(prose)>=3:
                widths=sorted(r["box"][2]-r["box"][0] for r in prose);median=widths[len(widths)//2]
                bodyfont=Counter(r["font"] for r in prose).most_common(1)[0][0]
                bodysize=Counter(round(r["size"],1) for r in prose).most_common(1)[0][0]
                candidates=[r for r in prose if r["box"][2]-r["box"][0]>=1.2*median and (r["font"]!=bodyfont or abs(r["size"]-bodysize)>bodysize*.04) and len(r["text"].split())<=450]
                if candidates:
                    r=min(candidates,key=lambda r:r["box"][1]);text=re.sub(r"\s+[A-Z]$","",r["text"])
                    return dict(text=text,page=number+1,basis="wide_distinct_font_summary_block",status="layout_abstract_candidate_not_verified",bbox=list(r["box"]))
    return dict(text="",basis="abstract_not_located",status="unavailable")


def extract_abstract(path):
    path=Path(path)
    return _extract(str(path.resolve()),path.stat().st_mtime_ns)
