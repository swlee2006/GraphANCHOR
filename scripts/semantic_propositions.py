"""Model-assisted consolidation of source propositions; no inferred learner mastery."""
from __future__ import annotations

import argparse
from collections import Counter,defaultdict
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/".codex_tools/semantic_deps"))
os.environ.setdefault("HF_HOME",str(ROOT/"external_models/semantic_models/cache"))
os.environ.setdefault("TRANSFORMERS_CACHE",str(ROOT/"external_models/semantic_models/cache/hub"))
os.environ.setdefault("TOKENIZERS_PARALLELISM","false")
from kg_bundle import digest,uid,validate_bundle,write_json
from proposition_pipeline import read_result

VERSION="consolidated_propositions_v2"
CODE_SHA256=digest(__file__)
DEFAULTS=dict(embedding_floor=.50,merge_entailment=.90,relation_entailment=.82,contradiction=.85,
              compression_entailment=.90,candidate_neighbors=3,cross_neighbors=3,max_display_words=38)


def strip_citations(text):
    # Only bibliographic numbers and simple figure references; never (10 mM).
    return re.sub(r"\s*\((?:(?:fig(?:ure)?s?\.?)\s+[Ss]?\d+(?:\.\d+)*(?:[A-H])?(?:\s*[,;–-]\s*(?:[Ss]?\d+)?[A-H]?)*|[0-9,\s–-]+)\)","",text,flags=re.I).strip()


def protected_signature(text):
    text=strip_citations(text)
    tokens=re.findall(r"[\w'-]+",text.casefold())
    protected={"not","no","never","without","unless","only","both","either","all","may","might","could","can","must","if","when"}
    return dict(cues=sorted(set(tokens)&protected),numbers=sorted(set(re.findall(r"\b\d+(?:\.\d+)?\b",text))))


def compatible(a,b):
    return protected_signature(a)==protected_signature(b)


def classify_pair(forward,reverse,cosine,a,b,policy=DEFAULTS):
    if forward.get("truncated") or reverse.get("truncated"):return "not_assessed_long_input"
    if min(forward["entailment"],reverse["entailment"])>=policy["merge_entailment"]:
        return "equivalent_candidate" if compatible(a,b) else "overlap_with_scope_difference"
    if min(forward["contradiction"],reverse["contradiction"])>=policy["contradiction"]:
        return "contradiction_candidate"
    if forward["entailment"]>=policy["relation_entailment"]:return "a_entails_b_candidate"
    if reverse["entailment"]>=policy["relation_entailment"]:return "b_entails_a_candidate"
    return "related_context_candidate" if cosine>=policy["embedding_floor"] else "unresolved"


def canonical_text(text):
    return " ".join(text.casefold().split())


def fragment_reason(text):
    if any(text.count(a)!=text.count(b) for a,b in (("(",")"),("[","]"))):return "unbalanced_source_brackets"
    if re.match(r"^(?:[Ss]?\d+[A-H]\.\s*)?\([A-H]\)|^Fig\.?\s*\d",text):return "figure_panel_not_standalone_claim"
    return None


def safe_merge(a,b):
    # Generic NLI equated different glossary definitions in the case run.
    # Semantic equivalence remains a proposal until independently validated.
    if a.get("definition_node_id")!=b.get("definition_node_id"):return False
    return canonical_text(a["statement"])==canonical_text(b["statement"])


def complete_link_groups(items,relations):
    """No transitive chain merging: every member pair must pass independently."""
    by_id={p["proposition_id"]:p for p in items}
    links={frozenset((r["a"],r["b"])) for r in relations if r["kind"]=="equivalent_candidate" and safe_merge(by_id[r["a"]],by_id[r["b"]])}
    duplicates=defaultdict(list)
    for p in items:duplicates[(p["source"],p.get("definition_node_id"),canonical_text(p["statement"]))].append(p["proposition_id"])
    for ids in duplicates.values():
        links.update(frozenset((a,b)) for i,a in enumerate(ids) for b in ids[i+1:])
    groups=[]
    for item in sorted(items,key=lambda p:(p["source"],len(p["statement"]),p["proposition_id"])):
        pid=item["proposition_id"]
        group=next((g for g in groups if g["source"]==item["source"] and all(frozenset((pid,other)) in links for other in g["members"])),None)
        if group:group["members"].append(pid)
        else:groups.append(dict(source=item["source"],members=[pid]))
    return groups


