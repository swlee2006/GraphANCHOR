"""Explicitly refine saved background analyses without rerunning paper extraction.

Previous reports and protocols are retained. A fixed paper dependency is recorded,
and unresolved source/interpretation checks remain unknown.
"""
import argparse,json,shutil,time
from pathlib import Path
from stable_qwen import atomic_json
from kg_bundle import digest

def execute(run,phase='gaps',cache_policy='off'):
    from execution_protocol import write_protocol
    from prepared_background import read_prepared
    from learning_library import describe_sources
    run=Path(run);stamp=str(time.time_ns());archive=run/'analysis/refinement_history'/stamp
    for stage in ['prepared_background','reading_foundations','background_gap_repair','background_explanation_precision']:
        p=run/'analysis'/stage/'report.json'
        if p.is_file():
            destination=archive/stage;destination.mkdir(parents=True,exist_ok=True);shutil.copy2(p,destination/'report.json')
    previous=run/'analysis/execution_protocol.json'
    previous_value=json.loads(previous.read_text()) if previous.is_file() else {}
    before=read_prepared(run);protocol=write_protocol(run,cache_policy)
    protocol['paper_dependency']=dict(policy='existing saved paper extraction retained; no inference replay claimed',
        prior_protocol=previous_value,event_pointer=json.loads((run/'analysis/events_current.json').read_text()))
    atomic_json(previous,protocol)
    stages=[]
    def stage(name,action):
        atomic_json(run/'analysis/pipeline_status.json',dict(status='running',stage=name,stages=stages))
        tick=time.perf_counter();value=action();stages.append(dict(stage=name,seconds=round(time.perf_counter()-tick,3),result=value));return value
    if phase=='all' or not before:
        from native_document_pipeline import prepare_textbook
        prepare_textbook(run,stage)
    else:
        from background_gap_repair import execute as repair
        from background_explanation_precision import execute as precision
        for name,action,directory in [('targeted_background_repair',lambda:repair(run),'background_gap_repair'),('background_explanation_precision',lambda:precision(run),'background_explanation_precision')]:
            marker=run/'analysis'/directory/'unavailable.json'
            try:stage(name,action)
            except Exception as exc:
                stages.append(dict(stage=name,status='failed',error_type=type(exc).__name__))
                atomic_json(marker,dict(status='failed',error_type=type(exc).__name__,policy='prior_verified_background_preserved'))
            else:marker.unlink(missing_ok=True)
    after=describe_sources(run,read_prepared(run));errors=[str(p.relative_to(run)) for p in (run/'analysis').glob('*/unavailable.json')]
    result=dict(run=run.name,phase=phase,before=before.get('counts',{}),after=after.get('counts',{}),stages=stages,unavailable=errors,archive=str(archive))
    atomic_json(archive/'refinement.json',result);atomic_json(run/'refinement_result.json',result)
    atomic_json(run/'evaluated_background.json',after)
    atomic_json(run/'analysis/pipeline_status.json',dict(status='complete',stage='complete',stages=stages,unavailable=errors))
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,nargs='+',required=True);p.add_argument('--phase',choices=['gaps','all'],default='gaps');p.add_argument('--cache-policy',choices=['off','exact'],default='off')
    a=p.parse_args()
    for run in a.run:execute(run,a.phase,a.cache_policy)
if __name__=='__main__':main()
