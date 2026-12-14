"""LLM-free, independent retrieval hints before paid semantic analysis.

These are inspectable search signals, not proof of textbook explanation/absence.
No cross-book BM25 scores or automatic exclusion threshold is used.
"""
from pathlib import Path
from collections import Counter
import json,re
import fitz
from stable_qwen import fingerprint,atomic_json
from kg_bundle import digest
VERSION='book_preflight_v2'

def paper_queries(pdf):
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    with fitz.open(pdf) as doc:
        text='\n'.join(p.get_text() for p in list(doc)[:2])[:18000]
    # Source-only phrases, weighted toward repeated scientific terms, no inferred prerequisite.
    tokens=re.findall(r'[A-Za-z][A-Za-z0-9-]*',text.lower())
    stop=ENGLISH_STOP_WORDS|{'figure','table','paper','study','results','method','research','using','used','show','based','section','www','http','https','abstract','copyright','author','authors','university','journal','science','short','long','type','types','system','systems','specific','containing','shown','different','however','including','associated','activity'}
    content=lambda t:t not in stop and (len(t)>=4 or t in {'dna','rna'})
    unigram=Counter(t for t in tokens if content(t) and len(t)>=5)
    # Keep TRUE adjacency: removing short tokens first invented 'type systems'.
    pairs=Counter(' '.join((a,b)) for a,b in zip(tokens,tokens[1:]) if content(a) and content(b))
    queries=[q for q,n in pairs.most_common(24) if n>=2][:8]
    queries.extend(w for w,n in unigram.most_common(16) if n>=2 and not any(w in q.split() for q in queries))
    return queries[:12]

def inspect_book(library,book,queries):
    from book_background import database_for_book
    from textbook_requirement_retrieval import connect,search
    database=database_for_book(library,book);hits={};matched=[]
    with connect(database) as con:
        for query in queries:
            rows=search(con,query,'body',2,require_all=True)
            if rows:matched.append(query)
            for row in rows:
                hits.setdefault(row['id'],dict(page=row['page'],heading=row['heading'],excerpt=row['text'][:330],queries=[]))['queries'].append(query)
    # No numerical relevance percentage: raw score scales differ across books.
    previews=sorted(hits.values(),key=lambda h:(-len(h['queries']),h['page']))[:3]
    phrase_hits=sum(len(q.split())>=2 for q in matched)
    state='candidates_found' if phrase_hits>=2 else 'limited_candidates' if previews else 'unconfirmed'
    return dict(book_id=book['id'],title=book['title'],color=book.get('color'),state=state,matched_queries=matched,previews=previews,policy='independent lexical candidates only; keep user selection; no absence inference')

def inspect(library,pdf,book_ids):
    queries=paper_queries(pdf);rows=[]
    for identifier in dict.fromkeys(book_ids):
        book=library.get(identifier)
        try:rows.append(inspect_book(library,book,queries))
        except Exception as exc:rows.append(dict(book_id=identifier,title=book['title'],color=book.get('color'),state='unavailable',error_type=type(exc).__name__,previews=[]))
    return dict(version=VERSION,paper_sha256=digest(pdf),queries=queries,books=rows,llm_requests=0,policy='search hints before semantic review; no automatic book rejection')
