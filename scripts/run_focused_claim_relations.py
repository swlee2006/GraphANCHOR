"""Run a bounded E-stage pilot, or inspect its plan without making API calls."""
import argparse
import json
from pathlib import Path

from event_graph import read_events
from proposition_pipeline import read_result
from paper_abstract import extract_abstract
from proposition_highlights import rank_for_views
from focused_claim_relations import make_plan, cache_folder, snapshot, infer
from stable_qwen import atomic_json


def load(run, event_revision=None, include_supplement=True):
    run=Path(run);analysis=run/"analysis"
    pointer=json.loads((analysis/"events_current.json").read_text(encoding="utf-8")) if event_revision is None else {"directory":str(event_revision)}
    event_folder=(analysis/pointer["directory"]).resolve()
    if analysis.resolve() not in event_folder.parents:
        raise ValueError("Invalid event revision")
    raw=analysis/"propositions";bundle=analysis/"bundle"
    raw_pointer=analysis/"propositions_current.json"
    if raw_pointer.exists():
        raw=(analysis/json.loads(raw_pointer.read_text(encoding="utf-8"))["directory"]).resolve()
        if analysis.resolve() not in raw.parents:
            raise ValueError("Invalid source proposition revision")
    if (event_folder/"claim_propositions/manifest.json").is_file():raw=event_folder/"claim_propositions"
    result=read_events(bundle,raw,event_folder,include_supplement=include_supplement)
    # E targets follow the explanation plan's role requirements, not merely
    # the map's looser display criterion (two concepts can share one role).
    allowed=set(result.get("explanation_plan",{}).get("paper_event_ids",[]))
    for event in result["events"]:
        if event["source"]=="paper" and event["event_id"] not in allowed:
            event["display_eligible"]=False
    props=read_result(bundle,raw)["propositions"]
    ranking=rank_for_views(props,result,extract_abstract(run/"inputs/paper.pdf"),paper_path=run/"inputs/paper.pdf")
    return result,props,ranking


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",type=Path,required=True)
    parser.add_argument("--report",type=Path,required=True)
    parser.add_argument("--event-revision",type=Path,help="Analyze a completed revision before publishing its pointer")
    parser.add_argument("--limit",type=int,default=3,choices=range(2,7))
    parser.add_argument("--target")
    parser.add_argument("--concept")
    parser.add_argument("--expanded",action="store_true")
    parser.add_argument("--prepare-only",action="store_true")
    parser.add_argument("--retry-failed",action="store_true",help="Explicit one-time retry of failed pairs; preserve previous attempts")
    args=parser.parse_args()
    result,props,ranking=load(args.run,args.event_revision)
    plan=make_plan(result,props,ranking,args.limit,args.target,args.concept,args.expanded)
    folder=cache_folder(args.run/"analysis",result)
    report=snapshot(plan,folder) if args.prepare_only else infer(plan,folder,args.retry_failed)
    atomic_json(args.report,report)
    print(json.dumps({k:report.get(k) for k in ("counts","new_pairs","new_requests","cached_pairs","invocation_seconds")}))
