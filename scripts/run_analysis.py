"""Run the same source-bound analysis as web uploads, with explicit input PDFs."""
import argparse
from pathlib import Path
import shutil
from demo_runtime import add_run_arguments,pipeline

def main():
    parser=argparse.ArgumentParser(description=__doc__);add_run_arguments(parser)
    parser.add_argument('--resume',action='store_true');args=parser.parse_args();run=args.output_dir.resolve().parent
    if args.output_dir.name!='analysis':parser.error('--output-dir must end with /analysis')
    inputs=run/'inputs';inputs.mkdir(parents=True,exist_ok=True)
    for name in ('paper','textbook'):
        source=getattr(args,name)
        if source:
            target=inputs/(name+'.pdf')
            if target.resolve()!=source.resolve():
                if target.exists():raise ValueError('Refusing to overwrite an existing input')
                shutil.copy2(source,target)
            setattr(args,name,target)
    if args.textbook and not args.resume:
        from learning_library import LearningLibrary
        from stable_qwen import atomic_json
        library=LearningLibrary(run.parent)
        book=library.register(args.textbook,'textbook.pdf')
        library.compose(run,[book['id']])
        atomic_json(run/'job.json',dict(run_id=run.name,status='queued',paper_name=args.paper.name,textbook_name=book['title'],library_book_ids=[book['id']]))
    pipeline(args)
if __name__=='__main__':main()