class Models:
    def __init__(self,model_manifest,cache,progress):
        import torch
        import numpy as np
        from transformers import AutoTokenizer,AutoModel,AutoModelForSequenceClassification
        self.torch,self.np=torch,np;torch.set_num_threads(4);torch.manual_seed(23)
        self.models=model_manifest;self.progress=progress;self.cache=cache;cache.mkdir(parents=True,exist_ok=True)
        self.embed_tokenizer=AutoTokenizer.from_pretrained(model_manifest["embedding"]["path"],local_files_only=True)
        self.embed_model=AutoModel.from_pretrained(model_manifest["embedding"]["path"],local_files_only=True).eval()
        self.nli_tokenizer=AutoTokenizer.from_pretrained(model_manifest["nli"]["path"],use_fast=False,local_files_only=True)
        self.nli_model=AutoModelForSequenceClassification.from_pretrained(model_manifest["nli"]["path"],local_files_only=True).eval()
        self.labels={int(i):label.lower() for i,label in self.nli_model.config.id2label.items()}
        if set(self.labels.values())!={"contradiction","entailment","neutral"}:raise ValueError("Unknown NLI label mapping")
        cachefile=cache/"nli.json";self.scores=json.loads(cachefile.read_text(encoding="utf-8")) if cachefile.exists() else {}

    def encode(self,texts):
        values=[]
        for start in range(0,len(texts),24):
            batch=self.embed_tokenizer(texts[start:start+24],padding=True,truncation=True,max_length=256,return_tensors="pt")
            with self.torch.inference_mode():
                hidden=self.embed_model(**batch).last_hidden_state
                mask=batch["attention_mask"].unsqueeze(-1)
                mean=(hidden*mask).sum(1)/mask.sum(1).clamp(min=1)
                mean=self.torch.nn.functional.normalize(mean,p=2,dim=1)
            values.extend(mean.cpu().numpy())
        return self.np.asarray(values)

    def nli(self,pairs,stage):
        keys=[uid("nli",self.models["nli"]["revision"],a,b) for a,b in pairs]
        missing={key:pair for key,pair in zip(keys,pairs) if key not in self.scores}
        entries=list(missing.items())
        for start in range(0,len(entries),12):
            batch=entries[start:start+12];valid=[]
            for key,(a,b) in batch:
                encoded=self.nli_tokenizer(a,b,add_special_tokens=True)
                if len(encoded["input_ids"])>512:self.scores[key]=dict(entailment=0,contradiction=0,neutral=1,truncated=True)
                else:valid.append((key,a,b))
            if valid:
                tokens=self.nli_tokenizer([v[1] for v in valid],[v[2] for v in valid],padding=True,truncation=False,return_tensors="pt")
                with self.torch.inference_mode():scores=self.nli_model(**tokens).logits.softmax(-1).cpu().tolist()
                for (key,_,_),row in zip(valid,scores):self.scores[key]={self.labels[i]:float(s) for i,s in enumerate(row)}
            if start%120==0 or start+12>=len(entries):
                write_json(self.cache/"nli.json",self.scores);self.progress(stage,min(start+12,len(entries)),len(entries))
        return [self.scores[key] for key in keys]

    def shorten(self,texts):
        cachefile=self.cache/"compression.json"
        saved=json.loads(cachefile.read_text(encoding="utf-8")) if cachefile.exists() else {}
        keys=[uid("compression",self.models["compression"]["revision"],t) for t in texts]
        missing={key:text for key,text in zip(keys,texts) if key not in saved}
        if not missing:return [saved[key] for key in keys]
        pending=list(missing.items())
        from transformers import AutoTokenizer,AutoModelForSeq2SeqLM
        tokenizer=AutoTokenizer.from_pretrained(self.models["compression"]["path"],use_fast=False,local_files_only=True)
        model=AutoModelForSeq2SeqLM.from_pretrained(self.models["compression"]["path"],local_files_only=True).eval()
        for start in range(0,len(pending),6):
            batch_items=pending[start:start+6]
            prompts=["Shorten this scientific statement. Preserve its meaning, names, negation and conditions. Return one concise sentence: "+t for _,t in batch_items]
            batch=tokenizer(prompts,padding=True,truncation=True,max_length=512,return_tensors="pt")
            with self.torch.inference_mode():output=model.generate(**batch,max_new_tokens=76,num_beams=2,do_sample=False)
            saved.update(zip([key for key,_ in batch_items],tokenizer.batch_decode(output,skip_special_tokens=True)))
            write_json(cachefile,saved)
            self.progress("compression_generation",min(start+6,len(pending)),len(pending))
        return [saved[key] for key in keys]


