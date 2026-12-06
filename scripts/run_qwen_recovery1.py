"""One unchanged sentence, larger generation budget, separate recovery history."""
import argparse
import json
from pathlib import Path

import qwen_demo_component as frozen
from scientific_claim_component import SchemaLLM


class RecoveryClient(SchemaLLM):
    def __init__(self, *args, **kwargs):
        kwargs["timeout"] = 600
        super().__init__(*args, **kwargs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    if len(frozen.read(args.run / "inputs.json")) != 1:
        raise ValueError("Recovery requires exactly one frozen sentence")
    frozen.SchemaLLM = RecoveryClient
    print("One sentence; max_tokens=8192, low reasoning, timeout=600s, no SDK retries", flush=True)
    print(json.dumps(frozen.infer(args.run, max_requests=1, max_tokens=8192)))
