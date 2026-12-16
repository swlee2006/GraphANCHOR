# -*- coding: utf-8 -*-
"""Local API connection; secrets stay in macOS Keychain or Windows Credential Manager."""

from prompt_store import prompt_text
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
CONFIG=ROOT/"outputs/department_connection/connection.json"
DEFAULT_URL=""
DEFAULT_MODEL="Qwen3.8-Flash-Next-NVFP4"


def storage_name():
    if sys.platform=="darwin":return "macOS Keychain"
    if os.name=="nt":return "Windows Credential Manager"
    raise RuntimeError("A supported operating-system credential store is required")


def vault():
    # Explicit backend: never fall back to a plaintext third-party keyring.
    if sys.platform=="darwin":
        from keyring.backends.macOS import Keyring
        return Keyring()
    if os.name=="nt":
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    raise RuntimeError("A supported operating-system credential store is required")


def validate_url(value):
    value=value.strip().rstrip("/")
    parsed=urlsplit(value)
    if parsed.scheme not in ("https","http") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Use the API base URL only, without keys, credentials or query parameters")
    return value


def service(url):
    return "GraphAnchor.department."+hashlib.sha256(url.encode()).hexdigest()[:20]


def load_config():
    config=json.loads(CONFIG.read_text(encoding="utf-8"))
    config["base_url"]=validate_url(config["base_url"])
    if config.get("service")!=service(config["base_url"]):raise ValueError("Credential endpoint mismatch")
    if not isinstance(config.get("model"),str) or not config["model"].strip():raise ValueError("Missing model ID")
    return config


def connection():
    config=load_config()
    secret=vault().get_password(config["service"],"api-key")
    if not secret:raise RuntimeError("No saved key; run configure in your terminal")
    return config,secret


def make_client(config,secret,timeout=30):
    from openai import OpenAI
    return OpenAI(base_url=config["base_url"],api_key=secret,timeout=timeout,max_retries=0)


def configure():
    if not sys.stdin.isatty():raise RuntimeError("Run configure in your own interactive terminal")
    storage=storage_name()
    print("API key is hidden and stored only in "+storage+". Do not paste it into chat.")
    url=validate_url(input("OpenAI-compatible API base URL: "))
    if urlsplit(url).scheme=="http":
        print("WARNING: HTTP does not encrypt the key in transit. Use HTTPS if your department supports it.")
        if input("Use this course HTTP endpoint on the approved network? [y/N]: ").strip().lower()!="y":
            raise RuntimeError("Cancelled; ask the department for its HTTPS endpoint")
    secret=getpass.getpass("Department API key (hidden): ").strip()
    if not secret:raise ValueError("Empty key")
    with make_client(dict(base_url=url),secret) as client:
        ids=[m.id for m in client.models.list().data]
    if not ids:raise RuntimeError("No models listed")
    print("Available model IDs:")
    for model in ids:print("  "+model)
    model=input("Exact chat model ID [Enter: "+DEFAULT_MODEL+"]: ").strip() or DEFAULT_MODEL
    if model not in ids:raise ValueError("Model ID was not listed; use its exact spelling")
    config=dict(version=1,base_url=url,model=model,service=service(url),storage=storage)
    # Never write the key to config, reports, command arguments or shell history.
    vault().set_password(config["service"],"api-key",secret)
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    CONFIG.write_text(json.dumps(config,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Configured. Key is in "+storage+"; config contains URL/model only.")


def probe():
    config,secret=connection()
    started=time.perf_counter()
    with make_client(config,secret,timeout=90) as client:
        result=client.chat.completions.create(model=config["model"],
            messages=[dict(role="user",content=prompt_text("department_connection", "probe_reply"))],
            temperature=0,max_tokens=256,reasoning_effort="low")
    choice=result.choices[0]
    report=dict(api_reachable=True,requested_model=config["model"],served_model=result.model,
        elapsed_seconds=round(time.perf_counter()-started,3),finish_reason=choice.finish_reason,
        answer_nonempty=bool(choice.message.content),
        usage=result.usage.model_dump() if result.usage else None,
        no_research_source_text_sent=True)
    (CONFIG.parent/"probe.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))


def run_script(arguments):
    arguments=arguments[1:] if arguments[:1]==["--"] else arguments
    if not arguments:raise ValueError("Supply a repository Python script after --")
    script=(ROOT/arguments[0]).resolve()
    if not script.is_relative_to(ROOT/"scripts") or script.suffix!=".py" or not script.is_file():
        raise ValueError("Only existing Python scripts inside this repository's scripts directory are allowed")
    config,secret=connection()
    env=dict(os.environ,OPENAI_BASE_URL=config["base_url"],OPENAI_API_KEY=secret,OPENAI_MODEL=config["model"])
    env.update(GRAPHANCHOR_LLM_BASE_URL=config["base_url"],GRAPHANCHOR_LLM_API_KEY=secret,GRAPHANCHOR_LLM_MODEL=config["model"])
    return subprocess.run([sys.executable,"-u",str(script),*arguments[1:]],cwd=ROOT,env=env).returncode


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["configure","probe","status","forget","run"])
    parser.add_argument("arguments",nargs=argparse.REMAINDER)
    args=parser.parse_args()
    try:
        if args.command=="configure":configure()
        elif args.command=="probe":probe()
        elif args.command=="run":return run_script(args.arguments)
        elif args.command=="status":
            if not CONFIG.exists():print("Not configured");return 1
            config=load_config()
            print(json.dumps(dict(configured=True,model=config["model"],
                credential_present=bool(vault().get_password(config["service"],"api-key"))),ensure_ascii=False))
        elif CONFIG.exists():
            config=load_config()
            vault().delete_password(config["service"],"api-key")
            CONFIG.unlink()
            print("Saved connection removed")
        return 0
    except Exception as exc:
        # SDK/keyring exception strings may contain remote content or secrets.
        print(json.dumps(dict(status="failed",error_type=type(exc).__name__,
            http_status=getattr(exc,"status_code",None),
            hint="Check URL, network, model ID and operating-system credential access; never share your key.")),file=sys.stderr)
        return 1


if __name__=="__main__":raise SystemExit(main())
