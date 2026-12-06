"""CPU inference using official PURE classes and weights, with legacy utilities.

No retraining. AllenNLP 0.9's actual FeedForward/util sources are loaded without
its obsolete package dependency graph. Gold labels are stripped before inference.
"""
import argparse
import importlib.util
import json
import logging
import os
import subprocess
import sys
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evaluate_public_benchmarks import digest, load_jsonl, write_json


def legacy_utilities(folder):
    for name in ('allennlp', 'allennlp.common', 'allennlp.common.checks',
                 'allennlp.nn', 'allennlp.modules'):
        sys.modules[name] = types.ModuleType(name)
    sys.modules['allennlp.common'].FromParams = type('FromParams', (), {})
    sys.modules['allennlp.common.checks'].ConfigurationError = ValueError
    sys.modules['allennlp.nn'].Activation = type('Activation', (), {})
    for module, file in [('allennlp.nn.util','allennlp_util.py'),
                         ('allennlp.modules.feedforward','allennlp_feedforward.py')]:
        spec = importlib.util.spec_from_file_location(module, folder/file)
        obj = importlib.util.module_from_spec(spec)
        sys.modules[module] = obj
        spec.loader.exec_module(obj)
    sys.modules['allennlp.nn'].util = sys.modules['allennlp.nn.util']
    sys.modules['allennlp.modules'].FeedForward = sys.modules['allennlp.modules.feedforward'].FeedForward


