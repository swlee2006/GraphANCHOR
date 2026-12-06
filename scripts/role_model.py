"""Inference adapter for the published AllenNLP SRL-BERT parameters."""
import argparse
import json
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault("HF_HOME",str(ROOT/"external_models/semantic_models/cache"))
os.environ.setdefault("TRANSFORMERS_CACHE",str(ROOT/"external_models/semantic_models/cache/hub"))


def bio_decode(probabilities,labels):
    """Same probability potentials and BIO constraints as AllenNLP SrlBert."""
    import numpy as np
    values=np.asarray(probabilities);size=len(labels)
    transitions=np.zeros((size,size))
    for i,previous in enumerate(labels):
        for j,label in enumerate(labels):
            if label.startswith("I-") and previous not in (label,"B-"+label[2:]):transitions[i,j]=-np.inf
    score=values[0].copy()
    for j,label in enumerate(labels):
        if label.startswith("I-"):score[j]=-np.inf
    back=[]
    for row in values[1:]:
        options=score[:,None]+transitions
        indices=options.argmax(0);back.append(indices)
        score=options[indices,np.arange(size)]+row
    path=[int(score.argmax())]
    for previous in reversed(back):path.append(int(previous[path[-1]]))
    return list(reversed(path))


class RoleModel:
    def __init__(self,home=None):
        import torch
        from transformers import BertModel,BertConfig,BertTokenizer
        self.torch=torch;torch.set_num_threads(4)
        home=Path(home or ROOT/"external_models/role_model")
        self.manifest=json.loads((home/"manifest.json").read_text(encoding="utf-8"))
        self.labels=(home/"vocabulary/labels.txt").read_text(encoding="utf-8").splitlines()
        config=json.loads((home/"config.json").read_text(encoding="utf-8"))["model"]["bert_model"]
        self.bert=BertModel(BertConfig.from_dict(config) if isinstance(config,dict) else BertConfig())
        self.head=torch.nn.Linear(self.bert.config.hidden_size,len(self.labels))
        state=torch.load(home/"weights.th",map_location="cpu",weights_only=True)
        bert={key.removeprefix("bert_model."):value for key,value in state.items() if key.startswith("bert_model.")}
        # Older archives may include this non-learned buffer; no learned weight is ignored.
        if "embeddings.position_ids" not in self.bert.state_dict():bert.pop("embeddings.position_ids",None)
        self.bert.load_state_dict(bert,strict=True)
        self.head.load_state_dict({key.removeprefix("tag_projection_layer."):value for key,value in state.items() if key.startswith("tag_projection_layer.")},strict=True)
        unexpected=[k for k in state if not k.startswith(("bert_model.","tag_projection_layer."))]
        if unexpected:raise ValueError("Unmapped checkpoint weights: "+str(unexpected))
        self.bert.eval();self.head.eval()
        self.tokenizer=BertTokenizer.from_pretrained(home/"tokenizer",local_files_only=True)

    def predict(self,jobs):
        results=[]
        for start in range(0,len(jobs),12):
            batch=jobs[start:start+12];encoded=[]
            for job in batch:
                ids=[self.tokenizer.cls_token_id];types=[0];offsets=[]
                for i,word in enumerate(job["words"]):
                    offsets.append(len(ids))
                    pieces=self.tokenizer.tokenize(word) or [self.tokenizer.unk_token]
                    ids.extend(self.tokenizer.convert_tokens_to_ids(pieces));types.extend([int(i==job["predicate_index"])]*len(pieces))
                ids.append(self.tokenizer.sep_token_id);types.append(0)
                encoded.append((ids,types,offsets))
            valid=[i for i,e in enumerate(encoded) if len(e[0])<=512]
            outcomes={i:dict(job_id=batch[i]["job_id"],status="input_too_long",tags=[]) for i in range(len(batch))}
            if valid:
                width=max(len(encoded[i][0]) for i in valid)
                tensor=lambda rows:self.torch.tensor(rows,dtype=self.torch.long)
                ids=tensor([encoded[i][0]+[0]*(width-len(encoded[i][0])) for i in valid])
                types=tensor([encoded[i][1]+[0]*(width-len(encoded[i][1])) for i in valid])
                mask=tensor([[1]*len(encoded[i][0])+[0]*(width-len(encoded[i][0])) for i in valid])
                with self.torch.inference_mode():probabilities=self.head(self.bert(input_ids=ids,token_type_ids=types,attention_mask=mask).last_hidden_state).softmax(-1).cpu().numpy()
                for at,i in enumerate(valid):
                    ids,_,offsets=encoded[i];scores=probabilities[at,:len(ids)]
                    path=bio_decode(scores,self.labels)
                    tags=[self.labels[path[o]] for o in offsets]
                    outcomes[i]=dict(job_id=batch[i]["job_id"],status="predicted",tags=tags,
                                     token_scores=[float(scores[o,path[o]]) for o in offsets])
            results.extend(outcomes[i] for i in range(len(batch)))
            print(json.dumps(dict(stage="srl_roles",done=min(start+12,len(jobs)),total=len(jobs))),flush=True)
        return results


def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--cache",type=Path,required=True)
    args=p.parse_args();jobs=json.loads(args.input.read_text(encoding="utf-8"))
    model=RoleModel();revision=model.manifest["archive_sha256"]
    from kg_bundle import uid,write_json
    saved=json.loads(args.cache.read_text(encoding="utf-8")) if args.cache.exists() else {}
    keys={j["job_id"]:uid("srl",revision,j["words"],j["predicate_index"]) for j in jobs}
    missing={keys[j["job_id"]]:j for j in jobs if keys[j["job_id"]] not in saved}
    pending=list(missing.values())
    for offset in range(0,len(pending),96):
        for value in model.predict(pending[offset:offset+96]):saved[keys[value["job_id"]]]=value
        write_json(args.cache,saved)
    write_json(args.output,dict(model=model.manifest,results=[dict(saved[keys[j["job_id"]]],job_id=j["job_id"]) for j in jobs]))


if __name__=="__main__":main()
