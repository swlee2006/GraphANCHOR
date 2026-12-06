"""Conservative secret-pattern checks; never print matched credential values."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
RULES={
    'api_key':re.compile(rb'sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}'),
    'github_token':re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})'),
    'aws_access_key':re.compile(rb'(?:AKIA|ASIA)[A-Z0-9]{16}'),
    'private_key':re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
}
TEXT={'.py','.js','.mjs','.html','.css','.md','.txt','.json','.jsonl','.yml','.yaml','.toml','.ps1','.ini','.cfg','.log'}
MAX_BYTES=20*1024*1024

def forbidden_public_path(name):
    path=Path(name);parts=path.parts
    if not parts:return False
    first=parts[0].lower()
    if first in {'outputs','data','external_models','private_archive','etc','.aws','.codex','.agents'} or first.startswith('.venv'):return True
    if path.name.startswith('.env') or path.name in {'connection.json','probe.json'}:return True
    if 'irb' in path.name.lower():return True
    return path.suffix.lower() in {'.pdf','.docx','.pptx','.hwp','.rtf','.zip','.7z','.npz','.pkl','.log','.key','.pem','.sqlite3','.db'}


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)


def findings(data,name,object_id=None):
    return [dict(path=name,line=data.count(b'\n',0,m.start())+1,kind=kind,
                 **({'object':object_id} if object_id else {}))
            for kind,rule in RULES.items() for m in rule.finditer(data)]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--history-ref');args=parser.parse_args()
    hits=[];skipped=[];count=0;policy_hits=[]
    if args.history_ref:
        entries=git('rev-list','--objects',args.history_ref).splitlines()
        candidates={}
        for entry in entries:
            parts=entry.split(b' ',1)
            if len(parts)!=2:continue
            oid=parts[0].decode('ascii');name=parts[1].decode('utf-8','replace')
            if forbidden_public_path(name):policy_hits.append(dict(path=name,object=oid,kind='private_or_nonredistributable_path'))
            if Path(name).suffix.lower() in TEXT:candidates[oid]=name
        process=subprocess.Popen(['git','cat-file','--batch'],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        try:
            for oid,name in candidates.items():
                process.stdin.write((oid+'\n').encode('ascii'));process.stdin.flush()
                header=process.stdout.readline().split()
                if len(header)!=3:raise ValueError('Unexpected Git object response')
                size=int(header[2])
                if size>MAX_BYTES:
                    remaining=size
                    while remaining:
                        block=process.stdout.read(min(remaining,1024*1024))
                        if not block:raise ValueError('Incomplete Git object')
                        remaining-=len(block)
                    skipped.append(dict(path=name,object=oid,bytes=size))
                else:
                    data=process.stdout.read(size);count+=1;hits.extend(findings(data,name,oid))
                if process.stdout.read(1)!=b'\n':raise ValueError('Incomplete Git object separator')
        finally:
            process.stdin.close();process.stdout.close();process.wait()
    else:
        names={name.decode('utf-8') for name in git('ls-files','-c','-o','--exclude-standard','-z').split(b'\0') if name}
        for name in sorted(names):
            path=ROOT/name
            if forbidden_public_path(name):policy_hits.append(dict(path=name,kind='private_or_nonredistributable_path'))
            if not path.is_file() or path.suffix.lower() not in TEXT:continue
            if path.stat().st_size>MAX_BYTES:skipped.append(dict(path=name,bytes=path.stat().st_size));continue
            count+=1;hits.extend(findings(path.read_bytes(),name))
    print(json.dumps(dict(scope=args.history_ref or 'tracked_and_nonignored_worktree',text_objects_scanned=count,
                         findings_without_values=hits,publication_policy_findings=policy_hits,oversized_not_scanned=skipped,
                         limitation='Pattern scan only; does not establish absence of secrets or redistribution rights.'),ensure_ascii=False,indent=2))
    if hits or policy_hits or skipped:raise SystemExit(1)


if __name__=='__main__':main()
