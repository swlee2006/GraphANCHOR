"""Atomic run artifacts and deterministic fingerprints for the current demo."""
import hashlib,json,uuid
from pathlib import Path
MODEL="Qwen3.8-Flash-Next-NVFP4"

def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        temporary.replace(path)
    finally:
        if temporary.exists():temporary.unlink()


def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))


def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True).encode()).hexdigest()