def choose_anchor(raw,bundle):
    manifest=json.loads((Path(bundle)/"run_manifest.json").read_text(encoding="utf-8"))
    path=Path(manifest["inputs"]["paper"]["prepared"]).parent/"paper_scope.jsonl"
    grouped=defaultdict(list)
    for p in raw:
        if p["source"]=="paper":grouped[p["unit_id"]].append(p)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            unit=json.loads(line);key=unit.get("textunit_id") or unit.get("unit_id")
            if len(unit["text"].split())>=60 and len(grouped[key])>=2:
                return dict(basis="first_substantive_paper_paragraph_not_manually_authored_goal",text=unit["text"],
                            proposition_ids=[p["proposition_id"] for p in grouped[key]],unit_id=key)
    first=[p for p in raw if p["source"]=="paper"][:8]
    return dict(basis="first_paper_candidates_fallback_not_verified_abstract",text=" ".join(p["statement"] for p in first),proposition_ids=[p["proposition_id"] for p in first])


def build(bundle,raw_folder,output,progress_file=None,compression_limit=40):
    import numpy as np
    import networkx as nx
    bundle,raw_folder,output=Path(bundle),Path(raw_folder),Path(output)
    if output.exists():raise ValueError("Use a new semantic output revision")
    model_manifest=json.loads((ROOT/"external_models/semantic_models/models.json").read_text(encoding="utf-8"))
    policy=dict(DEFAULTS);started=time.time()
    def progress(stage,done=0,total=0):
        value=dict(status="running",stage=stage,done=done,total=total,seconds=round(time.time()-started,1))
        print(json.dumps(value),flush=True)
        if progress_file:write_json(progress_file,value)
    raw=read_result(bundle,raw_folder);data=validate_bundle(bundle);all_items=raw["propositions"]
    nodes={n["node_id"]:n for source in ("base","paper") for n in data[source+"_nodes.csv"]}
    evidence={e["evidence_id"]:e for e in data["evidence.csv"]}
    excluded=[];items=[]
    for p in all_items:
        if p.get("source_origin")=="bundle_glossary_evidence":
            node_id=evidence.get(p["unit_id"],{}).get("subject_id")
            if node_id in nodes:p.update(definition_node_id=node_id,definition_label=nodes[node_id]["label"])
        words=p["statement"].split();reason=None
        if not p["statement"].rstrip().endswith((".","!","?",'"',"”", ")")):reason="unfinished_source_fragment"
        elif len(words)<6:reason="too_short_for_standalone_reading"
        elif len(words)>145:reason="long_compound_source_requires_review"
        reason=reason or fragment_reason(p["statement"])
        if reason:excluded.append(dict(proposition_id=p["proposition_id"],reason=reason))
        else:items.append(p)
    if not items:raise ValueError("No eligible proposition candidates")
    progress("load_public_models")
    engine=Models(model_manifest,bundle.parent/"semantic_cache",progress)
    vectors=engine.encode([p["statement"] for p in items]);similarity=vectors@vectors.T
    index={p["proposition_id"]:i for i,p in enumerate(items)}
    anchor=choose_anchor(items,bundle)
    anchor_indices=[index[pid] for pid in anchor["proposition_ids"] if pid in index]
    anchor_vector=vectors[anchor_indices].mean(0) if anchor_indices else vectors.mean(0)
    anchor_vector/=max(1e-9,np.linalg.norm(anchor_vector))
    relevance=vectors@anchor_vector
    pair_ids=set()
    for i,p in enumerate(items):
        for same,k in ((True,policy["candidate_neighbors"]),(False,policy["cross_neighbors"])):
            ranked=sorted((j for j,q in enumerate(items) if j!=i and ((q["source"]==p["source"])==same)),key=lambda j:(-float(similarity[i,j]),j))[:k]
            pair_ids.update(tuple(sorted((i,j))) for j in ranked if similarity[i,j]>=policy["embedding_floor"])
    pairs=sorted(pair_ids)
    scored=engine.nli([(items[a]["statement"],items[b]["statement"]) for a,b in pairs]+[(items[b]["statement"],items[a]["statement"]) for a,b in pairs],"relation_inference")
    relations=[]
    for at,(a,b) in enumerate(pairs):
        f,r=scored[at],scored[len(pairs)+at]
        relations.append(dict(relation_id=uid("sr",items[a]["proposition_id"],items[b]["proposition_id"]),a=items[a]["proposition_id"],b=items[b]["proposition_id"],
                              cosine=float(similarity[a,b]),forward=f,reverse=r,kind=classify_pair(f,r,float(similarity[a,b]),items[a]["statement"],items[b]["statement"],policy),review_status="unreviewed"))
    for relation in relations:
        relation["review_status"]="unreviewed_model_proposal"
        relation["automatic_merge_allowed"]=safe_merge(items[index[relation["a"]]],items[index[relation["b"]]])
    progress("complete_link_consolidation")
    groups=complete_link_groups(items,relations);by_id={p["proposition_id"]:p for p in items};owner={}
    for group in groups:
        members=[by_id[pid] for pid in group["members"]]
        representative=min(members,key=lambda p:(len(p["statement"].split()),p["proposition_id"]))
        cid=uid("claim",VERSION,group["source"],*sorted(group["members"]))
        group.update(claim_id=cid,representative_id=representative["proposition_id"],statement=representative["statement"],display_text=representative["statement"],
                     definition_label=representative.get("definition_label"),concept_ids=sorted({c for p in members for c in p["concept_ids"]}),
                     relevance=float(max(relevance[index[p["proposition_id"]]] for p in members)),review_status="unreviewed",compression_status="original")
        for pid in group["members"]:owner[pid]=cid
    group_by_id={g["claim_id"]:g for g in groups}
    graph=nx.Graph();graph.add_nodes_from(group_by_id)
    for r in relations:
        a,b=owner[r["a"]],owner[r["b"]]
        if a!=b and group_by_id[a]["source"]==group_by_id[b]["source"]:graph.add_edge(a,b,weight=max(.01,r["cosine"]))
    central=nx.pagerank(graph,weight="weight") if graph.number_of_edges() else {c:0 for c in graph}
    maximum=max(central.values(),default=1) or 1
    for g in groups:
        p=by_id[g["representative_id"]];length=len(p["statement"].split())
        quality=1 if 8<=length<=38 else .6
        caption=bool(re.match(r"^\(?[A-H]\)|^Fig\.?\s*\d",p["statement"]))
        g["ranking_score"]=.70*g["relevance"]+.15*central[g["claim_id"]]/maximum+.15*quality-(.2 if caption else 0)
        g["ranking_basis"]="paper_anchor_embedding_0.70_source_graph_centrality_0.15_readability_0.15_not_learning_necessity"
    ordered=sorted(groups,key=lambda g:(-g["ranking_score"],g["claim_id"]))
    # Abstractive suggestions are never adopted just because they are shorter.
    targets=[g for g in ordered if len(g["statement"].split())>14][:compression_limit]
    suggestions=engine.shorten([g["statement"] for g in targets]) if targets else []
    candidates=[];compression_audit=[]
    for g,suggestion in zip(targets,suggestions):
        quote=g["statement"]
        cleaned=strip_citations(quote)
        options=[(suggestion.strip(),"flan_t5_small"),(cleaned,"citation_removed")]
        for text,method in options:
            reason=None
            if len(text.split())<5:reason="too_short_or_not_a_sentence"
            elif len(text.split())>=.9*len(quote.split()):reason="less_than_10_percent_shorter"
            elif not compatible(quote,text):reason="protected_cues_or_numbers_changed"
            elif not text.endswith((".","!","?",'"',"”")):reason="unfinished_generated_sentence"
            # Protect all grounded concept surface forms that actually occur here.
            labels=[nodes[c]["label"] for c in g["concept_ids"] if c in nodes and nodes[c]["label"].casefold() in quote.casefold()]
            if not reason and any(label.casefold() not in text.casefold() for label in labels):reason="grounded_concept_surface_omitted"
            if reason:
                compression_audit.append(dict(claim_id=g["claim_id"],suggestion=text,method=method,accepted=False,rejection_reason=reason));continue
            candidates.append((g,text,method))
    scores=engine.nli([(g["statement"],text) for g,text,_ in candidates]+[(text,g["statement"]) for g,text,_ in candidates],"compression_validation")
    for i,(g,text,method) in enumerate(candidates):
        f,r=scores[i],scores[len(candidates)+i]
        passed=not(f.get("truncated") or r.get("truncated")) and min(f["entailment"],r["entailment"])>=policy["compression_entailment"]
        compression_audit.append(dict(claim_id=g["claim_id"],suggestion=text,method=method,forward=f,reverse=r,accepted=passed,rejection_reason=None if passed else "bidirectional_entailment_below_threshold"))
        if passed and len(text)<len(g["display_text"]):g.update(display_text=text,compression_status=method+"_nli_checked_candidate")
    for g in groups:
        g["display_review_reasons"]=[]
        if len(g["display_text"].split())>policy["max_display_words"]:g["display_review_reasons"].append("too_long_after_safe_compression")
        if re.match(r"^(?:this|these|those|it|they|such|the former|the latter)\b",g["display_text"],re.I):g["display_review_reasons"].append("unresolved_leading_reference")
        g["display_eligible"]=not g["display_review_reasons"]
        g["source_propositions"]=[by_id[pid] for pid in g["members"]]
    projected={}
    for r in relations:
        a,b=owner[r["a"]],owner[r["b"]]
        if a==b:continue
        key=(a,b,r["kind"])
        if key not in projected or r["cosine"]>projected[key]["cosine"]:projected[key]=dict(r,a=a,b=b,evidence_proposition_ids=[r["a"],r["b"]])
    manifest=dict(version=VERSION,status="complete",raw_manifest_sha256=digest(raw_folder/"manifest.json"),bundle_sha256=digest(bundle/"run_manifest.json"),
                  code_sha256=CODE_SHA256,models=model_manifest,policy=policy,anchor=anchor,
                  counts=dict(raw=len(all_items),eligible=len(items),excluded=len(excluded),claims=len(groups),merged=len(items)-len(groups),semantic_merge_proposals=sum(r["kind"]=="equivalent_candidate" and not r["automatic_merge_allowed"] for r in relations),
                              display_eligible=sum(g["display_eligible"] for g in groups),shortened=sum(g["compression_status"]!="original" for g in groups),
                              relations=dict(Counter(r["kind"] for r in projected.values()))),seconds=round(time.time()-started,2),
                  limitations=["Generic SNLI/MultiNLI NLI and generic sentence embeddings; not calibrated on Campbell/Cas9.",
                    "Thresholds and ranking weights are disclosed engineering policies, not validated educational criteria.",
                    "Model entailment is not scientific truth, pedagogical prerequisite or user mastery.",
                    "Only identical normalized statements with compatible definition identity merge automatically; semantic equivalence stays a review proposal.",
                    "Compression is conservatively rejected on missing cues/numbers/concepts or failed bidirectional NLI.",
                    "No required-background K is invented; uncovered research findings are not classified as missing prerequisites."])
    output.parent.mkdir(parents=True,exist_ok=True);temporary=Path(tempfile.mkdtemp(prefix=".semantic-",dir=output.parent))
    try:
        for name,value in (("claims.json",ordered),("relations.json",list(projected.values())),("pair_audit.json",relations),("compression_audit.json",compression_audit),("excluded.json",excluded)):
            write_json(temporary/name,value)
        manifest["files"]={p.name:digest(p) for p in temporary.iterdir()}
        write_json(temporary/"manifest.json",manifest);temporary.replace(output)
    finally:
        if temporary.exists():shutil.rmtree(temporary)
    progress("complete",len(groups),len(groups));return manifest