def load_checkpoint(cls, folder, **kwargs):
    import torch
    from transformers import BertConfig
    config = BertConfig.from_pretrained(str(folder), local_files_only=True)
    config.return_dict = False
    model = cls(config, **kwargs)
    state = torch.load(folder/'pytorch_model.bin', map_location='cpu', weights_only=True)
    missing, unexpected = model.load_state_dict(state, strict=False)
    # Modern Transformers register deterministic position buffers differently.
    allowed = {'bert.embeddings.position_ids','bert.embeddings.token_type_ids'}
    if set(missing)-allowed or set(unexpected)-allowed:
        raise ValueError(f'Checkpoint mismatch: missing={missing}, unexpected={unexpected}')
    model.eval()
    return model, dict(missing_keys=missing, unexpected_keys=unexpected,
                       weights_sha256=digest(folder/'pytorch_model.bin'))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--pure-repo', type=Path, default=Path('external_models/PURE'))
    p.add_argument('--assets', type=Path, default=Path('external_models/benchmarks'))
    p.add_argument('--entity-model', type=Path, required=True)
    p.add_argument('--relation-model', type=Path)
    p.add_argument('--stage', choices=['entity','relation','all'], default='all')
    p.add_argument('--gold', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--threads', type=int, default=4)
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--workers', type=int, default=1,
                   help='Concurrent read-only relation forwards; use 1 for reference execution')
    p.add_argument('--unlabeled-input', action='store_true',
                   help='Run inference on documents without gold ner/relations and skip official evaluation')
    p.add_argument('--provenance-target', type=Path,
                   help='Optional additional model_run.json path for a prepared GraphAnchor run')
    args = p.parse_args()
    if args.stage in ('all','relation') and args.relation_model is None:
        p.error('--relation-model required for relation stage')
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    os.environ['HF_HOME'] = str((args.assets/'hf_cache').resolve())
    os.environ['TRANSFORMERS_CACHE'] = str((args.assets/'hf_cache').resolve())
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.pure_repo.resolve()))
    legacy_utilities(args.assets)
    import numpy as np
    import torch
    from transformers import BertTokenizer
    from torch.utils.data import DataLoader, TensorDataset
    from entity.models import EntityModel, BertForEntity
    from entity.utils import convert_dataset_to_samples, batchify
    from shared.data_structures import Dataset, evaluate_predictions
    from shared.const import task_ner_labels, get_labelmap
    from relation.models import BertForRelationApprox
    import run_entity
    import run_relation_approx as rel

    torch.set_num_threads(args.threads)
    torch.manual_seed(0)
    np.random.seed(0)
    gold = load_jsonl(args.gold)
    entity_file = args.output/'ent_pred_test.json'
    manifest_path = args.output/'run_manifest.json'
    if args.stage != 'relation':
        unlabeled = args.output/'input_unlabeled.jsonl'
        with unlabeled.open('w', encoding='utf-8') as f:
            for key, doc in gold.items():
                blank = [[] for _ in doc['sentences']]
                f.write(json.dumps(dict(doc_key=key, sentences=doc['sentences'], ner=blank, relations=blank))+'\n')
        manifest = dict(gold_sha256=digest(args.gold), threads=args.threads, batch_size=args.batch_size,
                        code_sha256=digest(__file__), device='cpu', seed=0,
                        context_window=0, max_span_length=8, relation_max_seq_length=250,
                        gold_labels_used_for_inference=False,
                        evaluation_mode='unlabeled_inference' if args.unlabeled_input else 'official_gold_evaluation',
                        upstream_commit=subprocess.check_output(['git','-C',str(args.pure_repo),'rev-parse','HEAD'],text=True).strip())
        started = time.perf_counter()
        entity = EntityModel.__new__(EntityModel)
        entity.tokenizer = BertTokenizer.from_pretrained(str(args.entity_model),local_files_only=True)
        entity.bert_model, manifest['entity_checkpoint'] = load_checkpoint(BertForEntity, args.entity_model, num_ner_labels=7, max_span_length=8)
        entity._model_device = 'cpu'
        ner_label2id, run_entity.ner_id2label = get_labelmap(task_ner_labels['scierc'])
        dataset = Dataset(str(unlabeled))
        samples, _ = convert_dataset_to_samples(dataset,8,ner_label2id=ner_label2id,context_window=0)
        batches = batchify(samples,args.batch_size)
        print(f'Entity inference: {len(samples)} sentences, {len(batches)} batches',flush=True)
        original_run_batch = entity.run_batch
        completed_batches = 0
        def monitored_batch(*values, **options):
            nonlocal completed_batches
            result = original_run_batch(*values, **options)
            completed_batches += 1
            progress = dict(stage="entity", done=completed_batches, total=len(batches),
                            seconds=round(time.perf_counter()-started,1))
            write_json(args.output/'inference_progress.json',progress)
            print(json.dumps(progress),flush=True)
            return result
        entity.run_batch = monitored_batch
        run_entity.output_ner_predictions(entity,batches,dataset,str(entity_file))
        entity.run_batch = original_run_batch
        del original_run_batch
        manifest['entity_seconds'] = time.perf_counter()-started
        del entity
        write_json(manifest_path,manifest)
    else:
        if not entity_file.exists() or not manifest_path.exists():
            p.error('relation stage requires prior ent_pred_test.json and run_manifest.json')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if manifest['gold_sha256'] != digest(args.gold):
            p.error('gold input differs from entity stage')
        manifest['relation_threads'] = args.threads
        manifest['relation_batch_size'] = args.batch_size
        manifest['relation_workers'] = args.workers
        manifest['code_sha256_relation_resume'] = digest(__file__)
    if args.stage == 'entity':
        return
    started = time.perf_counter()
    # Use checkpoint label/marker mappings, never regenerate from test data.
    labels = json.loads((args.relation_model/'label_list.json').read_text())
    markers = json.loads((args.relation_model/'special_tokens.json').read_text())
    tokenizer = BertTokenizer.from_pretrained(str(args.entity_model),do_lower_case=True,local_files_only=True)
    logging.getLogger('run_relation_approx').setLevel(logging.WARNING)
    dataset, features, _ = rel.get_features_from_file(str(entity_file),
        {v:i for i,v in enumerate(labels)},250,tokenizer,markers,use_gold=False,
        context_window=0,batch_computation=True,unused_tokens=True)
    model, manifest['relation_checkpoint'] = load_checkpoint(BertForRelationApprox,args.relation_model,num_rel_labels=len(labels))
    attrs = ['input_ids','position_ids','input_mask','segment_ids','sub_obj_ids','sub_obj_masks']
    tensors = [torch.tensor([getattr(f,a) for f in features],dtype=torch.long) for a in attrs]
    loader = DataLoader(TensorDataset(*tensors),batch_size=args.batch_size)
    predictions = []
    print(f'Relation inference: {len(features)} features, {len(loader)} batches',flush=True)
    def infer(batch):
        ids, positions, mask, segments, pairs, pair_mask = batch
        with torch.inference_mode():
            logits = model(ids,segments,mask,labels=None,sub_obj_ids=pairs,
                           sub_obj_masks=None,input_position=positions)
        return logits.argmax(-1)[pair_mask.bool()].tolist()
    batches = list(loader)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for batch_no, batch_predictions in enumerate(pool.map(infer,batches)):
            predictions.extend(batch_predictions)
            write_json(args.output/'inference_progress.json',dict(stage="relation",done=batch_no+1,
                total=len(batches),seconds=round(time.perf_counter()-started,1)))
            if batch_no % 20 == 0 or batch_no+1 == len(batches):
                print(f'Relation batch {batch_no+1}/{len(batches)}',flush=True)
    output = args.output/'predictions.jsonl'
    rel.print_pred_json(dataset,features,predictions,dict(enumerate(labels)),str(output))
    manifest['relation_seconds'] = time.perf_counter()-started
    if args.unlabeled_input:
        manifest['official_scores'] = None
        manifest['evaluation_skipped_reason'] = 'No gold annotations in prepared GraphAnchor input.'
    else:
        predictions_by_id = load_jsonl(output)
        merged = args.output/'official_evaluation_input.jsonl'
        with merged.open('w',encoding='utf-8') as f:
            for key,doc in gold.items():
                pred = predictions_by_id[key]
                if doc['sentences'] != pred['sentences']:
                    raise ValueError('Prediction token mismatch')
                f.write(json.dumps(dict(doc,predicted_ner=pred['predicted_ner'],predicted_relations=pred['predicted_relations']))+'\n')
        scores = evaluate_predictions(Dataset(str(merged)))
        manifest['official_scores'] = scores
        write_json(args.output/'official_scores.json',scores)
    manifest['environment'] = subprocess.check_output([sys.executable,'-m','pip','freeze'],text=True).splitlines()
    manifest['status'] = 'prediction_process_completed'
    write_json(args.output/'run_manifest.json',manifest)
    if args.provenance_target:
        args.provenance_target.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.provenance_target, manifest)
    print(json.dumps(manifest.get('official_scores'),indent=2),flush=True)


if __name__ == '__main__':
    main()
