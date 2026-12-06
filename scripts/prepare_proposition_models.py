"""Download pinned public model snapshots; no document content leaves this PC."""
import json
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
HOME=ROOT/"external_models/semantic_models"
os.environ["HF_HOME"]=str(HOME/"cache")
os.environ["TRANSFORMERS_CACHE"]=str(HOME/"cache/hub")
from huggingface_hub import HfApi,snapshot_download

MODELS={"embedding":"sentence-transformers/all-MiniLM-L6-v2",
        "nli":"cross-encoder/nli-deberta-v3-small", "compression":"google/flan-t5-small"}


if __name__=="__main__":
    HOME.mkdir(parents=True,exist_ok=True)
    manifest={}
    for role,model in MODELS.items():
        info=HfApi().model_info(model)
        files={f.rfilename for f in info.siblings}
        weight="model.safetensors" if "model.safetensors" in files else "pytorch_model.bin"
        patterns=[weight,"config.json","tokenizer*","special_tokens_map.json","spm.model","spiece.model","vocab*","generation_config.json"]
        folder=HOME/role
        snapshot_download(model,revision=info.sha,local_dir=str(folder),local_dir_use_symlinks=False,allow_patterns=patterns,max_workers=2)
        manifest[role]=dict(model=model,revision=info.sha,path=str(folder),weight=weight)
        print(role,info.sha,flush=True)
    (HOME/"models.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
