"""Retrieve source sentences, then bidirectional NLI; never infer prerequisites."""
import argparse
import json
from pathlib import Path
from kg_bundle import digest,write_json
from proposition_pipeline import read_result
from event_graph import read_events
from paper_abstract import extract_abstract
from proposition_highlights import rank_for_views


def classify_pair(forward,reverse,threshold=.85):
    if forward.get("truncated") or reverse.get("truncated"):return "unresolved"
    if max(forward["contradiction"],reverse["contradiction"])>=threshold:return "contradiction_candidate"
    if min(forward["entailment"],reverse["entailment"])>=threshold:return "equivalent_claim_candidate"
    if forward["entailment"]>=threshold:return "base_supports_paper_candidate"
    if reverse["entailment"]>=threshold:return "paper_supports_base_candidate"
    return "related_context_unverified"


def build(folder):
    from semantic_propositions import Models,ROOT
    analysis=folder/"analysis";bundle=analysis/"bundle"
    def revision(name,default):
        pointer=analysis/(name+"_current.json")
        path=(analysis/json.loads(pointer.read_text(encoding="utf-8"))["directory"]).resolve() if pointer.exists() else analysis/default
        if not path.is_relative_to(analysis.resolve()):raise ValueError("Invalid revision")
        return path
    rawdir=revision("propositions","propositions");eventdir=revision("events","events")
    raw=read_result(bundle,rawdir);events=read_events(bundle,rawdir,eventdir)
    abstract=extract_abstract(folder/"inputs/paper.pdf")
    ranking=rank_for_views(raw["propositions"],events,abstract,paper_path=folder/"inputs/paper.pdf")
    selected={p["proposition_id"] for p in ranking["sources"]["paper"][:12]}
    papers=[p for p in raw["propositions"] if p["proposition_id"] in selected]
    base=[p for p in raw["propositions"] if p["source"]=="base"]
    if not papers or not base:raise ValueError("No source propositions for bridge analysis")
    models=json.loads((ROOT/"external_models/semantic_models/models.json").read_text(encoding="utf-8"))
    progress=lambda stage,*numbers:print(stage,*numbers,flush=True)
    engine=Models(models,analysis/"semantic_cache",progress)
    vectors=engine.encode([p["quote"] for p in papers+base]);candidates=[]
    for i,p in enumerate(papers):
        similarity=vectors[len(papers):]@vectors[i]
        for j in similarity.argsort()[::-1][:3]:candidates.append((p,base[int(j)],float(similarity[j])))
    pairs=[(b["quote"],p["quote"]) for p,b,_ in candidates]
    scores=engine.nli(pairs+[(p,b) for b,p in pairs],"bidirectional_claim_inference")
    output=[]
    for i,(p,b,cosine) in enumerate(candidates):
        forward,reverse=scores[i],scores[i+len(candidates)]
        output.append(dict(paper_proposition_id=p["proposition_id"],base_proposition_id=b["proposition_id"],
            paper_quote=p["quote"],base_quote=b["quote"],paper_page=p["pdf_page"],base_page=b["pdf_page"],
            cosine=cosine,base_to_paper=forward,paper_to_base=reverse,kind=classify_pair(forward,reverse)))
    artifact=dict(status="complete",raw_sha256=digest(rawdir/"manifest.json"),events_sha256=digest(eventdir/"manifest.json"),
        ranking_code_sha256=digest(Path(__file__).with_name("proposition_highlights.py")),paper_sha256=digest(folder/"inputs/paper.pdf"),
        abstract=abstract,models={k:models[k] for k in ("embedding","nli")},threshold=.85,
        candidate_policy="top12_abstract_guided_paper_claims_top3_dense_base_sentences_each",pairs=output,
        limitations=["Generic NLI is not calibrated on this biology domain.","Neutral is not lack of background value.","No prerequisite or student readiness inference.","No percentage of all knowledge explained can be inferred from retrieved pairs."])
    write_json(analysis/"proposition_bridges.json",artifact)
    print(json.dumps(dict(pairs=len(output),kinds={kind:sum(p["kind"]==kind for p in output) for kind in {p["kind"] for p in output}})),flush=True)


def read_bridges(analysis,raw,event):
    path=analysis/"proposition_bridges.json"
    if not path.exists():return dict(status="not_analyzed",pairs=[])
    value=json.loads(path.read_text(encoding="utf-8"))
    if (value["raw_sha256"]!=digest(raw/"manifest.json") or value["events_sha256"]!=digest(event/"manifest.json")
        or value.get("ranking_code_sha256")!=digest(Path(__file__).with_name("proposition_highlights.py"))
        or value.get("paper_sha256")!=digest(analysis.parent/"inputs/paper.pdf")):
        return dict(status="stale_rebuild_required",pairs=[])
    return value


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--run-dir",type=Path,required=True)
    build(parser.parse_args().run_dir)
