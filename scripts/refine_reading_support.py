"""Resume source-bound textbook enrichment and within-paper supporting sentences."""
import argparse
import json
from pathlib import Path
import time
from prepared_background import read_prepared,execute as prepare_background
from reading_foundations import enrich
from paper_support import execute as paper_support
from paper_content_roles import execute as prepare_roles
from stable_qwen import atomic_json
from paper_claim_relations import execute as prepare_relations
from background_gap_repair import execute as repair_gaps


def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--run',type=Path);g.add_argument('--run-root',type=Path);a=p.parse_args()
    runs=[a.run] if a.run else sorted(r for r in a.run_root.iterdir() if (r/'analysis/prepared_background/report.json').is_file())
    for run in runs:
        start=time.perf_counter();result=dict(run=run.name)
        for name,action in [('content_roles',lambda:prepare_roles(run)),('paper_relations',lambda:prepare_relations(run)),('background_requirements',lambda:prepare_background(run)),('textbook',lambda:enrich(run,read_prepared(run,include_enrichment=False))),('gap_repair',lambda:repair_gaps(run)),('paper',lambda:paper_support(run))]:
            try:result[name]=action()
            except Exception as exc:result[name]=dict(status='failed',error_type=type(exc).__name__)
            atomic_json(run/'analysis/reading_support_refinement_status.json',result)
            print(json.dumps(dict(run=run.name,stage=name,seconds=round(time.perf_counter()-start,3),result=result[name]),ensure_ascii=False),flush=True)
        result['seconds']=round(time.perf_counter()-start,3);atomic_json(run/'analysis/reading_support_refinement_status.json',result)

if __name__=='__main__':main()
