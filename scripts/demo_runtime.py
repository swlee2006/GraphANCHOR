"""Current demo configuration: one native PDF -> LLM -> evidence -> reading-map path."""
import sys
from pathlib import Path
from native_document_pipeline import pipeline
ROOT=Path(__file__).resolve().parents[1]
def add_run_arguments(p):
    p.add_argument('--paper',type=Path,required=True)
    p.add_argument('--textbook',type=Path)
    p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--catalog',type=Path)
    p.add_argument('--scope-units',type=int,default=20)
    p.add_argument('--seed-limit',type=int,default=5)
    p.add_argument('--threads',type=int,default=2)
    p.add_argument('--knowledge-provider',choices=['extractive','llm'],default='extractive')
    p.add_argument('--knowledge-model')
    p.add_argument('--proposition-provider',choices=['topdown'],default='topdown')
    p.add_argument('--semantic-provider',choices=['off'],default='off')
    p.add_argument('--event-provider',choices=['qwen'],default='qwen')
    p.add_argument('--qwen-paper-limit',type=int,default=0)
    p.add_argument('--qwen-base-limit',type=int,default=0)
    p.add_argument('--qwen-effort',choices=['none','low'],default='none')
    p.add_argument('--cache-policy',choices=['exact','off'],default='exact')
    p.set_defaults(prepare_python=Path(sys.executable),native_document=True,defer_events=False)
