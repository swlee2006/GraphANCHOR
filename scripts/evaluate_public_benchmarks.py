"""Evaluate frozen rule extraction and external predictions against public gold.

Common projections intentionally discard types/direction and are NOT official
semantic-relation scores. Prediction generation never receives gold annotations.
"""
import argparse
import csv
import hashlib
import itertools
import json
import platform
import time
from pathlib import Path

from build_knowledge_graph import concept_patterns, parse_blocks, suggest_concepts


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def measures(gold, predicted):
    gold, predicted = set(gold), set(predicted)
    tp = len(gold & predicted)
    fp, fn = len(predicted - gold), len(gold - predicted)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return dict(tp=tp, fp=fp, fn=fn, precision=p, recall=r,
                f1=2*p*r/(p+r) if p+r else 0.0,
                gold=len(gold), predicted=len(predicted))


def per_label_measures(gold, predicted, label_index=-1):
    labels = sorted({row[label_index] for row in set(gold) | set(predicted)})
    return {label: measures((r for r in gold if r[label_index] == label),
                            (r for r in predicted if r[label_index] == label))
            for label in labels}


def rule_mentions(text, top_k):
    concepts, _ = suggest_concepts([], parse_blocks(text, 'paper'), top_k)
    return sorted({(m.start(), m.end(), concept)
                   for concept, pattern in concept_patterns(concepts).items()
                   for m in pattern.finditer(text)})


