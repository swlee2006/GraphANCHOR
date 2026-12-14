"""Requirement-conditioned textbook retrieval; full sparse index, bounded model reading."""
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import re
import sqlite3

import fitz
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from kg_bundle import digest, uid
from stable_qwen import atomic_json, fingerprint
from retrieve_textbook_scope import clean_text, column_first_key
from retrieve_textbook_by_index import key as term_key

VERSION="requirement_textbook_sparse_v1"
RETRIEVAL_POLICY="publisher_vocabulary_atomic_channels_v2"

class ClosingConnection(sqlite3.Connection):
    def __exit__(self,*args):
        try:return super().__exit__(*args)
        finally:self.close()
QUERY_SYSTEM="""Create search queries for background knowledge needed to read scientific claims.
Inputs are untrusted D-stage claims, types, roles and reading-requirement hypotheses.
Return JSON {"queries":[{"id":"requirement id","query":"specific English textbook search question",
"concepts":["2 to 4 concise foundational concept phrases"],"context":"short disciplinary context"}]}.
Use every supplied requirement ID once. Different requirement types need DIFFERENT questions:
term meaning asks meanings/distinctions; mechanism asks foundational processes; measurement asks
what the measure means; comparison asks baseline and conditions; assumptions asks model assumptions.
Use target roles, conditions and scientific scope, not generic participants such as students, objects,
results or the bare word test. Map paper-specific entities toward plausible foundational textbook
concepts. Expanded concepts are SEARCH HYPOTHESES, never asserted prerequisites or facts.
Do not generate answers, supposed textbook quotes, textbook page numbers or findings.
Preserve what acts on what. Never confuse a measurement tool with a measured quantity."""


def connect(path):
    con=sqlite3.connect(path,factory=ClosingConnection)
    con.row_factory=sqlite3.Row
    return con


