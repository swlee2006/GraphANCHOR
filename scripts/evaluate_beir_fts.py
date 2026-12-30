"""Replay BEIR test qrels against the demo's lexical candidate retrieval only."""
import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from textbook_requirement_retrieval import search


def evaluate(archive):
    prefix = archive.stem + '/'
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE docs(id TEXT PRIMARY KEY,kind TEXT,text TEXT,heading TEXT,page INTEGER,extra TEXT)')
    db.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,kind UNINDEXED,text,heading,tokenize='porter unicode61')")
    with ZipFile(archive) as z:
        for line in z.open(prefix+'corpus.jsonl'):
            doc = json.loads(line)
            item = (doc['_id'], 'body', doc['text'], doc.get('title') or '')
            db.execute("INSERT INTO docs VALUES (?,?,?,?,NULL,'{}')",item)
            db.execute("INSERT INTO search VALUES (?,?,?,?)",item)
        queries = {r['_id']: r['text'] for r in map(json.loads,z.open(prefix+'queries.jsonl'))}
        gold = defaultdict(dict)
        for q,d,score in list(csv.reader(z.read(prefix+'qrels/test.tsv').decode().splitlines(),delimiter='\t'))[1:]:
            if int(score)>0:
                gold[q][d] = int(score)

    def dcg(scores):
        return sum(s/math.log2(i+2) for i,s in enumerate(scores[:10]))

    results = {}
    for q,labels in gold.items():
        ids = [r['id'] for r in search(db, queries[q], 'body', 20)]
        gains = [labels.get(i,0) for i in ids]
        results[q] = dict(hit8=int(any(gains[:8])),recall20=sum(s>0 for s in gains)/len(labels),
                          ndcg10=dcg(gains)/dcg(sorted(labels.values(), reverse=True)))
    summary = {k:sum(r[k] for r in results.values())/len(results) for k in ('hit8','recall20','ndcg10')}
    summary.update(queries=len(results),docs=db.execute('SELECT count(*) FROM docs').fetchone()[0],
                   hits=sum(r['hit8'] for r in results.values()),sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
    db.close()
    return dict(summary=summary,per_query=results)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    print(json.dumps(evaluate(parser.parse_args().archive),indent=2))