def read_brat(path):
    entities, relations = {}, []
    for line in path.read_text(encoding='utf-8').splitlines():
        fields = line.split('\t')
        if line.startswith('T'):
            kind, offsets = fields[1].split(' ', 1)
            if ';' in offsets:
                raise ValueError('Discontinuous entity requires an explicit protocol')
            start, end = map(int, offsets.split())
            entities[fields[0]] = (start, end, kind)
        elif line.startswith('R'):
            kind, a, b = fields[1].split()
            relations.append((a.split(':')[1], b.split(':')[1], kind))
        elif line.startswith('*'):
            # BRAT equivalence groups represent all pairs of synonyms.
            kind, *ids = fields[1].split()
            relations.extend((a, b, kind) for a, b in itertools.combinations(ids, 2))
    return entities, relations


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def scienceie(args):
    gold, pred, rows, details = set(), set(), [], []
    pred_dir = args.output / 'brat_predictions'
    pred_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(args.gold.glob('*.ann'))
    if not files:
        raise ValueError('No BRAT annotations')
    external = load_jsonl(args.predictions) if args.predictions else None
    mapping = json.loads(args.mapping.read_text(encoding='utf-8')) if args.predictions else None
    if external is not None and set(external) != {p.stem for p in files}:
        raise ValueError('Prediction IDs do not exactly match ScienceIE test')
    for ann in files:
        text = ann.with_suffix('.txt').read_bytes().decode('utf-8')
        # Extract first; gold is read only for scoring.
        if external is None:
            mentions = rule_mentions(text, args.top_k)
        else:
            item = mapping[ann.stem]
            doc = external[ann.stem]
            scierc_sets(doc, True)
            if doc['sentences'] != item['sentences'] or digest(ann.with_suffix('.txt')) != item['sha256']:
                raise ValueError('ScienceIE token/source mismatch')
            offsets = item['offsets']
            mentions = [(offsets[a][0],offsets[b][1],kind)
                        for sentence in doc['predicted_ner'] for a,b,kind in sentence]
        spans = sorted({(a, b) for a, b, _ in mentions})
        (pred_dir / ann.name).write_text('\n'.join(
            f'T{i}\tMaterial {a} {b}\t{text[a:b].replace(chr(10), " ")}'
            for i, (a, b) in enumerate(spans, 1))+'\n', encoding='utf-8')
        entities, _ = read_brat(ann)
        g = {(ann.stem, a, b) for a, b, _ in entities.values()}
        p = {(ann.stem, a, b) for a, b in spans}
        gold.update(g)
        pred.update(p)
        rows.append(dict(document=ann.stem, **measures(g, p)))
        details.append(dict(document=ann.stem, text_sha256=digest(ann.with_suffix('.txt')),
                            gold_sha256=digest(ann), predictions=mentions,
                            missed=[text[a:b] for _, a, b in sorted(g-p)],
                            false_positive=[text[a:b] for _, a, b in sorted(p-g)]))
    result = dict(dataset='ScienceIE', split='official_test', documents=len(files),
                  model=args.model if external is not None else 'GraphAnchor-rule',
                  top_k=None if external is not None else args.top_k,
                  boundary=measures(gold, pred), typed_ner=None,
                  semantic_relations=None)
    write_json(args.output / 'prediction_details.json', details)
    with (args.output / 'per_document.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return result


def token_text(sentences):
    text, starts, ends, offset = '', {}, {}, 0
    for sent in sentences:
        for token in sent:
            starts[len(text)] = offset
            text += token
            ends[len(text)] = offset
            text += ' '
            offset += 1
        text += '\n'
    return text, starts, ends


def predict_scierc(doc, top_k):
    # Deliberately pass only the text to the existing extractor.
    text, starts, ends = token_text(doc['sentences'])
    mentions = rule_mentions(text, top_k)
    aligned = {(starts[a], ends[b], c) for a, b, c in mentions
               if a in starts and b in ends}
    output = dict(doc_key=doc['doc_key'], sentences=doc['sentences'],
                  predicted_ner=[], predicted_relations=[])
    offset = 0
    for sent in doc['sentences']:
        local = sorted((a, b, c) for a, b, c in aligned
                       if offset <= a <= b < offset+len(sent))
        output['predicted_ner'].append([[a, b, 'UNTYPED'] for a, b in
                                      sorted({(a, b) for a, b, _ in local})])
        pairs = set()
        for x, y in itertools.combinations(local, 2):
            # Existing GraphAnchor links distinct concepts, not identical mentions.
            if x[2] != y[2] and x[:2] != y[:2]:
                a, b = sorted((x[:2], y[:2]))
                pairs.add((*a, *b, 'COOCCURS'))
        output['predicted_relations'].append([list(p) for p in sorted(pairs)])
        offset += len(sent)
    output['unaligned_mentions'] = sum(a not in starts or b not in ends for a,b,_ in mentions)
    return output


def load_jsonl(path):
    docs = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    keys = [doc['doc_key'] for doc in docs]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate document IDs')
    return {doc['doc_key']: doc for doc in docs}


def scierc_sets(doc, prediction=False):
    prefix = 'predicted_' if prediction else ''
    result = {k: set() for k in ('boundary', 'typed_ner', 'pair_untyped', 'typed_relation', 'strict_relation')}
    ner, relations = doc[prefix+'ner'], doc[prefix+'relations']
    if len(ner) != len(doc['sentences']) or len(relations) != len(ner):
        raise ValueError('Incomplete sentence predictions')
    offset = 0
    for i, (sent, ents, rels) in enumerate(zip(doc['sentences'], ner, relations)):
        types = {}
        for a, b, kind in ents:
            if not offset <= a <= b < offset+len(sent):
                raise ValueError('Entity out of sentence bounds')
            key = (doc['doc_key'], i, a, b)
            result['boundary'].add(key)
            result['typed_ner'].add((*key, kind))
            types[(a, b)] = kind
        for a, b, c, d, kind in rels:
            if (a,b) not in types or (c,d) not in types:
                raise ValueError('Relation endpoint not predicted as an entity')
            x, y = sorted(((a,b), (c,d)))
            result['pair_untyped'].add((doc['doc_key'], i, *x, *y))
            key = (doc['doc_key'], i, a,b,c,d,kind)
            result['typed_relation'].add(key)
            result['strict_relation'].add((*key,types[(a,b)],types[(c,d)]))
        offset += len(sent)
    return result


def scierc(args):
    gold = load_jsonl(args.gold)
    if args.predictions:
        predicted = load_jsonl(args.predictions)
    else:
        predicted = {key: predict_scierc(dict(doc_key=key, sentences=d['sentences']), args.top_k)
                     for key,d in gold.items()}
        with (args.output / 'predictions.jsonl').open('w', encoding='utf-8') as f:
            for doc in predicted.values():
                f.write(json.dumps(doc)+'\n')
    if gold.keys() != predicted.keys():
        raise ValueError('Prediction document IDs do not exactly match gold')
    g_all, p_all = {}, {}
    for key, doc in gold.items():
        if doc['sentences'] != predicted[key]['sentences']:
            raise ValueError('Prediction tokens differ from benchmark')
        gs, ps = scierc_sets(doc), scierc_sets(predicted[key], True)
        for metric in gs:
            g_all.setdefault(metric,set()).update(gs[metric])
            p_all.setdefault(metric,set()).update(ps[metric])
    result = dict(dataset='SciERC', split='official_test', documents=len(gold),
                  gold_sha256=digest(args.gold), model=args.model if args.predictions else 'GraphAnchor-rule',
                  top_k=None if args.predictions else args.top_k,
                  unaligned_mentions=sum(d.get('unaligned_mentions',0) for d in predicted.values()))
    for metric in g_all:
        result[metric] = measures(g_all[metric],p_all[metric]) if args.predictions or metric in ('boundary','pair_untyped') else None
    if args.predictions:
        result['per_label'] = {
            'typed_ner': per_label_measures(g_all['typed_ner'], p_all['typed_ner']),
            'typed_relation': per_label_measures(g_all['typed_relation'], p_all['typed_relation']),
            'strict_relation': per_label_measures(g_all['strict_relation'], p_all['strict_relation'], 6),
        }
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('dataset', choices=['scienceie','scierc'])
    p.add_argument('--gold', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--predictions', type=Path)
    p.add_argument('--mapping', type=Path)
    p.add_argument('--model', default='PURE')
    p.add_argument('--top-k', type=int, default=20)
    args = p.parse_args()
    if args.top_k < 1:
        p.error('--top-k must be positive')
    if args.dataset == 'scienceie' and args.predictions and not args.mapping:
        p.error('--mapping required for ScienceIE external predictions')
    args.output.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    result = (scienceie if args.dataset == 'scienceie' else scierc)(args)
    result.update(seconds=time.perf_counter()-start, python=platform.python_version(),
                  extractor_sha256=digest(Path(__file__).with_name('build_knowledge_graph.py')),
                  evaluator_sha256=digest(__file__))
    write_json(args.output / 'metrics.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