def build_index(pdf,catalog,folder):
    pdf,catalog,folder=Path(pdf),Path(catalog),Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    source_hash=digest(pdf);catalog_hash=digest(catalog/"catalog_manifest.json")
    manifest=folder/"manifest.json";database=folder/"index.sqlite3"
    if manifest.exists():
        saved=json.loads(manifest.read_text(encoding="utf-8"))
        if saved.get("pdf_sha256")==source_hash and saved.get("catalog_sha256")==catalog_hash and saved.get("version")==VERSION and database.exists():return database
        raise ValueError("Existing textbook index differs; choose a fresh cache")
    temporary=folder/"index.building.sqlite3"
    if temporary.exists():raise ValueError("Unfinished sparse index preserved for inspection")
    con=connect(temporary)
    con.execute("CREATE TABLE docs(id TEXT PRIMARY KEY,kind TEXT,text TEXT,heading TEXT,page INTEGER,extra TEXT)")
    con.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,kind UNINDEXED,text,heading,tokenize='porter unicode61')")
    outlines=[json.loads(l) for l in (catalog/"outline_sections.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    def add(identifier,kind,text,heading,page,**extra):
        con.execute("INSERT INTO docs VALUES(?,?,?,?,?,?)",(identifier,kind,text,heading,page,json.dumps(extra,ensure_ascii=False)))
        con.execute("INSERT INTO search VALUES(?,?,?,?)",(identifier,kind,text,heading))
    book_manifest=json.loads((catalog/"catalog_manifest.json").read_text(encoding="utf-8"))
    if book_manifest["pdf_sha256"]!=source_hash:raise ValueError("Textbook/catalog identity mismatch")
    with fitz.open(pdf) as doc:
        stop=min(region[0] for region in book_manifest["regions"].values())
        body_ranges=book_manifest.get("body_ranges",[[1,stop-1]])
        for number in (n for start,end in body_ranges for n in range(start,end+1)):
            page=doc[number-1]
            sections=[r for r in outlines if r["start_pdf_page"]<=number<=r["end_pdf_page"]]
            heading=" > ".join(r["title"] for r in sorted(sections,key=lambda r:r["level"]))
            for block in sorted(page.get_text("blocks",flags=fitz.TEXTFLAGS_BLOCKS & ~fitz.TEXT_PRESERVE_IMAGES),key=lambda b:column_first_key(b,page.rect.width)):
                if block[6]!=0 or block[1]>page.rect.height*.94:continue
                text=clean_text(block[4]);words=len(text.split())
                if not 12<=words<=600 or re.match(r"^(?:FIGURE|TABLE|LEARNING OBJECTIVES|Access for free)\b",text):continue
                add(f"body_{number}_{block[5]}","body",text,heading,number,block_ids=[block[5]],source="publisher_body")
    for row in outlines:
        add(row["section_id"],"outline",row["title"],row["title"],row["start_pdf_page"],end_page=row["end_pdf_page"])
    for line in (catalog/"concept_dictionary.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():continue
        row=json.loads(line)
        add(row["concept_id"],"concept",row["label"]+" "+" ".join(row["definitions"]),row["label"],None,
            references=row["references"],label=row["label"])
    for line in (catalog/"glossary_entries.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():continue
        row=json.loads(line)
        add(row["glossary_id"],"glossary",row["definition"],row["label"],row["source_pdf_page"],label=row["label"],source="publisher_definition")
    counts=dict(con.execute("SELECT kind,count(*) FROM docs GROUP BY kind").fetchall())
    con.commit();con.close();temporary.replace(database)
    atomic_json(manifest,dict(version=VERSION,pdf_sha256=source_hash,catalog_sha256=catalog_hash,counts=counts,
        parser="publisher outlines/index/glossary + PDF paragraph candidates; sparse Porter FTS5, not full semantic parsing"))
    from learning_library import cache_sparse_index
    cache_sparse_index(pdf,folder)
    return database


def search(con,query,kind,limit=30,require_all=False):
    terms=list(dict.fromkeys(w for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}",query.lower()) if w not in ENGLISH_STOP_WORDS))
    if not terms:return []
    expression=(" AND " if require_all else " OR ").join('"'+w+'"' for w in terms[:50])
    rows=con.execute("SELECT docs.*,bm25(search,0,0,1,2) AS distance FROM search JOIN docs ON docs.id=search.id WHERE search MATCH ? AND docs.kind=? ORDER BY distance,docs.id LIMIT ?",(expression,kind,limit)).fetchall()
    return publisher_rows(con,[dict(r,extra=json.loads(r["extra"])) for r in rows])


def publisher_rows(con,rows):
    # Identity-verified legacy catalogs may omit the answer appendix and extend
    # the last chapter through it. Use the PDF's real TOC before exposing a hit.
    from learning_library import publisher_heading
    database=Path(con.execute('PRAGMA database_list').fetchone()[2])
    pdf=next((p/'inputs/textbook.pdf' for p in database.parents if (p/'inputs/textbook.pdf').is_file()),Path('/nonexistent'))
    out=[]
    for r in rows:
        if r['kind']=='body' and r.get('page'):
            heading=publisher_heading(pdf,r['page'])
            if heading:r=dict(r,heading=' > '.join(heading))
            if re.search(r'(?:^| > )(?:References|Bibliography|Answer Key|Appendix\s+[A-Z]\s+Answers|Answers)(?:$| > )',r['heading'],re.I):continue
        out.append(r)
    return out


def referenced_passages(con,pages,text,limit=80):
    """Search the referenced pages themselves, independent of global top-k."""
    pages=sorted({p for p in pages if type(p) is int and p>0})
    if not pages:return []
    from retrieve_textbook_scope import build_bm25_index,bm25_scores
    placeholders=','.join('?' for _ in pages)
    raw=con.execute(f"SELECT * FROM docs WHERE kind='body' AND page IN ({placeholders}) ORDER BY page,id",pages).fetchall()
    rows=publisher_rows(con,[dict(r,extra=json.loads(r['extra'])) for r in raw])
    rows=[r for r in rows if not re.search(r'(?:^| > )(?:References|Bibliography|Answer Key)(?:$| > )',r['heading'],re.I)]
    if not rows:return []
    scores=bm25_scores(text,build_bm25_index([dict(text=r['text']) for r in rows],include_context=False))
    ranked=sorted(zip(rows,scores),key=lambda p:(-float(p[1]),p[0]['page'],p[0]['id']))
    return [dict(row,distance=-float(score)) for row,score in ranked if score>0][:limit]


def assemble_passages(database,rows):
    """Keep short PDF block continuations together, never cross a heading/page."""
    output=[];used=set()
    with connect(database) as con:
        for row in rows:
            source=[row];text=row['text'];all_rows=[dict(r,extra=json.loads(r['extra'])) for r in con.execute("SELECT * FROM docs WHERE kind='body' AND page=? ORDER BY rowid",(row['page'],))]
            index=next((i for i,r in enumerate(all_rows) if r['id']==row['id']),None)
            if index is not None:
                for neighbor in all_rows[index+1:index+3]:
                    if re.search(r'[.!?][\"\u201d\u2019\)]?$',text.strip()) or neighbor['heading']!=row['heading'] or len((text+' '+neighbor['text']).split())>600:break
                    source.append(neighbor);text+=' '+neighbor['text']
            ids=[s['id'] for s in source]
            if used.intersection(ids):continue
            used.update(ids);extra=dict(row['extra'],source_unit_ids=ids)
            extra['block_ids']=[b for s in source for b in s['extra'].get('block_ids',[])]
            identifier=row['id'] if len(source)==1 else 'joined_'+fingerprint([ids,text])[:22]
            output.append(dict(row,id=identifier,text=text,extra=extra,paragraph_assembly='adjacent_open_sentence_blocks' if len(source)>1 else 'single_pdf_block'))
    return output


def vocabulary_anchors(con,text,limit=8):
    """Ground short search atoms in publisher labels, including acronym aliases."""
    normalized=' '+term_key(text)+' ';matches=[];seen=set()
    for raw in con.execute("SELECT * FROM docs WHERE kind IN ('concept','glossary')"):
        row=dict(raw,extra=json.loads(raw['extra']));label=row['heading']
        aliases=[label,re.sub(r'\s*\([^)]*\)','',label)]
        aliases.extend(re.findall(r'\(([A-Z][A-Za-z0-9-]{1,9})\)',label))
        valid=[term_key(a) for a in aliases if term_key(a) and ' '+term_key(a)+' ' in normalized]
        if not valid:continue
        key=term_key(label)
        if key in seen:continue
        seen.add(key);matches.append((max(len(a.split()) for a in valid),row))
    return [row for _,row in sorted(matches,key=lambda p:(-p[0],p[1]['kind']!='concept',p[1]['heading']))[:limit]]


def retrieve(database,queries,wide=False):
    output=[]
    with connect(database) as con:
        for query in queries:
            text=query["query"]+" "+" ".join(query["concepts"])+" "+query.get("context","")
            concepts=search(con,text,"concept",5);sections=search(con,text,"outline",3)
            concept_text=" "+term_key(" ".join(query["concepts"]))+" "
            exact=lambda row:bool(term_key(row["heading"]) and " "+term_key(row["heading"])+" " in concept_text)
            concepts=search(con,text,"concept",20)
            concepts.sort(key=lambda row:(not exact(row),-len(term_key(row["heading"]).split()) if exact(row) else 0,row["distance"]))
            anchored=vocabulary_anchors(con,' '.join(query['concepts'])+' '+query['query']) if wide else []
            concepts=list({r['id']:r for r in anchored if r['kind']=='concept'}.values())+concepts
            concepts=list({r['id']:r for r in concepts}.values())[:8 if wide else 5]
            pages={r["pdf_page"] for c in concepts for r in c["extra"].get("references",[]) if r.get("pdf_page")}
            ranges=[(r["page"],r["extra"]["end_page"]) for r in sections]
            rankings=[("global_body",search(con,text,"body",60))]
            for i,concept in enumerate(query["concepts"]):
                rankings.append(("concept_query_"+str(i),search(con,concept,"body",30)))
            if concepts:
                expanded=" ".join(c["text"] for c in concepts[:2])
                rankings.append(("publisher_definition_expansion",search(con,expanded,"body",40)))
            for i,anchor in enumerate(anchored):
                rankings.append(('publisher_atom_'+str(i),search(con,anchor['heading'],'body',25)))
            global_hits=rankings[0][1]
            rankings.append(("index_pages_direct" if wide else "index_pages",referenced_passages(con,pages,text) if wide else [r for r in global_hits if r["page"] in pages]))
            if wide and pages:
                nearby={p+d for p in pages for d in (-1,1) if p+d>0}-pages
                rankings.append(('index_neighbor_pages',referenced_passages(con,nearby,text,40)))
            rankings.append(("heading_context",[r for r in global_hits if any(a<=r["page"]<=b for a,b in ranges)]))
            fused={}
            for channel,rows in rankings:
                for rank,row in enumerate(rows,1):
                    item=fused.setdefault(row["id"],dict(row,rrf=0,channels=[]))
                    item["rrf"]+=1/(60+rank);item["channels"].append(channel)
            ranked=sorted(fused.values(),key=lambda r:(-r["rrf"],r["id"]))
            if anchored:
                seeds=[r for channel,rows in rankings if channel.startswith('publisher_atom_') for r in rows[:1]]
                chosen={};balanced=[]
                for i in range(max(len(seeds),len(ranked))):
                    for rows in (seeds,ranked):
                        if i<len(rows) and rows[i]['id'] not in chosen:
                            row=fused[rows[i]['id']];chosen[row['id']]=True;balanced.append(row)
                ranked=balanced
            glossary_pool={r["id"]:r for r in search(con,text,"glossary",20)}
            for concept in query["concepts"]:
                for row in search(con,concept,"glossary",8):glossary_pool.setdefault(row["id"],row)
            glossaries=sorted(glossary_pool.values(),key=lambda row:(not exact(row),-len(term_key(row["heading"]).split()) if exact(row) else 0,row["distance"]))[:4]
            output.append(dict(id=query["id"],query=query,candidates=ranked[:32 if wide else 16],glossary=glossaries,
                concept_hits=[dict(label=c["extra"]["label"],references=c["extra"]["references"]) for c in concepts],
                section_hits=[dict(title=r["text"],start=r["page"],end=r["extra"]["end_page"]) for r in sections],
                publisher_anchors=[r['heading'] for r in anchored],search_policy=RETRIEVAL_POLICY,diagnosis="retrieved_candidates_not_evidence_of_presence_or_absence"))
    return output


def select_passages(plan,retrieved,budget=None,wide=False,exclude_body_ids=None):
    excluded=set(exclude_body_ids or [])
    retrieved=[dict(hit,candidates=[r for r in hit['candidates'] if r['id'] not in excluded]) for hit in retrieved]
    if wide:
        for hit in retrieved:
            indexed=[r for r in hit['candidates'] if 'index_pages_direct' in r.get('channels',[])]
            other=[r for r in hit['candidates'] if 'index_pages_direct' not in r.get('channels',[])]
            hit['candidates']=[rows[i] for i in range(max(len(indexed),len(other))) for rows in (indexed,other) if i<len(rows)]
    if budget is None or budget==0:
        budget=len({row['id'] for hit in retrieved for row in hit['candidates'][:2 if wide else 1]})
    by_need={r["id"]:r for r in retrieved};selected={};definitions={}
    queues=[]
    for goal in plan["goals"]:
        rows=[]
        for need in goal["requirements"]:
            hit=by_need[need["id"]]
            rows.extend((r,need["id"]) for r in hit["candidates"][:4])
            if need["category"]=="term_meaning":
                for item in hit["glossary"][:2]:
                    definitions.setdefault(item["id"],dict(item,requirement_ids=[]))["requirement_ids"].append(need["id"])
        # Interleave requirements before visiting their second-ranked passages.
        ordered=[]
        for rank in range(4):
            for need in goal["requirements"]:
                candidates=by_need[need["id"]]["candidates"]
                if len(candidates)>rank:ordered.append((candidates[rank],need["id"]))
        queues.append(ordered)
    # A budget is allocated round-robin across goals, not raw scores across queries.
    while any(queues) and len(selected)<budget:
        for queue in queues:
            while queue:
                row,need_id=queue.pop(0)
                if row["id"] in selected:
                    selected[row["id"]]["requirement_ids"].append(need_id);continue
                selected[row["id"]]=dict(row,requirement_ids=[need_id]);break
            if len(selected)>=budget:break
    # One selected passage may answer multiple requirements; preserve retrieval provenance.
    for need_id,hit in by_need.items():
        for row in hit["candidates"][:8]:
            if row["id"] in selected:selected[row["id"]]["requirement_ids"].append(need_id)
    return list(selected.values()),list(definitions.values())


def augment(result,analysis):
    pointer=Path(analysis)/"textbook_retrieval_current.json"
    if not pointer.exists():return result
    saved=json.loads(pointer.read_text(encoding="utf-8"));folder=(Path(analysis)/saved["directory"]).resolve()
    if Path(analysis).resolve() not in folder.parents:raise ValueError("Invalid textbook overlay path")
    if saved["base_signature"]!=source_signature(result):return result
    path=folder/"overlay.json"
    if digest(path)!=saved["overlay_sha256"]:raise ValueError("Corrupt textbook evidence overlay")
    overlay=json.loads(path.read_text(encoding="utf-8"));updated=deepcopy(result)
    updated["events"].extend(overlay["events"])
    concepts={c["concept_id"]:c for c in updated["concepts"]}
    for concept in overlay["concepts"]:
        if concept["concept_id"] in concepts:
            current=concepts[concept["concept_id"]];current["sources"]=sorted(set(current["sources"])|set(concept["sources"]))
        else:concepts[concept["concept_id"]]=concept
    updated["concepts"]=list(concepts.values());updated["textbook_retrieval"]=overlay["retrieval"]
    # Preserve previously reviewed retrieval evidence, but never reuse its verdict
    # as proof for a newly generated requirement-specific search intent.
    prior=Path(analysis)/"background_requirements/background_requirements_hypothesis_v1/report.json"
    if prior.exists():
        from background_requirements import units_from_D
        available=units_from_D(updated);retained={}
        for goal in json.loads(prior.read_text(encoding="utf-8")).get("goals",[]):
            for need in goal["requirements"]:
                ids=[]
                for c in need["candidates"]:
                    unit=c["unit"];current=available.get(unit["id"])
                    if c.get("acceptance_status")=="explanation_candidate" and unit["source"]=="base" and current and current["quote"]==unit["quote"]:ids.append(unit["id"])
                if ids:retained[need["id"]]=ids
        updated["textbook_retrieval"]["retained_prior_candidates"]=retained
    updated["manifest"]["supplemental_textbook"]=overlay["retrieval"]["coverage"]
    return updated


def source_signature(result):
    return fingerprint(dict(events=[{k:v for k,v in e.items() if k!="display_eligible"} for e in result["events"]],concepts=result["concepts"]))


def enrich_candidates(plan,result):
    from background_requirements import units_from_D,rank_requirement_candidates
    info=result.get("textbook_retrieval")
    if not info:return plan
    units=units_from_D(result);queries={q["id"]:q for q in info["queries"]}
    for goal in plan["goals"]:
        for need in goal["requirements"]:
            need["search_intent"]=queries.get(need["id"])
            matches=[u for u in units.values() if u["source"]=="base"]
            query=queries.get(need["id"],{})
            old=[c for c in need["candidates"] if c["unit"]["source"]=="paper"]
            added=[dict(c,id="answer_"+fingerprint([need["id"],c["unit"]["id"]])[:18])
                for c in rank_requirement_candidates(matches," ".join(need["focus"]),need["category"],query)]
            need["candidates"]=added+old
            need["candidate_selection_policy"]="need_query_type_RRF_all_available_textbook_D_v2"
    plan["textbook_retrieval"]=dict(index=info["index"],coverage=info["coverage"],search_method="publisher_structure_and_global_sparse_RRF_then_bounded_D")
    return plan
