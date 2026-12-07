"""Complete missing initial-map E reviews, reusing saved retrieval and textbook D."""
import argparse
import json
from pathlib import Path
import time
from shared_textbook_background import prepare_initial_map


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--run',type=Path)
    group.add_argument('--run-root',type=Path)
    args=parser.parse_args()
    runs=[args.run] if args.run else sorted(p for p in args.run_root.iterdir() if (p/'analysis/document_background/tasks.json').is_file())
    for run in runs:
        start=time.perf_counter();summary=prepare_initial_map(run)
        print(json.dumps(dict(run=run.name,seconds=round(time.perf_counter()-start,3),**summary)),flush=True)


if __name__=='__main__':main()