def read_semantic(bundle,raw,folder):
    folder=Path(folder);manifest=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    if manifest["version"]!=VERSION or manifest["status"]!="complete" or manifest["raw_manifest_sha256"]!=digest(Path(raw)/"manifest.json") or manifest["bundle_sha256"]!=digest(Path(bundle)/"run_manifest.json"):
        raise ValueError("Stale semantic revision; rebuild after raw proposition changes")
    for name,expected in manifest["files"].items():
        if digest(folder/name)!=expected:raise ValueError("Semantic artifact hash mismatch")
    return dict(manifest=manifest,claims=json.loads((folder/"claims.json").read_text(encoding="utf-8")),relations=json.loads((folder/"relations.json").read_text(encoding="utf-8")))


def overview(result,limit=20):
    claims={g["claim_id"]:g for g in result["claims"] if g["display_eligible"]}
    papers=sorted((g for g in claims.values() if g["source"]=="paper"),key=lambda g:(-g["ranking_score"],g["claim_id"]))
    selected=[];reasons={};selected_papers=[]
    similarities={frozenset((r["a"],r["b"])):r["cosine"] for r in result["relations"]}
    while papers and len(selected)<limit:
        paper=max(papers,key=lambda g:(.75*g["ranking_score"]-.25*max((similarities.get(frozenset((g["claim_id"],other)),0) for other in selected_papers),default=0),g["claim_id"]))
        papers.remove(paper);selected_papers.append(paper["claim_id"])
        selected.append(paper["claim_id"]);reasons[paper["claim_id"]]="paper_relevance_candidate"
        bridges=[]
        for r in result["relations"]:
            if paper["claim_id"] not in {r["a"],r["b"]} or r["kind"] not in {"equivalent_candidate","a_entails_b_candidate","b_entails_a_candidate","overlap_with_scope_difference"}:continue
            other=r["b"] if r["a"]==paper["claim_id"] else r["a"]
            if other in claims and claims[other]["source"]=="base":bridges.append((r["cosine"],other))
        for _,other in sorted(bridges,reverse=True)[:2]:
            if other not in selected and len(selected)<limit:selected.append(other);reasons[other]="model_relation_to_selected_paper_not_prerequisite"
    ids=set(selected)
    return dict(nodes=[dict(claims[c],selection_reason=reasons[c]) for c in selected],
                edges=[r for r in result["relations"] if r["a"] in ids and r["b"] in ids and r["kind"]!="unresolved"],
                manifest=result["manifest"],basis="proposition_relations_drive_selection_no_source_quota",mastery="not_assessed")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bundle",type=Path,required=True);p.add_argument("--raw",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--progress-file",type=Path);p.add_argument("--compression-limit",type=int,default=40)
    args=p.parse_args();print(json.dumps(build(args.bundle,args.raw,args.output,args.progress_file,args.compression_limit)["counts"],indent=2))
